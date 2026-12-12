"""Control daemon: guards, dry run, send-once, receipts, halts. No network.

    python3 -I -m unittest discover -s tests -p 'test_ground_daemon.py'
"""
import hashlib
import os
import tempfile
import time
import unittest

import ground_helpers as gh
from ground_helpers import FakeApi, packet, pulse

import actions as act
import daemon
from daemon import PlanRunner, check_guards, load_plan, read_world, render_actions
from store import Store

LIFTER = "asm_starter_lifter_1"
ON_PAD = {"assembly_id": LIFTER, "node_id": "earth_baja", "in_transit": False, "fuel_t": 520.1,
          "link_tier": "high_gain_pass"}


class ApiError(Exception):
    def __init__(self, status, body=""):
        Exception.__init__(self, "HTTP %s" % status)
        self.status, self.body = status, body


def receipt(seq, ok=True, summary="ok", created_id=None, tick=None):
    return packet(seq, "action_receipt", tick=tick, company_id="co-test", ok=ok, summary=summary,
                  created_id=created_id)


def flight(seq, outcome="success", assembly=LIFTER):
    return packet(seq, "flight_playback", id="flt-1", assembly_id=assembly, phase="ascent",
                  outcome=outcome, diagnostic="Orbit achieved: 205 x 231 km",
                  achieved_apoapsis_m=231000.0, achieved_periapsis_m=205000.0)


def simple_plan(*steps):
    return {"plan_id": "p1", "steps": list(steps)}


TRADE = {"id": "buy", "guards": [{"guard": "cash_at_least", "usd": 1000}],
         "actions": [{"kind": "spot_trade", "node_id": "earth", "commodity": "lox", "delta_tonnes": 10.0},
                     {"kind": "spot_trade", "node_id": "earth", "commodity": "lh2", "delta_tonnes": 1.0}]}
REFUEL = {"id": "refuel", "actions": [{"kind": "refuel_assembly", "assembly_id": LIFTER, "lox_tonnes": 10.0}]}


class Base(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)
        self.store.kv_set("company_id", "co-test")
        self.api = FakeApi()
        self.logs = []
        self.seq = 0
        self.tick = 900

    def feed(self, *packets):
        self.store.add_packets(0, list(packets))

    def beat(self, **kw):
        """A fresh pulse on the next tick; returns the world the daemon would read."""
        self.seq += 1
        self.tick += 1
        kw.setdefault("assemblies", [ON_PAD])
        self.feed(pulse(self.seq, self.tick, **kw))
        return read_world(self.store)

    def runner(self, plan, live=True, allow=None):
        allow = [s["id"] for s in plan["steps"]] if allow is None else allow
        return PlanRunner(plan, self.store, api=self.api, live=live, allow=allow, log=self.logs.append)


class GuardTests(Base):
    def test_no_pulse_blocks_everything(self):
        res = check_guards({"id": "x"}, read_world(self.store))
        self.assertEqual([(n, ok) for n, ok, _ in res], [("pulse_fresh", False)])

    def test_stale_pulse_blocks_even_when_not_listed(self):
        self.beat()
        old = read_world(self.store, now=time.time() + 300)
        self.assertFalse(check_guards({"id": "x", "guards": [{"guard": "weather_clear"}]}, old)[0][1])
        self.assertTrue(all(ok for _, ok, _ in check_guards({"id": "x"}, read_world(self.store))))

    def test_each_guard_reads_measured_state(self):
        world = self.beat(cash=5000.0, clearance="caution", wind=22.0)
        cases = [({"guard": "cash_at_least", "usd": 5000}, True), ({"guard": "cash_at_least", "usd": 5001}, False),
                 ({"guard": "weather_clear"}, False), ({"guard": "wind_below", "ms": 25}, True),
                 ({"guard": "wind_below", "ms": 22}, False),
                 ({"guard": "assembly_at", "assembly_id": LIFTER, "node_id": "earth_baja"}, True),
                 ({"guard": "assembly_at", "assembly_id": LIFTER, "node_id": "leo_return"}, False),
                 ({"guard": "assembly_at", "assembly_id": "asm_ghost", "node_id": "earth_baja"}, False),
                 ({"guard": "assembly_fuel_at_least", "assembly_id": LIFTER, "t": 520.0}, True),
                 ({"guard": "assembly_fuel_at_least", "assembly_id": LIFTER, "t": 521.0}, False),
                 ({"guard": "tick_at_least", "tick": self.tick}, True),
                 ({"guard": "tick_at_least", "tick": self.tick + 1}, False)]
        for g, want in cases:
            got = dict((n, ok) for n, ok, _ in check_guards({"id": "x", "guards": [g]}, world))
            self.assertEqual(got[g["guard"]], want, g)

    def test_weather_only_clear_passes(self):
        for state, want in (("clear", True), ("caution", False), ("scrub", False), (None, False)):
            world = self.beat(clearance=state)
            self.assertEqual(daemon._g_weather_clear(world, {})[0], want, state)

    def test_in_transit_or_unreported_fuel_blocks(self):
        moving = dict(ON_PAD, in_transit=True)
        world = self.beat(assemblies=[moving])
        self.assertFalse(daemon._g_assembly_at(world, {"assembly_id": LIFTER, "node_id": "earth_baja"})[0])
        world = self.beat(assemblies=[{"assembly_id": LIFTER, "node_id": "earth_baja"}])
        self.assertFalse(daemon._g_assembly_fuel_at_least(world, {"assembly_id": LIFTER, "t": 1})[0])

    def test_unknown_or_broken_guard_blocks(self):
        world = self.beat()
        res = check_guards({"id": "x", "guards": [{"guard": "vibes"}, {"guard": "cash_at_least"}]}, world)
        self.assertEqual([ok for _, ok, _ in res], [True, False, False])


class SendTests(Base):
    def test_dry_run_sends_nothing(self):
        r = self.runner(simple_plan(TRADE), live=False)
        for _ in range(5):
            self.assertEqual(r.on_tick(self.beat()), "ready")
        self.assertEqual(self.api.posted, [])
        self.assertEqual(sum("would send" in m for m in self.logs), 1, "said once, not every tick")

    def test_live_without_allow_sends_nothing(self):
        r = self.runner(simple_plan(TRADE), live=True, allow=[])
        self.assertEqual(r.on_tick(self.beat()), "ready")
        self.assertEqual(self.api.posted, [])

    def test_blocked_guard_sends_nothing(self):
        r = self.runner(simple_plan(TRADE))
        self.assertEqual(r.on_tick(self.beat(cash=10.0)), "waiting")
        self.assertEqual(self.api.posted, [])

    def test_stale_data_sends_nothing(self):
        r = self.runner(simple_plan(TRADE))
        self.beat()
        self.assertEqual(r.on_tick(read_world(self.store, now=time.time() + 120)), "waiting")
        self.assertEqual(self.api.posted, [])

    def test_no_company_id_sends_nothing(self):
        self.store.kv_set("company_id", None)
        r = self.runner(simple_plan(TRADE))
        self.assertEqual(r.on_tick(self.beat()), "waiting")
        self.assertEqual(self.api.posted, [])

    def test_send_once_then_wait_for_receipts(self):
        r = self.runner(simple_plan(TRADE, REFUEL))
        self.assertEqual(r.on_tick(self.beat()), "sent")
        self.assertEqual(len(self.api.posted), 1)
        batch, key = self.api.posted[0]
        self.assertEqual(key, act.idempotency_key("co-test", "p1", "buy", 1))
        self.assertEqual([a["commodity"] for a in batch], ["lox", "lh2"])
        for _ in range(3):                                   # HTTP 200 is not completion
            self.assertEqual(r.on_tick(self.beat()), "sent")
        self.assertEqual(len(self.api.posted), 1)
        self.seq += 1
        self.feed(receipt(self.seq, summary="Bought 10 t lox"))
        self.assertEqual(r.on_tick(self.beat()), "sent", "one of two receipts is not enough")
        self.seq += 1
        self.feed(receipt(self.seq, summary="Bought 1 t lh2"))
        self.assertEqual(r.on_tick(self.beat()), "done-step")
        self.assertEqual(r.on_tick(self.beat()), "sent")     # next step goes out
        self.assertEqual(self.api.posted[1][1], act.idempotency_key("co-test", "p1", "refuel", 1))
        row = self.store.action_get(key)
        self.assertEqual((row["http_ok"], row["queued"], row["receipt_ok"]), (1, 2, 1))

    def test_receipts_from_before_the_send_do_not_count(self):
        self.seq += 1
        self.feed(receipt(self.seq, summary="something a teammate did earlier"))
        r = self.runner(simple_plan(REFUEL))
        self.assertEqual(r.on_tick(self.beat()), "sent")
        self.assertEqual(r.on_tick(self.beat()), "sent")

    def test_failed_receipt_halts_and_nothing_else_is_sent(self):
        r = self.runner(simple_plan(REFUEL, TRADE))
        r.on_tick(self.beat())
        self.seq += 1
        self.feed(receipt(self.seq, ok=False, summary="Insufficient lox at earth_baja"))
        self.assertEqual(r.on_tick(self.beat()), "halted")
        self.assertIn("Insufficient lox", r.state["note"])
        for _ in range(3):
            self.assertEqual(r.on_tick(self.beat()), "halted")
        self.assertEqual(len(self.api.posted), 1)

    def test_missing_receipt_times_out_into_a_halt(self):
        r = self.runner(simple_plan(REFUEL))
        r.on_tick(self.beat())
        status = None
        for _ in range(daemon.RECEIPT_TIMEOUT_TICKS + 2):
            status = r.on_tick(self.beat())
        self.assertEqual(status, "halted")
        self.assertEqual(len(self.api.posted), 1, "a timeout never resends")

    def test_restart_does_not_resend(self):
        plan = simple_plan(REFUEL)
        self.runner(plan).on_tick(self.beat())
        again = self.runner(plan)                            # a new process reading the same database
        self.assertEqual(again.on_tick(self.beat()), "sent")
        self.assertEqual(len(self.api.posted), 1)
        self.seq += 1
        self.feed(receipt(self.seq))
        self.assertEqual(again.on_tick(self.beat()), "done-step")
        self.assertEqual(self.runner(plan).on_tick(self.beat()), "done")

    def test_server_rejection_halts(self):
        self.api.post_error = ApiError(400, {"error": "unknown field"})
        r = self.runner(simple_plan(REFUEL))
        self.assertEqual(r.on_tick(self.beat()), "halted")
        self.assertIn("rejected", r.state["note"])

    def test_transport_failure_halts_and_resume_reuses_the_key(self):
        self.api.post_error = ApiError(None)
        r = self.runner(simple_plan(REFUEL))
        self.assertEqual(r.on_tick(self.beat()), "halted")
        self.api.post_error = None
        r.resume()
        self.assertEqual(r.on_tick(self.beat()), "sent")
        self.assertEqual(self.api.posted[0][1], act.idempotency_key("co-test", "p1", "refuel", 1))

    def test_unexpected_exception_is_not_swallowed(self):
        self.api.post_error = ZeroDivisionError()
        with self.assertRaises(ZeroDivisionError):
            self.runner(simple_plan(REFUEL)).on_tick(self.beat())

    def test_resume_after_a_timeout_waits_again_without_resending(self):
        r = self.runner(simple_plan(REFUEL))
        r.on_tick(self.beat())
        for _ in range(daemon.RECEIPT_TIMEOUT_TICKS + 2):
            r.on_tick(self.beat())
        r.resume()
        self.assertEqual(r.on_tick(self.beat()), "sent")
        self.assertEqual(len(self.api.posted), 1)

    def test_retry_uses_a_new_key_and_skip_moves_on(self):
        r = self.runner(simple_plan(REFUEL, TRADE))
        r.on_tick(self.beat())
        r.retry("refuel")
        r.on_tick(self.beat())
        self.assertEqual([k for _, k in self.api.posted],
                         [act.idempotency_key("co-test", "p1", "refuel", 1),
                          act.idempotency_key("co-test", "p1", "refuel", 2)])
        r.skip("refuel")
        self.assertEqual(r.on_tick(self.beat()), "sent")
        self.assertEqual(self.api.posted[-1][1], act.idempotency_key("co-test", "p1", "buy", 1))
        with self.assertRaises(ValueError):
            r.skip("nope")

    def test_receipt_match_ignores_other_peoples_receipts(self):
        step = dict(REFUEL, receipt_match=[LIFTER])
        r = self.runner(simple_plan(step))
        r.on_tick(self.beat())
        self.seq += 1
        self.feed(receipt(self.seq, ok=False, summary="Teammate's trade failed"))
        self.assertEqual(r.on_tick(self.beat()), "sent")
        self.seq += 1
        self.feed(receipt(self.seq, summary="Refuelled %s" % LIFTER))
        self.assertEqual(r.on_tick(self.beat()), "done-step")

    def test_epoch_change_while_waiting_halts(self):
        r = self.runner(simple_plan(REFUEL))
        r.on_tick(self.beat())
        self.store.begin_epoch(1)
        self.store.add_packets(1, [pulse(1, self.tick + 1, assemblies=[ON_PAD])])
        self.assertEqual(r.on_tick(read_world(self.store)), "halted")


class SoftwareAndLaunchTests(Base):
    def write_source(self, text):
        path = os.path.join(tempfile.mkdtemp(), "ctl.py")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        return path, hashlib.sha256(text.encode()).hexdigest()

    GOOD = "import math\n\ndef step(telem, mem):\n    return {\"throttle\": 1.0}\n"

    def upload_step(self, path, **extra):
        a = {"kind": "upload_flight_software", "name": "ctl_{sha8}", "phase": "ascent", "source_file": path}
        a.update(extra)
        return {"id": "upload", "actions": [a]}

    BIND = {"id": "bind", "actions": [{"kind": "bind_flight_software", "assembly_id": LIFTER,
                                       "phase": "ascent", "program_id": "{upload.created_id}"}]}

    def test_upload_sends_the_file_and_bind_uses_the_receipt_id(self):
        path, sha = self.write_source(self.GOOD)
        r = self.runner(simple_plan(self.upload_step(path, source_sha256=sha), self.BIND))
        r.on_tick(self.beat())
        sent = self.api.posted[0][0][0]
        self.assertEqual(sent, {"kind": "upload_flight_software", "name": "ctl_" + sha[:8],
                                "phase": "ascent", "source": self.GOOD})
        self.seq += 1
        self.feed(receipt(self.seq, summary="Compiled ctl", created_id="gnc-77aa"))
        r.on_tick(self.beat())
        r.on_tick(self.beat())
        self.assertEqual(self.api.posted[1][0][0]["program_id"], "gnc-77aa")
        logged = self.store.action_get(self.api.posted[0][1])["actions"]
        self.assertNotIn("def step", logged, "the action log keeps a digest, not the source")

    def test_pinned_hash_mismatch_halts_before_sending(self):
        path, _ = self.write_source(self.GOOD)
        r = self.runner(simple_plan(self.upload_step(path, source_sha256="0" * 64)))
        self.assertEqual(r.on_tick(self.beat()), "halted")
        self.assertEqual(self.api.posted, [])

    def test_linter_failure_halts_before_sending(self):
        path, _ = self.write_source("def step(telem, mem):\n    f = lambda x: x\n    return {}\n")
        r = self.runner(simple_plan(self.upload_step(path)))
        self.assertEqual(r.on_tick(self.beat()), "halted")
        self.assertIn("lambda", r.state["note"])
        self.assertEqual(self.api.posted, [])

    def test_missing_receipt_id_halts_the_bind(self):
        path, _ = self.write_source(self.GOOD)
        r = self.runner(simple_plan(self.upload_step(path), self.BIND))
        r.on_tick(self.beat())
        self.seq += 1
        self.feed(receipt(self.seq, summary="Compiled", created_id=None))
        r.on_tick(self.beat())
        self.assertEqual(r.on_tick(self.beat()), "halted")
        self.assertEqual(len(self.api.posted), 1)

    def test_invalid_action_halts_before_sending(self):
        bad = {"id": "x", "actions": [{"kind": "spot_trade", "node_id": "earth", "commodity": "lox",
                                       "delta_tonnes": 10.0, "surprise": 1}]}
        r = self.runner(simple_plan(bad))
        self.assertEqual(r.on_tick(self.beat()), "halted")
        self.assertEqual(self.api.posted, [])

    LAUNCH = {"id": "launch",
              "guards": [{"guard": "weather_clear"},
                         {"guard": "assembly_at", "assembly_id": LIFTER, "node_id": "earth_baja"}],
              "actions": [{"kind": "launch_transit", "assembly_id": LIFTER,
                           "destination_node": "leo_return", "launch_azimuth_deg": 133.63}],
              "receipt_match": [LIFTER], "await_flight": {"assembly_id": LIFTER, "timeout_ticks": 5}}

    def test_launch_holds_for_weather_then_goes_and_waits_for_the_flight(self):
        r = self.runner(simple_plan(self.LAUNCH))
        for state in ("scrub", "caution", "scrub"):
            self.assertEqual(r.on_tick(self.beat(clearance=state)), "waiting")
        self.assertEqual(self.api.posted, [])
        self.assertEqual(r.on_tick(self.beat(clearance="clear")), "sent")
        self.assertEqual(self.api.posted[0][0][0]["launch_azimuth_deg"], 133.63)
        self.seq += 1
        self.feed(receipt(self.seq, summary="Launched %s -> leo_return" % LIFTER, created_id="tr-1"))
        self.assertEqual(r.on_tick(self.beat(clearance="scrub")), "flying")   # weather no longer matters
        self.assertEqual(r.on_tick(self.beat()), "flying")
        self.seq += 1
        self.feed(flight(self.seq))
        self.assertEqual(r.on_tick(self.beat()), "done-step")
        self.assertEqual(r.on_tick(self.beat()), "done")
        self.assertEqual(len(self.api.posted), 1)

    def test_failed_flight_halts(self):
        r = self.runner(simple_plan(self.LAUNCH))
        r.on_tick(self.beat())
        self.seq += 1
        self.feed(receipt(self.seq, summary="Launched %s" % LIFTER))
        r.on_tick(self.beat())
        self.seq += 1
        self.feed(flight(self.seq, outcome="rud"))
        self.assertEqual(r.on_tick(self.beat()), "halted")

    def test_someone_elses_flight_is_ignored_and_no_playback_times_out(self):
        r = self.runner(simple_plan(self.LAUNCH))
        r.on_tick(self.beat())
        self.seq += 1
        self.feed(receipt(self.seq, summary="Launched %s" % LIFTER))
        r.on_tick(self.beat())
        self.seq += 1
        self.feed(flight(self.seq, assembly="asm_other"))
        status = None
        for _ in range(8):
            status = r.on_tick(self.beat())
        self.assertEqual(status, "halted")
        self.assertIn("no flight_playback", r.state["note"])


class PlanFileTests(Base):
    PLAN = os.path.join(gh.ROOT, "plans", "first_orbit.json")

    def test_loader_rejects_broken_plans(self):
        def write(obj):
            import json
            path = os.path.join(tempfile.mkdtemp(), "p.json")
            with open(path, "w") as fh:
                json.dump(obj, fh)
            return path
        for bad in ({"steps": [dict(REFUEL)]}, {"plan_id": "x", "steps": []},
                    {"plan_id": "x", "steps": [dict(REFUEL), dict(REFUEL)]},
                    {"plan_id": "x", "steps": [{"id": "a"}]},
                    {"plan_id": "x", "steps": [dict(REFUEL, guards=[{"guard": "vibes"}])]}):
            with self.assertRaises(ValueError):
                load_plan(write(bad))

    def test_checked_in_plan_builds_and_matches_the_handoff(self):
        plan = load_plan(self.PLAN)
        ids = [s["id"] for s in plan["steps"]]
        self.assertEqual(ids, ["buy_propellant", "refuel", "upload", "bind", "launch"])
        done = {"upload": {"created_id": "gnc-1"}}
        built = {s["id"]: render_actions(s, done) for s in plan["steps"]}
        bought = {a["commodity"]: a["delta_tonnes"] for a in built["buy_propellant"]}
        self.assertEqual(bought, {"lox": 414.1, "lch4": 90.2, "lh2": 15.8})
        fuel = built["refuel"][0]
        self.assertEqual((fuel["lox_tonnes"], fuel["lch4_tonnes"], fuel["lh2_tonnes"]), (414.06, 90.2, 15.73))
        self.assertNotIn("rp1_tonnes", fuel)
        with open(os.path.join(gh.ROOT, "flight_sw", "ascent_v1.py"), encoding="utf-8") as fh:
            self.assertEqual(built["upload"][0]["source"], fh.read())
        launch = built["launch"][0]
        self.assertEqual((launch["destination_node"], launch["launch_azimuth_deg"]), ("leo_return", 133.63))
        self.assertNotIn("weather_override", launch)
        guards = [g["guard"] for g in plan["steps"][-1]["guards"]]
        self.assertIn("weather_clear", guards)

    SINGLE = os.path.join(gh.ROOT, "plans", "power_sat_single.json")
    LAUNCH = os.path.join(gh.ROOT, "plans", "power_sat_launch.json")

    def _modules(self):
        import json
        with open(os.path.join(gh.ROOT, "docs", "api", "catalog.json"), encoding="utf-8") as fh:
            return {m["kind"]: m for m in json.load(fh)["modules"]}

    def test_the_satellite_the_server_agreed_to_build_on_earth(self):
        # Live receipts. Two transmitters (840 kW): "requires Vacuum Orbital
        # Shipyard assembly". One transmitter (420 kW): "packed payload kit
        # 'gryvin-powersat-a' (kit-40145, ..., 7.8t) at earth_baja for $98790".
        mods = self._modules()
        plan = load_plan(self.SINGLE)
        built = {s["id"]: render_actions(s, {}) for s in plan["steps"]}
        bp = built["register_blueprint"][0]
        parts = [bp["frame"]] + bp["modules"]
        self.assertEqual(sorted(bp["modules"]), ["radiator", "solar_power_transmitter"])
        self.assertAlmostEqual(sum(mods[k]["mass_t"] for k in parts), 7.8, places=6)
        self.assertEqual(sum(mods[k]["power_gen_kw"] for k in parts), 420.0)
        self.assertAlmostEqual(sum(mods[k]["import_cost"] for k in parts) * 0.89, 98790.0, places=2)
        self.assertGreater(sum(mods[k]["heat_reject_kw"] for k in parts),
                           sum(mods[k]["heat_gen_kw"] for k in parts))
        self.assertGreater(sum(mods[k]["power_gen_kw"] for k in parts),
                           sum(mods[k]["power_draw_kw"] for k in parts))
        kit = built["build_kit"][0]
        self.assertTrue(kit["packed"])
        self.assertEqual((kit["blueprint_id"], kit["node_id"]), (bp["name"], "earth_baja"))

    def test_launch_plan_carries_both_built_kits_within_what_the_twin_flew(self):
        import hashlib
        mods = self._modules()
        kit = render_actions(load_plan(self.SINGLE)["steps"][1], {})[0]
        kit_b = render_actions(load_plan(os.path.join(gh.ROOT, "plans", "power_sat_kit_b.json"))["steps"][0], {})[0]
        self.assertEqual(dict(kit_b, label=kit["label"]), kit)          # identical but for the label
        plan = load_plan(self.LAUNCH)
        ids = [s["id"] for s in plan["steps"]]
        self.assertEqual(ids, ["buy_propellant", "refuel", "upload", "bind", "upload_site", "launch",
                               "deploy_a", "deploy_b", "bind_site", "switch_on"])
        done = {"upload": {"created_id": "gnc-1"}, "upload_site": {"created_id": "edge-1"},
                "deploy_a": {"created_id": "asm-sat-1"}, "deploy_b": {"created_id": "asm-sat-2"}}
        built = {s["id"]: render_actions(s, done) for s in plan["steps"]}

        launch = built["launch"][0]
        self.assertEqual((launch["destination_node"], launch["launch_azimuth_deg"]), ("leo_return", 133.63))
        self.assertEqual(launch["kits"], [kit["label"], kit_b["label"]])
        kit_t = sum(mods[k]["mass_t"] for k in ("frame_orbital", "solar_power_transmitter", "radiator"))
        # 16.6 t: more than the 13 t the stand flew. tests/test_calibration.py
        # flies exactly this mass in the calibrated twin.
        self.assertAlmostEqual(len(launch["kits"]) * kit_t + sum(launch["cargo"].values()), 16.6, places=6)
        bought = {a["commodity"]: a["delta_tonnes"] for a in built["buy_propellant"]}
        self.assertEqual(bought, {"lox": 414.1, "lch4": 90.2, "lh2": 15.8, "structural_parts": 1.0})
        self.assertEqual(launch["cargo"], {"structural_parts": bought["structural_parts"]})
        # Live receipt, tick 3688: loading all 520.1 t bought was refused,
        # "onboard propellant 520.10t exceeds active tank capacity (520.0t)".
        # So the load is what the tanks hold, a hair under, and never more
        # than was bought.
        fuel = built["refuel"][0]
        load = fuel["lox_tonnes"] + fuel["lch4_tonnes"] + fuel["lh2_tonnes"]
        self.assertLess(load, 520.0)
        self.assertGreaterEqual(load, 519.9)
        for tank, good in (("lox_tonnes", "lox"), ("lch4_tonnes", "lch4"), ("lh2_tonnes", "lh2")):
            self.assertLessEqual(fuel[tank], bought[good])
        self.assertLessEqual(plan["steps"][5]["guards"][2]["t"], load)
        self.assertNotIn("weather_override", launch)
        self.assertIn("weather_clear", [g["guard"] for g in plan["steps"][5]["guards"]])

        # The two programs are pinned to the exact sources the stands qualified.
        for sid, rel, stand_sha in (("upload", "ascent_v1.py", "c6b14f74"), ("upload_site", "site_power_v1.py", "fabc983c")):
            with open(os.path.join(gh.ROOT, "flight_sw", rel), "rb") as fh:
                raw = fh.read()
            self.assertEqual(built[sid][0]["source"], raw.decode("utf-8"))
            self.assertTrue(hashlib.sha256(raw).hexdigest().startswith(stand_sha), rel)
            self.assertTrue(built[sid][0]["name"].endswith(stand_sha))

        # After arrival: deploy the same kit, bind the site program to it, switch it on.
        self.assertEqual(built["deploy_a"][0]["kit_id"], kit["label"])
        self.assertEqual(built["deploy_b"][0]["kit_id"], kit_b["label"])
        self.assertEqual(built["bind_site"], [
            {"kind": "bind_site_autonomy", "assembly_id": "asm-sat-1", "program_id": "edge-1"},
            {"kind": "bind_site_autonomy", "assembly_id": "asm-sat-2", "program_id": "edge-1"}])
        self.assertEqual(built["switch_on"], [
            {"kind": "set_policy", "assembly_id": "asm-sat-1", "enabled": True, "duty_cycle": 1.0},
            {"kind": "set_policy", "assembly_id": "asm-sat-2", "enabled": True, "duty_cycle": 1.0}])
        with self.assertRaises(ValueError):          # a deploy receipt without an id: no bind
            render_actions(plan["steps"][8], {"upload_site": {"created_id": "edge-1"},
                                              "deploy_a": {"created_id": "asm-sat-1"},
                                              "deploy_b": {"created_id": None}})

    def test_a_pinned_source_that_changed_is_refused(self):
        step = {"id": "upload_site", "actions": [
            {"kind": "upload_site_autonomy", "name": "x", "source_file": "flight_sw/site_power_v1.py",
             "lint_entry": "step_site", "source_sha256": "0" * 64}]}
        with self.assertRaises(ValueError):
            render_actions(step, {})

    def test_skip_can_supply_the_id_a_step_created(self):
        plan = load_plan(os.path.join(gh.ROOT, "plans", "power_sat_launch.json"))
        r = self.runner(plan)
        r.skip("buy_propellant")
        self.assertEqual(r.state["index"], 1)
        r.skip("deploy_a", "asm-sat-9")
        self.assertEqual(r.step_state("deploy_a")["created_id"], "asm-sat-9")

    def test_explain_runs_on_an_empty_database_and_sends_nothing(self):
        lines = []
        self.assertTrue(daemon.explain(load_plan(self.PLAN), self.store, out=lines.append))
        text = "\n".join(lines)
        self.assertIn("BLOCK", text)
        self.assertNotIn("def step", text, "source is shown as a digest")
        self.assertEqual(self.api.posted, [])

    def test_full_plan_runs_end_to_end_against_the_fake_stream(self):
        plan = load_plan(self.PLAN)
        r = self.runner(plan)
        replies = {"buy_propellant": [("Bought lox", None), ("Bought lch4", None), ("Bought lh2", None)],
                   "refuel": [("Refuelled %s" % LIFTER, None)],
                   "upload": [("Compiled ascent_v1", "gnc-0001")],
                   "bind": [("Bound gnc-0001 to %s" % LIFTER, None)],
                   "launch": [("Launched %s -> leo_return" % LIFTER, "tr-1")]}
        for sid in [s["id"] for s in plan["steps"]]:
            self.assertEqual(r.on_tick(self.beat()), "sent", sid)
            for summary, cid in replies[sid]:
                self.seq += 1
                self.feed(receipt(self.seq, summary=summary, created_id=cid))
            if sid == "launch":
                self.assertEqual(r.on_tick(self.beat()), "flying")
                self.seq += 1
                self.feed(flight(self.seq))
            self.assertEqual(r.on_tick(self.beat()), "done-step", sid)
        self.assertEqual(r.on_tick(self.beat()), "done")
        self.assertEqual(len(self.api.posted), 5)
        self.assertEqual(len(set(k for _, k in self.api.posted)), 5)
        self.assertEqual(self.api.posted[3][0][0]["program_id"], "gnc-0001")


if __name__ == "__main__":
    unittest.main()
