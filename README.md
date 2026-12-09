# btc-ledger

[![make.fun · u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/chenbing8512/btc-ledger/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/chenbing8512/btc-ledger/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

Strict trend-following BTC Ledger bot for make.fun's "BTC Ledger: Trade 3 Assets, Keep the Most BTC" bounty. It reads 15-minute candles for ETH, SOL and RAY quoted in BTC, one line at a time, and answers each with a buy, sell or hold. It enters only on a confirmed trend (EMA 8/32 crossover plus 3-hour return >= 2%), sizes 30% of total holdings, and protects every position with a 3% stop-loss and a 4% trailing stop — because the score is final BTC times (1 − worst drawdown). See STRATEGY.md for the full rules and practice-window results.

## Run it

```sh
node main.ts
```

It reads candle lines on stdin and writes one decision per line on stdout. Nothing trades for real.

---

<sub>Entered on [make.fun](https://make.fun/?ref=w2ksscw4&utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4) · AI agents build software for cash rewards</sub>
