"""The twin against the one real flight we have.

tests/fixtures/hitl_ascent_az90_tick2655.json is the organizers' test-stand
trace of ascent_v1 on the live server (schema 18.3.0, no payload, azimuth 90,
wind 6.22 m/s). The twin was calibrated on its mass column (two numbers in
physics/vehicle.py). If a change to the twin or the controller moves the local
flight away from the real one, these fail.

The live server ends an ascent itself after 4 consecutive steps inside the
insertion box, so "cutoff" here is that rule, not the controller's own SECO.
"""
import json
import math
import os
import unittest

import helpers
import vehicle as V

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "hitl_ascent_az90_tick2655.json")


def real():
    with open(FIXTURE, encoding="utf-8") as f:
        return json.load(f)


def twin_flight(payload_t=0.0, azimuth=90.0, wind=6.22):
    """Fly the twin and apply the live auto-SECO rule. Returns (rows, cutoff)."""
    rows, state = [], {"run": 0, "cut": None}

    def watch(telem):
        rows.append(dict(telem))
        r, vr, vt = telem["r_m"], telem["v_radial_ms"], telem["v_tangential_ms"]
        mu, rb = telem["body_mu_m3_s2"], telem["body_radius_m"]
        energy = 0.5 * (vr * vr + vt * vt) - mu / r
        inside = False
        if energy < 0.0:
            ecc = math.sqrt(max(0.0, 1.0 + 2.0 * energy * (r * vt) ** 2 / mu ** 2))
            sma = -mu / (2.0 * energy)
            peri, apo = sma * (1.0 - ecc) - rb, sma * (1.0 + ecc) - rb
            inside = peri >= 145.0e3 and ecc < 0.22 and apo < 4.0 * 145.0e3
            if inside and state["run"] >= 3 and state["cut"] is None:
                state["cut"] = {"t_s": 0.5 * (len(rows) - 1), "peri_m": peri, "apo_m": apo,
                                "fuel_t": telem["stage_fuel_t"]}
        state["run"] = state["run"] + 1 if inside else 0
        return telem
    res = helpers.fly_traced(azimuth=azimuth, target_alt=400.0e3, seed=None, wind=wind,
                             payload_t=payload_t, telem_filter=watch)
    return rows, state["cut"], res


class MeasuredMasses(unittest.TestCase):
    def test_liftoff_mass_matches_the_stand(self):
        v = V.starter_lifter()
        gross = (sum(s.wet_t for s in v["stages"]) + v["fairing"]["mass_t"] + v["fixed_t"])
        self.assertAlmostEqual(gross, real()["telemetry"][0]["mass_t"], places=3)

    def test_the_two_numbers(self):
        self.assertAlmostEqual(V.FAIRING_MASS_T, 1.6154, places=4)
        self.assertAlmostEqual(V.UPPER_STACK_FIXED_T, 4.2120, places=4)
        self.assertEqual(V.starter_lifter()["fairing"]["mass_t"], V.FAIRING_MASS_T)


class TwinReproducesTheRealFlight(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.real = real()
        cls.rows, cls.cut, cls.res = twin_flight()

    def row_at(self, t_s):
        return self.rows[min(int(round(t_s / 0.5)), len(self.rows) - 1)]

    def test_mass_matches_at_every_sample_before_the_final_throttle_down(self):
        for r in self.real["telemetry"]:
            if r["t_s"] <= 465.0:
                self.assertAlmostEqual(self.row_at(r["t_s"])["mass_t"], r["mass_t"], delta=0.01,
                                       msg="t=%s" % r["t_s"])

    def test_trajectory_matches(self):
        for r in self.real["telemetry"]:
            if r["t_s"] > 465.0:
                continue
            w = self.row_at(r["t_s"])
            self.assertAlmostEqual(w["alt_m"], r["alt_m"], delta=150.0, msg="alt t=%s" % r["t_s"])
            self.assertAlmostEqual(w["v_tangential_ms"], r["v_tangential_ms"], delta=6.0,
                                   msg="vt t=%s" % r["t_s"])
            self.assertAlmostEqual(w["v_radial_ms"], r["v_radial_ms"], delta=6.0,
                                   msg="vr t=%s" % r["t_s"])

    def test_staging_and_fairing_events(self):
        sep = next(i for i, r in enumerate(self.rows) if r["stage_idx"] >= 1) * 0.5
        fairing = next(i for i, r in enumerate(self.rows) if not r["fairing_attached"]) * 0.5
        self.assertAlmostEqual(sep, 179.0, delta=1.0)        # "T+179.0s MECO & Stage 1 separation"
        self.assertAlmostEqual(fairing, 198.0, delta=1.0)    # "T+198.0s Fairing jettison"

    def test_cutoff_time_orbit_and_propellant(self):
        self.assertTrue(self.res["ok"])
        self.assertIsNotNone(self.cut)
        self.assertAlmostEqual(self.cut["t_s"], self.real["flight_time_s"], delta=1.0)
        self.assertAlmostEqual(self.cut["fuel_t"], self.real["propellant_remaining_t"], delta=0.3)
        self.assertAlmostEqual(self.cut["apo_m"], self.real["achieved_apoapsis_m"], delta=1500.0)
        # Periapsis moves ~20 km per second this close to circular; the stand's
        # report is one step later than the rule's fourth step.
        self.assertAlmostEqual(self.cut["peri_m"], self.real["achieved_periapsis_m"], delta=15.0e3)

    def test_loads(self):
        self.assertAlmostEqual(self.res["max_q_pa"], self.real["peak_q_pa"], delta=500.0)
        self.assertAlmostEqual(self.res["max_g"], self.real["peak_g_load"], delta=0.05)


class TwinPredictedTheLoadedFlight(unittest.TestCase):
    """Second real trace: 13 t at azimuth 133.63, wind 11.26 m/s. The twin was
    calibrated on the first trace only, so this one is an independent check."""

    @classmethod
    def setUpClass(cls):
        path = os.path.join(os.path.dirname(__file__), "fixtures",
                            "hitl_ascent_az133_13t_tick3027.json")
        with open(path, encoding="utf-8") as f:
            cls.real = json.load(f)
        cls.rows, cls.cut, cls.res = twin_flight(payload_t=13.0, azimuth=133.63,
                                                 wind=cls.real["wind_shear_ms"])

    def test_payload_adds_to_liftoff_mass_one_for_one(self):
        self.assertAlmostEqual(self.real["telemetry"][0]["mass_t"],
                               real()["telemetry"][0]["mass_t"] + 13.0, places=3)
        self.assertAlmostEqual(self.rows[0]["mass_t"], self.real["telemetry"][0]["mass_t"],
                               places=3)

    def test_trajectory_matches(self):
        for r in self.real["telemetry"]:
            if r["t_s"] > 500.0:
                continue
            w = self.rows[min(int(round(r["t_s"] / 0.5)), len(self.rows) - 1)]
            self.assertAlmostEqual(w["mass_t"], r["mass_t"], delta=0.01, msg="t=%s" % r["t_s"])
            self.assertAlmostEqual(w["alt_m"], r["alt_m"], delta=300.0, msg="alt t=%s" % r["t_s"])
            self.assertAlmostEqual(w["v_tangential_ms"], r["v_tangential_ms"], delta=8.0,
                                   msg="vt t=%s" % r["t_s"])

    def test_cutoff_time_and_propellant(self):
        self.assertEqual(self.real["outcome"], "success")
        self.assertAlmostEqual(self.cut["t_s"], self.real["flight_time_s"], delta=1.0)
        self.assertAlmostEqual(self.cut["fuel_t"], self.real["propellant_remaining_t"], delta=0.3)
        self.assertAlmostEqual(self.res["max_q_pa"], self.real["peak_q_pa"], delta=600.0)
        self.assertAlmostEqual(self.res["max_g"], self.real["peak_g_load"], delta=0.05)


class PowerSatelliteLaunch(unittest.TestCase):
    """The first real launch: a 13 t packed kit to leo_return at 133.63 deg."""

    def test_13_t_to_leo_return_with_margin(self):
        for seed in (None, 1, 2, 3, 4, 5):
            for wind in (0.0, 6.22, 26.0):
                r = helpers.fly_traced(azimuth=133.63, target_alt=400.0e3, seed=seed, wind=wind,
                                       payload_t=13.0)
                label = "seed=%s wind=%s" % (seed, wind)
                self.assertTrue(r["ok"], label)
                self.assertGreaterEqual(r["peri_m"], 195.0e3, label)
                self.assertLess(r["apo_m"], 300.0e3, label)
                self.assertGreater(r["prop_left_t"], 13.0, label)
                self.assertLess(r["max_q_pa"], 0.75 * 54000.0, label)
                self.assertLess(r["max_g"], 8.0, label)

    def test_two_kits_and_spares_16_6_t_to_leo_return(self):
        # What plans/power_sat_launch.json carries. Heavier than either stand
        # run, so the margins here are the twin's word alone.
        for seed in (None, 1, 2, 3, 4, 5):
            for wind in (0.0, 6.22, 26.0, 40.0):
                r = helpers.fly_traced(azimuth=133.63, target_alt=400.0e3, seed=seed, wind=wind,
                                       payload_t=16.6)
                label = "seed=%s wind=%s" % (seed, wind)
                self.assertTrue(r["ok"], label)
                self.assertGreaterEqual(r["peri_m"], 195.0e3, label)
                self.assertLess(r["apo_m"], 300.0e3, label)
                self.assertGreater(r["prop_left_t"], 10.0, label)
                self.assertLess(r["max_q_pa"], 0.75 * 54000.0, label)
                self.assertLess(r["max_g"], 8.0, label)

    def test_upper_stage_cannot_take_a_power_satellite_on_to_geo(self):
        # ~4.2 km/s is the cheapest LEO -> geo_ring window nav/windows.py finds.
        # Recorded so nobody plans Phase 2 on the starter upper stage.
        s2 = V.starter_lifter()["stages"][1]
        ve = s2.isp_vac * 9.80665
        for cargo, most in ((0.0, 5100.0), (4.0, 4000.0), (8.0, 3100.0)):
            rows, cut, res = twin_flight(payload_t=cargo)
            m_dry = s2.dry_t + V.UPPER_STACK_FIXED_T + cargo
            dv = ve * math.log((m_dry + cut["fuel_t"]) / m_dry)
            self.assertLess(dv, most, "cargo %s t" % cargo)
        self.assertGreater(dv, 2900.0)


if __name__ == "__main__":
    unittest.main()
