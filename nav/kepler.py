"""Keplerian node propagation from the catalog's orbital elements.

PHYSICS_SPEC section 3 (docs/docs_physics.txt):

    M(t) = M_0 + 2*pi * t_hours / T_hours,   t_hours = tick * 8.64
    E - e*sin(E) = M
    x_p = a*(cos(E) - e),  y_p = a*sqrt(1 - e^2)*sin(E)
    rotate by arg_periapsis, inc, lon_asc_node

What the saved catalog snapshot (docs/api/catalog.json, tick 277) adds, checked
to machine precision against every node's `state_vector` for the sun, earth,
mars and jupiter frames (tests/test_nav.py::SnapshotAgreement):

  * the POSITION phase uses the catalog's `period_hours`, exactly as M(t) says;
  * the VELOCITY uses the two-body mean motion n = sqrt(mu / a^3), not
    2*pi/period_hours (the two differ by 0.09 % on leo_return and by 1.2 %
    on low_mars_orbit; `period_check` reports it per node);
  * `a` is in km, except for nodes whose parent is "sun", where it is in AU;
  * the server's axes are y-up: server (x, y, z) = ours (x, z, -y). That is a
    proper rotation, so every length, angle and delta-v here is unaffected;
    `to_server_axes` converts when a vector has to be compared with the API.
    The reference plane is the same for every parent frame, so node
    inclinations are measured from the plane of the heliocentric orbits.

States are returned in the parent's frame (z along the reference-plane normal),
km and km/s. Stdlib only; run with `python3 -I`.
"""
import json
import math
import os

SIM_HOURS_PER_TICK = 8.64
AU_KM = 149597870.7

# km^3/s^2, PHYSICS_SPEC section 1.
MU = {
    "sun": 1.32712440018e11,
    "earth": 398600.4418,
    "moon": 4904.8695,
    "mars": 42828.37,
    "jupiter": 126686534.0,
}

# Parents whose catalog `a` is in AU rather than km.
AU_PARENTS = ("sun",)

# Surface radius of a parent body, km, as the catalog's own surface nodes carry
# it in `a` ("earth" 6378.0, "moon" 1737.4) or in `radius_km` ("mars" 3389.5).
BODY_RADIUS_KM = {"earth": 6378.0, "moon": 1737.4, "mars": 3389.5}
# A node whose periapsis is within this of its parent's surface is a ground
# site (the highest catalog spaceport sits 3.6 km up), not an orbit.
SURFACE_MARGIN_KM = 50.0

TWO_PI = 2.0 * math.pi

_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_CATALOG = os.path.join(_REPO, "docs", "api", "catalog.json")


def load_catalog(catalog_path=None):
    """The saved GET /v1/catalog snapshot as a dict."""
    with open(catalog_path or DEFAULT_CATALOG) as fh:
        return json.load(fh)


def load_nodes(catalog_path=None):
    """{node_id: orbital_elements} for every catalog node that has elements."""
    out = {}
    for node in load_catalog(catalog_path)["nodes"]:
        el = node.get("orbital_elements")
        if el:
            out[node["id"]] = el
    return out


def tick_to_hours(tick):
    return tick * SIM_HOURS_PER_TICK


def mu_for(elements):
    """mu of the node's parent body, km^3/s^2. ValueError if it has none."""
    parent = elements.get("parent")
    if parent not in MU:
        raise ValueError(
            "no gravitational parameter for parent frame %r (known: %s); "
            "Lagrange-point frames are not two-body orbits"
            % (parent, ", ".join(sorted(MU))))
    return MU[parent]


def semi_major_axis_km(elements):
    a = float(elements["a"])
    if elements.get("parent") in AU_PARENTS:
        a *= AU_KM
    return a


def is_surface_site(elements):
    """True for a node that sits on its parent body rather than orbiting it.

    Spaceports, the `earth` node and the lunar sites carry elements too, but
    the snapshot shows a spaceport moving at the ground's rotation speed, not
    at the Keplerian speed those elements imply, so `node_state` is not valid
    for them and a Lambert transfer from one means nothing.
    """
    if float(elements.get("period_hours") or 0.0) <= 0.0:
        return True
    radius = BODY_RADIUS_KM.get(elements.get("parent"))
    if radius is None:
        return False
    periapsis = semi_major_axis_km(elements) * (1.0 - float(elements["e"]))
    return periapsis < radius + SURFACE_MARGIN_KM


def solve_kepler(M, e):
    """Eccentric anomaly E (rad) with E - e*sin(E) = M, for 0 <= e < 1.

    Keeps the revolution count of M, so E - e*sin(E) reproduces M itself and
    not just M mod 2*pi. Newton iteration held inside the bracket
    [M - e, M + e], which always contains the root.
    """
    if not 0.0 <= e < 1.0:
        raise ValueError("solve_kepler needs 0 <= e < 1, got %r" % (e,))
    turns = math.floor(M / TWO_PI + 0.5)
    m = M - TWO_PI * turns                      # [-pi, pi)
    if e == 0.0:
        return M
    lo, hi = m - e, m + e
    E = m + e * math.sin(m)
    if E < lo or E > hi:
        E = m
    for _ in range(100):
        f = E - e * math.sin(E) - m
        if f > 0.0:
            hi = E
        else:
            lo = E
        step = f / (1.0 - e * math.cos(E))
        nxt = E - step
        if nxt <= lo or nxt >= hi:
            nxt = 0.5 * (lo + hi)
        if abs(nxt - E) <= 1e-15 * max(1.0, abs(E)):
            E = nxt
            break
        E = nxt
    return E + TWO_PI * turns


def mean_anomaly(elements, t_hours):
    """M(t) in radians, from the catalog period (not from mu)."""
    period = float(elements.get("period_hours") or 0.0)
    if period <= 0.0:
        raise ValueError(
            "node has period_hours = %r: it is not an orbiting node "
            "(surface sites carry a zero period)" % (elements.get("period_hours"),))
    return math.radians(elements["mean_anomaly_0_deg"]) + TWO_PI * t_hours / period


def _rotate(elements, x, y):
    """Perifocal (x, y, 0) -> parent frame: Rz(lon_asc_node) Rx(inc) Rz(arg_periapsis)."""
    w = math.radians(elements["arg_periapsis_deg"])
    i = math.radians(elements["inc_deg"])
    O = math.radians(elements["lon_asc_node_deg"])
    cw, sw = math.cos(w), math.sin(w)
    ci, si = math.cos(i), math.sin(i)
    cO, sO = math.cos(O), math.sin(O)
    x1, y1 = cw * x - sw * y, sw * x + cw * y
    return (cO * x1 - sO * ci * y1, sO * x1 + cO * ci * y1, si * y1)


def node_state(elements, t_hours, mu=None):
    """(r_vec_km, v_vec_kms) of a node in its parent's frame at sim time t_hours."""
    if mu is None:
        mu = mu_for(elements)
    a = semi_major_axis_km(elements)
    e = float(elements["e"])
    E = solve_kepler(mean_anomaly(elements, t_hours), e)
    cE, sE = math.cos(E), math.sin(E)
    b_over_a = math.sqrt(1.0 - e * e)
    xp, yp = a * (cE - e), a * b_over_a * sE
    # dE/dt = n / (1 - e cos E), with the two-body n (see module docstring).
    n = math.sqrt(mu / (a * a * a))
    edot = n / (1.0 - e * cE)
    vxp, vyp = -a * sE * edot, a * b_over_a * cE * edot
    return _rotate(elements, xp, yp), _rotate(elements, vxp, vyp)


def to_server_axes(vec):
    """Our (x, y, z) with z normal to the reference plane -> the API's y-up axes."""
    return (vec[0], vec[2], -vec[1])


def period_check(elements, mu=None):
    """Compare the catalog `period_hours` with 2*pi*sqrt(a^3/mu).

    Returns period_hours, kepler_period_hours, diff_hours (catalog - Kepler)
    and rel_diff. The Kepler fields are None when the parent has no mu.
    """
    period = float(elements.get("period_hours") or 0.0)
    out = {"period_hours": period, "kepler_period_hours": None,
           "diff_hours": None, "rel_diff": None}
    if mu is None:
        mu = MU.get(elements.get("parent"))
    if mu is None:
        return out
    a = semi_major_axis_km(elements)
    kep = TWO_PI * math.sqrt(a * a * a / mu) / 3600.0
    out["kepler_period_hours"] = kep
    out["diff_hours"] = period - kep
    out["rel_diff"] = (period - kep) / kep
    return out
