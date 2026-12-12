"""Single-revolution Lambert solver (universal variables) and transfer cost.

`lambert` finds the conic through r1 and r2 with a given time of flight;
`transfer_cost` prices a node-to-node move as the two impulses

    |v1_transfer - v1_node| + |v2_node - v2_transfer|

at (depart_hours, tof_hours), which is what the server is documented to charge
("evaluates the 3D patched-conic Lambert transfer at (depart_sim_hours,
tof_hours) and computes ejection + capture burns"). The spec does not say
whether the server takes the short way, the prograde way, or the cheaper of
the two; `transfer_cost` takes the cheaper and reports both, so a caller can
see how much rides on that choice.

Stdlib only; run with `python3 -I`.
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from kepler import node_state  # noqa: E402

# Below this |sin(transfer angle)| the transfer plane is not defined by r1 and
# r2 (0, 180 or 360 degrees apart) and the solver declines to answer.
SIN_EPS = 1e-8
_Z_MAX = 4.0 * math.pi * math.pi        # one full revolution
_Z_MIN = -1024.0                        # absurdly fast hyperbola; beyond it, give up
_TOL = 1e-13


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def _norm(a):
    return math.sqrt(_dot(a, a))


def stumpff_c(z):
    if z > 1e-2:
        return (1.0 - math.cos(math.sqrt(z))) / z
    if z < -1e-2:
        return (math.cosh(math.sqrt(-z)) - 1.0) / (-z)
    return 0.5 - z / 24.0 + z * z / 720.0 - z * z * z / 40320.0 + z ** 4 / 3628800.0


def stumpff_s(z):
    if z > 1e-2:
        s = math.sqrt(z)
        return (s - math.sin(s)) / (s * s * s)
    if z < -1e-2:
        s = math.sqrt(-z)
        return (math.sinh(s) - s) / (s * s * s)
    return (1.0 / 6.0 - z / 120.0 + z * z / 5040.0 - z * z * z / 362880.0
            + z ** 4 / 39916800.0)


def transfer_angle(r1, r2):
    """Short-way angle between r1 and r2 in radians, [0, pi]."""
    return math.atan2(_norm(_cross(r1, r2)), _dot(r1, r2))


def lambert(r1, r2, dt_s, mu, long_way=False):
    """Velocities (v1, v2) of the conic from r1 to r2 in dt_s seconds, or None.

    Single revolution. `long_way=False` sweeps the angle between r1 and r2 that
    is under 180 degrees, `long_way=True` the one over 180. Returns None when
    there is no usable answer: non-positive time, a zero vector, r1 and r2
    (anti)parallel so the plane is undefined, or no root in the single-rev
    range.
    """
    if dt_s <= 0.0 or mu <= 0.0:
        return None
    R1, R2 = _norm(r1), _norm(r2)
    if R1 <= 0.0 or R2 <= 0.0:
        return None
    sin_d = _norm(_cross(r1, r2)) / (R1 * R2)
    cos_d = _dot(r1, r2) / (R1 * R2)
    if sin_d < SIN_EPS:
        return None
    # A = sin(dtheta) * sqrt(R1 R2 / (1 - cos(dtheta))) = +-sqrt(R1 R2 (1 + cos)),
    # with 1 + cos taken from sin^2 / (1 - cos) when cos is near -1.
    one_plus_cos = 1.0 + cos_d if cos_d > -0.5 else sin_d * sin_d / (1.0 - cos_d)
    A = math.sqrt(R1 * R2 * one_plus_cos)
    if long_way:
        A = -A
    target = math.sqrt(mu) * dt_s

    def evaluate(z):
        """(y, F, dF/dz) at z; F is None where y < 0 (z too low)."""
        C, S = stumpff_c(z), stumpff_s(z)
        if C <= 0.0:
            return None, None, None
        sqC = math.sqrt(C)
        y = R1 + R2 + A * (z * S - 1.0) / sqC
        if y < 0.0:
            return y, None, None
        sqy = math.sqrt(y)
        x = sqy / sqC
        F = x * x * x * S + A * sqy - target
        if y == 0.0:
            return y, F, None
        if abs(z) > 1e-2:
            dF = (x * x * x * ((C - 1.5 * S / C) / (2.0 * z) + 0.75 * S * S / C)
                  + 0.125 * A * (3.0 * S * sqy / C + A * sqC / sqy))
        else:
            dF = (math.sqrt(2.0) / 40.0 * y * sqy
                  + 0.125 * A * (sqy + A * math.sqrt(0.5 / y)))
        return y, F, dF

    # F rises monotonically with z on the single-rev branch and -> +inf as
    # z -> 4 pi^2. "Too low" means y < 0 or F < 0.
    hi = _Z_MAX
    lo = -4.0
    try:
        while True:
            y, F, _ = evaluate(lo)
            if F is None or F < 0.0:
                break
            hi = lo
            lo *= 4.0
            if lo < _Z_MIN:
                return None
        z = 0.0 if lo < 0.0 < hi else 0.5 * (lo + hi)
        y = None
        for _ in range(200):
            y, F, dF = evaluate(z)
            if F is None:
                if y is None:           # C underflowed at the top of the range
                    hi = z
                else:
                    lo = z
                nxt = 0.5 * (lo + hi)
            else:
                if abs(F) <= _TOL * target:
                    break
                if F < 0.0:
                    lo = z
                else:
                    hi = z
                nxt = z - F / dF if dF else 0.5 * (lo + hi)
                if not lo < nxt < hi:
                    nxt = 0.5 * (lo + hi)
            scale = 1e-14 * max(1.0, abs(z))
            if hi - lo <= scale or abs(nxt - z) <= scale:
                z = nxt
                y, F, dF = evaluate(z)
                break
            z = nxt
        else:
            return None
        if F is None or y is None or y <= 0.0:
            return None
        if abs(F) > 1e-6 * target:
            return None
    except (OverflowError, ZeroDivisionError, ValueError):
        return None

    f = 1.0 - y / R1
    g = A * math.sqrt(y / mu)
    gdot = 1.0 - y / R2
    if g == 0.0:
        return None
    v1 = tuple((b - f * a) / g for a, b in zip(r1, r2))
    v2 = tuple((gdot * b - a) / g for a, b in zip(r1, r2))
    return v1, v2


def _sub_norm(a, b):
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


def cost_between_states(r1, v1, r2, v2, tof_s, mu):
    """Price a transfer between two known states. See `transfer_cost`."""
    best = None
    per_way = {"short": None, "long": None}
    for name, long_way in (("short", False), ("long", True)):
        sol = lambert(r1, r2, tof_s, mu, long_way)
        if sol is None:
            continue
        d1 = _sub_norm(sol[0], v1)
        d2 = _sub_norm(v2, sol[1])
        per_way[name] = d1 + d2
        if best is None or d1 + d2 < best["dv_total_kms"]:
            # prograde = the transfer turns the same way as the source orbit
            prograde = _dot(_cross(r1, sol[0]), _cross(r1, v1)) > 0.0
            best = {"dv_total_kms": d1 + d2, "dv_depart_kms": d1,
                    "dv_arrive_kms": d2, "way": name, "prograde": prograde}
    if best is None:
        return None
    angle = math.degrees(transfer_angle(r1, r2))
    best["transfer_angle_deg"] = angle if best["way"] == "short" else 360.0 - angle
    best["dv_short_kms"] = per_way["short"]
    best["dv_long_kms"] = per_way["long"]
    return best


def transfer_cost(src_el, dst_el, depart_hours, tof_hours, mu):
    """Two-impulse cost of leaving src at depart_hours and meeting dst tof_hours later.

    Both nodes must orbit the same parent, whose mu (km^3/s^2) is passed in.
    Returns None when neither direction has a solution, else a dict:

      dv_total_kms, dv_depart_kms, dv_arrive_kms   the cheaper direction
      way                 "short" (< 180 deg swept) or "long" (> 180 deg)
      prograde            True if it turns the same way as the source orbit
      transfer_angle_deg  angle swept by the chosen direction
      dv_short_kms, dv_long_kms   total for each direction (None = no solution)
    """
    r1, v1 = node_state(src_el, depart_hours, mu)
    r2, v2 = node_state(dst_el, depart_hours + tof_hours, mu)
    return cost_between_states(r1, v1, r2, v2, tof_hours * 3600.0, mu)
