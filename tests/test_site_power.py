"""The power satellite's onboard site program, flight_sw/site_power_v1.py.

No twin exists for site physics (the spec publishes the I/O contract and the
bus temperature limits, not the hazard rules), so these test the decisions and
the contract, not an outcome: what it commands in each situation, that every
command is a documented key in its documented range, and that no telemetry
value, missing or null, can make it raise. A VM error on board latches the last
commands at full power draw.
"""
import math
import os
import re
import sys
import unittest

import helpers  # noqa: F401  (puts tools/ and flight_sw/ on the path)

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import lint_vm  # noqa: E402

PATH = os.path.join(ROOT, "flight_sw", "site_power_v1.py")
SPEC = os.path.join(ROOT, "docs", "live_skill_v18.3.md")


def clamp(x, lo, hi):
    return lo if x < lo else (hi if x > hi else x)


def load():
    ns = {"clamp": clamp, "min": min, "max": max, "abs": abs, "sqrt": math.sqrt}
    with open(PATH, encoding="utf-8") as f:
        exec(compile(f.read(), PATH, "exec"), ns)
    return ns["step_site"]


def spec_contract():
    """Telemetry keys and actuator keys of step_site, parsed from the live spec."""
    with open(SPEC, encoding="utf-8") as f:
        text = f.read()
    sec = text[text.index("### 6.3 Edge Site Autonomy"):]
    telem_part, act_part = sec.split("**Return Actuator Keys", 1)
    telem = set(re.findall(r"`([a-z_0-9]+)`", telem_part)) - {"telem", "dict", "step_site"}
    acts = set(re.findall(r'"([a-z_]+)"\??:', act_part.split("\n\n")[0]))
    return telem, acts


NOMINAL = {"tick": 3000, "node_id": "leo_return", "in_transit": False, "solar_flux": 0.94,
           "bus_temp_k": 290.0, "battery_pct": 0.9, "health": 1.0, "collision_risk_pct": 0.4,
           "in_conjunction": False, "flare_active": False, "cme_eta_ticks": None,
           "edac_seu_count": 0, "sel_latched": False, "loop_a_kpa": 200.0, "loop_b_kpa": 200.0,
           "repair_parts_needed_t": 0.0, "has_active_fault": False}


def run(**over):
    t = dict(NOMINAL)
    t.update(over)
    return load()(t, {})


class Contract(unittest.TestCase):
    def test_passes_the_vm_linter(self):
        errs, size = lint_vm.lint(PATH, "step_site")
        self.assertEqual(errs, [])
        self.assertLess(size, 24576)

    def test_no_module_level_statements_except_the_function(self):
        import ast
        with open(PATH, encoding="utf-8") as f:
            tree = ast.parse(f.read())
        self.assertEqual([type(n).__name__ for n in tree.body], ["FunctionDef"])

    def test_never_indexes_telemetry_directly(self):
        with open(PATH, encoding="utf-8") as f:
            self.assertNotIn("telem[", f.read())

    def test_reads_only_keys_the_live_spec_lists(self):
        telem_keys, _ = spec_contract()
        with open(PATH, encoding="utf-8") as f:
            used = set(re.findall(r'telem\.get\("([a-z_0-9]+)"', f.read()))
        self.assertTrue(used)
        self.assertEqual(used - telem_keys, set())

    def test_returns_only_documented_actuators_in_range(self):
        _, acts = spec_contract()
        cases = [{}, dict(NOMINAL), {"bus_temp_k": 400.0}, {"bus_temp_k": 200.0},
                 {"collision_risk_pct": 99.0, "flare_active": True, "sel_latched": True,
                  "health": 0.2, "battery_pct": 0.01, "loop_a_kpa": 1.0}]
        for telem in cases:
            cmd = load()(dict(telem), {"pa_max": 200.0})
            self.assertEqual(set(cmd) - acts, set(), telem)
            self.assertTrue(0.0 <= cmd["duty_cycle"] <= 1.5)
            self.assertIn(cmd["coolant_loop"], (0, 1, 2, 3))
            self.assertTrue(0.0 <= cmd.get("heater_kw", 0.0) <= 150.0)

    def test_empty_or_null_telemetry_never_raises(self):
        step = load()
        self.assertEqual(step({}, {})["duty_cycle"], 1.0)
        telem_keys, _ = spec_contract()
        nulls = {k: None for k in telem_keys}
        cmd = step(nulls, {})
        self.assertTrue(cmd["enabled"])
        self.assertEqual(cmd["duty_cycle"], 1.0)
        for key in NOMINAL:                       # each key missing, each key null
            for variant in ("missing", "null"):
                t = dict(NOMINAL)
                if variant == "missing":
                    del t[key]
                else:
                    t[key] = None
                step(t, {})

    def test_memory_stays_small_over_a_long_run(self):
        step, mem = load(), {}
        for i in range(500):
            step(dict(NOMINAL, tick=i, edac_seu_count=i // 7, loop_a_kpa=200.0 - 0.1 * i), mem)
        self.assertLessEqual(len(mem), 3)
        self.assertLess(len(repr(mem)), 200)      # the VM allows 16,384 bytes


class Decisions(unittest.TestCase):
    def test_nominal_beams_at_full_duty_and_does_nothing_else(self):
        self.assertEqual(run(), {"enabled": True, "duty_cycle": 1.0, "coolant_loop": 1,
                                 "heater_kw": 0.0})

    def test_evades_debris(self):
        self.assertNotIn("evade_conjunction", run(collision_risk_pct=1.2))
        self.assertTrue(run(collision_risk_pct=1.3)["evade_conjunction"])
        self.assertTrue(run(in_conjunction=True)["evade_conjunction"])
        self.assertEqual(run(collision_risk_pct=37.0)["duty_cycle"], 1.0)   # keeps earning

    def test_solar_storm_drops_the_load_and_resumes(self):
        for over in ({"flare_active": True}, {"cme_eta_ticks": 0}, {"cme_eta_ticks": 1}):
            cmd = run(**over)
            self.assertEqual(cmd["duty_cycle"], 0.0, over)
            self.assertTrue(cmd["edac_scrub"], over)
            self.assertTrue(cmd["enabled"], over)
        for over in ({"cme_eta_ticks": 2}, {"cme_eta_ticks": -1}, {"cme_eta_ticks": None}):
            self.assertEqual(run(**over)["duty_cycle"], 1.0, over)

    def test_radiation_upsets(self):
        step, mem = load(), {}
        self.assertNotIn("edac_scrub", step(dict(NOMINAL, edac_seu_count=0), mem))
        self.assertTrue(step(dict(NOMINAL, edac_seu_count=2), mem)["edac_scrub"])
        self.assertNotIn("edac_scrub", step(dict(NOMINAL, edac_seu_count=2), mem))
        self.assertTrue(run(sel_latched=True)["avionics_power_cycle"])
        self.assertNotIn("avionics_power_cycle", run())

    def test_thermal_ladder(self):
        self.assertEqual(run(bus_temp_k=334.0)["coolant_loop"], 1)
        self.assertEqual(run(bus_temp_k=336.0)["coolant_loop"], 3)
        self.assertEqual(run(bus_temp_k=345.0)["duty_cycle"], 1.0)
        self.assertAlmostEqual(run(bus_temp_k=365.0)["duty_cycle"], 0.5)
        self.assertEqual(run(bus_temp_k=385.0)["duty_cycle"], 0.0)
        self.assertEqual(run(bus_temp_k=420.0)["duty_cycle"], 0.0)       # below the 395 K damage line
        self.assertEqual(run(bus_temp_k=246.0)["heater_kw"], 0.0)
        self.assertAlmostEqual(run(bus_temp_k=240.0)["heater_kw"], 10.0)
        self.assertEqual(run(bus_temp_k=100.0)["heater_kw"], 40.0)

    def test_leaking_coolant_loop_is_abandoned(self):
        step, mem = load(), {}
        self.assertEqual(step(dict(NOMINAL), mem)["coolant_loop"], 1)
        self.assertEqual(step(dict(NOMINAL, loop_a_kpa=90.0), mem)["coolant_loop"], 2)
        # Hot with one loop gone: stay on the good one, do not reopen the leak.
        self.assertEqual(step(dict(NOMINAL, loop_a_kpa=90.0, bus_temp_k=350.0), mem)["coolant_loop"], 2)
        self.assertEqual(step(dict(NOMINAL, loop_a_kpa=90.0, loop_b_kpa=90.0), mem)["coolant_loop"], 1)

    def test_repairs(self):
        self.assertNotIn("auto_repair", run(health=0.92))
        self.assertTrue(run(health=0.91)["auto_repair"])
        self.assertTrue(run(health=85.0)["auto_repair"])                 # percent form
        self.assertNotIn("auto_repair", run(health=95.0))
        self.assertTrue(run(has_active_fault=True)["auto_repair"])
        self.assertTrue(run(repair_parts_needed_t=0.3)["auto_repair"])

    def test_low_battery_halves_the_load(self):
        self.assertEqual(run(battery_pct=0.09)["duty_cycle"], 0.5)
        self.assertEqual(run(battery_pct=9.0)["duty_cycle"], 0.5)        # percent form
        self.assertEqual(run(battery_pct=0.5)["duty_cycle"], 1.0)
        self.assertEqual(run(battery_pct=0.05, flare_active=True)["duty_cycle"], 0.0)


if __name__ == "__main__":
    unittest.main()
