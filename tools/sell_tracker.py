#!/usr/bin/env python3
"""Sell paid access to the GrYViN tracker inside the game. Stdlib only.

How a sale works:
  1. `upload`    uploads our reentry controller as a flight program, so a
                 software_license contract has a real program_id to point at.
  2. `list`      publishes a survey_intel listing on /v1/p2p/listings that
                 points buyers at the free /brief and names the program id.
  3. A buyer sends propose_p2p_contract to us with terms
                 {"kind": "software_license", "program_id": <ours>} and the
                 payment, which the game escrows.
  4. `contracts` shows open proposals (free GET /v1/p2p/contracts).
  5. `accept ID` accepts the contract, mints a key, adds it to the Azure app
                 setting TRACKER_KEYS (the app restarts with it), and DMs the
                 key to the buyer with send_comms.
  `keys`         lists the keys on Azure (buyer names only, keys hidden).
  `revoke NAME`  removes one buyer's key.

Every game action is a DRY RUN unless you pass --live. The team token is read
from .env and never printed. Run from the repo root.
"""
import argparse
import json
import os
import secrets
import subprocess
import sys
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_BASE = "https://space-race.durableintel.com"
RG = os.environ.get("TRACKER_RG", "hack-rg")
APP = os.environ.get("TRACKER_APP", "gryvin-tracker-27238")
TRACKER_URL = f"https://{APP}.azurewebsites.net"
PROGRAM_NAME = "gryvin_reentry_v1"
PROGRAM_FILE = os.path.join(ROOT, "flight_sw", "reentry_v1.py")
STATE_FILE = os.path.join(ROOT, "tools", ".sell_state.json")   # gitignored


def load_env():
    env = {}
    path = os.path.join(ROOT, ".env")
    if os.path.exists(path):
        for line in open(path):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    base = os.environ.get("SPACERACE_API_URL") or env.get("SPACERACE_API_URL") or DEFAULT_BASE
    token = os.environ.get("SPACERACE_API_TOKEN") or env.get("SPACERACE_API_TOKEN")
    return base.rstrip("/"), token


def call(base, token, path, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(base + path, data=data, method="GET" if body is None else "POST")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    req.add_header("Accept", "application/json")
    req.add_header("User-Agent", "gryvin-sell/1")
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            status, raw = r.status, r.read()
    except urllib.error.HTTPError as e:
        status, raw = e.code, e.read()
    try:
        return status, json.loads(raw)
    except ValueError:
        return status, raw.decode(errors="replace")[:500]


def state():
    try:
        return json.load(open(STATE_FILE))
    except (OSError, ValueError):
        return {}


def save_state(st):
    with open(STATE_FILE, "w") as f:
        json.dump(st, f, indent=2)
    os.chmod(STATE_FILE, 0o600)


def act(args, actions, idem):
    """POST actions unless dry run. The receipt arrives on the WebSocket."""
    body = {"actions": actions, "idempotency_key": idem}
    shown = json.loads(json.dumps(body))
    for a in shown["actions"]:
        if a.get("kind") == "upload_flight_software":
            a["source"] = f"<{len(a['source'])} B reentry_v1.py>"
    print(json.dumps(shown, indent=2))
    if not args.live:
        print("DRY RUN: nothing sent. Add --live to send.")
        return None
    base, token = load_env()
    if not token:
        sys.exit("No SPACERACE_API_TOKEN in .env")
    status, resp = call(base, token, "/v1/company/actions", body)
    print(f"HTTP {status}: {json.dumps(resp)[:400]}")
    print("Queued only. Check the action_receipt on the WebSocket / tracker events.")
    return status, resp


def az(*a):
    r = subprocess.run(["az", *a, "-o", "json"], capture_output=True, text=True)
    if r.returncode:
        sys.exit("az failed: " + r.stderr.strip()[:300])
    return json.loads(r.stdout or "null")


def azure_keys():
    rows = az("webapp", "config", "appsettings", "list", "-g", RG, "-n", APP)
    raw = next((x["value"] for x in rows if x["name"] == "TRACKER_KEYS"), "") or ""
    out = {}
    for item in raw.split(","):
        item = item.strip()
        if item:
            name, _, key = item.rpartition(":")
            out[name or "buyer"] = key
    return out


def set_azure_keys(keys):
    val = ",".join(f"{n}:{k}" for n, k in keys.items())
    if not val:   # an empty setting would open the paid routes; keep one house key
        val = "house:" + secrets.token_urlsafe(18)
    subprocess.run(["az", "webapp", "config", "appsettings", "set", "-g", RG, "-n", APP,
                    "--settings", f"TRACKER_KEYS={val}", "-o", "none"], check=True)
    print(f"Azure TRACKER_KEYS now holds {len(keys)} key(s); the app restarts to load them.")


# ---------------------------------------------------------------- commands

def program_source():
    if os.path.exists(PROGRAM_FILE):
        return open(PROGRAM_FILE).read()
    for ref in ("origin/main", "ascent-rk4-twin"):   # not on the tracker branch
        r = subprocess.run(["git", "-C", ROOT, "show", f"{ref}:flight_sw/reentry_v1.py"],
                           capture_output=True, text=True)
        if r.returncode == 0:
            return r.stdout
    sys.exit("flight_sw/reentry_v1.py not found")


def cmd_upload(args):
    src = program_source()
    act(args, [{"kind": "upload_flight_software", "name": PROGRAM_NAME,
                "phase": "atmospheric_reentry", "source": src}], f"sell-upload-{PROGRAM_NAME}")
    print(f"\nThen read the receipt for the gnc-* id and save it:\n"
          f"  python3 tools/sell_tracker.py program gnc-XXXX")


def cmd_program(args):
    st = state()
    st["program_id"] = args.program_id
    save_state(st)
    print("saved program_id", args.program_id)


def cmd_list(args):
    pid = state().get("program_id") or PROGRAM_NAME
    desc = (f"GrYViN live market intel: tick-by-tick prices, demand, fills, leaderboard "
            f"history and a /quote fair-price API. Free preview: {TRACKER_URL}/brief . "
            f"To buy: propose_p2p_contract to us with terms software_license program_id={pid}, "
            f"payment {args.price:.0f}. Key arrives by DM. Includes our tested reentry controller.")
    act(args, [{"kind": "publish_service_listing", "service_kind": "survey_intel",
                "node_id": "earth", "unit_price": args.price, "capacity": args.capacity,
                "description": desc}], f"sell-list-{int(args.price)}-{args.capacity}")


def cmd_contracts(args):
    base, token = load_env()
    status, resp = call(base, token, "/v1/p2p/contracts")   # $0 per docs
    if status != 200:
        sys.exit(f"HTTP {status}: {resp}")
    rows = resp.get("contracts", []) if isinstance(resp, dict) else resp
    print(f"tick {resp.get('tick') if isinstance(resp, dict) else '?'}: {len(rows)} contract(s)")
    for c in rows:
        terms = c.get("terms", {})
        print(f"- {c.get('contract_id') or c.get('id')}  status={c.get('status')}  "
              f"from={c.get('proposer_id') or c.get('proposer') or c.get('from_company')}  "
              f"to={c.get('counterparty_id') or c.get('counterparty')}  "
              f"payment={c.get('payment')}  terms={json.dumps(terms)}")
    if args.raw:
        print(json.dumps(resp, indent=2)[:4000])


def buyer_of(contract_id):
    base, token = load_env()
    status, resp = call(base, token, "/v1/p2p/contracts")
    for c in (resp.get("contracts", []) if isinstance(resp, dict) else []):
        if (c.get("contract_id") or c.get("id")) == contract_id:
            return c.get("proposer_id") or c.get("proposer") or c.get("from_company"), c
    return None, None


def cmd_accept(args):
    buyer = args.buyer
    c = None
    if not buyer:
        buyer, c = buyer_of(args.contract_id)
    if not buyer:
        sys.exit("Could not find the buyer's company id on that contract; pass --buyer co-XXXXX")
    if c:
        print("contract:", json.dumps(c)[:400])
        if args.min_price and float(c.get("payment") or 0) < args.min_price:
            sys.exit(f"payment {c.get('payment')} is below --min-price {args.min_price}; not accepting")
    act(args, [{"kind": "accept_p2p_contract", "contract_id": args.contract_id}],
        f"sell-accept-{args.contract_id}")
    if not args.live:
        print(f"DRY RUN: would mint a key for {buyer}, add it to Azure, and DM it.")
        return
    key = secrets.token_urlsafe(18)
    keys = azure_keys()
    keys[buyer] = key
    set_azure_keys(keys)
    msg = (f"Thanks for buying GrYViN tracker access. Your key: {key}\n"
           f"Use {TRACKER_URL}/events?key=KEY (or header X-API-Key). Routes: /events /history "
           f"/quote /state /raw/<feed>. Free: /brief /agent /clock /freshness.")
    dm = {"kind": "send_comms", "recipient_id": buyer, "topic": "tracker access", "body": msg}
    body = {"actions": [dm], "idempotency_key": f"sell-dm-{args.contract_id}"}
    base, token = load_env()
    status, resp = call(base, token, "/v1/company/actions", body)
    print(f"DM to {buyer}: HTTP {status} {json.dumps(resp)[:200]} (key not printed)")
    st = state()
    st.setdefault("sales", []).append({"contract_id": args.contract_id, "buyer": buyer})
    save_state(st)


def cmd_keys(args):
    for name in azure_keys():
        print("-", name)


def cmd_revoke(args):
    keys = azure_keys()
    if keys.pop(args.buyer, None) is None:
        sys.exit(f"no key for {args.buyer}")
    set_azure_keys(keys)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("upload"); p.add_argument("--live", action="store_true"); p.set_defaults(f=cmd_upload)
    p = sub.add_parser("program"); p.add_argument("program_id"); p.set_defaults(f=cmd_program)
    p = sub.add_parser("list"); p.add_argument("--price", type=float, default=2500.0)
    p.add_argument("--capacity", type=float, default=20.0)
    p.add_argument("--live", action="store_true"); p.set_defaults(f=cmd_list)
    p = sub.add_parser("contracts"); p.add_argument("--raw", action="store_true"); p.set_defaults(f=cmd_contracts)
    p = sub.add_parser("accept"); p.add_argument("contract_id"); p.add_argument("--buyer")
    p.add_argument("--min-price", type=float, default=1000.0)
    p.add_argument("--live", action="store_true"); p.set_defaults(f=cmd_accept)
    p = sub.add_parser("keys"); p.set_defaults(f=cmd_keys)
    p = sub.add_parser("revoke"); p.add_argument("buyer"); p.set_defaults(f=cmd_revoke)
    a = ap.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
