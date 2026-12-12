"""nav/: Kepler propagation, Lambert, window finder, launch geometry, budget.

Run with the rest:  python3 -I -m unittest discover -s tests
or alone:           python3 -I -m unittest discover -s tests -p 'test_nav.py'
Stdlib only. Uses the saved catalog snapshot in docs/api/catalog.json.
"""
import math
import os
import sys
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
NAV = os.path.join(ROOT, "nav")
if NAV not in sys.path:
    sys.path.insert(0, NAV)

import budget             # noqa: E402
import kepler             # noqa: E402
import lambert            # noqa: E402
import launch_geometry    # noqa: E402
import windows            # noqa: E402

MU_E = kepler.MU["earth"]
NODES = kepler.load_nodes()
CATALOG = kepler.load_catalog()
BAJA = launch_geometry.load_spaceports()["earth_baja"]
EARTH_SHELLS = ("leo_equatorial", "leo_return", "leo_freeflyer", "sso_polar",
                "meo_ring", "geo_ring")


def norm(v):
    return math.sqrt(sum(x * x for x in v))


def sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def orbiting_nodes():
    """Nodes that are real two-body orbits around a body with a known mu."""
    return {k: el for k, el in NODES.items()
            if el["parent"] in kepler.MU and not kepler.is_surface_site(el)}


def rk4_two_body(r, v, dt_s, mu, steps):
    """Plain fixed-step RK4 on r'' = -mu r / |r|^3."""
    def acc(p):
        k = -mu / norm(p) ** 3
        return (k * p[0], k * p[1], k * p[2])

    def axpy(a, h, b):
        return tuple(x + h * y for x, y in zip(a, b))

    h = dt_s / steps
    for _ in range(steps):
        k1r, k1v = v, acc(r)
        k2r, k2v = axpy(v, 0.5 * h, k1v), acc(axpy(r, 0.5 * h, k1r))
        k3r, k3v = axpy(v, 0.5 * h, k2v), acc(axpy(r, 0.5 * h, k2r))
        k4r, k4v = axpy(v, h, k3v), acc(axpy(r, h, k3r))
        r = tuple(x + h / 6.0 * (a + 2 * b + 2 * c + d)
                  for x, a, b, c, d in zip(r, k1r, k2r, k3r, k4r))
        v = tuple(x + h / 6.0 * (a + 2 * b + 2 * c + d)
                  for x, a, b, c, d in zip(v, k1v, k2v, k3v, k4v))
    return r, v


class KeplerSolver(unittest.TestCase):
    def test_known_triples(self):
        # (M, e, E) in radians. The first is Vallado's example 2-1, the second
        # Curtis' example 3.1; the rest are exact by construction.
        cases = [
            (math.radians(235.4), 0.4, math.radians(220.512074767522)),
            (3.6029, 0.37255, 3.4794),
            (0.0, 0.7, 0.0),
            (math.pi, 0.3, math.pi),
            (math.pi / 2 - 0.5, 0.5, math.pi / 2),
            (1.25, 0.0, 1.25),
        ]
        for M, e, E in cases:
            tol = 1e-4 if E == 3.4794 else 1e-11
            self.assertAlmostEqual(kepler.solve_kepler(M, e), E, delta=tol,
                                   msg="M=%r e=%r" % (M, e))

    def test_round_trip_keeps_the_revolution(self):
        for e in (0.0, 0.0006, 0.1, 0.5852, 0.9, 0.99):
            for k in range(-60, 61):
                E = 0.37 * k                      # about -22 .. +22 rad
                M = E - e * math.sin(E)
                got = kepler.solve_kepler(M, e)
                self.assertAlmostEqual(got, E, delta=1e-9, msg="e=%r E=%r" % (e, E))
                self.assertAlmostEqual(got - e * math.sin(got), M, delta=1e-12)

    def test_rejects_open_orbits(self):
        for e in (1.0, 1.3, -0.1):
            with self.assertRaises(ValueError):
                kepler.solve_kepler(1.0, e)


class NodeState(unittest.TestCase):
    def test_tick_to_hours(self):
        self.assertAlmostEqual(kepler.tick_to_hours(1), 8.64)
        self.assertAlmostEqual(kepler.tick_to_hours(1835), 15854.4)
        self.assertAlmostEqual(kepler.tick_to_hours(CATALOG["tick"]), CATALOG["sim_hours"])

    def test_mu_table_is_the_spec(self):
        self.assertEqual(kepler.MU, {"sun": 1.32712440018e11, "earth": 398600.4418,
                                     "moon": 4904.8695, "mars": 42828.37,
                                     "jupiter": 126686534.0})

    def test_load_nodes_has_the_earth_shells(self):
        for node_id in EARTH_SHELLS:
            self.assertEqual(NODES[node_id]["parent"], "earth")
        self.assertEqual(NODES["geo_ring"]["a"], 42164.0)

    def test_radius_and_speed_of_near_circular_nodes(self):
        checked = 0
        for node_id, el in orbiting_nodes().items():
            if el["e"] > 0.005:
                continue
            a = kepler.semi_major_axis_km(el)
            mu = kepler.MU[el["parent"]]
            for t in (0.0, 1234.5, kepler.tick_to_hours(1835)):
                r, v = kepler.node_state(el, t)
                self.assertAlmostEqual(norm(r) / a, 1.0, delta=el["e"] + 1e-12, msg=node_id)
                self.assertAlmostEqual(norm(v) / math.sqrt(mu / a), 1.0,
                                       delta=max(1e-3, 1.1 * el["e"]), msg=node_id)
            checked += 1
        self.assertGreaterEqual(checked, 8)
        for node_id in EARTH_SHELLS:            # all six are under e = 0.0012
            el = NODES[node_id]
            r, v = kepler.node_state(el, 777.0)
            self.assertAlmostEqual(norm(v) / math.sqrt(MU_E / el["a"]), 1.0, delta=1.3e-3)

    def test_vis_viva_holds_on_eccentric_nodes(self):
        for node_id in ("nea_1986da", "nea_didymos", "mercury", "mars_phobos"):
            el = NODES[node_id]
            a, mu = kepler.semi_major_axis_km(el), kepler.MU[el["parent"]]
            for t in (0.0, 5000.0, 31234.0):
                r, v = kepler.node_state(el, t)
                self.assertAlmostEqual(norm(v) ** 2, mu * (2.0 / norm(r) - 1.0 / a),
                                       delta=1e-9 * mu / a, msg=node_id)
                self.assertGreaterEqual(norm(r), a * (1 - el["e"]) * (1 - 1e-12))
                self.assertLessEqual(norm(r), a * (1 + el["e"]) * (1 + 1e-12))

    def test_orbit_plane_has_the_catalog_inclination_and_node(self):
        for node_id, el in orbiting_nodes().items():
            r, v = kepler.node_state(el, 4321.0)
            h = cross(r, v)
            inc = math.degrees(math.acos(h[2] / norm(h)))
            self.assertAlmostEqual(inc, el["inc_deg"], delta=1e-7, msg=node_id)
            if el["inc_deg"] > 0.01:
                node = math.degrees(math.atan2(h[0], -h[1])) % 360.0
                d = abs(node - el["lon_asc_node_deg"] % 360.0)
                self.assertLess(min(d, 360.0 - d), 1e-6, msg=node_id)

    def test_state_repeats_after_one_catalog_period(self):
        for node_id, el in orbiting_nodes().items():
            a = kepler.semi_major_axis_km(el)
            r0, v0 = kepler.node_state(el, 100.0)
            r1, v1 = kepler.node_state(el, 100.0 + el["period_hours"])
            self.assertLess(norm(sub(r1, r0)) / a, 1e-9, msg=node_id)
            self.assertLess(norm(sub(v1, v0)) / norm(v0), 1e-9, msg=node_id)
            rh, _ = kepler.node_state(el, 100.0 + 0.5 * el["period_hours"])
            self.assertGreater(norm(sub(rh, r0)) / a, 1.0, msg=node_id)

    def test_period_check(self):
        chk = kepler.period_check(NODES["leo_return"])
        self.assertEqual(chk["period_hours"], 1.544)
        self.assertAlmostEqual(chk["kepler_period_hours"],
                               2 * math.pi * math.sqrt(6778.0 ** 3 / MU_E) / 3600.0)
        self.assertAlmostEqual(chk["kepler_period_hours"], 1.5426, delta=1e-4)
        self.assertAlmostEqual(chk["diff_hours"], 1.544 - chk["kepler_period_hours"])
        self.assertLess(abs(chk["rel_diff"]), 2e-3)
        # The catalog periods are rounded, not derived: the Earth shells are
        # within 0.1 % of Kepler's third law and the worst node, low_mars_orbit,
        # is 1.2 % off. Position follows the catalog figure regardless.
        for node_id in EARTH_SHELLS:
            self.assertLess(abs(kepler.period_check(NODES[node_id])["rel_diff"]), 1e-3,
                            msg=node_id)
        worst = max(orbiting_nodes().items(),
                    key=lambda kv: abs(kepler.period_check(kv[1])["rel_diff"]))
        self.assertEqual(worst[0], "low_mars_orbit")
        self.assertAlmostEqual(kepler.period_check(worst[1])["rel_diff"], 0.012, delta=0.001)
        # a Lagrange-point frame has no mu to check against
        self.assertIsNone(kepler.period_check(NODES["lunar_gateway"])["kepler_period_hours"])

    def test_nodes_that_cannot_be_propagated(self):
        with self.assertRaises(ValueError):          # Lagrange-point parent
            kepler.node_state(NODES["lunar_gateway"], 0.0)
        with self.assertRaises(ValueError):          # zero period: a lunar ground site
            kepler.node_state(NODES["shackleton_rim"], 0.0)
        self.assertTrue(kepler.is_surface_site(NODES["earth_baja"]))
        self.assertTrue(kepler.is_surface_site(NODES["earth"]))
        self.assertTrue(kepler.is_surface_site(NODES["shackleton_rim"]))
        self.assertFalse(kepler.is_surface_site(NODES["leo_return"]))
        self.assertFalse(kepler.is_surface_site(NODES["llo_depot"]))
        self.assertFalse(kepler.is_surface_site(NODES["mars"]))


class SnapshotAgreement(unittest.TestCase):
    """node_state against the server's own state_vector in the saved catalog."""

    def setUp(self):
        self.t = CATALOG["sim_hours"]
        self.raw = {n["id"]: n for n in CATALOG["nodes"]}

    def test_velocity_matches_for_every_orbiting_node(self):
        for node_id, el in orbiting_nodes().items():
            _, v = kepler.node_state(el, self.t)
            served = self.raw[node_id]["state_vector"]["vel_kms"]
            self.assertLess(norm(sub(kepler.to_server_axes(v), served)), 1e-9, msg=node_id)

    def test_heliocentric_position_matches_for_sun_parent_nodes(self):
        checked = 0
        for node_id, el in orbiting_nodes().items():
            if el["parent"] != "sun":
                continue
            r, _ = kepler.node_state(el, self.t)
            served = self.raw[node_id]["state_vector"]["pos_km"]
            self.assertLess(norm(sub(kepler.to_server_axes(r), served)), 1e-3, msg=node_id)
            checked += 1
        self.assertGreaterEqual(checked, 15)

    def test_relative_position_matches_within_a_parent_frame(self):
        # pos_km is heliocentric, so compare node-to-node differences.
        for group in (EARTH_SHELLS, ("low_mars_orbit", "mars_phobos", "mars_deimos"),
                      ("jupiter_io", "jupiter_europa", "jupiter_callisto")):
            ref = group[0]
            r_ref, _ = kepler.node_state(NODES[ref], self.t)
            p_ref = self.raw[ref]["state_vector"]["pos_km"]
            for node_id in group[1:]:
                r, _ = kepler.node_state(NODES[node_id], self.t)
                mine = kepler.to_server_axes(sub(r, r_ref))
                served = sub(self.raw[node_id]["state_vector"]["pos_km"], p_ref)
                self.assertLess(norm(sub(mine, served)), 1e-3, msg=node_id)


class LambertSolver(unittest.TestCase):
    R1, R2 = 6778.0, 42164.0

    def hohmann(self):
        at = 0.5 * (self.R1 + self.R2)
        vp = math.sqrt(MU_E * (2 / self.R1 - 1 / at))
        va = math.sqrt(MU_E * (2 / self.R2 - 1 / at))
        tof = math.pi * math.sqrt(at ** 3 / MU_E)
        return vp, va, tof

    def test_reproduces_a_hohmann_transfer(self):
        vp, va, tof = self.hohmann()
        th = math.radians(179.5)
        r1 = (self.R1, 0.0, 0.0)
        r2 = (self.R2 * math.cos(th), self.R2 * math.sin(th), 0.0)
        v1, v2 = lambert.lambert(r1, r2, tof, MU_E)
        self.assertAlmostEqual(norm(v1) / vp, 1.0, delta=0.01)
        self.assertAlmostEqual(norm(v2) / va, 1.0, delta=0.01)
        self.assertEqual(v1[2], 0.0)
        self.assertGreater(v1[1], 0.0)                       # counter-clockwise
        # total burn from and into circular orbits, against the textbook sum
        vc1 = (0.0, math.sqrt(MU_E / self.R1), 0.0)
        s = math.sqrt(MU_E / self.R2)
        vc2 = (-s * math.sin(th), s * math.cos(th), 0.0)
        dv = norm(sub(v1, vc1)) + norm(sub(vc2, v2))
        ideal = (vp - vc1[1]) + (s - va)
        self.assertAlmostEqual(ideal, 3.855, delta=0.001)
        self.assertAlmostEqual(dv / ideal, 1.0, delta=0.01)
        self.assertGreaterEqual(dv, ideal - 1e-9)            # Hohmann is the floor

    def test_quarter_circle(self):
        R = 7000.0
        vc = math.sqrt(MU_E / R)
        quarter = 0.5 * math.pi * math.sqrt(R ** 3 / MU_E)
        v1, v2 = lambert.lambert((R, 0.0, 0.0), (0.0, R, 0.0), quarter, MU_E)
        for got, want in zip(v1 + v2, (0.0, vc, 0.0, -vc, 0.0, 0.0)):
            self.assertAlmostEqual(got, want, delta=1e-9)

    def test_ninety_degree_transfer_lands_on_r2(self):
        r1 = (7000.0, 0.0, 0.0)
        r2 = (0.0, 12000.0 * math.cos(0.35), 12000.0 * math.sin(0.35))
        self.assertAlmostEqual(math.degrees(lambert.transfer_angle(r1, r2)), 90.0)
        for dt_s, long_way in ((3000.0, False), (5400.0, False), (14400.0, True)):
            v1, v2 = lambert.lambert(r1, r2, dt_s, MU_E, long_way)
            r_end, v_end = rk4_two_body(r1, v1, dt_s, MU_E, int(dt_s))
            self.assertLess(norm(sub(r_end, r2)), 1.0, msg="dt=%r long=%r" % (dt_s, long_way))
            self.assertLess(norm(sub(v_end, v2)), 1e-3)
            # the long way goes round the other side of the plane normal
            swept_positive = sum(a * b for a, b in zip(cross(r1, v1), cross(r1, r2))) > 0
            self.assertEqual(swept_positive, not long_way)

    def test_hyperbolic_transfer_lands_on_r2(self):
        r1, r2 = (7000.0, 0.0, 0.0), (0.0, 42000.0, 3000.0)
        v1, v2 = lambert.lambert(r1, r2, 3600.0, MU_E)
        self.assertGreater(0.5 * norm(v1) ** 2 - MU_E / 7000.0, 0.0)   # unbound
        r_end, _ = rk4_two_body(r1, v1, 3600.0, MU_E, 3600)
        self.assertLess(norm(sub(r_end, r2)), 1.0)

    def test_returns_none_instead_of_garbage(self):
        _, _, tof = self.hohmann()
        r1 = (self.R1, 0.0, 0.0)
        for long_way in (False, True):
            self.assertIsNone(lambert.lambert(r1, (-self.R2, 0.0, 0.0), tof, MU_E, long_way))
            self.assertIsNone(lambert.lambert(r1, (9000.0, 0.0, 0.0), tof, MU_E, long_way))
            self.assertIsNone(lambert.lambert(r1, (0.0, 0.0, 0.0), tof, MU_E, long_way))
            self.assertIsNone(lambert.lambert(r1, (0.0, 9000.0, 0.0), 0.0, MU_E, long_way))
            self.assertIsNone(lambert.lambert(r1, (0.0, 9000.0, 0.0), -5.0, MU_E, long_way))
        # one second the long way round is not a transfer anyone can fly
        self.assertIsNone(lambert.lambert(r1, (0.0, 42000.0, 0.0), 1.0, MU_E, True))

    def test_stays_accurate_right_up_to_the_180_degree_cutoff(self):
        vp, _, tof = self.hohmann()
        for eps in (1e-2, 1e-4, 1e-6):
            th = math.pi - eps
            r2 = (self.R2 * math.cos(th), self.R2 * math.sin(th), 0.0)
            v1, _ = lambert.lambert((self.R1, 0.0, 0.0), r2, tof, MU_E)
            self.assertAlmostEqual(norm(v1) / vp, 1.0, delta=2 * eps + 1e-9)

    def test_transfer_cost_fields(self):
        src, dst = NODES["leo_freeflyer"], NODES["geo_ring"]
        c = lambert.transfer_cost(src, dst, kepler.tick_to_hours(1730), 5.1, MU_E)
        self.assertAlmostEqual(c["dv_total_kms"], c["dv_depart_kms"] + c["dv_arrive_kms"])
        self.assertAlmostEqual(c["dv_total_kms"], 4.157, delta=0.01)
        self.assertIn(c["way"], ("short", "long"))
        both = [x for x in (c["dv_short_kms"], c["dv_long_kms"]) if x is not None]
        self.assertAlmostEqual(c["dv_total_kms"], min(both))
        self.assertEqual(c["dv_total_kms"], c["dv_%s_kms" % c["way"]])
        self.assertTrue(c["prograde"])
        self.assertTrue(0.0 < c["transfer_angle_deg"] < 360.0)
        self.assertEqual(c["way"] == "short", c["transfer_angle_deg"] < 180.0)
        # the cost is what an independent recomputation from the states gives
        r1, v1 = kepler.node_state(src, kepler.tick_to_hours(1730))
        r2, v2 = kepler.node_state(dst, kepler.tick_to_hours(1730) + 5.1)
        t1, t2 = lambert.lambert(r1, r2, 5.1 * 3600.0, MU_E, c["way"] == "long")
        self.assertAlmostEqual(norm(sub(t1, v1)), c["dv_depart_kms"])
        self.assertAlmostEqual(norm(sub(v2, t2)), c["dv_arrive_kms"])
        r_end, _ = rk4_two_body(r1, t1, 5.1 * 3600.0, MU_E, 18360)
        self.assertLess(norm(sub(r_end, r2)), 1.0)


class WindowFinder(unittest.TestCase):
    # The full scans (ticks 1500..2099, tof 3.0..11.0 h step 0.1) put the best
    # window at these ticks; the tests scan 20 ticks around each to stay fast.
    def test_regression_leo_return_to_geo(self):
        best = windows.best_windows("leo_return", "geo_ring", 1825, 20, 3.0, 11.0, 0.1,
                                    nodes=NODES, top=1)[0]
        self.assertAlmostEqual(best["dv_total_kms"], 4.810, delta=0.01)
        self.assertEqual(best["tick"], 1835)
        self.assertAlmostEqual(best["tof_hours"], 5.0)
        self.assertAlmostEqual(best["depart_hours"], 1835 * 8.64)

    def test_regression_leo_freeflyer_to_geo(self):
        best = windows.best_windows("leo_freeflyer", "geo_ring", 1720, 20, 3.0, 11.0, 0.1,
                                    top=1)[0]
        self.assertAlmostEqual(best["dv_total_kms"], 4.157, delta=0.01)
        self.assertEqual(best["tick"], 1730)
        self.assertAlmostEqual(best["tof_hours"], 5.1)

    def test_result_shape_and_order(self):
        rows = windows.best_windows("leo_freeflyer", "geo_ring", 1725, 12, 4.0, 7.0, 0.5,
                                    nodes=NODES, top=5)
        self.assertEqual(len(rows), 5)
        totals = [w["dv_total_kms"] for w in rows]
        self.assertEqual(totals, sorted(totals))
        self.assertEqual(len(set(w["tick"] for w in rows)), 5)      # one row per tick
        for w in rows:
            for key in ("tick", "depart_hours", "tof_hours", "dv_total_kms",
                        "dv_depart_kms", "dv_arrive_kms"):
                self.assertIn(key, w)
            self.assertTrue(1725 <= w["tick"] < 1737)
            self.assertAlmostEqual(w["depart_hours"], w["tick"] * 8.64)
            self.assertTrue(4.0 <= w["tof_hours"] <= 7.0)
            self.assertAlmostEqual(w["dv_total_kms"], w["dv_depart_kms"] + w["dv_arrive_kms"])
            again = lambert.transfer_cost(NODES["leo_freeflyer"], NODES["geo_ring"],
                                          w["depart_hours"], w["tof_hours"], MU_E)
            self.assertAlmostEqual(again["dv_total_kms"], w["dv_total_kms"])
        everything = windows.best_windows("leo_freeflyer", "geo_ring", 1725, 12, 4.0, 7.0,
                                          0.5, nodes=NODES, top=None)
        self.assertEqual(len(everything), 12)
        self.assertEqual(everything[:5], rows)

    def test_tof_grid_includes_both_ends(self):
        grid = windows.tof_grid(3.0, 11.0, 0.1)
        self.assertEqual(len(grid), 81)
        self.assertEqual((grid[0], grid[20], grid[-1]), (3.0, 5.0, 11.0))

    def test_parent_mismatch_raises(self):
        for src, dst in (("leo_return", "lunar_gateway"), ("leo_return", "low_mars_orbit"),
                         ("geo_ring", "nea_bennu"), ("llo_depot", "geo_ring")):
            with self.assertRaises(ValueError) as ctx:
                windows.best_windows(src, dst, 1500, 2, 3.0, 11.0, 1.0, nodes=NODES)
            self.assertIn("same parent", str(ctx.exception))
            self.assertIn(src, str(ctx.exception))

    def test_other_refusals(self):
        bad = [
            ("leo_return", "no_such_node", 3.0, 11.0, 1.0),     # unknown node
            ("leo_return", "leo_return", 3.0, 11.0, 1.0),       # same node
            ("earth_baja", "leo_return", 3.0, 11.0, 1.0),       # a launch, not a transfer
            ("leo_return", "geo_ring", 0.5, 11.0, 1.0),         # server minimum is 1 h
            ("leo_return", "geo_ring", 3.0, 200001.0, 1.0),     # server maximum
            ("leo_return", "geo_ring", 3.0, 11.0, 0.0),         # no step
            ("leo_return", "geo_ring", 11.0, 3.0, 1.0),         # empty range
        ]
        for src, dst, lo, hi, step in bad:
            with self.assertRaises(ValueError, msg=(src, dst, lo, hi, step)):
                windows.best_windows(src, dst, 1500, 2, lo, hi, step, nodes=NODES)

    def test_works_in_another_parent_frame(self):
        rows = windows.best_windows("low_mars_orbit", "mars_phobos", 0, 10, 1.4, 4.6, 0.2,
                                    nodes=NODES, top=3)
        ref = windows.hohmann_reference(NODES["low_mars_orbit"], NODES["mars_phobos"],
                                        kepler.MU["mars"])
        self.assertEqual(len(rows), 3)
        self.assertGreater(rows[0]["dv_total_kms"], 0.9 * ref["dv_total_kms"])
        self.assertLess(rows[0]["dv_total_kms"], 3.0 * ref["dv_total_kms"])

    def test_hohmann_reference(self):
        geo = NODES["geo_ring"]
        for src, by_inc, tof_h in (("leo_return", 4.820, 5.29), ("leo_freeflyer", 4.163, 5.32)):
            ref = windows.hohmann_reference(NODES[src], geo, MU_E)
            self.assertAlmostEqual(ref["dv_total_delta_inc_kms"], by_inc, delta=0.001)
            self.assertAlmostEqual(ref["tof_hours"], tof_h, delta=0.005)
            self.assertAlmostEqual(ref["dv_total_kms"], ref["dv_depart_kms"] + ref["dv_arrive_kms"])
            self.assertAlmostEqual(ref["delta_inc_deg"], NODES[src]["inc_deg"] - 0.2)
            # the planes' nodes are not aligned, so the true turn is a bit larger
            self.assertGreater(ref["plane_change_deg"], ref["delta_inc_deg"])
            self.assertLess(ref["plane_change_deg"], NODES[src]["inc_deg"] + 0.2)
            self.assertGreater(ref["dv_total_kms"], ref["dv_total_delta_inc_kms"])
            self.assertLess(ref["dv_total_kms"], ref["dv_total_delta_inc_kms"] + 0.02)
            # going back down costs the same, with the burns swapped
            back = windows.hohmann_reference(geo, NODES[src], MU_E)
            self.assertAlmostEqual(back["dv_total_kms"], ref["dv_total_kms"])
            self.assertAlmostEqual(back["dv_depart_kms"], ref["dv_arrive_kms"])
            self.assertAlmostEqual(back["tof_hours"], ref["tof_hours"])
        self.assertAlmostEqual(windows.hohmann_reference(NODES["leo_freeflyer"], geo, MU_E)
                               ["plane_change_deg"], 28.67, delta=0.01)

    def test_hohmann_reference_coplanar_textbook(self):
        a = {"a": 6778.0, "inc_deg": 10.0, "lon_asc_node_deg": 30.0, "parent": "earth"}
        b = {"a": 42164.0, "inc_deg": 10.0, "lon_asc_node_deg": 30.0, "parent": "earth"}
        ref = windows.hohmann_reference(a, b, MU_E)
        self.assertAlmostEqual(ref["plane_change_deg"], 0.0, delta=1e-6)
        self.assertAlmostEqual(ref["dv_depart_kms"], 2.398, delta=0.001)
        self.assertAlmostEqual(ref["dv_arrive_kms"], 1.457, delta=0.001)
        self.assertAlmostEqual(ref["tof_hours"], 5.29, delta=0.005)

    def test_best_window_is_close_to_the_reference(self):
        best = windows.best_windows("leo_freeflyer", "geo_ring", 1728, 5, 4.5, 6.0, 0.1,
                                    nodes=NODES, top=1)[0]
        ref = windows.hohmann_reference(NODES["leo_freeflyer"], NODES["geo_ring"], MU_E)
        self.assertAlmostEqual(best["dv_total_kms"] / ref["dv_total_kms"], 1.0, delta=0.02)

    def test_default_tof_range_brackets_the_hohmann_time(self):
        lo, hi, step = windows.default_tof_range(5.317)
        self.assertEqual((lo, hi, step), (3.2, 11.2, 0.1))
        lo, hi, step = windows.default_tof_range(0.9)
        self.assertGreaterEqual(lo, windows.TOF_MIN_H)


class LaunchGeometry(unittest.TestCase):
    def test_baja_is_the_catalog_spaceport(self):
        self.assertEqual((BAJA["lat_deg"], BAJA["min_azimuth_deg"], BAJA["max_azimuth_deg"]),
                         (30.97, 80.0, 200.0))

    def test_azimuths_for_inclination(self):
        both = launch_geometry.azimuths_for_inclination(51.64, 30.97)
        self.assertEqual(len(both), 2)
        self.assertAlmostEqual(both[0], 46.37, delta=0.005)
        self.assertAlmostEqual(both[1], 133.63, delta=0.005)
        polar = launch_geometry.azimuths_for_inclination(97.6, 30.97)
        self.assertAlmostEqual(polar[0], 188.87, delta=0.005)
        self.assertAlmostEqual(polar[1], 351.13, delta=0.005)
        self.assertEqual(launch_geometry.azimuths_for_inclination(28.5, 30.97), [])
        self.assertEqual(launch_geometry.azimuths_for_inclination(2.5, 30.97), [])
        self.assertEqual(launch_geometry.azimuths_for_inclination(170.0, 30.97), [])
        east = launch_geometry.azimuths_for_inclination(30.97, 30.97)
        self.assertEqual(len(east), 1)
        self.assertAlmostEqual(east[0], 90.0, delta=1e-4)
        for az in both + polar:
            want = 51.64 if az in both else 97.6
            self.assertAlmostEqual(launch_geometry.achieved_inclination(30.97, az), want,
                                   delta=1e-9)

    def test_achieved_inclination(self):
        self.assertAlmostEqual(launch_geometry.achieved_inclination(30.97, 90.0), 30.97)
        self.assertAlmostEqual(launch_geometry.achieved_inclination(30.97, 133.63), 51.64,
                               delta=0.005)
        self.assertAlmostEqual(launch_geometry.achieved_inclination(30.97, 188.87), 97.6,
                               delta=0.005)
        self.assertAlmostEqual(launch_geometry.achieved_inclination(0.0, 0.0), 90.0)
        self.assertAlmostEqual(launch_geometry.achieved_inclination(0.0, 270.0), 180.0)

    def test_azimuth_in_corridor(self):
        self.assertAlmostEqual(launch_geometry.azimuth_in_corridor(BAJA, 51.64), 133.63,
                               delta=0.005)
        self.assertAlmostEqual(launch_geometry.azimuth_in_corridor(BAJA, 97.6), 188.87,
                               delta=0.005)
        self.assertIsNone(launch_geometry.azimuth_in_corridor(BAJA, 28.5))
        self.assertIsNone(launch_geometry.azimuth_in_corridor(BAJA, 2.5))
        # reachable in principle, but both azimuths are outside this corridor
        narrow = {"lat_deg": 30.97, "min_azimuth_deg": 80.0, "max_azimuth_deg": 120.0}
        self.assertIsNone(launch_geometry.azimuth_in_corridor(narrow, 51.64))
        # a corridor that starts west of north: the answer is the number the
        # server will find inside [min, max], here negative
        north = {"lat_deg": 60.0, "min_azimuth_deg": -20.0, "max_azimuth_deg": 95.0}
        az = launch_geometry.azimuth_in_corridor(north, 97.6)
        self.assertAlmostEqual(az, -15.34, delta=0.005)
        self.assertAlmostEqual(launch_geometry.achieved_inclination(60.0, az), 97.6)

    def test_plane_change_and_rotation(self):
        self.assertAlmostEqual(launch_geometry.plane_change_dv_ms(7579.7, 30.97, 28.5),
                               326.7, delta=0.1)
        self.assertAlmostEqual(launch_geometry.plane_change_dv_ms(7579.7, 28.5, 30.97),
                               326.7, delta=0.1)
        self.assertEqual(launch_geometry.plane_change_dv_ms(7579.7, 51.64, 51.64), 0.0)
        self.assertAlmostEqual(launch_geometry.plane_change_dv_ms(1000.0, 0.0, 60.0), 1000.0)
        self.assertAlmostEqual(launch_geometry.rotational_assist_ms(30.97, 90.0), 398.8,
                               delta=0.05)
        self.assertAlmostEqual(launch_geometry.rotational_assist_ms(30.97, 133.63), 288.7,
                               delta=0.05)
        self.assertAlmostEqual(launch_geometry.rotational_assist_ms(0.0, 90.0), 465.1)
        self.assertLess(launch_geometry.rotational_assist_ms(30.97, 188.87), 0.0)

    def test_plan_launch_known_answers_from_baja(self):
        plan = launch_geometry.plan_launch(BAJA, NODES["leo_return"])
        self.assertTrue(plan["direct"])
        self.assertAlmostEqual(plan["azimuth_deg"], 133.63, delta=0.005)
        self.assertAlmostEqual(plan["achieved_inc_deg"], 51.64)
        self.assertEqual(plan["plane_change_deg"], 0.0)
        self.assertEqual(plan["plane_change_dv_ms"], 0.0)

        plan = launch_geometry.plan_launch(BAJA, NODES["sso_polar"])
        self.assertTrue(plan["direct"])
        self.assertAlmostEqual(plan["azimuth_deg"], 188.87, delta=0.005)
        self.assertEqual(plan["plane_change_dv_ms"], 0.0)

        plan = launch_geometry.plan_launch(BAJA, NODES["leo_freeflyer"])
        self.assertFalse(plan["direct"])
        self.assertEqual(plan["azimuth_deg"], 90.0)
        self.assertAlmostEqual(plan["achieved_inc_deg"], 30.97)
        self.assertAlmostEqual(plan["plane_change_deg"], 2.47, delta=0.001)
        self.assertAlmostEqual(plan["plane_change_dv_ms"], 327.0, delta=1.0)
        self.assertAlmostEqual(plan["v_orb_ms"], 7579.7, delta=0.1)       # 560 km shell

        plan = launch_geometry.plan_launch(BAJA, NODES["leo_equatorial"])
        self.assertFalse(plan["direct"])
        self.assertEqual(plan["azimuth_deg"], 90.0)
        self.assertAlmostEqual(plan["plane_change_deg"], 28.47, delta=0.001)
        self.assertAlmostEqual(plan["plane_change_dv_ms"], 3770.0, delta=10.0)
        self.assertAlmostEqual(plan["rotational_assist_ms"], 398.8, delta=0.05)

    def test_plan_launch_accepts_an_altitude(self):
        by_alt = launch_geometry.plan_launch(BAJA, {"inc_deg": 28.5, "alt_km": 560.0})
        by_a = launch_geometry.plan_launch(BAJA, NODES["leo_freeflyer"])
        self.assertAlmostEqual(by_alt["plane_change_dv_ms"], by_a["plane_change_dv_ms"])
        with self.assertRaises(ValueError):
            launch_geometry.plan_launch(BAJA, {"inc_deg": 28.5})

    def test_plan_launch_uses_the_corridor_edge_when_that_is_closest(self):
        narrow = {"lat_deg": 30.97, "min_azimuth_deg": 80.0, "max_azimuth_deg": 120.0}
        plan = launch_geometry.plan_launch(narrow, NODES["leo_return"])
        self.assertFalse(plan["direct"])
        self.assertEqual(plan["azimuth_deg"], 120.0)
        self.assertAlmostEqual(plan["achieved_inc_deg"], 42.05, delta=0.01)
        self.assertAlmostEqual(plan["plane_change_deg"], 9.59, delta=0.01)
        # and no azimuth in the corridor does better
        for k in range(401):
            az = 80.0 + 0.1 * k
            miss = abs(launch_geometry.achieved_inclination(30.97, az) - 51.64)
            self.assertGreaterEqual(miss, plan["plane_change_deg"] - 1e-9)

    def test_every_catalog_spaceport_gets_an_in_corridor_plan(self):
        for port in launch_geometry.load_spaceports().values():
            for shell in EARTH_SHELLS[:4]:
                plan = launch_geometry.plan_launch(port, NODES[shell])
                self.assertGreaterEqual(plan["azimuth_deg"], port["min_azimuth_deg"] - 1e-9)
                self.assertLessEqual(plan["azimuth_deg"], port["max_azimuth_deg"] + 1e-9)
                self.assertAlmostEqual(
                    launch_geometry.achieved_inclination(port["lat_deg"], plan["azimuth_deg"]),
                    plan["achieved_inc_deg"], delta=1e-7)
                self.assertEqual(plan["direct"], plan["plane_change_deg"] == 0.0)


class Budget(unittest.TestCase):
    def test_tsiolkovsky(self):
        # 455 s * 9.80665 = 4462.02575 m/s; * ln 2 = 3092.84 m/s
        self.assertAlmostEqual(budget.tsiolkovsky_dv_ms(455.0, 10.0, 5.0), 3092.84, delta=0.01)
        self.assertEqual(budget.tsiolkovsky_dv_ms(455.0, 7.0, 7.0), 0.0)
        # e-fold of mass gives exactly one exhaust velocity
        self.assertAlmostEqual(budget.tsiolkovsky_dv_ms(378.0, math.e, 1.0), 378.0 * 9.80665)
        with self.assertRaises(ValueError):
            budget.tsiolkovsky_dv_ms(455.0, 5.0, 10.0)
        with self.assertRaises(ValueError):
            budget.tsiolkovsky_dv_ms(455.0, 5.0, 0.0)

    def test_propellant_for_dv(self):
        self.assertAlmostEqual(budget.propellant_for_dv_t(455.0, 10.0, 3092.84), 5.0, delta=1e-5)
        # 378 s: ve = 3706.91 m/s; 100 t * (1 - exp(-3000 / 3706.91)) = 55.48 t
        self.assertAlmostEqual(budget.propellant_for_dv_t(378.0, 100.0, 3000.0), 55.48, delta=0.01)
        self.assertEqual(budget.propellant_for_dv_t(378.0, 100.0, 0.0), 0.0)
        with self.assertRaises(ValueError):
            budget.propellant_for_dv_t(378.0, 100.0, -1.0)

    def test_the_two_are_inverses(self):
        for isp, m0, dv in ((342.0, 520.0, 1234.0), (455.0, 120.0, 4157.0), (2900.0, 30.0, 9000.0)):
            prop = budget.propellant_for_dv_t(isp, m0, dv)
            self.assertAlmostEqual(budget.tsiolkovsky_dv_ms(isp, m0, m0 - prop), dv, delta=1e-6)

    def test_can_afford(self):
        # dry 4 + payload 1 = 5 t burnout, 5 t propellant: 3092.84 m/s on board
        self.assertAlmostEqual(budget.can_afford(455.0, 4.0, 5.0, 1.0, 3000.0), 92.84, delta=0.01)
        self.assertAlmostEqual(budget.can_afford(455.0, 4.0, 5.0, 1.0, 3200.0), -107.16, delta=0.01)
        self.assertAlmostEqual(budget.can_afford(455.0, 4.0, 0.0, 1.0, 10.0), -10.0)
        # more payload, less margin
        self.assertLess(budget.can_afford(455.0, 4.0, 5.0, 2.0, 3000.0),
                        budget.can_afford(455.0, 4.0, 5.0, 1.0, 3000.0))

    def test_oberth(self):
        v_circ = math.sqrt(MU_E / 6778.0)
        self.assertAlmostEqual(budget.oberth_dv_kms(0.0, MU_E, 6778.0),
                               (math.sqrt(2.0) - 1.0) * v_circ)
        self.assertAlmostEqual(budget.oberth_dv_kms(0.0, MU_E, 6778.0), 3.176, delta=0.001)
        self.assertAlmostEqual(budget.oberth_dv_kms(3.0, MU_E, 6778.0),
                               math.sqrt(9.0 + 2.0 * v_circ ** 2) - v_circ)


if __name__ == "__main__":
    unittest.main()
