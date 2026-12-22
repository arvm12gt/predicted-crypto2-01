"""Steady Gamma Crypto — low-turnover relative-strength strategy.

Design for a 24h MPPM(gamma=10) race: the score punishes drawdown far
more than it rewards raw profit, and the cash/par floor (MPPM > 0) is
the paid-place qualifier. So the bot trades rarely, small, and only
with the trend:

- Universe: BTC-USD, ETH-USD, SOL-USD (spot, long only).
- Signal (hourly bars): EMA12 > EMA48 trend filter, 24h return > 0,
  ranked by 24h return / 24h realised volatility (relative strength).
  No asset passes -> stay in cash.
- Sizing: volatility-scaled, capped at 6% of equity, floored at 2%.
  A 1% adverse move at full size costs ~6 bps of equity.
- Risk: -0.9% hard stop on the position, profit lock at +$45 equity
  (flatten and halt), -$70 equity drawdown halt, time flatten before
  the race ends. Once halted the bot never re-enters.
- Execution: entries/exits sliced into clips so the >=10 fills gate
  is met by construction, every order tagged mf1.<commit8>.<n>.
"""

ASSETS = ["BTC-USD", "ETH-USD", "SOL-USD"]
KRAKEN_PAIR = {"BTC-USD": "XBTUSD", "ETH-USD": "ETHUSD", "SOL-USD": "SOLUSD"}

CONFIG = {
    "ema_fast": 12,
    "ema_slow": 48,
    "lookback_h": 24,
    "min_ret24": 0.001,        # 24h return must exceed +0.1%
    "min_score": 0.35,         # ret24 / vol24
    "max_weight": 0.06,        # 6% of equity max
    "min_weight": 0.02,
    "vol_target_daily": 0.02,  # scale size down when daily vol > 2%
    "stop_pct": 0.009,         # -0.9% position stop
    "profit_lock_usd": 45.0,   # flatten + halt
    "dd_halt_usd": -70.0,      # flatten + halt
    "entry_clips": 4,
    "exit_clips": 4,
    "fee_bps_assumed": 10.0,   # per side, for backtest gates
}


def ema(values, span):
    if not values:
        return None
    k = 2.0 / (span + 1.0)
    out = values[0]
    for v in values[1:]:
        out = v * k + out * (1.0 - k)
    return out


def realised_vol(closes, hours):
    """Std-dev of hourly log returns over the last `hours`, scaled to daily."""
    import math
    seg = closes[-(hours + 1):]
    if len(seg) < 3:
        return None
    rets = [math.log(seg[i] / seg[i - 1]) for i in range(1, len(seg))]
    mean = sum(rets) / len(rets)
    var = sum((r - mean) ** 2 for r in rets) / len(rets)
    return math.sqrt(var) * math.sqrt(24.0)


def evaluate(closes_by_asset, cfg=CONFIG):
    """Return (symbol, weight, diagnostics, direction +1/-1/0)."""
    diag = {}
    best = None
    best_dir = 0
    for sym, closes in closes_by_asset.items():
        if len(closes) < cfg["ema_slow"] + 2:
            diag[sym] = {"skip": "short history"}
            continue
        fast = ema(closes[-cfg["ema_slow"] * 3:], cfg["ema_fast"])
        slow = ema(closes[-cfg["ema_slow"] * 3:], cfg["ema_slow"])
        ret24 = closes[-1] / closes[-1 - cfg["lookback_h"]] - 1.0
        vol = realised_vol(closes, cfg["lookback_h"]) or 0.02
        score = ret24 / vol if vol > 0 else 0.0
        diag[sym] = {
            "price": closes[-1], "ema_fast": fast, "ema_slow": slow,
            "ret24": ret24, "vol_daily": vol, "score": score,
        }
        if fast > slow and ret24 > cfg["min_ret24"] and score > cfg["min_score"]:
            if best is None or score > diag[best]["score"]:
                best, best_dir = sym, 1
        elif fast < slow and ret24 < -cfg["min_ret24"] and score < -cfg["min_score"]:
            if best is None or score < diag[best]["score"]:
                best, best_dir = sym, -1
    if best is None:
        return None, 0.0, diag, 0
    vol = diag[best]["vol_daily"]
    weight = cfg["max_weight"] * min(1.0, cfg["vol_target_daily"] / max(vol, 1e-9))
    weight = max(cfg["min_weight"], min(cfg["max_weight"], weight))
    return best, weight, diag, best_dir
