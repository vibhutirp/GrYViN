"""physics/constants.py against the text of PHYSICS_SPEC (docs/docs_physics.txt).

The numbers are parsed out of the spec, not retyped here, so a refreshed spec
or a slipped digit in constants.py both show up as a failure.
"""
import re
import unittest

import helpers
import constants as C

SPEC = helpers.read_doc("docs_physics.txt")


def _num(s):
    return float(s.replace(",", "").strip())


def _row(first_cell):
    for line in SPEC.splitlines():
        cells = [c.strip() for c in line.split("|")]
        if len(cells) > 2 and cells[1] == first_cell:
            return cells[2:]
    raise AssertionError("no spec table row for %r" % first_cell)


class EarthRow(unittest.TestCase):
    def test_planetary_constants(self):
        r = _row("earth")
        e = C.EARTH
        self.assertEqual(e["g0"], _num(r[0]))
        self.assertEqual(e["R_m"], _num(r[1]) * 1000.0)
        self.assertEqual(e["rot_vel_eq"], _num(r[2].split()[0]))
        self.assertEqual(e["temp0_k"], _num(r[3]))
        self.assertEqual(e["rho0"], _num(r[4]))
        self.assertEqual(e["H_scale"], _num(r[5]))
        self.assertEqual(e["atm_top_m"], _num(r[6]) * 1000.0)
        self.assertEqual(e["k_sg"], _num(r[7]))
        self.assertEqual(e["parking_alt_m"], _num(r[8]) * 1000.0)
        self.assertEqual(e["min_safe_peri_m"], _num(r[9]) * 1000.0)
        self.assertEqual(e["v_circ"], _num(r[10]))

    def test_mu_g0_and_step(self):
        self.assertIn("3.986004418e14 m^3/s^2", SPEC)
        self.assertEqual(C.EARTH["mu"], 3.986004418e14)
        self.assertIn("G0_MS2 = 9.80665", SPEC)
        self.assertEqual(C.G0, 9.80665)
        self.assertIn("dt = 0.5 s", SPEC)
        self.assertEqual(C.DT, 0.5)

    def test_gamma_r_and_wind_triple(self):
        self.assertIn("gamma_R = 401.8 Earth", SPEC)
        self.assertEqual(C.EARTH["gamma_R"], 401.8)
        m = re.search(r"Earth \((\d+), (\d+), ([\d.]+)\)", SPEC)
        self.assertEqual(C.EARTH["wind"], tuple(float(x) for x in m.groups()))

    def test_min_safe_peri_is_atm_top_plus_margin(self):
        self.assertEqual(C.EARTH["min_safe_peri_m"],
                         C.EARTH["atm_top_m"] + C.ORBIT["atmospheric_peri_margin_m"])


class Tables(unittest.TestCase):
    def test_propellants(self):
        for name, p in C.PROPELLANTS.items():
            with self.subTest(propellant=name):
                r = _row(name)
                self.assertEqual(p["isp_base"], _num(r[0]))
                self.assertEqual(p["tank_mass_frac"], _num(r[1]))
                self.assertEqual(p["lox_frac"], _num(r[2]))

    def test_earth_shells(self):
        for name, s in C.EARTH_SHELLS.items():
            with self.subTest(shell=name):
                r = _row(name)
                self.assertEqual(s["alt_m"], _num(r[0]) * 1000.0)
                self.assertEqual(s["a_km"], _num(r[1]))
                self.assertEqual(s["inc_deg"], _num(r[2]))
                self.assertAlmostEqual(s["a_km"], 6378.0 + s["alt_m"] / 1000.0, places=6)

    def test_dispersion_ranges(self):
        self.assertIn("atm_disp in [0.985, 1.015], thrust_disp in [0.990, 1.010], "
                      "wind_disp in [-1.0, 1.0]", SPEC)
        self.assertEqual(C.DISPERSION["atm_disp"], (0.985, 1.015))
        self.assertEqual(C.DISPERSION["thrust_disp"], (0.990, 1.010))
        self.assertEqual(C.DISPERSION["wind_disp"], (-1.0, 1.0))


class Limits(unittest.TestCase):
    def test_rud_limits(self):
        self.assertIn("default 52,000 Pa; drops to 14,000 Pa if fairing jettisoned "
                      "in atmosphere", SPEC)
        self.assertIn("Q > 5,000 Pa and Q * sin(aoa_rad) > 0.30 * max_q_limit_pa", SPEC)
        self.assertIn("unfaired q_dot > 280,000 W/m^2", SPEC)
        self.assertIn("axial load > 13.0 g", SPEC)
        self.assertEqual(C.RUD, {
            "max_q_default_pa": 52000.0, "max_q_unfaired_in_atm_pa": 14000.0,
            "aoa_q_floor_pa": 5000.0, "aoa_q_frac": 0.30,
            "unfaired_qdot_wm2": 280000.0, "axial_g": 13.0})

    def test_insertion_criteria(self):
        self.assertIn("min_safe_peri = atm_top_m + 35 km", SPEC)
        self.assertIn("periapsis_m >= min_safe_peri, e < 0.22, "
                      "apoapsis_m < 4 * target_alt", SPEC)
        self.assertIn("active_throttle < 0.01", SPEC)
        self.assertEqual(C.ORBIT, {"e_max": 0.22, "apo_factor": 4.0,
                                   "atmospheric_peri_margin_m": 35.0e3,
                                   "seco_throttle": 0.01})


if __name__ == "__main__":
    unittest.main()
