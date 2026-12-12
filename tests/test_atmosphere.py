"""physics/atmosphere.py against PHYSICS_SPEC section 4.2, value by value."""
import math
import unittest

import helpers
import atmosphere as atm

E = helpers.EARTH


class Barometric(unittest.TestCase):
    def test_sea_level(self):
        rho, p, T, a = atm.atmosphere(0.0, E)
        self.assertAlmostEqual(rho, 1.225, places=12)
        self.assertAlmostEqual(p, 101325.0, places=6)
        self.assertEqual(T, 288.0)
        self.assertAlmostEqual(a, math.sqrt(401.8 * 288.0), places=9)

    def test_scale_height_switches_at_12_km(self):
        below, _, _, _ = atm.atmosphere(11999.0, E)
        above, _, _, _ = atm.atmosphere(12000.0, E)
        self.assertAlmostEqual(below, 1.225 * math.exp(-11999.0 / (1.04 * 8400.0)), places=12)
        self.assertAlmostEqual(above, 1.225 * math.exp(-12000.0 / (0.90 * 8400.0)), places=12)
        self.assertLess(above, below)

    def test_temperature_lapse_and_floor(self):
        self.assertAlmostEqual(atm.atmosphere(5000.0, E)[2], 288.0 - 27.5, places=9)
        self.assertAlmostEqual(atm.atmosphere(12000.0, E)[2], 222.0, places=9)
        self.assertAlmostEqual(atm.atmosphere(60000.0, E)[2], 222.0, places=9)
        cold = dict(E, temp0_k=200.0)
        self.assertEqual(atm.atmosphere(12000.0, cold)[2], 190.0)
        self.assertGreaterEqual(atm.atmosphere(12000.0, cold)[3], 180.0)

    def test_top_fade_and_vacuum(self):
        h = 107000.0                      # 3 km under the top: tau = 0.5
        rho, p, _, _ = atm.atmosphere(h, E)
        self.assertAlmostEqual(rho, 1.225 * math.exp(-h / 7560.0) * 0.5, places=15)
        self.assertAlmostEqual(p, 101325.0 * math.exp(-h / 7560.0) * 0.5, places=9)
        self.assertEqual(atm.atmosphere(110000.0, E), (0.0, 0.0, 288.0, 300.0))
        self.assertEqual(atm.atmosphere(400000.0, E), (0.0, 0.0, 288.0, 300.0))

    def test_dispersion_scales_density_and_pressure_only(self):
        n = atm.atmosphere(8000.0, E, 1.0)
        d = atm.atmosphere(8000.0, E, 1.015)
        self.assertAlmostEqual(d[0] / n[0], 1.015, places=12)
        self.assertAlmostEqual(d[1] / n[1], 1.015, places=12)
        self.assertEqual(d[2:], n[2:])

    def test_airless_body(self):
        moon = dict(E, atm_top_m=0.0, rho0=0.0)
        self.assertEqual(atm.atmosphere(0.0, moon)[:2], (0.0, 0.0))
        self.assertEqual(atm.atmosphere(0.0, moon)[3], 300.0)


class Wind(unittest.TestCase):
    def test_no_live_wind_uses_seeded_jet_stream(self):
        self.assertEqual(atm.wind_shear(11500.0, E, 0.0, 0.0), 0.0)
        self.assertAlmostEqual(atm.wind_shear(11500.0, E, 0.0, 1.0), 26.0, places=12)
        self.assertAlmostEqual(atm.wind_shear(11500.0, E, 0.0, -0.5), -13.0, places=12)
        z = 4200.0 / 4200.0
        self.assertAlmostEqual(atm.wind_shear(15700.0, E, 0.0, 1.0),
                               26.0 * math.exp(-0.5 * z * z), places=12)

    def test_live_wind_profile(self):
        live = 20.0
        # at the jet-stream peak the shape factor is 1 and the fade is still 1
        self.assertAlmostEqual(atm.wind_shear(11500.0, E, live, 0.0), live, places=12)
        self.assertAlmostEqual(atm.wind_shear(11500.0, E, live, 1.0), live * 1.10, places=12)
        # far from the peak only the 0.32 floor remains, faded near the top
        h = 92500.0
        fade = (110000.0 - h) / 35000.0
        z = (h - 11500.0) / 4200.0
        want = live * (0.32 + 0.68 * math.exp(-0.5 * z * z)) * fade
        self.assertAlmostEqual(atm.wind_shear(h, E, live, 0.0), want, places=12)
        self.assertEqual(atm.wind_shear(110000.0, E, live, 0.0), 0.0)

    def test_live_wind_sign_rule(self):
        live = 20.0
        self.assertGreater(atm.wind_shear(11500.0, E, live, -0.15), 0.0)   # not below -0.15
        self.assertLess(atm.wind_shear(11500.0, E, live, -0.16), 0.0)
        self.assertAlmostEqual(atm.wind_shear(11500.0, E, live, -1.0), -live * 0.90, places=12)


class Drag(unittest.TestCase):
    F = 12.5 / 4.8

    def test_subsonic_is_base_plus_small_transonic_tail(self):
        cd = atm.drag_coefficient(0.0, True, self.F)
        base = 0.34 / math.sqrt(self.F)
        self.assertAlmostEqual(cd, base + 0.28 * math.exp(-((1.05 / 0.32) ** 2)), places=12)

    def test_transonic_peak(self):
        cd = atm.drag_coefficient(1.05, True, self.F)
        self.assertAlmostEqual(cd, 0.34 / math.sqrt(self.F) + 0.28, places=12)

    def test_supersonic_term_starts_above_mach_1_25(self):
        at = atm.drag_coefficient(1.25, True, self.F)
        just = atm.drag_coefficient(1.2500001, True, self.F)
        self.assertGreater(just - at, 0.13 / math.sqrt(1.25 ** 2 - 0.85) - 1e-3)
        m = 3.0
        want = (0.34 / math.sqrt(self.F) + 0.28 * math.exp(-(((m - 1.05) / 0.32) ** 2))
                + 0.13 / math.sqrt(m * m - 0.85))
        self.assertAlmostEqual(atm.drag_coefficient(m, True, self.F), want, places=12)

    def test_base_clamp_and_unfaired_multiplier(self):
        self.assertAlmostEqual(atm.drag_coefficient(0.0, True, 0.5),
                               0.34 + 0.28 * math.exp(-((1.05 / 0.32) ** 2)), places=12)
        self.assertAlmostEqual(atm.drag_coefficient(0.0, True, 100.0),
                               0.14 + 0.28 * math.exp(-((1.05 / 0.32) ** 2)), places=12)
        self.assertAlmostEqual(atm.drag_coefficient(2.0, False, 2.8),
                               2.75 * atm.drag_coefficient(2.0, True, 2.8), places=12)

    def test_reference_area(self):
        a, f = atm.ref_area(True, 4.8)
        self.assertAlmostEqual(a, math.pi * 2.4 ** 2, places=12)
        self.assertIsNone(f)
        self.assertAlmostEqual(atm.ref_area(True, 0.5)[0], math.pi * 0.25, places=12)
        self.assertEqual(atm.ref_area(False, 4.8), (16.0, 2.8))


class Propulsion(unittest.TestCase):
    def test_vacuum_has_no_loss(self):
        f, isp = atm.propulsion(0.0, 16.0, 356.0, 9, 890.0, 1.0)
        self.assertAlmostEqual(f, 9 * 890.0e3, places=6)
        self.assertEqual(isp, 356.0)

    def test_sea_level_backpressure(self):
        f, isp = atm.propulsion(101325.0, 16.0, 356.0, 9, 890.0, 1.0)
        eta = 1.0 - (0.045 + 0.0072 * 16.0)
        self.assertAlmostEqual(f, 9 * 890.0e3 * eta, places=6)
        self.assertAlmostEqual(isp, 356.0 * eta, places=9)
        # a vacuum nozzle at sea level loses far more
        f2, isp2 = atm.propulsion(101325.0, 78.0, 463.0, 2, 580.0, 1.0)
        self.assertAlmostEqual(isp2 / 463.0, 1.0 - (0.045 + 0.0072 * 78.0), places=12)

    def test_loss_clamp_and_thrust_dispersion(self):
        f, isp = atm.propulsion(101325.0, 120.0, 400.0, 1, 100.0, 1.0)
        self.assertAlmostEqual(isp, 400.0 * 0.28, places=9)      # loss capped at 0.72
        f1, isp1 = atm.propulsion(0.0, 16.0, 356.0, 9, 890.0, 1.010)
        self.assertAlmostEqual(f1, 9 * 890.0e3 * 1.010, places=6)
        self.assertEqual(isp1, 356.0)                            # Isp is not dispersed


if __name__ == "__main__":
    unittest.main()
