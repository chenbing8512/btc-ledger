#!/usr/bin/env python3
"""Exact replica of the kit's LedgerEngine (sim/btc-ledger/ledger.ts) for fast
strategy search on the practice window. All amounts are Python ints (BigInt).
BTC-quoted candles: o = floor(o_a * 10^12 / o_btc), c = floor(c_a * 10^12 / c_btc).
"""
import gzip, json, sys, math
from pathlib import Path

PBTC = 10 ** 12
START = PBTC
FEE_BPS = 30
STEP_MS = 15 * 60_000
KIT = Path.home() / "workspace/makefun/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4-kit"
UNIVERSE = ["ETH", "SOL", "RAY"]


def load_steps():
    def load(asset):
        out = []
        with gzip.open(KIT / f"dataset/candles/{asset}.ndjson.gz", "rt") as f:
            for line in f:
                out.append(json.loads(line))
        return out
    btc = load("BTC")
    steps = []
    for i in range(288):
        step = []
        for a in UNIVERSE:
            ca = load(a)[i]
            cb = btc[i]
            assert ca["t"] == cb["t"]
            o = (int(ca["o"]) * PBTC) // int(cb["o"])
            c = (int(ca["c"]) * PBTC) // int(cb["c"])
            step.append({"asset": a, "t": ca["t"], "o": o, "c": c})
        steps.append(step)
    return steps


class Engine:
    def __init__(self, steps):
        self.steps = steps
        self.btc = START
        self.qty = {a: 0 for a in UNIVERSE}
        self.latest = {a: 0 for a in UNIVERSE}
        self.curve = [START]
        self.trades = 0
        self.pending = []  # (asset, side, amount, step)

    def equity(self):
        e = self.btc
        for a in UNIVERSE:
            if self.qty[a]:
                e += (self.qty[a] * self.latest[a]) // PBTC
        return e

    def fill(self, step):
        opens = {c["asset"]: c["o"] for c in step}
        for (asset, side, amount, _k) in self.pending:
            if asset not in opens:
                continue
            open_ = opens[asset]
            if side == "buy":
                q = ((amount * 9970 // 10000) * PBTC) // open_
                if q == 0:
                    continue
                self.btc -= amount
                self.qty[asset] += q
            else:
                gross = (amount * open_) // PBTC
                self.btc += gross * 9970 // 10000
                self.qty[asset] -= amount
            self.trades += 1
        self.pending = []

    def run(self, decide):
        last = len(self.steps) - 1
        for k, step in enumerate(self.steps):
            self.fill(step)
            for cd in step:
                self.latest[cd["asset"]] = cd["c"]
                d = decide(k, cd, self)
                if d is None:
                    continue
                action, pct = d
                if action == "hold":
                    continue
                if k == last:
                    continue
                want = (self.equity() * pct) // 100
                if action == "buy":
                    waiting = sum(p[2] for p in self.pending if p[1] == "buy")
                    if want > self.btc - waiting:
                        continue
                    self.pending.append((cd["asset"], "buy", want, k))
                else:
                    selling = sum(p[2] for p in self.pending if p[1] == "sell" and p[0] == cd["asset"])
                    left = self.qty[cd["asset"]] - selling
                    if left <= 0:
                        continue
                    q = (want * PBTC) // cd["c"]
                    if q == 0:
                        continue
                    self.pending.append((cd["asset"], "sell", min(q, left), k))
            self.curve.append(self.equity())
        # close all positions at latest close with fee
        for a in UNIVERSE:
            q = self.qty[a]
            if q:
                gross = (q * self.latest[a]) // PBTC
                self.btc += gross * 9970 // 10000
                self.qty[a] = 0
        self.curve.append(self.btc)
        return self.score()

    def score(self):
        peak = self.curve[0]
        num, den = 1, 1
        for e in self.curve:
            if e > peak:
                peak = e
            if e * den < num * peak:
                num, den = e, peak
        final = self.curve[-1]
        return {
            "score": (final * num) // den,
            "final": final,
            "drawdown_ppm": ((den - num) * 1_000_000) // den,
            "trades": self.trades,
        }


def fmt(r):
    return (f"score={r['score']/1e12:.6f} final={r['final']/1e12:.6f} "
            f"dd={r['drawdown_ppm']/1e4:.2f}% trades={r['trades']}")


if __name__ == "__main__":
    steps = load_steps()
    # sanity: hold baseline
    eng = Engine(steps)
    print("hold    :", fmt(eng.run(lambda k, cd, e: ("hold", 0))))
    # momentum baseline replica
    held = {a: False for a in UNIVERSE}
    pending = {}

    def mom(k, cd, e):
        a = cd["asset"]
        if a in pending and cd["t"] == pending[a][1] + STEP_MS:
            held[a] = pending[a][0] == "buy"
        pending.pop(a, None)
        if cd["c"] > cd["o"] and not held[a]:
            pending[a] = ("buy", cd["t"])
            return ("buy", 20)
        if cd["c"] < cd["o"] and held[a]:
            pending[a] = ("sell", cd["t"])
            return ("sell", 100)
        return ("hold", 0)

    eng = Engine(steps)
    print("momentum:", fmt(eng.run(mom)))
