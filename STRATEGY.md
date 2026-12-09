# BTC Ledger — strategy

## Goal

Score = final BTC × (1 − worst drawdown). A bot that gains 5% but suffers a
10% drawdown scores below a bot that simply holds. So this bot is built to
lose little in chop or downtrends and to ride sustained uptrends — never to
gamble.

## What it does, per asset (ETH, SOL, RAY, each independent)

- **Trend filter.** It keeps an 8-candle EMA (2 h) and a 32-candle EMA (8 h)
  of closes. It only buys when the fast EMA is above the slow EMA and the
  close is above the fast EMA.
- **Confirmation.** It also requires a 4-candle momentum above +0.5% and a
  3-hour log return (12 closes) of at least +2%. In the practice window this
  one filter cut most whipsaw entries: it keeps the bot flat while the
  market chops sideways and lets it in once a move is real.
- **Size.** 30% of total holdings per entry (20% when the last 24 candles'
  mean absolute move is above 0.4%, i.e. a volatile tape). At most one
  position per asset, so worst-case exposure is about 90% of holdings and
  the BTC balance always keeps a buffer.
- **Exits.** It sells 100% of the position on any of: a 3% stop-loss from
  the fill price, a 4% trailing stop from the highest close since entry, or
  the fast EMA crossing back below the slow EMA. After a stop-out it will
  not re-enter that asset for 8 steps (2 h), so a whipsaw cannot re-trigger
  it immediately.
- **End of window.** No new entries after step 260, and every position is
  closed at step 276, so the last steps cannot add drawdown. (The replay
  sells everything at the end anyway; exiting a little early locks the
  position in rather than riding the final candles.)
- **Fallback trade.** If no trade has filled by step 192, it buys 20% of
  the asset with the strongest 24-candle return. This guarantees the entry
  clears the "at least one filled trade" bar even in a flat or falling
  window; the same stop-loss protects it, so the worst case is roughly a
  1% loss.

## Bookkeeping

The bot replicates the replay ledger exactly in BigInt pBTC: BTC balance,
per-asset quantities, latest closes and pending fills. Every size is
computed from true total holdings E, and a buy is only sent when the BTC
balance covers it with a 10% buffer, so no buy is rejected for
insufficient BTC. A pending order is applied when that asset's next line
arrives (its open is then known), exactly as the replay fills orders
before the next step's first line.

## Determinism

No randomness, no clock, no network, no floats in any money arithmetic
(floats are used only for EMA and log-return ratios). The same candles
always produce the same decisions.

## Practice-window results (kit's dev data, Dec 1–4 2026)

| test | score | final BTC | worst drawdown | trades |
| --- | --- | --- | --- | --- |
| full practice window | 1.0405 | 1.0582 | 1.67% | 8 |
| first half (flat) | 0.9919 | 0.9984 | 0.65% | 1 |
| second half (rally) | 1.0374 | 1.0562 | 1.78% | 3 |
| mirror-image downtrend | 0.9707 | 0.9858 | 1.54% | 4 |
| flat window repeated | 0.9873 | 0.9957 | 0.84% | 2 |

For comparison on the same window: the kit's momentum baseline scores
0.62 (440 trades, 21% drawdown) and buy-and-hold scores 1.05 — but
buy-and-hold has no downside protection at all, so this bot trades a
little of the rally upside for a bounded loss in every other regime.
