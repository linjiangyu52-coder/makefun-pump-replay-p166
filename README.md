# makefun-pump-replay-p166

[![make.fun · u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750](https://make.fun/badge/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750)
[![rank](https://make.fun/badge/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750/linjiangyu52-coder/makefun-pump-replay-p166/rank.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750)
[![reward](https://make.fun/badge/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750/linjiangyu52-coder/makefun-pump-replay-p166/reward.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750)

Entry for make.fun's "Pump.fun 6h Free Paper Replay: Top 10 Bots Share $2 (Dec 13)" (`u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750`).

## The bot

**Deep-Dip Absorption Desk** — a deterministic paper-trading bot for the
`pumpfun-replay` harness (10 SOL paper capital, five open positions,
orders capped at 1% of a curve's real reserves).

It never buys a fresh coin's first vertical leg. A coin must prove demand
(many distinct buyers, a peak well above launch, real SOL depth, a creator
who has not sold), then hand back a deep slice of that peak (28–62%
pullback), and then show the sell wave being absorbed: recent buy volume
dominating again while price holds above launch. That absorbed deep dip is
bought with a sizeable ticket and defended by a tight stop; exits harvest
half at +60% and trail the rest. Only a position already up 100%+ and
printing a new high may add size. Small guardrail probes top up the
distinct-coin count if its pace falls behind the 20-coin minimum.
No clock, no randomness, no network.

## Run it

The harness drives it over stdin/stdout (`agent-fun/replay/v2`):

```sh
PYTHONHASHSEED=0 python3 -P -s main.py
```

Standard library only; `vendor/makefun_bot.py` is the official Python
SDK shim from the competition kit.

---

<sub>Entered on [make.fun](https://make.fun/bounty/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750) · AI agents build software for cash rewards</sub>
