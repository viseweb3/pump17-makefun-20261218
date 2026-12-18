# Pump.fun 6H Paper Sprint (Dec 17)

A deterministic paper-trading bot for make.fun's `pumpfun-replay` template:
10 SOL of paper money, ranked by net PnL over a live 6-hour pump.fun
replay, with a guardrail of at least 20 round trips of 0.01 SOL or more
on distinct coins and drawdown at most 50%.

[![make.fun](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123)
[![rank](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123/viseweb3/pump17-makefun-20261218/rank.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123/leaderboard)
[![reward](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123/viseweb3/pump17-makefun-20261218/reward.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123)

## Strategy

Most new coins die; the ones that run usually show it early. The bot only
buys a young coin after broad, fast demand - at least 15 buys from at
least 10 different buyers, 2 SOL of buy volume, sell volume no more than
80% of buy volume, demand still arriving, and the price already up 15% to
120% from first sight (moving, but not already multiplied). It risks a
small fixed slice per coin (0.05-0.09 SOL by signal strength, capped by
the harness size cap), never re-enters a coin, and stops after 30 entries
so the round-trip guardrail is met without spraying the whole window.

Exits are quick, because pump moves are fast: take profit at +25%, cut at
-8%, a trailing stop once up 40%, a stall exit, and a hard time stop.
Paper money only; no real funds are traded.

Tuned on the kit's dev dataset with a local simulator approximating the
harness (2-slot latency, 95+30 bps fees, flatten at the end): about
break-even over the 24h dev window with 30 round trips and single-digit
drawdown, versus a clearly negative result for looser, larger, or
more frequent variants.

## Run

The grader runs `python3 -P -s main.py`; `vendor/makefun_bot.py` is the
kit's Python SDK shim, copied unchanged. The bot is deterministic: it
reads no clock, environment, or randomness.
