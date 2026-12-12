"""Launch azimuth, achieved inclination and plane-change cost from a spaceport.

PHYSICS_SPEC section 2 (docs/docs_physics.txt):

    cos(inc_achieved) = cos(lat) * sin(az)
    v_rot    = 465.1 * cos(lat) * sin(az)                    (m/s)
    dv_plane = 2 * v_orb * sin(|inc_achieved - inc_target| / 2)

Azimuth is measured from north through east (90 = due east). A spaceport is a
dict with lat_deg, min_azimuth_deg and max_azimuth_deg, as in the catalog's
`earth_spaceports[]`. Some catalog corridors start below zero (for example
-20..115); azimuths are returned as the number that lies inside
[min_azimuth_deg, max_azimuth_deg], since that is the range the server checks.

Stdlib only; run with `python3 -I`.
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from kepler import MU, load_catalog  # noqa: E402

EARTH_ROT_EQUATOR_MS = 465.1
EARTH_RADIUS_KM = 6378.0        # shell table: 400 km altitude <-> a = 6,778 km
_EPS = 1e-9


def load_spaceports(catalog_path=None):
    """{spaceport_id: spaceport dict} from the saved catalog."""
    return {s["id"]: s for s in load_catalog(catalog_path)["earth_spaceports"]}


def achieved_inclination(lat_deg, az_deg):
    """Direct-ascent inclination in degrees, 0..180 (above 90 is retrograde)."""
    c = math.cos(math.radians(lat_deg)) * math.sin(math.radians(az_deg))
    return math.degrees(math.acos(max(-1.0, min(1.0, c))))


def azimuths_for_inclination(inc_deg, lat_deg):
    """Azimuths in [0, 360) that reach inc_deg directly from lat_deg.

    Two branches (az and 180 - az), one when they coincide at due east/west,
    and an empty list when the inclination is below the site latitude (or
    above 180 - latitude) and so cannot be reached without a plane change.
    """
    cl = math.cos(math.radians(lat_deg))
    if cl <= 0.0:
        return []
    s = math.cos(math.radians(inc_deg)) / cl
    if abs(s) > 1.0 + _EPS:
        return []
    s = max(-1.0, min(1.0, s))
    az = math.degrees(math.asin(s))
    out = []
    for cand in (az % 360.0, (180.0 - az) % 360.0):
        if all(abs(cand - o) > 1e-7 for o in out):
            out.append(cand)
    return sorted(out)


def _into_corridor(spaceport, az_deg):
    """az_deg shifted by whole turns into [min, max], or None if it is outside."""
    lo = float(spaceport["min_azimuth_deg"])
    hi = float(spaceport["max_azimuth_deg"])
    k = math.ceil((lo - az_deg - _EPS) / 360.0)
    cand = az_deg + 360.0 * k
    if cand <= hi + _EPS:
        return min(max(cand, lo), hi)
    return None


def azimuth_in_corridor(spaceport, inc_deg):
    """The azimuth inside the spaceport's corridor that reaches inc_deg, or None.

    When both branches are allowed, the first in compass order is returned;
    they have the same rotational assist.
    """
    for az in azimuths_for_inclination(inc_deg, spaceport["lat_deg"]):
        usable = _into_corridor(spaceport, az)
        if usable is not None:
            return usable
    return None


def plane_change_dv_ms(v_orb_ms, inc_a_deg, inc_b_deg):
    return 2.0 * v_orb_ms * math.sin(math.radians(abs(inc_a_deg - inc_b_deg)) / 2.0)


def rotational_assist_ms(lat_deg, az_deg):
    return (EARTH_ROT_EQUATOR_MS * math.cos(math.radians(lat_deg))
            * math.sin(math.radians(az_deg)))


def _shell_radius_km(shell):
    if shell.get("a") is not None:
        return float(shell["a"])
    for key, scale in (("alt_km", 1.0), ("altitude_km", 1.0), ("alt_m", 1e-3)):
        if shell.get(key) is not None:
            return EARTH_RADIUS_KM + float(shell[key]) * scale
    raise ValueError("shell needs 'a' (km) or 'alt_km' to size the plane change")


def plan_launch(spaceport, shell):
    """Azimuth and plane-change bill for launching from spaceport into shell.

    `shell` is a catalog node's orbital elements (inc_deg and a in km), or any
    dict with inc_deg and alt_km. If the inclination is reachable inside the
    corridor the plane change is zero; otherwise the in-corridor azimuth with
    the smallest |inc_achieved - inc_target| is used and the difference is
    priced at the shell's circular speed.

    Returns azimuth_deg, achieved_inc_deg, target_inc_deg, plane_change_deg,
    plane_change_dv_ms, v_orb_ms, rotational_assist_ms and direct (bool).
    """
    lat = float(spaceport["lat_deg"])
    inc = float(shell["inc_deg"])
    v_orb_ms = math.sqrt(MU["earth"] / _shell_radius_km(shell)) * 1000.0

    az = azimuth_in_corridor(spaceport, inc)
    direct = az is not None
    if direct:
        achieved = inc
    else:
        # |inc(az) - target| has no zero inside the corridor, so its minimum is
        # at a corridor end or where inc(az) turns around (due east / due west).
        lo = float(spaceport["min_azimuth_deg"])
        hi = float(spaceport["max_azimuth_deg"])
        cands = [lo, hi]
        for turn in (90.0, 270.0):
            inside = _into_corridor(spaceport, turn)
            if inside is not None:
                cands.append(inside)
        az = min(cands, key=lambda c: (abs(achieved_inclination(lat, c) - inc), c))
        achieved = achieved_inclination(lat, az)
    change = abs(achieved - inc)
    return {
        "azimuth_deg": az,
        "achieved_inc_deg": achieved,
        "target_inc_deg": inc,
        "plane_change_deg": change,
        "plane_change_dv_ms": plane_change_dv_ms(v_orb_ms, achieved, inc),
        "v_orb_ms": v_orb_ms,
        "rotational_assist_ms": rotational_assist_ms(lat, az),
        "direct": direct,
    }
