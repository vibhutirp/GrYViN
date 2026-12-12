"""One HITL flight qualification run. $2,000 per completed run, no refund.

    python3 -I tools/hitl_flight.py --azimuth 90                 # print only
    python3 -I tools/hitl_flight.py --whoami                     # $0 check
    python3 -I tools/hitl_flight.py --azimuth 90 --fire --confirm-sha <sha256>

Rules this script enforces (CLAUDE.md hard rule 4, protocol section 2):
  * Nothing is sent without --fire, and --fire needs --confirm-sha: the hash
    printed by the dry run, so the source cannot change between the look and
    the shot.
  * The VM linter runs first; a script that fails it is never sent.
  * Exactly one POST. No retry on any error: a transport reset after the
    server received the request could charge twice.
  * The team token is read from .env and never printed or written anywhere.

Stdlib only.
"""
import argparse
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
import lint_vm  # noqa: E402

FEE_USD = 2000.0
STAND_PATH = "/v1/company/test-stand/flight"
WHOAMI_PATH = "/v1/company/whoami"


def load_env():
    """SPACERACE_API_URL / SPACERACE_API_TOKEN from the environment or .env."""
    env = {}
    path = os.path.join(ROOT, ".env")
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k = k.strip()
                if k.startswith("export "):
                    k = k[len("export "):].strip()
                env[k] = v.strip().strip('"').strip("'")
    url = os.environ.get("SPACERACE_API_URL") or env.get("SPACERACE_API_URL")
    token = os.environ.get("SPACERACE_API_TOKEN") or env.get("SPACERACE_API_TOKEN")
    return url, token


def host_of(url):
    return url.split("://", 1)[-1].split("/", 1)[0]


def call(url, token, path, body=None, timeout=180.0):
    """One request, no retry. Returns (status, parsed_json_or_text)."""
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url.rstrip("/") + path, data=data,
                                 method="GET" if body is None else "POST")
    req.add_header("Authorization", "Bearer " + token)
    req.add_header("Accept", "application/json")
    req.add_header("User-Agent", "hitl-flight/1")
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status, raw = resp.status, resp.read()
    except urllib.error.HTTPError as err:
        status, raw = err.code, err.read()
    text = raw.decode("utf-8", errors="replace")
    try:
        return status, json.loads(text)
    except ValueError:
        return status, text


def build_body(args, source):
    body = {"blueprint_id": args.blueprint, "phase": "ascent",
            "launch_azimuth_deg": args.azimuth, "script": source}
    if args.payload_t:
        body["payload_mass_t"] = args.payload_t
    if args.seed is not None:
        body["dispersion_seed"] = args.seed
    if args.wind is not None:
        body["wind_shear_ms"] = args.wind
    if args.spaceport:
        body["spaceport_id"] = args.spaceport
    return body


def required_telem_keys(source):
    """Every key the script reads as telem["..."]: a missing one is a script_error."""
    import ast
    keys = set()
    for n in ast.walk(ast.parse(source)):
        if isinstance(n, ast.Subscript) and isinstance(n.value, ast.Name) and n.value.id == "telem":
            sl = n.slice
            if isinstance(sl, ast.Index):
                sl = sl.value
            if isinstance(sl, ast.Constant) and isinstance(sl.value, str):
                keys.add(sl.value)
    return keys


def missing_live_keys(url, token, source):
    """Keys the script requires that the LIVE flight computer does not list.
    One free GET /v1/schema. Returns (missing, version), or (None, reason) if
    the list could not be read. The first paid run died on exactly this: the
    ICD text listed a key the live server does not send."""
    try:
        status, schema = call(url, token, "/v1/schema", timeout=30.0)
    except Exception as err:
        return None, "transport error %s" % type(err).__name__
    if status != 200 or not isinstance(schema, dict):
        return None, "HTTP %s" % status
    live = (schema.get("flight_computer_docs") or {}).get("telem_keys")
    if not live:
        return None, "no flight_computer_docs.telem_keys in the schema"
    return sorted(required_telem_keys(source) - set(live)), schema.get("version")


def show_whoami(url, token):
    status, who = call(url, token, WHOAMI_PATH, timeout=30.0)
    if status != 200 or not isinstance(who, dict):
        print("whoami failed: HTTP %s %s" % (status, str(who)[:300]))
        return None
    for k in ("company_id", "name", "tick", "cash_usd", "home_spaceport_id"):
        print("  %-18s %s" % (k, who.get(k)))
    print("  %-18s %s" % ("home_spaceport", json.dumps(who.get("home_spaceport"))))
    return who


def summarize(result):
    """Print the scalar fields; long arrays (telemetry) are only counted."""
    if not isinstance(result, dict):
        print(str(result)[:2000])
        return
    for k in sorted(result):
        v = result[k]
        if isinstance(v, list):
            if k == "events":
                print("  events:")
                for ev in v[:40]:
                    print("    " + str(ev)[:200])
            else:
                print("  %-26s [%d items]" % (k, len(v)))
        elif isinstance(v, dict):
            print("  %-26s {%s}" % (k, ", ".join(sorted(v))[:160]))
        else:
            print("  %-26s %s" % (k, str(v)[:300]))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--azimuth", type=float, help="launch_azimuth_deg (Baja corridor 80..200)")
    ap.add_argument("--script", default=os.path.join(ROOT, "flight_sw", "ascent_v1.py"))
    ap.add_argument("--blueprint", default="bp_starter_lifter_mk1")
    ap.add_argument("--payload-t", type=float, default=0.0)
    ap.add_argument("--seed", type=int, default=None, help="omit for the nominal run")
    ap.add_argument("--wind", type=float, default=None, help="omit for live wind")
    ap.add_argument("--spaceport", default=None, help="omit for the home spaceport")
    ap.add_argument("--whoami", action="store_true", help="$0 identity and cash check")
    ap.add_argument("--fire", action="store_true", help="send the paid run")
    ap.add_argument("--confirm-sha", default=None, help="sha256 from the dry run")
    args = ap.parse_args()

    url, token = load_env()
    have_creds = bool(url and token)

    if args.whoami and args.azimuth is None:
        if not have_creds:
            sys.exit("No credentials: put SPACERACE_API_URL and SPACERACE_API_TOKEN in .env")
        print("whoami @ %s ($0)" % host_of(url))
        sys.exit(0 if show_whoami(url, token) else 1)

    if args.azimuth is None:
        ap.error("--azimuth is required")

    errs, n_bytes = lint_vm.lint(args.script, "step")
    if errs:
        print("\n".join(errs))
        sys.exit("VM linter failed; nothing sent.")
    with open(args.script, "rb") as fh:
        raw = fh.read()
    sha = hashlib.sha256(raw).hexdigest()
    body = build_body(args, raw.decode("utf-8"))

    shown = dict(body, script="<%d bytes, sha256 %s>" % (n_bytes, sha))
    print("POST %s%s" % (host_of(url) if url else "<SPACERACE_API_URL not set>", STAND_PATH))
    print("Authorization: Bearer %s" % ("<token from .env, hidden>" if token else "<MISSING>"))
    print(json.dumps(shown, indent=2))
    print("Fee if the run completes, whatever the outcome: $%.0f" % FEE_USD)

    if not args.fire:
        print("\nDry print only. Nothing was sent. To send exactly this:")
        extra = " --payload-t %s" % args.payload_t if args.payload_t else ""
        print("  python3 -I tools/hitl_flight.py --azimuth %s%s --fire --confirm-sha %s"
              % (args.azimuth, extra, sha))
        return
    if not have_creds:
        sys.exit("No credentials: put SPACERACE_API_URL and SPACERACE_API_TOKEN in .env")
    if not url.startswith("https://"):
        sys.exit("SPACERACE_API_URL must be https://")
    if args.confirm_sha != sha:
        sys.exit("--confirm-sha does not match this source (%s). Nothing sent." % sha)
    missing, info = missing_live_keys(url, token, raw.decode("utf-8"))
    if missing is None:
        sys.exit("Could not read the live telemetry key list (%s). Nothing sent." % info)
    if missing:
        sys.exit("The live flight computer (schema %s) does not provide: %s. "
                 "The run would fail at T+0 and still cost $%.0f. Nothing sent."
                 % (info, ", ".join(missing), FEE_USD))
    print("Live schema %s provides every telemetry key the script requires." % info)

    print("\nBefore:")
    before = show_whoami(url, token)
    if before is None:
        sys.exit("Could not verify the account. Nothing sent.")
    if float(before.get("cash_usd", 0.0)) < FEE_USD:
        sys.exit("Cash is below the fee. Nothing sent.")

    print("\nFiring one run ...")
    try:
        status, result = call(url, token, STAND_PATH, body)
    except Exception as err:        # transport failure: the charge is unknown
        print("TRANSPORT ERROR: %s" % type(err).__name__)
        print("Do NOT rerun. The server may have received it. Check cash with --whoami.")
        sys.exit(2)

    os.makedirs(os.path.join(ROOT, "runs"), exist_ok=True)
    out = os.path.join(ROOT, "runs", "hitl_%s_%s.json"
                       % (time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()), sha[:8]))
    with open(out, "w", encoding="utf-8") as fh:
        json.dump({"request": shown, "http_status": status, "response": result}, fh, indent=1)
    print("HTTP %s  (saved to %s)" % (status, os.path.relpath(out, ROOT)))
    summarize(result)

    print("\nAfter:")
    after = show_whoami(url, token)
    if after is not None:
        print("  charged            $%.2f" % (float(before["cash_usd"]) - float(after["cash_usd"])))
    if status != 200:
        print("\nNot a completed run. Per the spec 400/402/429/503 are not charged; "
              "confirm with the cash figures above before trying again.")
        sys.exit(1)


if __name__ == "__main__":
    main()
