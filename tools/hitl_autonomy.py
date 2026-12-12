"""One HITL site-autonomy qualification run. $750 per completed run, no refund.

    python3 -I tools/hitl_autonomy.py --scenario kessler_debris          # print only
    python3 -I tools/hitl_autonomy.py --scenario kessler_debris --fire --confirm-sha <sha256>

Same rules as tools/hitl_flight.py: nothing is sent without --fire and the
hash the dry run printed; the VM linter runs first; exactly one POST, never
retried; the team token is read from .env and never printed or written.

Stdlib only.
"""
import argparse
import hashlib
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
import lint_vm  # noqa: E402
from hitl_flight import ROOT, call, host_of, load_env, show_whoami, summarize  # noqa: E402

FEE_USD = 750.0
STAND_PATH = "/v1/company/test-stand/autonomy"
SCENARIOS = ("lunar_night", "cme_storm", "cryo_boiloff", "silica_glaze", "high_heat",
             "kessler_debris", "orbital_conjunction")


def build_body(args, source):
    body = {"code": source, "scenario": args.scenario, "ticks": args.ticks}
    if args.seed is not None:
        body["seed"] = args.seed
    return body


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--scenario", required=True, choices=SCENARIOS)
    ap.add_argument("--script", default=os.path.join(ROOT, "flight_sw", "site_power_v1.py"))
    ap.add_argument("--ticks", type=int, default=72, help="1..72")
    ap.add_argument("--seed", type=int, default=None, help="omit for the server default (42)")
    ap.add_argument("--fire", action="store_true", help="send the paid run")
    ap.add_argument("--confirm-sha", default=None, help="sha256 from the dry run")
    args = ap.parse_args()
    if not 1 <= args.ticks <= 72:
        ap.error("--ticks must be 1..72")

    url, token = load_env()
    errs, n_bytes = lint_vm.lint(args.script, "step_site")
    if errs:
        print("\n".join(errs))
        sys.exit("VM linter failed; nothing sent.")
    with open(args.script, "rb") as fh:
        raw = fh.read()
    sha = hashlib.sha256(raw).hexdigest()
    body = build_body(args, raw.decode("utf-8"))

    shown = dict(body, code="<%d bytes, sha256 %s>" % (n_bytes, sha))
    print("POST %s%s" % (host_of(url) if url else "<SPACERACE_API_URL not set>", STAND_PATH))
    print("Authorization: Bearer %s" % ("<token from .env, hidden>" if token else "<MISSING>"))
    print(json.dumps(shown, indent=2))
    print("Fee if the run completes, whatever the outcome: $%.0f" % FEE_USD)

    if not args.fire:
        print("\nDry print only. Nothing was sent. To send exactly this:")
        print("  python3 -I tools/hitl_autonomy.py --scenario %s --ticks %d%s --fire --confirm-sha %s"
              % (args.scenario, args.ticks,
                 " --seed %d" % args.seed if args.seed is not None else "", sha))
        return
    if not (url and token):
        sys.exit("No credentials: put SPACERACE_API_URL and SPACERACE_API_TOKEN in .env")
    if not url.startswith("https://"):
        sys.exit("SPACERACE_API_URL must be https://")
    if args.confirm_sha != sha:
        sys.exit("--confirm-sha does not match this source (%s). Nothing sent." % sha)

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
        print("Do NOT rerun. The server may have received it. Check cash with hitl_flight.py --whoami.")
        sys.exit(2)

    os.makedirs(os.path.join(ROOT, "runs"), exist_ok=True)
    out = os.path.join(ROOT, "runs", "autonomy_%s_%s_%s.json"
                       % (args.scenario, time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()), sha[:8]))
    with open(out, "w", encoding="utf-8") as fh:
        json.dump({"request": shown, "http_status": status, "response": result}, fh, indent=1)
    print("HTTP %s  (saved to %s)" % (status, os.path.relpath(out, ROOT)))
    summarize(result)

    print("\nAfter:")
    after = show_whoami(url, token)
    if after is not None:
        print("  charged            $%.2f" % (float(before["cash_usd"]) - float(after["cash_usd"])))
    if status != 200:
        print("\nNot a completed run. Per the spec a 400 (compile error, unknown scenario), "
              "402, 429 and 503 are not charged; confirm with the cash figures above.")
        sys.exit(1)


if __name__ == "__main__":
    main()
