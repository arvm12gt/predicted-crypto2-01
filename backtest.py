"""Rolling 24h-window backtest of strategy.py on Kraken hourly bars.

Four hard gates (trading-race rule):
  1. >=3 different date windows all positive (incl. down/chop windows)
  2. max drawdown <= 1.0% of equity
  3. still positive at 2x fees
  4. live trade count <= 1.5x dev count (by construction: clips fixed)

Usage: python3 backtest.py <dir-with-kraken-*-1h.json>
Each window: evaluate signal at window start (history before it),
enter at first close, hourly stop / profit-lock / dd-halt checks on
closes, flatten at window end. Fees charged per clip side.
"""
import json
import os
import sys

from strategy import ASSETS, CONFIG, KRAKEN_PAIR, evaluate

EQUITY = 100_000.0


def load_closes(directory):
    out = {}
    for sym in ASSETS:
        path = os.path.join(directory, f"kraken-{KRAKEN_PAIR[sym]}-1h.json")
        data = json.load(open(path))
        key = [k for k in data["result"] if k != "last"][0]
        bars = sorted(data["result"][key], key=lambda b: b[0])
        out[sym] = ([int(b[0]) for b in bars], [float(b[4]) for b in bars])
    return out


def run_window(series, start_idx, fee_bps):
    """Simulate one 24h window starting at bar start_idx. Returns dict."""
    hist = {s: series[s][1][: start_idx + 1] for s in ASSETS}
    sym, weight, _, direction = evaluate(hist)
    if sym is None:
        return {"pnl": 0.0, "trades": 0, "max_dd": 0.0, "symbol": None}
    closes = series[sym][1]
    entry = closes[start_idx]
    notional = EQUITY * weight
    qty = direction * notional / entry
    fee_rate = fee_bps / 10_000.0
    fees = notional * fee_rate  # entry clips in aggregate
    peak = 0.0
    max_dd = 0.0
    exit_price = closes[min(start_idx + 24, len(closes) - 1)]
    trades = CONFIG["entry_clips"] + CONFIG["exit_clips"]
    for i in range(start_idx + 1, min(start_idx + 25, len(closes))):
        px = closes[i]
        pnl = qty * (px - entry) - fees
        peak = max(peak, pnl)
        max_dd = max(max_dd, peak - pnl)
        if (px - entry) * direction <= -entry * CONFIG["stop_pct"]:
            exit_price = px
            break
        if pnl >= CONFIG["profit_lock_usd"] or pnl <= CONFIG["dd_halt_usd"]:
            exit_price = px
            break
    pnl = qty * (exit_price - entry) - fees - qty * exit_price * fee_rate
    return {"pnl": pnl, "trades": trades, "max_dd": max_dd / EQUITY,
            "symbol": sym, "weight": weight}


def main():
    directory = sys.argv[1] if len(sys.argv) > 1 else "."
    series = load_closes(directory)
    n = min(len(series[s][1]) for s in ASSETS)
    # Non-overlapping 24h windows, stepping back from the latest bar.
    starts = list(range(n - 25, 200, -24))[::-1]
    for fee_mult, label in [(1.0, "1x fees"), (2.0, "2x fees")]:
        rows = [run_window(series, s, CONFIG["fee_bps_assumed"] * fee_mult)
                for s in starts]
        traded = [r for r in rows if r["symbol"]]
        pos = [r for r in traded if r["pnl"] > 0]
        print(f"--- {label}: {len(rows)} windows, {len(traded)} traded, "
              f"{len(pos)} positive, total PnL ${sum(r['pnl'] for r in rows):.2f}, "
              f"worst window ${min(r['pnl'] for r in rows):.2f}, "
              f"max DD {max(r['max_dd'] for r in rows) * 100:.3f}%, "
              f"trades/window {max((r['trades'] for r in rows), default=0)}")
        for s, r in zip(starts, rows):
            import datetime
            ts = datetime.datetime.fromtimestamp(
                series["BTC-USD"][0][s], datetime.timezone.utc)
            print(f"  {ts:%Y-%m-%d} {str(r['symbol']):8s} pnl ${r['pnl']:8.2f} "
                  f"dd {r['max_dd'] * 100:.3f}%")


if __name__ == "__main__":
    main()
