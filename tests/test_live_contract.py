"""The controller against what the LIVE flight computer provides.

docs/api/live_flight_computer.json is the flight_computer_docs section of the
live server's GET /v1/schema (version 18.3.0). The ICD text in docs/ is 18.4.0
and is not the same: the first paid HITL run died at T+0 with
KeyError: 'body_mu_m3_s2', a key the ICD lists and the live server lacks.
These tests fly the controller on the live key set only.

Refresh the fixture (a free GET) before any HITL run or upload:
    GET /v1/schema  ->  flight_computer_docs
"""
import ast
import json
import os
import unittest

import helpers
from helpers import CONTROLLER_PATH, LEO_FREEFLYER, LEO_RETURN, ROOT, SSO_POLAR, fly_traced

with open(os.path.join(ROOT, "docs", "api", "live_flight_computer.json"), encoding="utf-8") as _fh:
    LIVE = json.load(_fh)
LIVE_KEYS = set(LIVE["telem_keys"])

with open(CONTROLLER_PATH, encoding="utf-8") as _fh:
    _TREE = ast.parse(_fh.read())
_STEP = [n for n in _TREE.body if isinstance(n, ast.FunctionDef) and n.name == "step"][0]


def required_keys():
    """Keys read as telem["..."]: a missing one is a script_error."""
    keys = set()
    for n in ast.walk(_STEP):
        if isinstance(n, ast.Subscript) and isinstance(n.value, ast.Name) and n.value.id == "telem":
            sl = n.slice
            if isinstance(sl, ast.Index):
                sl = sl.value
            keys.add(sl.value)
    return keys


def only_live(telem):
    return {k: v for k, v in telem.items() if k in LIVE_KEYS}


def without(*names):
    def filt(telem):
        seen = only_live(telem)
        for name in names:
            seen.pop(name, None)
        return seen
    return filt


class LiveKeySet(unittest.TestCase):
    def test_fixture_is_the_live_schema(self):
        self.assertEqual(LIVE["schema_version"], "18.3.0")
        self.assertEqual(len(LIVE_KEYS), 65)
        self.assertNotIn("sr-", json.dumps(LIVE))

    def test_the_key_that_failed_the_first_hitl_run_is_absent_live(self):
        self.assertNotIn("body_mu_m3_s2", LIVE_KEYS)
        self.assertIn("local_g_ms2", LIVE_KEYS)

    def test_every_required_key_exists_on_the_live_server(self):
        missing = required_keys() - LIVE_KEYS
        self.assertEqual(missing, set(), "telem[...] on a key the live VM does not send")

    def test_controller_does_not_require_the_missing_key(self):
        self.assertNotIn("body_mu_m3_s2", required_keys())

    def test_commands_returned_are_live_ascent_commands(self):
        live_cmds = set(LIVE["ascent_command_keys"]) - {"success_criteria"}
        res = fly_traced(azimuth=90.0, target_alt=400.0e3, seed=1, telem_filter=only_live)
        sent = set()
        for cmd in res["cmds"]:
            sent |= set(cmd)
        self.assertTrue(sent)
        self.assertEqual(sent - live_cmds, set())

    def test_twin_provides_every_required_key(self):
        seen = {}

        def grab(telem):
            seen.update(telem)
            return telem
        fly_traced(azimuth=90.0, target_alt=400.0e3, seed=1, max_steps=3, telem_filter=grab)
        self.assertEqual(required_keys() - set(seen), set())
        self.assertIn("local_g_ms2", seen)

    def test_mu_from_local_gravity_matches_the_body_constant(self):
        rows = []

        def grab(telem):
            rows.append((telem["local_g_ms2"] * telem["r_m"] ** 2, telem["body_mu_m3_s2"]))
            return telem
        fly_traced(azimuth=90.0, target_alt=400.0e3, seed=1, max_steps=400, telem_filter=grab)
        self.assertGreater(len(rows), 100)
        for derived, mu in rows:
            self.assertAlmostEqual(derived / mu, 1.0, places=12)


class FlightsOnLiveKeys(unittest.TestCase):
    PLANS = (("leo_return", LEO_RETURN), ("leo_freeflyer", LEO_FREEFLYER), ("sso_polar", SSO_POLAR),
             ("due east", {"target_alt": 400.0e3, "azimuth": 90.0}))

    def fly_all(self, filt, seeds=(1, 2, 3), winds=(0.0, 6.22, 26.0)):
        out = []
        for name, plan in self.PLANS:
            for seed in seeds:
                for wind in winds:
                    res = fly_traced(azimuth=plan["azimuth"], target_alt=plan["target_alt"],
                                     seed=seed, wind=wind, telem_filter=filt)
                    self.assertTrue(res["ok"], "%s seed %d wind %.1f did not reach orbit" % (name, seed, wind))
                    self.assertTrue(helpers.spec_orbit_ok(res["apo_m"], res["peri_m"], res["ecc"],
                                                          plan["target_alt"], 0.0))
                    out.append(res)
        return out

    def test_reaches_orbit_on_the_live_key_set(self):
        runs = self.fly_all(only_live)
        self.assertGreaterEqual(min(r["peri_m"] for r in runs), 195.0e3)
        self.assertLessEqual(max(r["apo_m"] for r in runs), 240.0e3)

    def test_same_orbit_as_with_the_full_key_set(self):
        for name, plan in self.PLANS:
            a = fly_traced(azimuth=plan["azimuth"], target_alt=plan["target_alt"], seed=7, telem_filter=only_live)
            b = fly_traced(azimuth=plan["azimuth"], target_alt=plan["target_alt"], seed=7)
            self.assertAlmostEqual(a["peri_m"], b["peri_m"], delta=1.0, msg=name)
            self.assertAlmostEqual(a["apo_m"], b["apo_m"], delta=1.0, msg=name)

    def test_reaches_orbit_if_local_gravity_is_missing_too(self):
        self.fly_all(without("local_g_ms2"), seeds=(1,), winds=(6.22,))

    def test_reaches_orbit_if_thrust_and_mass_are_missing_too(self):
        self.fly_all(without("max_thrust_kn", "mass_t"), seeds=(1,), winds=(6.22,))

    REQUIRED = ("r_m", "v_radial_ms", "v_tangential_ms", "stage_fuel_t", "stage_idx")
    TOLERATED = ("body_radius_m", "alt_m", "dyn_pressure_pa", "max_q_limit_pa",
                 "v_rel_tangential_ms", "v_air_ms", "g_load", "fairing_attached",
                 "target_alt_m", "max_thrust_kn", "mass_t", "local_g_ms2")

    def test_only_five_keys_are_required(self):
        self.assertEqual(required_keys(), set(self.REQUIRED))

    def test_reaches_orbit_with_any_one_tolerated_key_missing(self):
        for key in self.TOLERATED:
            for name, plan in self.PLANS:
                res = fly_traced(azimuth=plan["azimuth"], target_alt=plan["target_alt"], seed=2,
                                 telem_filter=without(key))
                self.assertTrue(res["ok"], "%s without %s" % (name, key))
                self.assertLess(res["max_q_pa"], 52000.0, key)
                self.assertLess(res["max_g"], 13.0, key)

    def test_reaches_orbit_on_the_five_required_keys_alone(self):
        def bare(telem):
            return {k: telem[k] for k in self.REQUIRED}
        self.fly_all(bare, seeds=(1, 2), winds=(0.0, 26.0))

    def test_none_values_are_treated_as_missing(self):
        def nulled(telem):
            seen = only_live(telem)
            for key in self.TOLERATED:
                seen[key] = None
            return seen
        self.fly_all(nulled, seeds=(1,), winds=(6.22,))

    def test_live_auto_seco_rule_would_also_report_success(self):
        # v18.3: the server ends the ascent after 4 consecutive steps inside the
        # insertion box even while thrusting. Check the box is entered and that
        # apoapsis is then far below the tightest possible bound (4 x 145 km).
        import math
        for name, plan in self.PLANS:
            state = {"run": 0, "hit": None}

            def watch(telem, state=state):
                r, vr, vt = telem["r_m"], telem["v_radial_ms"], telem["v_tangential_ms"]
                mu, rb = telem["body_mu_m3_s2"], telem["body_radius_m"]
                energy = 0.5 * (vr * vr + vt * vt) - mu / r
                inside = False
                if energy < 0.0:
                    ecc = math.sqrt(max(0.0, 1.0 + 2.0 * energy * (r * vt) ** 2 / mu ** 2))
                    sma = -mu / (2.0 * energy)
                    apo, peri = sma * (1.0 + ecc) - rb, sma * (1.0 - ecc) - rb
                    inside = peri >= 145.0e3 and ecc < 0.22 and apo < 4.0 * 145.0e3
                    if inside and state["run"] >= 3 and state["hit"] is None:
                        state["hit"] = (peri, apo)
                state["run"] = state["run"] + 1 if inside else 0
                return only_live(telem)
            res = fly_traced(azimuth=plan["azimuth"], target_alt=plan["target_alt"], seed=3, telem_filter=watch)
            self.assertTrue(res["ok"], name)
            self.assertIsNotNone(state["hit"], name)
            self.assertGreaterEqual(state["hit"][0], 145.0e3)
            self.assertLess(state["hit"][1], 300.0e3)

    def test_zero_or_none_mu_is_treated_as_missing(self):
        for bad in (0.0, None, -1.0):
            def filt(telem, bad=bad):
                seen = only_live(telem)
                seen["body_mu_m3_s2"] = bad
                return seen
            res = fly_traced(azimuth=90.0, target_alt=400.0e3, seed=1, telem_filter=filt)
            self.assertTrue(res["ok"], "mu=%r" % (bad,))


if __name__ == "__main__":
    unittest.main()
