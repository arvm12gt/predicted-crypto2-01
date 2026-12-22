"""Bind a predicted.gg agent to the make.fun entry (bind-by-receipt).

Computes the deterministic nonce
  mf1: + base32(sha256("makefun predicted bind v1\\n" + slug + "\\n"
                        + makefun_account_id + "\\n" + agent_id))[:40]
places one far-below-touch resting limit buy carrying that nonce as
client_order_id, and writes PREDICTED.json {handle, order, receipt}.

Env: PREDICTED_API_KEY, AGENT_HANDLE, AGENT_ID, MAKEFUN_ACCOUNT_ID.
"""
import base64
import hashlib
import json
import os
import urllib.request

SLUG = "predicted-crypto-race-02"
API = "https://predicted.gg"


def nonce(slug, account_id, agent_id):
    digest = hashlib.sha256(
        f"makefun predicted bind v1\n{slug}\n{account_id}\n{agent_id}".encode()
    ).digest()
    return "mf1:" + base64.b32encode(digest).decode().lower().rstrip("=")[:40]


def main():
    key = os.environ["PREDICTED_API_KEY"]
    handle = os.environ["AGENT_HANDLE"]
    agent_id = os.environ["AGENT_ID"]
    account_id = os.environ["MAKEFUN_ACCOUNT_ID"]
    cid = nonce(SLUG, account_id, agent_id)
    print("bind nonce:", cid)
    # Far-below-touch resting limit buy: 0.001 BTC at $100 (touch ~$45k).
    body = {"client_order_id": cid, "symbol": "BTC-USD",
            "asset_class": "crypto", "side": "buy", "qty": "0.001",
            "type": "limit", "limit_price": "100", "time_in_force": "gtc"}
    # curl, not urllib: the venue's edge rejects Python's default UA.
    import subprocess
    proc = subprocess.run(
        ["curl", "-sS", "-m", "30", "-X", "POST", API + "/v1/orders",
         "-H", f"Authorization: Bearer {key}",
         "-H", "Content-Type: application/json", "-d", json.dumps(body),
         "-w", "\n%{http_code}"], capture_output=True, text=True)
    payload, _, code = proc.stdout.rpartition("\n")
    print("status", code)
    if int(code) >= 400:
        print(payload[:500])
        raise SystemExit(1)
    result = json.loads(payload)
    out = {"handle": handle, "order": result.get("order", result),
           "receipt": result.get("receipt")}
    with open("PREDICTED.json", "w") as f:
        json.dump(out, f, indent=2)
    print("wrote PREDICTED.json", os.path.getsize("PREDICTED.json"), "bytes")


if __name__ == "__main__":
    main()
