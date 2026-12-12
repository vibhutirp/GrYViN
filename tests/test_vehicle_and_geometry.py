"""Vehicle build-up (spec section 3) and launch geometry (spec section 2),
checked against hand calculations and against the figures in CLAUDE.md."""
import math
import unittest

import helpers
import vehicle as V


class DryMassFloor(unittest.TestCase):
    def test_stage1_by_hand(self):
        # 410 t methalox, 9 x 890 kN, eps 16, reusable
        tank = 410.0 * 0.048
        eng = max(9 * 890.0 / 1150.0, 0.08 * 9)
        reuse = min(4.5, 0.6 + 0.012 * 410.0)
        want = tank + eng + 0.004 * (16.0 - 8.0) + reuse + 0.45
        s1 = V.starter_lifter()["stages"][0]
        self.assertAlmostEqual(s1.dry_t, want, places=9)
        self.assertAlmostEqual(s1.dry_t, 31.6272, places=3)
        self.assertEqual(reuse, 4.5)                # the cap binds on this stage

    def test_stage2_by_hand(self):
        # 110 t hydrolox, 2 x 580 kN, eps 78, expendable
        want = 110.0 * 0.075 + 2 * 580.0 / 1150.0 + 0.004 * (78.0 - 8.0) + 0.45
        s2 = V.starter_lifter()["stages"][1]
        self.assertAlmostEqual(s2.dry_t, want, places=9)
        self.assertAlmostEqual(s2.dry_t, 9.9887, places=3)

    def test_floor_and_vacuum_built(self):
        self.assertEqual(V.dry_mass_floor(0.0, "kerolox", 8.0, 1, 1.0, False), 0.6)
        std = V.dry_mass_floor(100.0, "hydrolox", 8.0, 1, 115.0, False)
        vac = V.dry_mass_floor(100.0, "hydrolox", 8.0, 1, 115.0, False, vacuum_built=True)
        self.assertAlmostEqual(std - vac, 100.0 * 0.075 * 0.18, places=9)

    def test_reuse_hardware_below_its_cap(self):
        exp = V.dry_mass_floor(100.0, "methalox", 8.0, 1, 1150.0, False)
        reu = V.dry_mass_floor(100.0, "methalox", 8.0, 1, 1150.0, True)
        self.assertAlmostEqual(reu - exp, 0.6 + 0.012 * 100.0, places=9)

    def test_engine_mass_by_propulsion_type(self):
        base = 10.0 * 0.115 + 0.45
        self.assertAlmostEqual(V.dry_mass_floor(10.0, "lh2_ntp", 8.0, 1, 190.0, False),
                               base + 3.2 + 190.0 / 95.0, places=9)
        base = 10.0 * 0.110 + 0.45
        self.assertAlmostEqual(V.dry_mass_floor(10.0, "xenon_hall", 8.0, 1, 2.0, False),
                               base + 0.8 + 0.45 * 2.0, places=9)
        # many small engines: the 0.08 t per engine floor wins
        self.assertAlmostEqual(V.dry_mass_floor(0.0, "kerolox", 8.0, 20, 100.0, False),
                               0.08 * 20 + 0.45, places=9)


class Isp(unittest.TestCase):
    def test_vacuum_isp(self):
        s1, s2 = V.starter_lifter()["stages"]
        self.assertAlmostEqual(
            s1.isp_vac, 378.0 * (0.91 + 0.13 * math.log(2.0) / math.log(15.0)), places=9)
        self.assertAlmostEqual(
            s2.isp_vac, 455.0 * (0.91 + 0.13 * math.log(78.0 / 8.0) / math.log(15.0)), places=9)

    def test_eps_norm_is_clamped(self):
        lo = V.Stage("x", "kerolox", 10.0, 1, 100.0, 4.0, False)     # below eps 8
        hi = V.Stage("x", "kerolox", 10.0, 1, 100.0, 500.0, False)   # above eps 120
        self.assertAlmostEqual(lo.isp_vac, 342.0 * 0.91, places=9)
        self.assertAlmostEqual(hi.isp_vac, 342.0 * 1.04, places=9)


class Blueprint(unittest.TestCase):
    def test_published_figures(self):
        v = V.starter_lifter()
        s1, s2 = v["stages"]
        self.assertEqual((s1.propellant, s1.prop_t, s1.n_eng, s1.thrust_per_engine_kn,
                          s1.eps, s1.reusable), ("methalox", 410.0, 9, 890.0, 16.0, True))
        self.assertEqual((s2.propellant, s2.prop_t, s2.n_eng, s2.thrust_per_engine_kn,
                          s2.eps, s2.reusable), ("hydrolox", 110.0, 2, 580.0, 78.0, False))
        self.assertEqual(v["fairing"]["diameter_m"], 4.8)
        self.assertEqual(v["fairing"]["length_m"], 12.5)
        self.assertEqual(v["fairing"]["max_q_pa"], 54000.0)
        self.assertEqual(v["payload_t"], 0.0)
        self.assertEqual(V.starter_lifter(7.5)["payload_t"], 7.5)

    def test_refuel_load_in_handoff_covers_the_tanks(self):
        lox1, lch4 = 410.0 * 0.780, 410.0 * 0.220
        lox2, lh2 = 110.0 * 0.857, 110.0 * 0.143
        self.assertAlmostEqual(lox1, 319.8, places=6)
        self.assertAlmostEqual(lch4, 90.2, places=6)
        self.assertAlmostEqual(lox2, 94.27, places=6)
        self.assertAlmostEqual(lh2, 15.73, places=6)
        # CLAUDE.md load: LOX 414.1 t, LCH4 90.2 t, LH2 15.8 t
        self.assertGreaterEqual(414.1, lox1 + lox2)
        self.assertLess(414.1 - (lox1 + lox2), 0.05)
        self.assertGreaterEqual(90.2 + 1e-9, lch4)
        self.assertGreaterEqual(15.8, lh2)
        # The tanks hold 520.0 t and the server refuses a gram more (live
        # receipt, tick 3688), so the plans LOAD 414.06 / 90.2 / 15.73.
        self.assertAlmostEqual(lox1 + lox2 + lch4 + lh2, 520.0, places=6)
        self.assertLess(414.06 + 90.2 + 15.73, 520.0)

    def test_liftoff_thrust_to_weight(self):
        import atmosphere as atm
        v = V.starter_lifter()
        s1 = v["stages"][0]
        rho, p, T, a = atm.atmosphere(45.0, helpers.EARTH)
        f_max, _ = atm.propulsion(p, s1.eps, s1.isp_vac, s1.n_eng,
                                  s1.thrust_per_engine_kn, 0.990)   # weakest engines
        wet = sum(s.wet_t for s in v["stages"]) + v["fairing"]["mass_t"]
        twr = f_max / (wet * 1000.0 * helpers.G0)
        self.assertGreater(twr, 1.2)


def azimuth_for(inc_deg, lat_deg):
    """South-east branch of cos(inc) = cos(lat) * sin(az), or None."""
    s = math.cos(math.radians(inc_deg)) / math.cos(math.radians(lat_deg))
    if abs(s) > 1.0:
        return None
    return 180.0 - math.degrees(math.asin(s))


class LaunchGeometry(unittest.TestCase):
    LAT = helpers.BAJA["lat_deg"]

    def test_leo_return_azimuth(self):
        az = azimuth_for(51.64, self.LAT)
        self.assertAlmostEqual(az, 133.63, places=2)
        self.assertTrue(helpers.BAJA["min_azimuth_deg"] <= az <= helpers.BAJA["max_azimuth_deg"])

    def test_sso_polar_azimuth(self):
        az = azimuth_for(97.6, self.LAT)
        self.assertAlmostEqual(az, 188.87, places=2)
        self.assertTrue(helpers.BAJA["min_azimuth_deg"] <= az <= helpers.BAJA["max_azimuth_deg"])

    def test_low_inclination_shells_need_a_plane_change(self):
        self.assertIsNone(azimuth_for(28.5, self.LAT))     # leo_freeflyer
        self.assertIsNone(azimuth_for(2.5, self.LAT))      # leo_equatorial

    def test_freeflyer_plane_change_cost(self):
        # Lowest inclination from Baja is its latitude, flown due east.
        inc_min = math.degrees(math.acos(math.cos(math.radians(self.LAT)) * 1.0))
        self.assertAlmostEqual(inc_min, self.LAT, places=9)
        v_orb = math.sqrt(helpers.EARTH["mu"] / (helpers.EARTH["R_m"] + 560.0e3))
        dv = 2.0 * v_orb * math.sin(math.radians(abs(inc_min - 28.5)) / 2.0)
        self.assertAlmostEqual(dv, 327.0, delta=2.0)       # m/s, spec dv_plane formula

    def test_rotational_assist_scales_with_sin_azimuth(self):
        full = 465.1 * math.cos(math.radians(self.LAT))
        for az in (80.0, 90.0, 133.63, 188.87, 200.0):
            with self.subTest(azimuth=az):
                sim = helpers.AscentSim(V.starter_lifter(), helpers.BAJA,
                                        launch_azimuth_deg=az)
                want = full * math.sin(math.radians(az))
                self.assertAlmostEqual(sim.v_rot, want, places=9)
                self.assertAlmostEqual(sim.vt, want, places=9)
                self.assertAlmostEqual(sim.telem()["rot_vel_ms"], want, places=9)
        # 133.63 deg keeps about 72% of the due-east assist; 188.87 is retrograde.
        self.assertAlmostEqual(math.sin(math.radians(133.63)), 0.7238, places=3)
        self.assertLess(math.sin(math.radians(188.87)), 0.0)


if __name__ == "__main__":
    unittest.main()
