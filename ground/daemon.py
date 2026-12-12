"""Control daemon: a 1 s loop that reads OUR database and walks a plan.

    python3 -I ground/daemon.py --plan plans/first_orbit.json --explain
    python3 -I ground/daemon.py --plan plans/first_orbit.json            # dry run
    python3 -I ground/daemon.py --plan plans/first_orbit.json --live --allow buy_propellant,refuel

It never reads the server for state: ground/ingestor.py must be running and
writing the same database. Without --live it sends nothing. With --live it
sends only the steps named in --allow, one step at a time, and only when
every guard on that step passes against a fresh telemetry pulse.

A plan is a list of steps. Each step has guards (tests on measured state),
one batch of actions, and optionally a flight to wait for. A step is done
when the stream shows an ok action_receipt for each action; HTTP 200 only
means queued. A failed or missing receipt halts the plan for a person to
look at. Nothing is ever re-sent under a new key automatically.

Receipts carry no idempotency key, so they are matched by order: the first
receipts after the cursor we held when we sent. If a teammate sends actions
by hand in the same tick, give the step `receipt_match` substrings.
"""
import hashlib
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config                                   # noqa: E402
import actions as act                           # noqa: E402
from store import Store                         # noqa: E402

MAX_PULSE_AGE_S = 20.0          # never act on telemetry older than this
RECEIPT_TIMEOUT_TICKS = 8
FLIGHT_TIMEOUT_TICKS = 14       # the server keeps 16


# ----------------------------------------------------------------- world state
def read_world(store, now=None):
    """What the database knows right now. Every guard reads only this."""
    now = time.time() if now is None else now
    pulse = store.latest_pulse()
    world = {"now": now, "tick": None, "cash": None, "clearance": None, "wind_shear_ms": None,
             "lightning_risk": None, "pulse_age_s": None, "cursor": store.cursor(),
             "assemblies": {}}
    if pulse:
        row = store.db.execute("SELECT received_at FROM packets WHERE stream_epoch = ? AND seq = ?",
                               (pulse["stream_epoch"], pulse["seq"])).fetchone()
        world.update(tick=pulse["tick"], cash=pulse["cash"], clearance=pulse["clearance"],
                     wind_shear_ms=pulse["wind_shear_ms"], lightning_risk=pulse["lightning_risk"],
                     pulse_age_s=(now - row["received_at"]) if row else None)
    for a in store.assemblies():
        world["assemblies"][a["assembly_id"]] = a
    return world


# ---------------------------------------------------------------------- guards
def _g_pulse_fresh(world, g):
    age, limit = world["pulse_age_s"], g.get("max_age_s", MAX_PULSE_AGE_S)
    if age is None:
        return False, "no telemetry pulse in the database (is the ingestor running?)"
    return age <= limit, "pulse is %.1f s old (limit %.0f)" % (age, limit)


def _g_cash_at_least(world, g):
    if world["cash"] is None:
        return False, "cash unknown"
    return world["cash"] >= g["usd"], "cash $%s (need $%s)" % (format(world["cash"], ",.0f"),
                                                             format(g["usd"], ",.0f"))


def _g_weather_clear(world, g):
    return world["clearance"] == "clear", "home weather is %r" % world["clearance"]


def _g_wind_below(world, g):
    w = world["wind_shear_ms"]
    if w is None:
        return False, "wind unknown"
    return w < g["ms"], "wind shear %.1f m/s (limit %.1f)" % (w, g["ms"])


def _assembly(world, g):
    return world["assemblies"].get(g["assembly_id"])


def _g_assembly_at(world, g):
    a = _assembly(world, g)
    if a is None:
        return False, "%s not seen in telemetry" % g["assembly_id"]
    ok = a["node_id"] == g["node_id"] and not a["in_transit"]
    return ok, "%s is at %s%s" % (g["assembly_id"], a["node_id"], " (in transit)" if a["in_transit"] else "")


def _g_assembly_fuel_at_least(world, g):
    a = _assembly(world, g)
    if a is None or a["fuel_t"] is None:
        return False, "fuel of %s not reported in telemetry" % g["assembly_id"]
    return a["fuel_t"] >= g["t"], "%s has %.1f t (need %.1f)" % (g["assembly_id"], a["fuel_t"], g["t"])


def _g_tick_at_least(world, g):
    if world["tick"] is None:
        return False, "tick unknown"
    return world["tick"] >= g["tick"], "tick %s (need %s)" % (world["tick"], g["tick"])


GUARDS = {"pulse_fresh": _g_pulse_fresh, "cash_at_least": _g_cash_at_least,
          "weather_clear": _g_weather_clear, "wind_below": _g_wind_below,
          "assembly_at": _g_assembly_at, "assembly_fuel_at_least": _g_assembly_fuel_at_least,
          "tick_at_least": _g_tick_at_least}


def check_guards(step, world):
    """[(name, ok, text)]. pulse_fresh is always checked, listed or not."""
    guards = list(step.get("guards") or [])
    if not any(g.get("guard") == "pulse_fresh" for g in guards):
        guards.insert(0, {"guard": "pulse_fresh"})
    out = []
    for g in guards:
        fn = GUARDS.get(g.get("guard"))
        if fn is None:
            out.append((str(g.get("guard")), False, "unknown guard: blocks"))
            continue
        try:
            ok, text = fn(world, g)
        except (KeyError, TypeError) as err:
            ok, text = False, "guard misconfigured (%s): blocks" % err
        out.append((g["guard"], bool(ok), text))
    return out


# ------------------------------------------------------------------------ plan
def load_plan(path):
    with open(path, encoding="utf-8") as fh:
        plan = json.load(fh)
    problems = []
    if not plan.get("plan_id"):
        problems.append("plan_id missing")
    seen = set()
    for s in plan.get("steps") or []:
        sid = s.get("id")
        if not sid or sid in seen:
            problems.append("step id missing or repeated: %r" % sid)
        seen.add(sid)
        if not s.get("actions") and not s.get("await_flight"):
            problems.append("step %s has neither actions nor await_flight" % sid)
        for g in s.get("guards") or []:
            if g.get("guard") not in GUARDS:
                problems.append("step %s: unknown guard %r" % (sid, g.get("guard")))
    if not plan.get("steps"):
        problems.append("no steps")
    if problems:
        raise ValueError("bad plan %s: %s" % (path, "; ".join(problems)))
    return plan


def _source(path_rel):
    path = path_rel if os.path.isabs(path_rel) else os.path.join(config.ROOT, path_rel)
    with open(path, "rb") as fh:
        raw = fh.read()
    return raw.decode("utf-8"), hashlib.sha256(raw).hexdigest(), path


def render_actions(step, done_steps):
    """The step's actions as they would be sent. Raises ValueError if they
    cannot be built: missing file, hash mismatch, linter or schema problem."""
    out = []
    for raw in step.get("actions") or []:
        a = dict(raw)
        sha = None
        if "source_file" in a:
            src, sha, path = _source(a.pop("source_file"))
            want = a.pop("source_sha256", None)
            if want and want != sha:
                raise ValueError("%s is sha256 %s, the plan pins %s" % (path, sha[:12], want[:12]))
            entry = a.pop("lint_entry", "step")
            tools = os.path.join(config.ROOT, "tools")
            if tools not in sys.path:
                sys.path.insert(0, tools)
            import lint_vm
            errs, _ = lint_vm.lint(path, entry)
            if errs:
                raise ValueError("VM linter rejects %s: %s" % (path, "; ".join(errs[:3])))
            a["source"] = src
        for k, v in list(a.items()):
            if isinstance(v, str) and "{" in v:
                if sha:
                    v = v.replace("{sha8}", sha[:8])
                for sid, st in done_steps.items():
                    for field in ("created_id",):
                        token = "{%s.%s}" % (sid, field)
                        if token in v:
                            val = st.get(field)
                            if not val:
                                raise ValueError("step %s gave no %s for %r" % (sid, field, k))
                            v = v.replace(token, val)
                if "{" in v and k != "source":
                    raise ValueError("unresolved placeholder in %s: %r" % (k, v))
                a[k] = v
        problems = act.validate(a)
        if problems:
            raise ValueError("%s: %s" % (a.get("kind"), "; ".join(problems)))
        out.append(a)
    if len(out) > 64:
        raise ValueError("more than 64 actions in one step")
    return out


def _brief(action):
    a = dict(action)
    if "source" in a:
        raw = a["source"].encode("utf-8")
        a["source"] = "<%d bytes, sha256 %s>" % (len(raw), hashlib.sha256(raw).hexdigest()[:12])
    return json.dumps(a, sort_keys=True)


class PlanRunner:
    """Walks one plan. State lives in the database, so a restart resumes."""

    def __init__(self, plan, store, api=None, live=False, allow=(), company_id=None, log=None):
        self.plan, self.store, self.api = plan, store, api
        self.live = bool(live)
        self.allow = set(allow or ())
        self.company_id = company_id
        self._log = log or (lambda m: print(m, flush=True))
        self._key = "plan:%s" % plan["plan_id"]
        self._said = None
        self.state = store.kv_get(self._key) or {"status": "running", "index": 0, "steps": {}, "note": ""}

    # -- persistence -----------------------------------------------------------
    def _save(self):
        self.store.kv_set(self._key, self.state)

    def _say(self, text):
        if text != self._said:                    # one line per change, not per tick
            self._said = text
            self._log("[daemon] " + text)

    def _halt(self, why):
        self.state["status"], self.state["note"] = "halted", why
        self._save()
        self._log("[daemon] PLAN HALTED: %s" % why)

    def step_state(self, sid):
        return self.state["steps"].setdefault(sid, {"state": "pending", "attempt": 1})

    def _done_steps(self):
        return {sid: st for sid, st in self.state["steps"].items() if st.get("state") == "done"}

    # -- one evaluation ----------------------------------------------------------
    def on_tick(self, world):
        """Advance at most one transition. Returns a short status word."""
        st = self.state
        if st["status"] != "running":
            return st["status"]
        steps = self.plan["steps"]
        if st["index"] >= len(steps):
            st["status"] = "done"
            self._save()
            self._log("[daemon] plan %s complete" % self.plan["plan_id"])
            return "done"
        step = steps[st["index"]]
        ss = self.step_state(step["id"])
        if ss.pop("rearm", None):
            ss["sent_tick"] = world["tick"]              # restart the timeout after --resume
        if ss["state"] == "pending":
            return self._try_send(step, ss, world)
        if ss["state"] == "sent":
            return self._await_receipts(step, ss, world)
        if ss["state"] == "flying":
            return self._await_flight(step, ss, world)
        return ss["state"]

    def _try_send(self, step, ss, world):
        sid = step["id"]
        results = check_guards(step, world)
        blocked = [(n, t) for n, ok, t in results if not ok]
        if blocked:
            self._say("step %s waiting: %s" % (sid, "; ".join("%s: %s" % b for b in blocked)))
            return "waiting"
        try:
            batch = render_actions(step, self._done_steps())
        except (ValueError, OSError) as err:
            self._halt("step %s cannot be built: %s" % (sid, err))
            return "halted"
        if not batch:                                    # a pure wait step
            ss.update(state="flying", sent_tick=world["tick"],
                      cursor=list(world["cursor"] or (None, 0)))
            self._save()
            return "flying"
        company = self.company_id or self.store.kv_get("company_id")
        if not company:
            self._say("step %s waiting: company id unknown (no hello stored yet)" % sid)
            return "waiting"
        key = act.idempotency_key(company, self.plan["plan_id"], sid, ss["attempt"])
        if not self.live or sid not in self.allow:
            why = "dry run" if not self.live else "step not in --allow"
            self._say("step %s READY (%s), would send key=%s: %s"
                      % (sid, why, key, " | ".join(_brief(a) for a in batch)))
            return "ready"
        # ---- live send ----
        cursor = list(world["cursor"] or (None, 0))
        ss.update(state="sent", key=key, sent_tick=world["tick"], cursor=cursor, n=len(batch))
        self._save()                                     # remember we sent before we send
        self._log("[daemon] SENDING step %s key=%s: %s" % (sid, key, " | ".join(_brief(a) for a in batch)))
        try:
            resp = self.api.post_actions(batch, key)
        except Exception as err:
            if type(err).__name__ != "ApiError":
                raise
            self.store.action_record_sent(key, self.plan["plan_id"], sid, [json.loads(_brief(a)) for a in batch],
                                          world["tick"], {"error": str(err)}, False)
            if getattr(err, "status", None) is not None and 400 <= err.status < 500 and err.status != 429:
                ss["state"] = "failed"
                self._halt("step %s rejected by the server (HTTP %s): %s"
                           % (sid, err.status, str(getattr(err, "body", ""))[:300]))
            else:
                self._halt("step %s: send failed after retries (%s). It may or may not have been "
                           "queued; the same key is safe to send again with --resume." % (sid, err))
            return "halted"
        self.store.action_record_sent(key, self.plan["plan_id"], sid, [json.loads(_brief(a)) for a in batch],
                                      world["tick"], resp, True)
        self._log("[daemon] queued: %s" % json.dumps(resp, sort_keys=True))
        return "sent"

    def _await_receipts(self, step, ss, world):
        sid = step["id"]
        epoch, seq = ss["cursor"]
        cur = world["cursor"]
        if cur is None or epoch is None or cur[0] != epoch:
            self._halt("step %s: stream epoch changed while waiting for receipts" % sid)
            return "halted"
        rows = self.store.receipts_after(epoch, seq, 200)
        match = step.get("receipt_match")
        if match:
            rows = [r for r in rows if any(m.lower() in (r["summary"] or "").lower() for m in match)]
        rows = rows[:ss["n"]]
        bad = [r for r in rows if not r["ok"]]
        if bad:
            ss.update(state="failed", receipts=[r["summary"] for r in rows])
            self.store.action_record_receipt(ss["key"], bad[0])
            self._halt("step %s refused by the sim: %s" % (sid, bad[0]["summary"]))
            return "halted"
        if len(rows) >= ss["n"]:
            created = [r["created_id"] for r in rows if r["created_id"]]
            ss.update(receipts=[r["summary"] for r in rows], created_id=created[-1] if created else None)
            self.store.action_record_receipt(ss["key"], rows[-1])
            for r in rows:
                self._log("[daemon] receipt ok: %s" % r["summary"])
            if step.get("await_flight"):
                ss["state"] = "flying"
                self._save()
                return "flying"
            return self._finish(step, ss)
        if world["tick"] is not None and world["tick"] - ss["sent_tick"] > RECEIPT_TIMEOUT_TICKS:
            self._halt("step %s: %d of %d receipts after %d ticks. Check the receipts table before "
                       "doing anything; do not resend blindly." % (sid, len(rows), ss["n"], RECEIPT_TIMEOUT_TICKS))
            return "halted"
        self._say("step %s sent, %d of %d receipts so far" % (sid, len(rows), ss["n"]))
        return "sent"

    def _await_flight(self, step, ss, world):
        sid, want = step["id"], step["await_flight"]
        epoch, seq = ss["cursor"]
        row = self.store.db.execute(
            "SELECT * FROM flights WHERE stream_epoch = ? AND seq > ? AND assembly_id = ? ORDER BY seq LIMIT 1",
            (epoch, seq or 0, want["assembly_id"])).fetchone()
        if row:
            ss.update(flight_outcome=row["outcome"], flight_diagnostic=row["diagnostic"])
            self._log("[daemon] flight %s: %s  %s" % (row["flight_id"], row["outcome"], row["diagnostic"]))
            if row["outcome"] != "success":
                ss["state"] = "failed"
                self._halt("step %s: flight outcome %r" % (sid, row["outcome"]))
                return "halted"
            return self._finish(step, ss)
        limit = want.get("timeout_ticks", FLIGHT_TIMEOUT_TICKS)
        if world["tick"] is not None and world["tick"] - ss["sent_tick"] > limit:
            self._halt("step %s: no flight_playback within %d ticks" % (sid, limit))
            return "halted"
        self._say("step %s: waiting for the flight playback" % sid)
        return "flying"

    def _finish(self, step, ss):
        ss["state"] = "done"
        self.state["index"] += 1
        self._save()
        self._log("[daemon] step %s done" % step["id"])
        return "done-step"

    # -- operator controls -------------------------------------------------------
    def resume(self):
        """Clear a halt. A step halted on a send error goes back to pending and
        will be sent with the SAME key, which the server deduplicates."""
        if self.state["status"] != "halted":
            return
        steps = self.plan["steps"]
        if self.state["index"] < len(steps):
            ss = self.step_state(steps[self.state["index"]]["id"])
            if ss["state"] == "sent":
                logged = self.store.action_get(ss.get("key") or "") or {}
                if not logged.get("http_ok"):
                    ss["state"] = "pending"          # never reached the server for sure: same key again
                else:
                    ss["rearm"] = True               # queued: wait for the receipts a while longer
            elif ss["state"] == "flying":
                ss["rearm"] = True
        self.state["status"], self.state["note"] = "running", ""
        self._save()

    def skip(self, sid, created_id=None):
        """Mark a step done by hand (a teammate did it, or it was confirmed another way)."""
        ids = [s["id"] for s in self.plan["steps"]]
        if sid not in ids:
            raise ValueError("no step %r" % sid)
        self.step_state(sid).update(state="done", created_id=created_id, skipped=True)
        if ids.index(sid) == self.state["index"]:
            self.state["index"] += 1
        self.state["status"], self.state["note"] = "running", ""
        self._save()

    def retry(self, sid):
        """Send a step again under a NEW key. This can execute it twice: only
        after the receipts table shows the first attempt did not happen."""
        ss = self.step_state(sid)
        ss.update(state="pending", attempt=ss.get("attempt", 1) + 1)
        self.state["status"], self.state["note"] = "running", ""
        self._save()

    def reset(self):
        self.state = {"status": "running", "index": 0, "steps": {}, "note": ""}
        self._save()


def explain(plan, store, out=print):
    """Everything the plan would do, checked now, without sending anything."""
    world = read_world(store)
    runner = PlanRunner(plan, store)
    company = store.kv_get("company_id") or "co-UNKNOWN"
    out("plan %s   status %s   next step #%d" % (plan["plan_id"], runner.state["status"],
                                                 runner.state["index"] + 1))
    out("world: tick %s  cash %s  weather %s  wind %s  pulse age %s s"
        % (world["tick"], world["cash"], world["clearance"], world["wind_shear_ms"],
           None if world["pulse_age_s"] is None else round(world["pulse_age_s"], 1)))
    ok_all = True
    for i, step in enumerate(plan["steps"]):
        ss = runner.state["steps"].get(step["id"], {})
        out("\n%d. %s   [%s]" % (i + 1, step["id"], ss.get("state", "pending")))
        for name, ok, text in check_guards(step, world):
            out("     guard %-24s %s  %s" % (name, "pass " if ok else "BLOCK", text))
        try:
            fake_done = {s["id"]: {"created_id": "<%s.created_id>" % s["id"]} for s in plan["steps"][:i]}
            fake_done.update(runner._done_steps())
            batch = render_actions(step, fake_done)
        except (ValueError, OSError) as err:
            ok_all = False
            out("     CANNOT BUILD: %s" % err)
            continue
        if batch:
            out("     key   %s" % act.idempotency_key(company, plan["plan_id"], step["id"], ss.get("attempt", 1)))
        for a in batch:
            out("     send  %s" % _brief(a))
        if step.get("await_flight"):
            out("     then wait for flight_playback of %s" % step["await_flight"]["assembly_id"])
    return ok_all


def report_news(store, seen, log):
    """Print receipts, flights and warnings that arrived since `seen` (epoch, seq)."""
    cur = store.cursor()
    if cur is None:
        return seen
    if seen is None or seen[0] != cur[0]:
        return cur
    for r in store.db.execute("SELECT seq, ok, summary FROM receipts WHERE stream_epoch = ? AND seq > ? "
                              "ORDER BY seq", seen):
        log("[news] receipt %s: %s" % ("ok" if r["ok"] else "FAILED", r["summary"]))
    for r in store.db.execute("SELECT seq, outcome, diagnostic FROM flights WHERE stream_epoch = ? AND seq > ? "
                              "ORDER BY seq", seen):
        log("[news] flight %s: %s" % (r["outcome"], r["diagnostic"]))
    for r in store.db.execute("SELECT seq, severity, category, message FROM events WHERE stream_epoch = ? "
                              "AND seq > ? AND severity NOT IN ('info', 'notice') ORDER BY seq", seen):
        log("[news] %s %s: %s" % (r["severity"], r["category"], r["message"]))
    return cur


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="Control daemon. Sends nothing unless --live and --allow.")
    ap.add_argument("--plan", required=True)
    ap.add_argument("--db", default=config.DEFAULT_DB)
    ap.add_argument("--explain", action="store_true", help="print the whole plan, checked now, and exit")
    ap.add_argument("--live", action="store_true", help="really send the steps named in --allow")
    ap.add_argument("--allow", default="", help="comma-separated step ids that may be sent")
    ap.add_argument("--seconds", type=float, default=None)
    ap.add_argument("--resume", action="store_true", help="clear a halt and carry on")
    ap.add_argument("--skip", default=None, metavar="STEP[=ID]",
                    help="mark STEP done by hand; =ID supplies the id it created (for later {STEP.created_id})")
    ap.add_argument("--retry", default=None, metavar="STEP", help="resend STEP under a NEW key (can double-execute)")
    ap.add_argument("--reset-plan", action="store_true", help="forget this plan's progress")
    args = ap.parse_args(argv)
    plan = load_plan(args.plan)
    store = Store(args.db)
    if args.explain:
        return 0 if explain(plan, store) else 1
    allow = [s for s in args.allow.split(",") if s]
    unknown = set(allow) - set(s["id"] for s in plan["steps"])
    if unknown:
        raise SystemExit("--allow names unknown steps: %s" % ", ".join(sorted(unknown)))
    api = None
    if args.live:
        if not allow:
            raise SystemExit("--live needs --allow with the step ids the team has agreed to send.")
        import api_client
        api = api_client.from_env(source="daemon")
    runner = PlanRunner(plan, store, api=api, live=args.live, allow=allow)
    if args.reset_plan:
        runner.reset()
    if args.skip:
        sid, _, made = args.skip.partition("=")
        runner.skip(sid, made or None)
    if args.retry:
        runner.retry(args.retry)
    if args.resume:
        runner.resume()
    print("[daemon] plan %s  mode %s  allow %s  status %s"
          % (plan["plan_id"], "LIVE" if args.live else "dry run", allow or "-", runner.state["status"]), flush=True)
    if runner.state["status"] == "halted":
        print("[daemon] halted earlier: %s  (use --resume, --skip or --retry)" % runner.state["note"], flush=True)
    end = None if args.seconds is None else time.monotonic() + args.seconds
    seen, last_line = None, None
    try:
        while end is None or time.monotonic() < end:
            world = read_world(store)
            seen = report_news(store, seen, lambda m: print(m, flush=True))
            status = runner.on_tick(world)
            line = "tick %s  cash %s  weather %s  plan %s" % (
                world["tick"], None if world["cash"] is None else format(world["cash"], ",.0f"),
                world["clearance"], status)
            if world["tick"] is not None and line != last_line and world["tick"] % 10 == 0:
                print("[daemon] " + line, flush=True)
                last_line = line
            time.sleep(1.0)
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
