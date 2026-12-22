"""Live runner for Steady Gamma Crypto on predicted.gg.

One invocation = one decision tick (run hourly):
  1. Read account/positions/orders from predicted.gg.
  2. If halted (profit locked / drawdown halt / flattened): exit.
  3. If a position is open: check stop, profit lock, dd halt, signal
     flip and the time flatten; exit in clips when triggered.
  4. If flat: evaluate the hourly signal; enter in clips when a
     long/short relative-strength signal passes. If shorting is
     rejected by the venue, remember it and stay long-only.
  5. Fills floor: if fewer than 10 fills with <6h left, run tiny
     $300 round-trip clips on BTC-USD to clear the activity gate.

Every race order is tagged client_order_id mf1.<commit8>.<n> with a
monotonic counter persisted in the state file. The API key comes from
PREDICTED_API_KEY; the commit tag from COMMIT8. State lives outside
the repo (STATE_PATH) so no secrets or runtime files are committed.
"""
import json
import os
import sys
import time
import urllib.request

from strategy import ASSETS, CONFIG, KRAKEN_PAIR, evaluate

API = "https://predicted.gg"
RACE_END = "2026-12-22T21:15:00Z"
FLATTEN_AT = "2026-12-22T20:30:00Z"
FALLBACK_AT = "2026-12-22T15:15:00Z"  # T-6h fills floor


def http(method, path, key, body=None):
    # curl, not urllib: the venue's edge rejects Python's default UA.
    import subprocess
    cmd = ["curl", "-sS", "-m", "30", "-X", method, API + path,
           "-H", f"Authorization: Bearer {key}",
           "-H", "Content-Type: application/json",
           "-w", "\n%{http_code}"]
    if body is not None:
        cmd += ["-d", json.dumps(body)]
    out = subprocess.run(cmd, capture_output=True, text=True).stdout
    payload, _, code = out.rpartition("\n")
    return int(code), json.loads(payload)


def kraken_closes():
    out = {}
    for sym in ASSETS:
        url = (f"https://api.kraken.com/0/public/OHLC"
               f"?pair={KRAKEN_PAIR[sym]}&interval=60")
        with urllib.request.urlopen(url, timeout=30) as resp:
            data = json.load(resp)
        key = [k for k in data["result"] if k != "last"][0]
        bars = sorted(data["result"][key], key=lambda b: b[0])
        out[sym] = [float(b[4]) for b in bars]
    return out


class Bot:
    def __init__(self):
        self.key = os.environ["PREDICTED_API_KEY"]
        self.commit8 = os.environ["COMMIT8"]
        self.state_path = os.environ.get(
            "STATE_PATH", os.path.expanduser("~/.steady-gamma-state.json"))
        self.state = {"counter": 0, "halted": False, "short_ok": None,
                      "entry_price": None, "symbol": None, "direction": 0}
        if os.path.exists(self.state_path):
            self.state.update(json.load(open(self.state_path)))

    def save(self):
        with open(self.state_path, "w") as f:
            json.dump(self.state, f, indent=2)

    def order(self, symbol, side, notional):
        self.state["counter"] += 1
        cid = f"mf1.{self.commit8}.{self.state['counter']}"
        status, resp = http("POST", "/v1/orders", self.key, {
            "client_order_id": cid, "symbol": symbol,
            "asset_class": "crypto", "side": side,
            "notional": f"{notional:.2f}", "type": "market",
            "time_in_force": "gtc"})
        print(f"order {cid} {side} {symbol} ${notional:.2f} -> {status} "
              f"{json.dumps(resp)[:300]}")
        self.save()
        return status, resp

    def positions(self):
        _, resp = http("GET", "/v1/positions", self.key)
        items = resp.get("items", resp.get("positions", []))
        return [p for p in items if float(p.get("qty", 0)) != 0]

    def account(self):
        _, resp = http("GET", "/v1/account", self.key)
        return resp

    def fills(self):
        _, resp = http("GET", "/v1/fills?limit=100", self.key)
        return resp.get("items", resp.get("fills", []))

    def flatten(self, reason):
        for pos in self.positions():
            qty = float(pos["qty"])
            side = "sell" if qty > 0 else "buy"
            price = float(pos.get("mark_price") or pos.get("avg_entry_price") or 0)
            notional = abs(qty) * price
            clips = CONFIG["exit_clips"]
            for _ in range(clips):
                self.order(pos["symbol"], side, notional / clips)
                time.sleep(2)
        self.state.update(halted=True, symbol=None, direction=0,
                          entry_price=None)
        self.save()
        print(f"flattened: {reason}")

    def tick(self, now_iso):
        if self.state["halted"]:
            print("halted; nothing to do")
            return
        acct = self.account()
        equity = float(acct["equity"])
        pnl = equity - float(acct["starting_cash"])
        print(f"equity ${equity:.2f} pnl ${pnl:.2f} fees ${acct['fees_total']}")
        pos = self.positions()
        closes = kraken_closes()
        sym, weight, diag, direction = evaluate(closes)
        for s, d in diag.items():
            if "score" in d:
                print(f"  {s} px {d['price']:.2f} ret24 {d['ret24']*100:.2f}% "
                      f"vol {d['vol_daily']*100:.2f}% score {d['score']:.2f}")
        print(f"signal: {sym} dir {direction} weight {weight:.3f}")

        if pos:
            p = pos[0]
            qty = float(p["qty"])
            entry = float(p.get("avg_entry_price") or self.state["entry_price"] or 0)
            mark = float(p.get("mark_price") or closes[p["symbol"]][-1])
            move = (mark - entry) / entry * (1 if qty > 0 else -1)
            print(f"position {p['symbol']} qty {qty} entry {entry} mark {mark} "
                  f"move {move*100:.2f}%")
            if now_iso >= FLATTEN_AT:
                return self.flatten("time flatten")
            if pnl >= CONFIG["profit_lock_usd"]:
                return self.flatten("profit lock")
            if pnl <= CONFIG["dd_halt_usd"]:
                return self.flatten("drawdown halt")
            if move <= -CONFIG["stop_pct"]:
                return self.flatten("position stop")
            if sym != p["symbol"] or direction != (1 if qty > 0 else -1):
                # Signal gone/flipped: exit but stay armed for re-entry
                # only if a fresh signal exists next tick.
                self.flatten("signal exit")
                self.state["halted"] = False
                self.save()
            return

        # Flat.
        if now_iso >= FLATTEN_AT:
            self.state["halted"] = True
            self.save()
            print("past flatten time, flat; done")
            return
        if sym is None:
            if now_iso >= FALLBACK_AT and len(self.fills()) < 10:
                print("fills floor: tiny BTC round-trip clips")
                for _ in range(5):
                    self.order("BTC-USD", "buy", 300.0)
                    time.sleep(3)
                    self.order("BTC-USD", "sell", 300.0)
                    time.sleep(3)
                self.state["halted"] = True
                self.save()
            else:
                print("no signal; staying in cash")
            return
        if direction < 0 and self.state["short_ok"] is False:
            print("short signal but venue rejected shorts; staying in cash")
            return
        notional = equity * weight
        side = "buy" if direction > 0 else "sell"
        clips = CONFIG["entry_clips"]
        first = True
        entered = False
        for _ in range(clips):
            status, resp = self.order(sym, side, notional / clips)
            if status >= 400:
                if direction < 0 and first:
                    self.state["short_ok"] = False
                    self.save()
                    print("short rejected by venue; long-only from now")
                break
            if direction < 0:
                self.state["short_ok"] = True
            entered = True
            first = False
            time.sleep(2)
        if entered:
            self.state.update(symbol=sym, direction=direction,
                              entry_price=closes[sym][-1])
        self.save()


if __name__ == "__main__":
    import datetime
    now = datetime.datetime.now(datetime.timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ")
    Bot().tick(now)
