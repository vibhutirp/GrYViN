"""flight_sw/ascent_v1.step on hand-built telemetry: one decision per test."""
import math
import unittest

import helpers
import ascent_v1

MU, R = helpers.EARTH["mu"], helpers.EARTH["R_m"]


def telem(**kw):
    """A quiet coasting-through-the-atmosphere state; override what matters."""
    t = {"r_m": R + 30.0e3, "body_mu_m3_s2": MU, "body_radius_m": R,
         "v_radial_ms": 600.0, "v_tangential_ms": 1400.0, "alt_m": 30.0e3,
         "dyn_pressure_pa": 3000.0, "max_q_limit_pa": 54000.0,
         "stage_fuel_t": 150.0, "stage_idx": 0, "v_rel_tangential_ms": 1000.0,
         "v_air_ms": 1166.0, "target_alt_m": 400.0e3, "fairing_attached": True,
         "g_load": 2.0, "max_thrust_kn": 8000.0, "mass_t": 250.0}
    t.update(kw)
    return t


def orbit(peri_alt, apo_alt, **kw):
    """Telemetry at the periapsis of the given orbit, upper stage, no fairing."""
    rp, ra = R + peri_alt, R + apo_alt
    vt = math.sqrt(MU * (2.0 / rp - 2.0 / (rp + ra)))
    base = dict(r_m=rp, alt_m=peri_alt, v_radial_ms=0.0, v_tangential_ms=vt,
                v_rel_tangential_ms=vt - 300.0, v_air_ms=vt - 300.0,
                dyn_pressure_pa=0.0, stage_idx=1, stage_fuel_t=30.0,
                fairing_attached=False, g_load=0.4, max_thrust_kn=1160.0, mass_t=50.0)
    base.update(kw)
    return telem(**base)


def vacuum(alt, vr, vt, **kw):
    """Upper stage above the atmosphere with the given inertial velocity."""
    base = dict(r_m=R + alt, alt_m=alt, v_radial_ms=vr, v_tangential_ms=vt,
                v_rel_tangential_ms=vt - 300.0, v_air_ms=math.hypot(vr, vt - 300.0),
                dyn_pressure_pa=0.0, stage_idx=1, stage_fuel_t=60.0,
                fairing_attached=False, g_load=1.0, max_thrust_kn=1160.0, mass_t=50.0)
    base.update(kw)
    return telem(**base)


def g_net(alt, vt):
    r = R + alt
    return MU / (r * r) - vt * vt / r


def v_circ(alt):
    return math.sqrt(MU / (R + alt))


def apo_of(t):
    return helpers.apsides(t["r_m"], t["v_radial_ms"], t["v_tangential_ms"], MU, R)[0]


class Seco(unittest.TestCase):
    def test_cuts_off_inside_the_box(self):
        mem = {}
        cmd = ascent_v1.step(orbit(205.0e3, 460.0e3), mem)
        self.assertEqual(cmd["throttle"], 0.0)
        self.assertEqual(mem, {"seco": 1})

    def test_cutoff_latches_whatever_comes_next(self):
        mem = {}
        ascent_v1.step(orbit(205.0e3, 460.0e3), mem)
        for later in (orbit(100.0e3, 460.0e3), telem(alt_m=10.0), orbit(205.0e3, 9000.0e3)):
            cmd = ascent_v1.step(later, mem)
            self.assertEqual(cmd["throttle"], 0.0)
            self.assertNotIn("stage_sep", cmd)
            self.assertNotIn("fairing_jettison", cmd)

    def test_keeps_burning_below_its_periapsis_goal(self):
        mem = {}
        cmd = ascent_v1.step(orbit(195.0e3, 460.0e3), mem)
        self.assertGreaterEqual(cmd["throttle"], 0.32)
        self.assertEqual(mem, {})

    def test_gate_is_not_near_circular_only(self):
        # Hard rule 3: an eccentric orbit well inside the spec box must still
        # be taken. An earlier version held out for a circle and flew to escape.
        for peri, apo in ((201.0e3, 1300.0e3), (250.0e3, 1350.0e3), (300.0e3, 900.0e3)):
            with self.subTest(peri_km=peri / 1e3, apo_km=apo / 1e3):
                cmd = ascent_v1.step(orbit(peri, apo), {})
                self.assertEqual(cmd["throttle"], 0.0)

    def test_gate_is_never_looser_than_the_spec(self):
        # Wherever the controller cuts off, the spec must agree it is an orbit.
        cut = 0
        for peri in (140.0e3, 146.0e3, 150.0e3, 160.0e3, 200.0e3, 220.0e3, 400.0e3, 1000.0e3):
            for apo in (peri, 230.0e3, 460.0e3, 570.0e3, 590.0e3, 610.0e3, 1359.0e3, 1361.0e3,
                        1500.0e3, 1590.0e3, 1610.0e3, 2400.0e3, 4000.0e3):
                if apo < peri:
                    continue
                for tgt in (None, 0.0, 100.0e3, 150.0e3, 400.0e3, 560.0e3, 620.0e3):
                    for fuel in (30.0, 0.5):
                        mem = {}
                        cmd = ascent_v1.step(orbit(peri, apo, target_alt_m=tgt,
                                                   stage_fuel_t=fuel), mem)
                        if mem.get("seco") == 1:
                            cut += 1
                            rp, ra = R + peri, R + apo
                            ecc = (ra - rp) / (ra + rp)
                            spec_tgt = 400.0e3 if tgt is None else tgt
                            self.assertTrue(
                                helpers.spec_orbit_ok(apo, peri, ecc, spec_tgt, cmd["throttle"]),
                                (peri, apo, tgt, fuel))
        self.assertGreater(cut, 100)

    def test_does_not_cut_off_on_an_escape_trajectory(self):
        t = orbit(300.0e3, 300.0e3)
        t["v_tangential_ms"] *= 1.5
        mem = {}
        cmd = ascent_v1.step(t, mem)
        self.assertGreaterEqual(cmd["throttle"], 0.32)
        self.assertEqual(mem, {})

    def test_does_not_cut_off_outside_the_spec_box(self):
        for peri, apo in ((205.0e3, 1610.0e3), (144.0e3, 300.0e3), (205.0e3, 4000.0e3)):
            mem = {}
            ascent_v1.step(orbit(peri, apo, stage_fuel_t=0.5), mem)
            self.assertEqual(mem, {}, (peri, apo))

    def test_missing_target_means_400_km(self):
        mem = {}
        ascent_v1.step(orbit(205.0e3, 1300.0e3, target_alt_m=None), mem)
        self.assertEqual(mem, {"seco": 1})
        mem = {}
        ascent_v1.step(orbit(205.0e3, 1610.0e3, target_alt_m=None), mem)
        self.assertEqual(mem, {})

    def test_low_target_is_floored_at_145_km_like_the_spec(self):
        # 4 x 145 km = 580 km is the spec's apoapsis limit for these targets.
        for low in (0.0, 100.0e3, 144.0e3):
            with self.subTest(target=low):
                mem = {}
                ascent_v1.step(orbit(205.0e3, 450.0e3, target_alt_m=low), mem)
                self.assertEqual(mem, {"seco": 1})
                mem = {}
                ascent_v1.step(orbit(205.0e3, 600.0e3, target_alt_m=low), mem)
                self.assertEqual(mem, {})


class LastChanceCutoff(unittest.TestCase):
    """A valid orbit that is about to be lost is taken, even with thin margin.
    This is what stops the burn-to-escape failure on high targets."""

    def _seco(self, t):
        mem = {}
        ascent_v1.step(t, mem)
        return mem.get("seco") == 1

    def test_apoapsis_running_away(self):
        self.assertTrue(self._seco(orbit(155.0e3, 1250.0e3)))        # past 3.0 x 400 km
        self.assertTrue(self._seco(orbit(205.0e3, 1400.0e3)))        # past the normal cap
        self.assertTrue(self._seco(orbit(155.0e3, 2000.0e3, target_alt_m=620.0e3)))

    def test_compact_orbit_with_fuel_keeps_burning_for_margin(self):
        self.assertFalse(self._seco(orbit(155.0e3, 300.0e3)))
        self.assertFalse(self._seco(orbit(199.0e3, 1100.0e3)))

    def test_tank_nearly_dry(self):
        self.assertTrue(self._seco(orbit(155.0e3, 300.0e3, stage_fuel_t=0.9)))
        self.assertFalse(self._seco(orbit(155.0e3, 300.0e3, stage_fuel_t=1.1)))

    def test_stage_one_running_dry_is_a_staging_event_not_a_cutoff(self):
        t = orbit(155.0e3, 300.0e3, stage_fuel_t=0.3, stage_idx=0)
        mem = {}
        cmd = ascent_v1.step(t, mem)
        self.assertEqual(mem, {})
        self.assertIs(cmd.get("stage_sep"), True)

    def test_eccentricity_running_away(self):
        t = orbit(160.0e3, 3400.0e3, target_alt_m=1200.0e3)          # e about 0.20
        ecc = helpers.apsides(t["r_m"], 0.0, t["v_tangential_ms"], MU, R)[2]
        self.assertTrue(0.17 < ecc < 0.21)
        self.assertLess(3400.0e3, 3.0 * 1200.0e3)                    # not the apoapsis rule
        self.assertTrue(self._seco(t))

    def test_never_below_150_km_periapsis(self):
        self.assertFalse(self._seco(orbit(149.0e3, 1250.0e3, stage_fuel_t=0.5)))


class PadAndStaging(unittest.TestCase):
    def test_clears_the_pad_vertically_at_full_throttle(self):
        cmd = ascent_v1.step(telem(alt_m=0.0, r_m=R, v_radial_ms=0.0, v_tangential_ms=288.0,
                                   v_rel_tangential_ms=0.0, v_air_ms=0.0,
                                   dyn_pressure_pa=0.0, stage_fuel_t=410.0, g_load=0.0), {})
        self.assertEqual(cmd["throttle"], 1.0)
        self.assertEqual(cmd["pitch_deg"], 90.0)

    def test_stage_separation_when_stage_one_is_nearly_dry(self):
        self.assertIs(ascent_v1.step(telem(stage_fuel_t=0.4), {}).get("stage_sep"), True)
        self.assertIs(ascent_v1.step(telem(stage_fuel_t=0.0), {}).get("stage_sep"), True)
        self.assertNotIn("stage_sep", ascent_v1.step(telem(stage_fuel_t=0.5), {}))

    def test_never_separates_the_upper_stage(self):
        cmd = ascent_v1.step(telem(stage_fuel_t=0.0, stage_idx=1), {})
        self.assertNotIn("stage_sep", cmd)

    def test_separation_is_commanded_on_the_pad_too(self):
        # The pad branch returns early; a dry stage one there must still be dropped.
        cmd = ascent_v1.step(telem(alt_m=100.0, stage_fuel_t=0.0), {})
        self.assertIs(cmd.get("stage_sep"), True)


class Fairing(unittest.TestCase):
    def _cmd(self, **kw):
        base = dict(alt_m=101.0e3, r_m=R + 101.0e3, dyn_pressure_pa=50.0, stage_idx=1,
                    stage_fuel_t=100.0)
        base.update(kw)
        return ascent_v1.step(telem(**base), {})

    def test_jettison_high_and_slow_enough(self):
        self.assertIs(self._cmd().get("fairing_jettison"), True)

    def test_kept_below_100_km(self):
        self.assertNotIn("fairing_jettison", self._cmd(alt_m=99.0e3, r_m=R + 99.0e3))

    def test_kept_while_dynamic_pressure_is_noticeable(self):
        self.assertNotIn("fairing_jettison", self._cmd(dyn_pressure_pa=250.0))

    def test_not_repeated_once_gone(self):
        self.assertNotIn("fairing_jettison", self._cmd(fairing_attached=False))

    def test_jettison_q_is_far_under_the_unfaired_limit(self):
        # Released at 100 km the vehicle is still inside the 110 km atmosphere,
        # where the limit drops to 14,000 Pa. The 200 Pa gate is 70x under it.
        self.assertIs(self._cmd(dyn_pressure_pa=199.0).get("fairing_jettison"), True)
        self.assertLess(200.0, 14000.0 / 50.0)


class Throttle(unittest.TestCase):
    def _thr(self, **kw):
        return ascent_v1.step(telem(**kw), {})["throttle"]

    def test_full_throttle_when_nothing_is_near_a_limit(self):
        self.assertEqual(self._thr(), 1.0)

    def test_eases_off_approaching_max_q(self):
        self.assertEqual(self._thr(dyn_pressure_pa=0.85 * 54000.0), 1.0)
        self.assertEqual(self._thr(dyn_pressure_pa=0.90 * 54000.0), 0.62)
        self.assertEqual(self._thr(dyn_pressure_pa=0.96 * 54000.0), 0.40)

    def test_follows_the_limit_in_telemetry_not_a_constant(self):
        self.assertEqual(self._thr(dyn_pressure_pa=13000.0, max_q_limit_pa=14000.0), 0.62)
        self.assertEqual(self._thr(dyn_pressure_pa=13500.0, max_q_limit_pa=14000.0), 0.40)

    def test_eases_off_approaching_13_g(self):
        self.assertEqual(self._thr(g_load=10.9), 1.0)
        self.assertEqual(self._thr(g_load=11.5), 0.55)
        self.assertEqual(self._thr(g_load=12.5), 0.35)

    def test_never_commands_between_zero_and_the_floor(self):
        for q in (0.0, 30000.0, 50000.0, 53999.0):
            for g in (0.0, 11.5, 12.5, 14.0):
                thr = self._thr(dyn_pressure_pa=q, g_load=g)
                self.assertTrue(0.32 <= thr <= 1.0, (q, g, thr))

    def test_throttles_down_within_3_percent_of_circular_speed(self):
        near = vacuum(230.0e3, 0.0, 0.98 * v_circ(230.0e3))
        self.assertEqual(ascent_v1.step(near, {})["throttle"], 0.32)
        early = vacuum(230.0e3, 0.0, 0.96 * v_circ(230.0e3))
        self.assertEqual(ascent_v1.step(early, {})["throttle"], 1.0)
        low = vacuum(140.0e3, 300.0, 0.98 * v_circ(140.0e3))    # below 150 km: keep pushing
        self.assertEqual(ascent_v1.step(low, {})["throttle"], 1.0)


class Pitch(unittest.TestCase):
    def _pitch(self, **kw):
        return ascent_v1.step(telem(**kw), {})["pitch_deg"]

    def test_vertical_until_60_ms(self):
        self.assertEqual(self._pitch(alt_m=500.0, v_radial_ms=50.0, v_rel_tangential_ms=0.0,
                                     v_air_ms=50.0, dyn_pressure_pa=1000.0), 90.0)

    def test_gravity_turn_follows_measured_speed(self):
        last = 90.0
        for sp in (100.0, 500.0, 1000.0, 1500.0, 2200.0, 3000.0):
            p = self._pitch(alt_m=20.0e3, v_radial_ms=0.0, v_rel_tangential_ms=sp,
                            v_air_ms=sp, dyn_pressure_pa=1000.0)
            self.assertLessEqual(p, last)
            last = p
        self.assertEqual(last, 0.0)

    def test_stays_within_5_degrees_of_the_airflow_under_load(self):
        # climbing at 45 degrees; the speed schedule alone asks for about 52
        p = self._pitch(alt_m=12.0e3, v_radial_ms=500.0, v_rel_tangential_ms=500.0,
                        v_air_ms=707.0, dyn_pressure_pa=25000.0)
        self.assertAlmostEqual(p, 50.0, places=6)
        loose = self._pitch(alt_m=12.0e3, v_radial_ms=500.0, v_rel_tangential_ms=500.0,
                            v_air_ms=707.0, dyn_pressure_pa=5000.0)
        self.assertAlmostEqual(loose, 90.0 - 90.0 * ((707.1068 - 60.0) / 2140.0) ** 0.72,
                               places=3)
        # and from the other side: flying nearly level, the schedule is steeper
        p = self._pitch(alt_m=12.0e3, v_radial_ms=50.0, v_rel_tangential_ms=700.0,
                        v_air_ms=702.0, dyn_pressure_pa=25000.0)
        self.assertAlmostEqual(p, math.degrees(math.atan2(50.0, 700.0)) + 5.0, places=6)

    def test_level_flight_at_230_km_only_carries_the_missing_weight(self):
        # No climb-rate error: thrust tilts up just enough to make up the
        # gravity that orbital speed does not yet cancel.
        for vt in (5000.0, 6000.0, 7000.0):
            t = vacuum(230.0e3, 0.0, vt)
            want = math.degrees(math.asin(g_net(230.0e3, vt) / (1160.0 / 50.0)))
            self.assertAlmostEqual(ascent_v1.step(t, {})["pitch_deg"], want, places=9)
        # the faster it goes, the flatter it flies
        self.assertLess(ascent_v1.step(vacuum(230.0e3, 0.0, 7000.0), {})["pitch_deg"], 5.0)

    def test_climb_rate_errors_are_corrected_both_ways(self):
        acc, g = 1160.0 / 50.0, g_net(230.0e3, 7000.0)
        up = ascent_v1.step(vacuum(230.0e3, 10.0, 7000.0), {})["pitch_deg"]
        dn = ascent_v1.step(vacuum(230.0e3, -10.0, 7000.0), {})["pitch_deg"]
        self.assertAlmostEqual(up, math.degrees(math.asin((-1.0 + g) / acc)), places=9)
        self.assertAlmostEqual(dn, math.degrees(math.asin((1.0 + g) / acc)), places=9)
        self.assertLess(up, dn)

    def test_planned_climb_rate_tapers_to_zero_at_230_km(self):
        acc, vt = 1160.0 / 50.0, 7000.0
        for alt, want_vr in ((180.0e3, math.sqrt(6.0 * 50.0e3)), (228.0e3, math.sqrt(6.0 * 2.0e3)),
                             (232.0e3, -math.sqrt(6.0 * 2.0e3))):
            t = vacuum(alt, want_vr, vt)         # exactly on the profile
            want = math.degrees(math.asin(g_net(alt, vt) / acc))
            self.assertAlmostEqual(ascent_v1.step(t, {})["pitch_deg"], want, places=9)

    def test_pitch_authority_is_capped(self):
        too_fast = vacuum(225.0e3, 600.0, 7000.0)          # would overshoot 230 km
        self.assertAlmostEqual(ascent_v1.step(too_fast, {})["pitch_deg"], -30.0, places=9)
        above = vacuum(260.0e3, 0.0, 7000.0)
        self.assertAlmostEqual(ascent_v1.step(above, {})["pitch_deg"], -30.0, places=9)
        heavy = vacuum(120.0e3, 0.0, 3000.0, mass_t=120.0)  # just after staging
        self.assertAlmostEqual(ascent_v1.step(heavy, {})["pitch_deg"],
                               math.degrees(math.asin(0.82)), places=9)

    def test_uses_the_throttle_it_is_about_to_command(self):
        vt = 0.98 * v_circ(230.0e3)                        # throttled to 0.32 here
        t = vacuum(230.0e3, 0.0, vt)
        cmd = ascent_v1.step(t, {})
        self.assertEqual(cmd["throttle"], 0.32)
        want = math.degrees(math.asin(g_net(230.0e3, vt) / (0.32 * 1160.0 / 50.0)))
        self.assertAlmostEqual(cmd["pitch_deg"], want, places=9)

    def test_falls_back_to_measured_g_when_thrust_telemetry_is_missing(self):
        want = math.degrees(math.asin(g_net(230.0e3, 7000.0) / (2.0 * 9.80665)))
        for broken in ({"max_thrust_kn": None}, {"mass_t": None},
                       {"max_thrust_kn": 0.0}, {"mass_t": 0.0}):
            t = vacuum(230.0e3, 0.0, 7000.0, g_load=2.0)
            for k, v in broken.items():
                if v is None:
                    del t[k]
                else:
                    t[k] = v
            self.assertAlmostEqual(ascent_v1.step(t, {})["pitch_deg"], want, places=9)

    def test_survives_no_thrust_information_at_all(self):
        t = vacuum(230.0e3, 0.0, 7000.0, g_load=0.0)
        del t["max_thrust_kn"]
        del t["mass_t"]
        cmd = ascent_v1.step(t, {})
        self.assertTrue(-30.0 - 1e-9 <= cmd["pitch_deg"] <= 55.1)
        self.assertEqual(cmd["throttle"], 1.0)

    def test_always_inside_the_ascent_range(self):
        for vr in (-3000.0, -500.0, 0.0, 500.0, 3000.0):
            for alt in (1.0e3, 30.0e3, 69.0e3, 150.0e3, 229.0e3, 231.0e3, 500.0e3):
                p = self._pitch(alt_m=alt, r_m=R + alt, v_radial_ms=vr)
                self.assertTrue(-90.0 <= p <= 90.0, (vr, alt, p))


if __name__ == "__main__":
    unittest.main()
