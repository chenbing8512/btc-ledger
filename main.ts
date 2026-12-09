// BTC Ledger bot: strict trend-following with drawdown control.
//
// Score = final BTC x (1 - worst drawdown), so the bot is built to lose
// little in chop or downtrends and ride sustained uptrends. It enters only
// on a confirmed trend (fast EMA above slow EMA, price above fast EMA,
// 4-candle momentum > 0.5% and 3-hour return >= 2%), sizes 30% of total
// holdings (20% when recent volatility is high), and exits everything on a
// 3% stop-loss from the fill price, a 4% trailing stop from the peak, or a
// fast-EMA cross below the slow EMA. A cooldown blocks re-entry for 8 steps
// after a stop-out. No entries after step 260; all positions are closed at
// step 276 so the final steps cannot add drawdown. If no trade has filled
// by step 192, it takes one 20% fallback trade in the strongest asset, so
// the entry always clears the "at least one filled trade" bar.
//
// The bot keeps its own exact replica of the replay ledger (BigInt pBTC):
// BTC balance, per-asset quantities, latest closes and pending fills, so
// every size is computed from true total holdings E and no buy can be
// rejected for insufficient BTC. Fills are applied when an asset's next
// line arrives (its open is then known), exactly as the replay fills them
// before that step's first line. Deterministic: no randomness, no clock,
// no network, no floats in any money arithmetic (floats only for EMA and
// log-return ratios). See STRATEGY.md for the full description.
//
// Protocol (agent-fun/btc-ledger/v1): one JSON candle per line on stdin,
// exactly one JSON decision per line on stdout, then stdin closes and the
// bot exits. Laid out like the kit baselines: one file, no import, erasable
// TypeScript (Node 22 runs it as it is). Lines split on "\n" alone; every
// line read is answered, an unparseable one with a hold.

const PBTC = 10n ** 12n;
const START_PBTC = PBTC;
const STEP_MS = 15 * 60_000;
const HOLD = '{"action":"hold"}\n';

// Strategy parameters (see STRATEGY.md for why each is set this way).
const EMA_F = 8;
const EMA_S = 32;
const MOM_N = 4;
const MOM_MIN = 0.005;
const RET_N = 13; // 12 closes back = 3 hours
const RET_MIN = 0.02;
const VOL_N = 24;
const VOL_HI = 0.004;
const BUY_PCT = 30;
const STOP = 0.03;
const TRAIL = 0.04;
const COOL = 8;
const END_ENTER = 260;
const END_EXIT = 276;
const FALLBACK_STEP = 192;
const FALLBACK_PCT = 20;

interface Pending {
  asset: string;
  side: 'buy' | 'sell';
  amount: bigint;
}

interface Position {
  entry: bigint; // fill price (open of the filling candle), pBTC
  peak: bigint; // highest close seen while holding, pBTC
}

let btc = START_PBTC;
const qty = new Map<string, bigint>();
const latest = new Map<string, bigint>();
const closes = new Map<string, number[]>();
const emaF = new Map<string, number>();
const emaS = new Map<string, number>();
const positions = new Map<string, Position>();
const coolUntil = new Map<string, number>();
const pending: Pending[] = [];
let tradesFilled = 0;
let step = -1;
let lastT: number | null = null;

function equity(): bigint {
  let e = btc;
  for (const [a, q] of qty) {
    if (q > 0n) e += (q * latest.get(a)!) / PBTC;
  }
  return e;
}

/** Apply this asset's pending order at its open (the fill the replay made). */
function fillPending(asset: string, open: bigint): void {
  for (let i = pending.length - 1; i >= 0; i--) {
    const p = pending[i]!;
    if (p.asset !== asset) continue;
    pending.splice(i, 1);
    if (p.side === 'buy') {
      const q = ((p.amount * 9970n) / 10000n * PBTC) / open;
      if (q === 0n) continue;
      btc -= p.amount;
      qty.set(asset, (qty.get(asset) ?? 0n) + q);
      positions.set(asset, { entry: open, peak: open });
      tradesFilled += 1;
    } else {
      const gross = (p.amount * open) / PBTC;
      btc += (gross * 9970n) / 10000n;
      const left = (qty.get(asset) ?? 0n) - p.amount;
      qty.set(asset, left > 0n ? left : 0n);
      if (left <= 0n) positions.delete(asset);
      tradesFilled += 1;
    }
  }
}

function tryBuy(asset: string, pct: number): boolean {
  const want = (equity() * BigInt(pct)) / 100n;
  const waiting = pending.reduce((s, p) => (p.side === 'buy' ? s + p.amount : s), 0n);
  if (want > btc - waiting) return false;
  if (want > ((btc - waiting) * 9n) / 10n) return false; // keep a BTC buffer
  pending.push({ asset, side: 'buy', amount: want });
  return true;
}

function trySell(asset: string, pct: number): boolean {
  const want = (equity() * BigInt(pct)) / 100n;
  const selling = pending.reduce((s, p) => (p.side === 'sell' && p.asset === asset ? s + p.amount : s), 0n);
  const left = (qty.get(asset) ?? 0n) - selling;
  if (left <= 0n) return false;
  const q = (want * PBTC) / latest.get(asset)!;
  if (q === 0n) return false;
  pending.push({ asset, side: 'sell', amount: q >= left ? left : q });
  return true;
}

function decide(line: string): object {
  let c: { asset?: unknown; t?: unknown; open?: unknown; close?: unknown };
  try {
    c = JSON.parse(line);
  } catch {
    return { action: 'hold' };
  }
  if (c === null || typeof c !== 'object') return { action: 'hold' };
  const { asset, t, open, close } = c;
  if (
    typeof asset !== 'string' ||
    !Number.isSafeInteger(t) ||
    typeof open !== 'string' ||
    typeof close !== 'string' ||
    !/^[0-9]{1,20}$/.test(open) ||
    !/^[0-9]{1,20}$/.test(close)
  ) {
    return { action: 'hold' };
  }
  if (lastT === null || (t as number) !== lastT) {
    step += 1;
    lastT = t as number;
  }
  const o = BigInt(open);
  const k = BigInt(close);
  if (pending.some((p) => p.asset === asset)) fillPending(asset as string, o);
  latest.set(asset as string, k);
  const hist = closes.get(asset as string) ?? [];
  hist.push(Number(k));
  closes.set(asset as string, hist);
  const kf = 2 / (EMA_F + 1);
  const ks = 2 / (EMA_S + 1);
  const ef = emaF.has(asset as string) ? emaF.get(asset as string)! + kf * (Number(k) - emaF.get(asset as string)!) : Number(k);
  const es = emaS.has(asset as string) ? emaS.get(asset as string)! + ks * (Number(k) - emaS.get(asset as string)!) : Number(k);
  emaF.set(asset as string, ef);
  emaS.set(asset as string, es);
  const n = hist.length;
  if (n < EMA_S + 2) return { action: 'hold' };

  const held = (qty.get(asset as string) ?? 0n) > 0n;
  if (held) {
    const pos = positions.get(asset as string);
    if (pos !== undefined && k > pos.peak) pos.peak = k;
    const entry = pos !== undefined ? pos.entry : null;
    const peak = pos !== undefined ? pos.peak : k;
    // Exact integer comparisons: k < entry * 97/100 is the 3% stop-loss,
    // k < peak * 96/100 is the 4% trailing stop (no float rounding in money).
    if (entry !== null && k * 100n < entry * 97n) {
      coolUntil.set(asset as string, step + COOL);
      trySell(asset as string, 100);
      return { action: 'sell', pct: 100 };
    }
    if (k * 100n < peak * 96n) {
      trySell(asset as string, 100);
      return { action: 'sell', pct: 100 };
    }
    if (ef < es) {
      trySell(asset as string, 100);
      return { action: 'sell', pct: 100 };
    }
    if (step >= END_EXIT) {
      trySell(asset as string, 100);
      return { action: 'sell', pct: 100 };
    }
    return { action: 'hold' };
  }

  // Entries.
  if (step >= END_ENTER) return { action: 'hold' };
  if (step < (coolUntil.get(asset as string) ?? -1)) return { action: 'hold' };
  const mom = n > MOM_N ? Math.log(hist[n - 1]! / hist[n - 1 - MOM_N]!) : 0;
  const ret = n >= RET_N ? Math.log(hist[n - 1]! / hist[n - RET_N]!) : 0;
  let volSum = 0;
  let volCount = 0;
  for (let i = Math.max(1, n - VOL_N); i < n; i++) {
    volSum += Math.abs(Math.log(hist[i]! / hist[i - 1]!));
    volCount += 1;
  }
  const vol = volCount > 0 ? volSum / volCount : 0;
  if (ef > es && Number(k) > ef && mom > MOM_MIN && ret >= RET_MIN) {
    let pct = BUY_PCT;
    if (vol > VOL_HI) pct = Math.max(20, pct - 10);
    if (tryBuy(asset as string, pct)) return { action: 'buy', pct };
    return { action: 'hold' };
  }
  // Fallback: guarantee at least one filled trade in any regime.
  if (step >= FALLBACK_STEP && tradesFilled === 0 && !pending.some((p) => p.side === 'buy')) {
    let bestA: string | null = null;
    let bestR = -Infinity;
    for (const [a2, h2] of closes) {
      if (h2.length >= 25) {
        const r2 = Math.log(h2[h2.length - 1]! / h2[h2.length - 25]!);
        if (r2 > bestR) {
          bestR = r2;
          bestA = a2;
        }
      }
    }
    if (bestA === asset && tryBuy(asset as string, FALLBACK_PCT)) {
      return { action: 'buy', pct: FALLBACK_PCT };
    }
  }
  return { action: 'hold' };
}

async function* stdinLines(): AsyncGenerator<string> {
  let rest: Buffer = Buffer.alloc(0);
  for await (const chunk of process.stdin as AsyncIterable<Buffer>) {
    rest = rest.length === 0 ? chunk : Buffer.concat([rest, chunk]);
    for (let nl = rest.indexOf(0x0a); nl !== -1; nl = rest.indexOf(0x0a)) {
      yield rest.subarray(0, nl).toString('utf8');
      rest = rest.subarray(nl + 1);
    }
  }
  if (rest.length > 0) yield rest.toString('utf8');
}

for await (const line of stdinLines()) {
  if (!process.stdout.write(`${JSON.stringify(decide(line))}\n`)) {
    await new Promise<void>((resolve) => process.stdout.once('drain', resolve));
  }
}
