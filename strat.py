#!/usr/bin/env python3
"""Final strategy prototype (ported 1:1 to main.ts).
Trend-following with strict entry confirmation, stop-loss, trailing stop,
cooldown after stops, end-of-window derisking, and a fallback trade that
guarantees at least one filled trade in any regime (the bar for prizes).
Only the candle lines seen so far are used; internal BigInt ledger replica
tracks E, BTC balance, positions and pending fills.
"""
import math

PBTC = 10 ** 12
START = PBTC
STEP_MS = 15 * 60_000

PARAMS = {
    "ema_f": 8, "ema_s": 32, "mom_n": 4, "mom_min": 0.005,
    "ret_n": 13, "ret_min": 0.02,          # 3h log return >= 2% to enter
    "vol_n": 24, "vol_hi": 0.004,
    "buy_pct": 30, "stop": 0.03, "trail": 0.04, "cool": 8,
    "end_enter": 260, "end_exit": 276,
    "fallback_step": 192, "fallback_pct": 20,
}


class Bot:
    def __init__(self, p=None):
        self.p = p or PARAMS
        self.btc = START
        self.qty = {}
        self.latest = {}
        self.pending = []      # (asset, side, amount, t)
        self.closes = {}
        self.ema_f = {}
        self.ema_s = {}
        self.pos = {}          # asset -> {"entry","peak"}
        self.cool_until = {}
        self.trades_filled = 0
        self.step = -1
        self.last_t = None

    def _equity(self):
        e = self.btc
        for a, q in self.qty.items():
            if q:
                e += (q * self.latest[a]) // PBTC
        return e

    def _fill_pending(self, asset, o):
        still = []
        for (a2, side, amount, t) in self.pending:
            if a2 != asset:
                still.append((a2, side, amount, t))
                continue
            if side == "buy":
                q = ((amount * 9970 // 10000) * PBTC) // o
                if q == 0:
                    continue
                self.btc -= amount
                self.qty[asset] = self.qty.get(asset, 0) + q
                self.pos[asset] = {"entry": o, "peak": o}
                self.trades_filled += 1
            else:
                gross = (amount * o) // PBTC
                self.btc += gross * 9970 // 10000
                self.qty[asset] = self.qty.get(asset, 0) - amount
                if self.qty[asset] <= 0:
                    self.qty[asset] = 0
                    self.pos.pop(asset, None)
                self.trades_filled += 1
        self.pending = still

    def _buy(self, asset, pct):
        E = self._equity()
        want = (E * pct) // 100
        waiting = sum(x[2] for x in self.pending if x[1] == "buy")
        if want > self.btc - waiting:
            return False
        if want > (self.btc - waiting) * 9 // 10:
            return False
        self.pending.append((asset, "buy", want, self.last_t))
        return True

    def _sell(self, asset, pct=100):
        E = self._equity()
        want = (E * pct) // 100
        selling = sum(x[2] for x in self.pending if x[1] == "sell" and x[0] == asset)
        left = self.qty.get(asset, 0) - selling
        if left <= 0:
            return False
        q = (want * PBTC) // self.latest[asset]
        if q == 0:
            return False
        self.pending.append((asset, "sell", min(q, left), self.last_t))
        return True

    def decide(self, step, asset, t, o, c):
        p = self.p
        self.step = step
        self.last_t = t
        if any(x[0] == asset for x in self.pending):
            self._fill_pending(asset, o)
        self.latest[asset] = c
        hist = self.closes.setdefault(asset, [])
        hist.append(float(c))
        ef = self.ema_f.get(asset)
        es = self.ema_s.get(asset)
        kf, ks = 2.0 / (p["ema_f"] + 1), 2.0 / (p["ema_s"] + 1)
        ef = float(c) if ef is None else ef + kf * (float(c) - ef)
        es = float(c) if es is None else es + ks * (float(c) - es)
        self.ema_f[asset] = ef
        self.ema_s[asset] = es
        n = len(hist)
        if n < p["ema_s"] + 2:
            return ("hold", 0)
        in_pos = self.qty.get(asset, 0) > 0
        if in_pos:
            pos = self.pos.get(asset)
            if pos is not None and c > pos["peak"]:
                pos["peak"] = c
            entry = pos["entry"] if pos else None
            peak = pos["peak"] if pos else c
            if entry and c < entry * (1 - p["stop"]):
                self.cool_until[asset] = step + p["cool"]
                self._sell(asset)
                return ("sell", 100)
            if c < peak * (1 - p["trail"]):
                self._sell(asset)
                return ("sell", 100)
            if ef < es:
                self._sell(asset)
                return ("sell", 100)
            if p["end_exit"] >= 0 and step >= p["end_exit"]:
                self._sell(asset)
                return ("sell", 100)
            return ("hold", 0)

        # entries
        if step >= p["end_enter"]:
            return ("hold", 0)
        if step < self.cool_until.get(asset, -1):
            return ("hold", 0)
        mom = math.log(hist[-1] / hist[-1 - p["mom_n"]]) if n > p["mom_n"] else 0.0
        ret = math.log(hist[-1] / hist[-p["ret_n"]]) if n >= p["ret_n"] else 0.0
        rets = [abs(math.log(hist[i] / hist[i - 1])) for i in range(max(1, n - p["vol_n"]), n)]
        vol = sum(rets) / len(rets) if rets else 0.0
        if ef > es and c > ef and mom > p["mom_min"] and ret >= p["ret_min"]:
            pct = p["buy_pct"]
            if vol > p["vol_hi"]:
                pct = max(20, pct - 10)
            if self._buy(asset, pct):
                return ("buy", pct)
            return ("hold", 0)
        # fallback: guarantee at least one filled trade before the window ends
        if (step >= p["fallback_step"] and self.trades_filled == 0
                and not any(x[1] == "buy" for x in self.pending)):
            # strongest asset by 24-period return, evaluated on this asset's line
            best_a, best_r = None, None
            for a2, h2 in self.closes.items():
                if len(h2) >= 25:
                    r2 = math.log(h2[-1] / h2[-25])
                    if best_r is None or r2 > best_r:
                        best_a, best_r = a2, r2
            if best_a == asset:
                if self._buy(asset, p["fallback_pct"]):
                    return ("buy", p["fallback_pct"])
        return ("hold", 0)
