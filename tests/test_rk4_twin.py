"""physics/rk4.py: integrator accuracy, mass bookkeeping, RUD limits and the
insertion criterion (PHYSICS_SPEC 4.1 and 4.3)."""
import math
import unittest

import helpers
import rk4
import vehicle as V
from rk4 import AscentSim, apsides

MU, R = helpers.EARTH["mu"], helpers.EARTH["R_m"]
COAST = {"throttle": 0.0, "pitch_deg": 0.0}


def new_sim(**kw):
    return AscentSim(V.starter_lifter(kw.pop("payload_t", 0.0)), helpers.BAJA, **kw)


def put_in_orbit(sim, peri_alt, apo_alt, at="peri"):
    rp, ra = R + peri_alt, R + apo_alt
    a = 0.5 * (rp + ra)
    r = rp if at == "peri" else ra
    sim.r, sim.vr = r, 0.0
    sim.vt = math.sqrt(MU * (2.0 / r - 1.0 / a))
    sim.stage_idx = 1
    sim.fairing_attached = False


class Apsides(unittest.TestCase):
    def test_circular(self):
        r = R + 400.0e3
        apo, peri, ecc = apsides(r, 0.0, math.sqrt(MU / r), MU, R)
        self.assertAlmostEqual(apo, 400.0e3, delta=1e-3)
        self.assertAlmostEqual(peri, 400.0e3, delta=1e-3)
        self.assertLess(ecc, 1e-9)

    def test_ellipse_from_a_point_off_the_apsides(self):
        rp, ra = R + 200.0e3, R + 1000.0e3
        a, e = 0.5 * (rp + ra), (ra - rp) / (ra + rp)
        nu = math.radians(70.0)
        p = a * (1.0 - e * e)
        r = p / (1.0 + e * math.cos(nu))
        h = math.sqrt(MU * p)
        vt, vr = h / r, MU / h * e * math.sin(nu)
        apo, peri, ecc = apsides(r, vr, vt, MU, R)
        self.assertAlmostEqual(apo, 1000.0e3, delta=1e-2)
        self.assertAlmostEqual(peri, 200.0e3, delta=1e-2)
        self.assertAlmostEqual(ecc, e, places=10)

    def test_escape_trajectory(self):
        r = R + 300.0e3
        apo, peri, ecc = apsides(r, 0.0, 1.5 * math.sqrt(MU / r), MU, R)
        self.assertEqual(apo, float("inf"))
        self.assertAlmostEqual(peri, 300.0e3, delta=1e-2)
        self.assertGreater(ecc, 1.0)

    def test_sign_of_tangential_speed_does_not_matter(self):
        r = R + 250.0e3
        self.assertEqual(apsides(r, 120.0, 7600.0, MU, R), apsides(r, 120.0, -7600.0, MU, R))


class VacuumPropagation(unittest.TestCase):
    def test_circular_orbit_stays_circular(self):
        sim = new_sim()
        put_in_orbit(sim, 400.0e3, 400.0e3)
        r0 = sim.r
        for _ in range(4000):                      # 2000 s, a third of an orbit
            sim.advance(COAST)
        self.assertIsNone(sim.dead)
        self.assertAlmostEqual(sim.r, r0, delta=0.5)
        self.assertLess(apsides(sim.r, sim.vr, sim.vt, MU, R)[2], 1e-7)

    def test_half_an_orbit_carries_periapsis_to_apoapsis(self):
        sim = new_sim()
        put_in_orbit(sim, 200.0e3, 500.0e3)
        a = R + 350.0e3
        half_period = math.pi * math.sqrt(a ** 3 / MU)
        e0 = 0.5 * sim.vt ** 2 - MU / sim.r
        h0 = sim.r * sim.vt
        for _ in range(int(round(half_period / rk4.DT))):
            sim.advance(COAST)
        self.assertAlmostEqual(sim.r - R, 500.0e3, delta=5.0)
        self.assertAlmostEqual(sim.vr, 0.0, delta=0.5)
        self.assertAlmostEqual(0.5 * (sim.vr ** 2 + sim.vt ** 2) - MU / sim.r, e0, delta=1e-3)
        self.assertAlmostEqual(sim.r * sim.vt / h0, 1.0, places=10)

    def test_downrange_is_measured_against_the_rotating_ground(self):
        sim = new_sim(launch_azimuth_deg=133.63)
        put_in_orbit(sim, 400.0e3, 400.0e3)
        omega = sim.vt / sim.r - sim.v_rot / R
        for _ in range(200):
            sim.advance(COAST)
        self.assertAlmostEqual(sim.theta, omega * 100.0, delta=1e-7)
        self.assertAlmostEqual(sim.telem()["downrange_m"], sim.theta * R, places=6)


class PadState(unittest.TestCase):
    def test_initial_telemetry(self):
        sim = new_sim(launch_azimuth_deg=133.63)
        t = sim.telem()
        self.assertEqual(t["alt_m"], 0.0)
        self.assertEqual(t["r_m"], R)
        self.assertEqual(t["v_radial_ms"], 0.0)
        self.assertEqual(t["v_rel_tangential_ms"], 0.0)
        self.assertEqual(t["v_air_ms"], 0.0)
        self.assertEqual(t["dyn_pressure_pa"], 0.0)
        self.assertEqual(t["g_load"], 0.0)
        self.assertEqual(t["stage_idx"], 0)
        self.assertEqual(t["stage_fuel_t"], 410.0)
        self.assertTrue(t["fairing_attached"])
        self.assertEqual(t["max_q_limit_pa"], 54000.0)
        self.assertEqual(t["target_alt_m"], 400000.0)

    def test_gross_liftoff_mass(self):
        sim = new_sim(payload_t=3.0)
        s1, s2 = sim.vh["stages"]
        self.assertAlmostEqual(sim.mass_t(), 3.0 + V.FAIRING_MASS_T + V.UPPER_STACK_FIXED_T
                               + s1.wet_t + s2.wet_t, places=9)

    def test_full_throttle_lifts_off(self):
        sim = new_sim()
        for _ in range(10):
            sim.advance({"throttle": 1.0, "pitch_deg": 90.0})
        self.assertGreater(sim.r, R)
        self.assertGreater(sim.vr, 0.0)
        self.assertIsNone(sim.dead)


class MassAndThrottle(unittest.TestCase):
    def _burn(self, cmd):
        sim = new_sim()
        e = sim.advance(cmd)
        return 410.0 - sim.prop_t[0], e

    def test_propellant_burned_matches_thrust_over_isp(self):
        burned, e = self._burn({"throttle": 1.0, "pitch_deg": 90.0})
        self.assertAlmostEqual(e["F"], e["f_max"], places=6)
        self.assertAlmostEqual(burned, e["F"] / (e["isp_eff"] * helpers.G0) * rk4.DT / 1000.0,
                               places=12)
        self.assertGreater(burned, 1.0)            # about 1.3 t per half second

    def test_throttle_floor_and_cutoff(self):
        floor, _ = self._burn({"throttle": 0.32, "pitch_deg": 90.0})
        low, _ = self._burn({"throttle": 0.05, "pitch_deg": 90.0})
        full, _ = self._burn({"throttle": 1.0, "pitch_deg": 90.0})
        over, _ = self._burn({"throttle": 3.0, "pitch_deg": 90.0})
        off, e = self._burn({"throttle": 0.0, "pitch_deg": 90.0})
        self.assertEqual(low, floor)               # below 0.32 is held at 0.32
        self.assertAlmostEqual(floor / full, 0.32, places=9)
        self.assertEqual(over, full)
        self.assertEqual(off, 0.0)
        self.assertEqual(e["F"], 0.0)

    def test_missing_throttle_means_engines_off(self):
        burned, _ = self._burn({"pitch_deg": 90.0})
        self.assertEqual(burned, 0.0)

    def test_active_engines_scale_thrust(self):
        full, _ = self._burn({"throttle": 1.0, "pitch_deg": 90.0})
        three, _ = self._burn({"throttle": 1.0, "pitch_deg": 90.0, "active_engines": 3})
        many, _ = self._burn({"throttle": 1.0, "pitch_deg": 90.0, "active_engines": 99})
        self.assertAlmostEqual(three / full, 3.0 / 9.0, places=9)
        self.assertEqual(many, full)

    def test_empty_stage_makes_no_thrust(self):
        sim = new_sim()
        sim.prop_t[0] = 0.0
        e = sim.advance({"throttle": 1.0, "pitch_deg": 90.0})
        self.assertEqual(e["F"], 0.0)
        self.assertEqual(sim.prop_t[0], 0.0)

    def test_stage_separation_drops_stage_one(self):
        sim = new_sim()
        s1, s2 = sim.vh["stages"]
        before = sim.mass_t()
        sim.advance({"throttle": 0.0, "stage_sep": True})
        self.assertEqual(sim.stage_idx, 1)
        self.assertAlmostEqual(before - sim.mass_t(), s1.wet_t, places=9)
        self.assertEqual(sim.telem()["stage_fuel_t"], 110.0)
        self.assertEqual(sim.telem()["engine_count"], 2)
        sim.advance({"throttle": 0.0, "stage_sep": True})     # nothing left to drop
        self.assertEqual(sim.stage_idx, 1)

    def test_fairing_jettison_drops_its_mass_once(self):
        sim = new_sim()
        put_in_orbit(sim, 400.0e3, 400.0e3)
        sim.fairing_attached = True
        before = sim.mass_t()
        sim.advance({"throttle": 0.0, "fairing_jettison": True})
        self.assertFalse(sim.fairing_attached)
        self.assertAlmostEqual(before - sim.mass_t(), V.FAIRING_MASS_T, places=9)
        after = sim.mass_t()
        sim.advance({"throttle": 0.0, "fairing_jettison": True})
        self.assertEqual(sim.mass_t(), after)

    def test_pitch_is_clamped_to_ascent_range(self):
        a, b = new_sim(), new_sim()
        ea = a.advance({"throttle": 1.0, "pitch_deg": 250.0})
        eb = b.advance({"throttle": 1.0, "pitch_deg": 90.0})
        self.assertEqual(ea["F_r"], eb["F_r"])


class RudLimits(unittest.TestCase):
    def _low_fast(self, alt, v_air, fairing=True):
        sim = new_sim()
        sim.r = R + alt
        sim.vr = 0.0
        sim.vt = sim.v_rot * (sim.r / R) + v_air
        sim.fairing_attached = fairing
        return sim

    def test_max_q(self):
        sim = self._low_fast(10.0e3, 1500.0)
        sim.advance({"throttle": 0.0, "pitch_deg": 0.0})
        self.assertIn("RUD max_q", sim.dead)

    def test_max_q_limit_is_the_fairing_figure_not_the_default(self):
        # q between the 52,000 Pa default and this fairing's 54,000 Pa must survive
        sim = self._low_fast(10.0e3, 0.0)
        rho = helpers.EARTH["rho0"] * math.exp(-10045.0 / (1.04 * 8400.0))
        sim.vt += math.sqrt(2.0 * 53000.0 / rho)
        e = sim.advance({"throttle": 0.0, "pitch_deg": 0.0})
        self.assertAlmostEqual(e["q"], 53000.0, delta=1.0)
        self.assertIsNone(sim.dead)

    def test_angle_of_attack_load(self):
        sim = self._low_fast(10.0e3, 400.0)           # q about 31 kPa, under max Q
        sim.advance({"throttle": 0.0, "pitch_deg": 90.0})   # broadside to the airflow
        self.assertIn("RUD aoa", sim.dead)

    def test_angle_of_attack_ignored_below_5_kpa(self):
        sim = self._low_fast(40.0e3, 400.0)
        e = sim.advance({"throttle": 0.0, "pitch_deg": 90.0})
        self.assertLess(e["q"], 5000.0)
        self.assertIsNone(sim.dead)

    def test_unfaired_limit_in_atmosphere(self):
        sim = self._low_fast(30.0e3, 1300.0, fairing=False)
        self.assertEqual(sim.max_q_limit(), 14000.0)
        e = sim.advance({"throttle": 0.0, "pitch_deg": 0.0})
        self.assertTrue(14000.0 < e["q"] < 54000.0)
        self.assertIn("RUD max_q", sim.dead)

    def test_unfaired_limit_returns_to_normal_above_the_atmosphere(self):
        sim = new_sim()
        put_in_orbit(sim, 200.0e3, 200.0e3)
        self.assertEqual(sim.max_q_limit(), 54000.0)
        sim.r = R + 109.0e3
        self.assertEqual(sim.max_q_limit(), 14000.0)

    def test_unfaired_heating(self):
        sim = self._low_fast(60.0e3, 5000.0, fairing=False)
        e = sim.advance({"throttle": 0.0, "pitch_deg": 0.0})
        self.assertLess(e["q"], 14000.0)
        self.assertIn("RUD unfaired heating", sim.dead)

    def test_faired_vehicle_has_no_heating_limit(self):
        sim = self._low_fast(60.0e3, 5000.0, fairing=True)
        sim.advance({"throttle": 0.0, "pitch_deg": 0.0})
        self.assertIsNone(sim.dead)

    def test_axial_load(self):
        hot = {"name": "overpowered",
               "stages": [V.Stage("X", "methalox", 1.0, 9, 890.0, 16.0, False)],
               "fairing": {"diameter_m": 4.8, "length_m": 12.5, "mass_t": 0.0,
                           "max_q_pa": 54000.0},
               "payload_t": 0.0}
        sim = AscentSim(hot, helpers.BAJA)
        sim.r, sim.vr, sim.vt = R + 200.0e3, 0.0, math.sqrt(MU / (R + 200.0e3))
        sim.advance({"throttle": 1.0, "pitch_deg": 0.0})
        self.assertIn("RUD axial", sim.dead)

    def test_nominal_stack_stays_far_under_13_g(self):
        sim = new_sim()
        put_in_orbit(sim, 200.0e3, 200.0e3)
        sim.prop_t[1] = 0.5                           # nearly empty upper stage
        sim.advance({"throttle": 1.0, "pitch_deg": 0.0})
        self.assertIsNone(sim.dead)
        self.assertLess(sim.max_g_seen, 13.0)

    def test_impact(self):
        sim = new_sim()
        sim.r = R - 5.0
        sim.advance({"throttle": 0.0, "pitch_deg": 90.0})
        self.assertEqual(sim.dead, "impact")


class InsertionCriterion(unittest.TestCase):
    def _ok(self, peri, apo, throttle=0.0, target=400.0e3):
        sim = new_sim(target_alt_m=target)
        put_in_orbit(sim, peri, apo)
        return sim.orbit_ok(throttle)[0]

    def test_good_orbit(self):
        self.assertTrue(self._ok(205.0e3, 465.0e3))

    def test_periapsis_floor_is_145_km(self):
        self.assertTrue(self._ok(145.5e3, 465.0e3))
        self.assertFalse(self._ok(144.5e3, 465.0e3))

    def test_apoapsis_ceiling_is_four_times_target(self):
        self.assertTrue(self._ok(205.0e3, 1599.0e3))
        self.assertFalse(self._ok(205.0e3, 1601.0e3))
        self.assertTrue(self._ok(205.0e3, 2200.0e3, target=560.0e3))

    def test_low_targets_are_raised_to_145_km(self):
        self.assertTrue(self._ok(150.0e3, 570.0e3, target=50.0e3))
        self.assertFalse(self._ok(150.0e3, 590.0e3, target=50.0e3))

    def test_eccentricity_ceiling(self):
        # e = 0.22 with a 200 km periapsis needs an apoapsis near 3,907 km
        rp = R + 200.0e3
        ra_ok = rp * (1.0 + 0.215) / (1.0 - 0.215)
        ra_bad = rp * (1.0 + 0.225) / (1.0 - 0.225)
        self.assertTrue(self._ok(200.0e3, ra_ok - R, target=1200.0e3))
        self.assertFalse(self._ok(200.0e3, ra_bad - R, target=1200.0e3))

    def test_engines_must_be_commanded_off(self):
        self.assertTrue(self._ok(205.0e3, 465.0e3, throttle=0.0))
        self.assertFalse(self._ok(205.0e3, 465.0e3, throttle=0.32))
        self.assertFalse(self._ok(205.0e3, 465.0e3, throttle=0.01))

    def test_matches_the_independent_spec_gate(self):
        for peri, apo, thr, tgt in ((205e3, 465e3, 0.0, 400e3), (140e3, 465e3, 0.0, 400e3),
                                    (205e3, 1700e3, 0.0, 400e3), (205e3, 1700e3, 0.0, 560e3),
                                    (300e3, 300e3, 1.0, 400e3)):
            sim = new_sim(target_alt_m=tgt)
            put_in_orbit(sim, peri, apo)
            ok, a, p, e = sim.orbit_ok(thr)
            self.assertEqual(ok, helpers.spec_orbit_ok(a, p, e, tgt, thr))


class Dispersion(unittest.TestCase):
    def test_unseeded_run_is_nominal(self):
        sim = new_sim()
        self.assertEqual((sim.atm_disp, sim.thrust_disp, sim.wind_disp), (1.0, 1.0, 0.0))

    def test_seed_is_deterministic(self):
        a, b = new_sim(seed=17), new_sim(seed=17)
        self.assertEqual((a.atm_disp, a.thrust_disp, a.wind_disp),
                         (b.atm_disp, b.thrust_disp, b.wind_disp))
        c = new_sim(seed=18)
        self.assertNotEqual((a.atm_disp, a.thrust_disp), (c.atm_disp, c.thrust_disp))

    def test_samples_stay_inside_the_spec_ranges_and_spread(self):
        atm_d, thr_d, wind_d = [], [], []
        for seed in range(1, 501):
            s = new_sim(seed=seed)
            atm_d.append(s.atm_disp)
            thr_d.append(s.thrust_disp)
            wind_d.append(s.wind_disp)
        self.assertTrue(0.985 <= min(atm_d) and max(atm_d) <= 1.015)
        self.assertTrue(0.990 <= min(thr_d) and max(thr_d) <= 1.010)
        self.assertTrue(-1.0 <= min(wind_d) and max(wind_d) <= 1.0)
        # the sweep must actually reach the corners, not cluster in the middle
        self.assertLess(min(atm_d), 0.988)
        self.assertGreater(max(atm_d), 1.012)
        self.assertLess(min(thr_d), 0.992)
        self.assertGreater(max(thr_d), 1.008)
        self.assertLess(min(wind_d), -0.8)
        self.assertGreater(max(wind_d), 0.8)

    def test_repeat_flight_is_bit_identical(self):
        a = helpers.fly_traced(azimuth=133.63, seed=5)
        b = helpers.fly_traced(azimuth=133.63, seed=5)
        self.assertEqual((a["apo_m"], a["peri_m"], a["t"], a["prop_left_t"]),
                         (b["apo_m"], b["peri_m"], b["t"], b["prop_left_t"]))


if __name__ == "__main__":
    unittest.main()
