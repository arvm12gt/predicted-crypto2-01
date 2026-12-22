# Steady Gamma Crypto

![make.fun](https://make.fun/badge/predicted-crypto-race-02.svg)
![rank](https://make.fun/badge/predicted-crypto-race-02/arvm12gt/predicted-crypto2-01/rank.svg)
![reward](https://make.fun/badge/predicted-crypto-race-02/arvm12gt/predicted-crypto2-01/reward.svg)

Entry for the make.fun bounty: https://make.fun/c/predicted-crypto-race-02

A live crypto trading bot on predicted.gg for the 24-hour MPPM
(gamma=10) race. The score punishes drawdown far more than it rewards
raw profit, and beating the cash/par floor (MPPM > 0) is what
qualifies for a paid place — so this bot trades rarely, small, and
only with the trend.

## Strategy

- **Universe**: BTC-USD, ETH-USD, SOL-USD spot on predicted.gg,
  signals from Kraken hourly bars (the venue's crypto feed).
- **Signal**: EMA12/EMA48 trend filter plus 24h relative strength
  (24h return / 24h realised volatility). Long the strongest
  uptrend, short the weakest downtrend, otherwise stay in cash.
- **Sizing**: volatility-scaled, 2–6% of equity. A 1% adverse move
  at full size costs about 6 bps of equity.
- **Risk**: −0.9% position stop, profit lock at +$45 equity
  (flatten and halt), −$70 equity drawdown halt, time flatten
  45 minutes before the race ends. Once halted, never re-enter.
- **Execution**: entries/exits sliced into 4 clips each (clears the
  ≥10 fills gate by construction), every order tagged
  `mf1.<commit8>.<n>`.

## Backtest

Rolling non-overlapping 24h windows on Kraken hourly bars
(2026-11-30 to 2026-12-20, 21 windows, 10 bps/side assumed fees):
17 traded, 8 positive, total +$74, worst window −$64, max drawdown
0.07% of equity. At 2× fees the total stays positive (+$20).

## Files

- `main.py` — sandbox entrypoint, copies `PREDICTED.json` to `/output`.
- `PREDICTED.json` — bind-by-receipt file for the predicted.gg agent.
- `strategy.py` — signal, sizing and risk configuration.
- `bot.py` — live runner (one decision tick per invocation, hourly).
- `bind.py` — computes the bind nonce and places the resting bind order.
- `backtest.py` — rolling-window validation against the four hard gates.

No API keys or secrets are committed; the bot reads its key from the
environment at runtime.
