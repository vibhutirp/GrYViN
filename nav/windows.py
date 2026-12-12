"""Departure-window finder for orbit-to-orbit moves.

The server will not choose a departure time or a transfer time: a
`launch_transit` between orbital nodes must carry `tof_hours` (1.0..200000.0),
and the bill is the Lambert transfer at (departure sim hours, tof_hours). So
for each tick in a range this scans a grid of transfer times and keeps the
cheapest; `best_windows` returns the cheapest ticks.

    python3 -I nav/windows.py leo_freeflyer geo_ring --from-tick 1500 --ticks 600

Both nodes must orbit the same parent body. Stdlib only.
"""
import argparse
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from kepler import (is_surface_site, load_nodes, mu_for, node_state,  # noqa: E402
                    semi_major_axis_km, tick_to_hours)
from lambert import cost_between_states  # noqa: E402

# Server limits on tof_hours (PHYSICS_SPEC section 3).
TOF_MIN_H = 1.0
TOF_MAX_H = 200000.0

DEFAULT_THRESHOLDS_KMS = (4.5, 5.0, 5.5, 6.0)


def _pair(src_id, dst_id, nodes):
    """(src_el, dst_el, mu) after checking the pair can be solved here."""
    if nodes is None:
        nodes = load_nodes()
    for node_id in (src_id, dst_id):
        if node_id not in nodes:
            raise ValueError("unknown node %r (no orbital elements in the catalog)"
                             % (node_id,))
    if src_id == dst_id:
        raise ValueError("source and destination are the same node %r" % (src_id,))
    src_el, dst_el = nodes[src_id], nodes[dst_id]
    p1, p2 = src_el.get("parent"), dst_el.get("parent")
    if p1 != p2:
        raise ValueError(
            "%s orbits %r but %s orbits %r: this solver only handles two nodes "
            "around the same parent body (no patched-conic transfers)"
            % (src_id, p1, dst_id, p2))
    for node_id, el in ((src_id, src_el), (dst_id, dst_el)):
        if is_surface_site(el):
            raise ValueError(
                "%s is a surface site, not an orbit: a move from or to the "
                "ground is a launch or a landing, not a Lambert transfer"
                % (node_id,))
    return src_el, dst_el, mu_for(src_el)


def tof_grid(tof_min_h, tof_max_h, tof_step_h):
    """tof_min, tof_min + step, ... up to and including tof_max."""
    if tof_step_h <= 0.0:
        raise ValueError("tof_step_h must be positive, got %r" % (tof_step_h,))
    if tof_max_h < tof_min_h:
        raise ValueError("tof_max_h %r is below tof_min_h %r" % (tof_max_h, tof_min_h))
    if tof_min_h < TOF_MIN_H or tof_max_h > TOF_MAX_H:
        raise ValueError(
            "tof range %r..%r h is outside what the server accepts (%r..%r h)"
            % (tof_min_h, tof_max_h, TOF_MIN_H, TOF_MAX_H))
    count = int(math.floor((tof_max_h - tof_min_h) / tof_step_h + 1e-9)) + 1
    return [round(tof_min_h + k * tof_step_h, 9) for k in range(count)]


def scan_ticks(src_id, dst_id, tick_from, tick_count, tof_min_h, tof_max_h,
               tof_step_h, nodes=None):
    """Cheapest transfer time for each tick, in tick order.

    One dict per tick that has any solution: tick, depart_hours, tof_hours,
    dv_total_kms, dv_depart_kms, dv_arrive_kms, way, prograde,
    transfer_angle_deg, and tof_at_edge (True when the cheapest transfer time
    is the first or last of the grid, so the real optimum may lie outside it).
    """
    src_el, dst_el, mu = _pair(src_id, dst_id, nodes)
    tofs = tof_grid(tof_min_h, tof_max_h, tof_step_h)
    out = []
    for tick in range(int(tick_from), int(tick_from) + int(tick_count)):
        t0 = tick_to_hours(tick)
        r1, v1 = node_state(src_el, t0, mu)
        best, best_k = None, None
        for k, tof in enumerate(tofs):
            r2, v2 = node_state(dst_el, t0 + tof, mu)
            c = cost_between_states(r1, v1, r2, v2, tof * 3600.0, mu)
            if c is not None and (best is None
                                  or c["dv_total_kms"] < best["dv_total_kms"]):
                best, best_k = c, k
        if best is None:
            continue
        out.append({
            "tick": tick,
            "depart_hours": t0,
            "tof_hours": tofs[best_k],
            "dv_total_kms": best["dv_total_kms"],
            "dv_depart_kms": best["dv_depart_kms"],
            "dv_arrive_kms": best["dv_arrive_kms"],
            "way": best["way"],
            "prograde": best["prograde"],
            "transfer_angle_deg": best["transfer_angle_deg"],
            "tof_at_edge": len(tofs) > 1 and best_k in (0, len(tofs) - 1),
        })
    return out


def best_windows(src_id, dst_id, tick_from, tick_count, tof_min_h, tof_max_h,
                 tof_step_h, nodes=None, top=5):
    """The `top` cheapest departure ticks (all of them if top is None).

    Each tick appears once, with its own cheapest transfer time; the list is
    sorted by dv_total_kms. See `scan_ticks` for the fields.
    """
    rows = scan_ticks(src_id, dst_id, tick_from, tick_count, tof_min_h,
                      tof_max_h, tof_step_h, nodes)
    rows.sort(key=lambda w: (w["dv_total_kms"], w["tick"]))
    return rows if top is None else rows[:top]


def _unit_normal(el):
    i = math.radians(el["inc_deg"])
    O = math.radians(el["lon_asc_node_deg"])
    return (math.sin(i) * math.sin(O), -math.sin(i) * math.cos(O), math.cos(i))


def relative_inclination_deg(src_el, dst_el):
    """Angle between the two orbit planes (uses both inc and lon_asc_node)."""
    n1, n2 = _unit_normal(src_el), _unit_normal(dst_el)
    c = n1[0] * n2[0] + n1[1] * n2[1] + n1[2] * n2[2]
    return math.degrees(math.acos(max(-1.0, min(1.0, c))))


def _hohmann(r1, r2, mu, angle_deg):
    """(dv_depart, dv_arrive, tof_h), with the whole plane change at the larger radius."""
    at = 0.5 * (r1 + r2)
    vc1, vc2 = math.sqrt(mu / r1), math.sqrt(mu / r2)
    vt1 = math.sqrt(mu * (2.0 / r1 - 1.0 / at))
    vt2 = math.sqrt(mu * (2.0 / r2 - 1.0 / at))
    cos_a = math.cos(math.radians(angle_deg))
    if r1 <= r2:
        dv1 = abs(vt1 - vc1)
        dv2 = math.sqrt(vt2 * vt2 + vc2 * vc2 - 2.0 * vt2 * vc2 * cos_a)
    else:
        dv1 = math.sqrt(vt1 * vt1 + vc1 * vc1 - 2.0 * vt1 * vc1 * cos_a)
        dv2 = abs(vt2 - vc2)
    return dv1, dv2, math.pi * math.sqrt(at ** 3 / mu) / 3600.0


def hohmann_reference(src_el, dst_el, mu):
    """Ideal two-burn cost between the two nodes taken as circular orbits of radius a.

    Coplanar burn at the smaller radius; at the larger one (the far apsis of
    the transfer ellipse) the circularising burn also turns the plane through
    the full angle between the two orbits. Returns

      dv_total_kms, dv_depart_kms, dv_arrive_kms, tof_hours
      plane_change_deg        true angle between the planes (inc and node)
      delta_inc_deg           |inc_src - inc_dst| only
      dv_total_delta_inc_kms  the same sum with delta_inc_deg as the turn;
                              equal to dv_total_kms only if the nodes line up

    The node longitudes never change in this simulation, so plane_change_deg
    is the turn every transfer between these two nodes has to pay for. It is
    a reference, not a floor: a Lambert window that splits the turn between
    both burns can come in slightly under it.
    """
    r1, r2 = semi_major_axis_km(src_el), semi_major_axis_km(dst_el)
    angle = relative_inclination_deg(src_el, dst_el)
    d_inc = abs(src_el["inc_deg"] - dst_el["inc_deg"])
    dv1, dv2, tof_h = _hohmann(r1, r2, mu, angle)
    alt1, alt2, _ = _hohmann(r1, r2, mu, d_inc)
    return {
        "dv_total_kms": dv1 + dv2,
        "dv_depart_kms": dv1,
        "dv_arrive_kms": dv2,
        "tof_hours": tof_h,
        "plane_change_deg": angle,
        "delta_inc_deg": d_inc,
        "dv_total_delta_inc_kms": alt1 + alt2,
    }


def default_tof_range(hohmann_tof_h):
    """(tof_min, tof_max, step): about 0.6x..2.1x the Hohmann time on a round step."""
    step = hohmann_tof_h / 50.0
    mag = 10.0 ** math.floor(math.log10(step))
    step = round(step / mag) * mag
    lo = max(TOF_MIN_H, round(0.6 * hohmann_tof_h / step) * step)
    hi = min(TOF_MAX_H, round(2.1 * hohmann_tof_h / step) * step)
    return round(lo, 9), round(hi, 9), round(step, 9)


def _main(argv=None):
    ap = argparse.ArgumentParser(
        description="Cheapest departure ticks and tof_hours between two nodes "
                    "that orbit the same body.")
    ap.add_argument("src")
    ap.add_argument("dst")
    ap.add_argument("--from-tick", type=int, default=0)
    ap.add_argument("--ticks", type=int, default=600)
    ap.add_argument("--tof-min", type=float, default=None,
                    help="hours (default: about 0.6x the Hohmann time)")
    ap.add_argument("--tof-max", type=float, default=None,
                    help="hours (default: about 2.1x the Hohmann time)")
    ap.add_argument("--tof-step", type=float, default=None, help="hours")
    ap.add_argument("--top", type=int, default=5)
    ap.add_argument("--under", default=",".join("%g" % t for t in DEFAULT_THRESHOLDS_KMS),
                    help="comma-separated dv thresholds in km/s to count ticks under")
    ap.add_argument("--catalog", default=None, help="path to a saved /v1/catalog JSON")
    args = ap.parse_args(argv)

    try:
        nodes = load_nodes(args.catalog)
        src_el, dst_el, mu = _pair(args.src, args.dst, nodes)
        ref = hohmann_reference(src_el, dst_el, mu)
        lo, hi, step = default_tof_range(ref["tof_hours"])
        lo = args.tof_min if args.tof_min is not None else lo
        hi = args.tof_max if args.tof_max is not None else hi
        step = args.tof_step if args.tof_step is not None else step
        thresholds = [float(x) for x in args.under.split(",") if x.strip()]
        rows = scan_ticks(args.src, args.dst, args.from_tick, args.ticks, lo, hi,
                          step, nodes)
    except ValueError as err:
        print("error: %s" % err, file=sys.stderr)
        return 2

    last = args.from_tick + args.ticks - 1
    print("%s -> %s around %s: ticks %d..%d (sim hours %.2f..%.2f), tof %g..%g h step %g"
          % (args.src, args.dst, src_el["parent"], args.from_tick, last,
             tick_to_hours(args.from_tick), tick_to_hours(last), lo, hi, step))
    print("ideal reference (Hohmann, whole plane change at the far apsis):")
    print("  %.3f km/s = depart %.3f + arrive %.3f, tof %.2f h, plane change %.2f deg"
          % (ref["dv_total_kms"], ref["dv_depart_kms"], ref["dv_arrive_kms"],
             ref["tof_hours"], ref["plane_change_deg"]))
    print("  %.3f km/s if only the inclination difference (%.2f deg) had to be turned"
          % (ref["dv_total_delta_inc_kms"], ref["delta_inc_deg"]))
    if not rows:
        print("no Lambert solution anywhere in this range")
        return 1

    ranked = sorted(rows, key=lambda w: (w["dv_total_kms"], w["tick"]))
    print("top %d windows (cheapest tof for each tick):" % min(args.top, len(ranked)))
    print("  %6s %12s %9s %9s %8s %8s  %-5s %7s" % (
        "tick", "depart_h", "tof_h", "total", "depart", "arrive", "way", "angle"))
    for w in ranked[:args.top]:
        print("  %6d %12.2f %9g %9.3f %8.3f %8.3f  %-5s %7.1f%s" % (
            w["tick"], w["depart_hours"], w["tof_hours"], w["dv_total_kms"],
            w["dv_depart_kms"], w["dv_arrive_kms"], w["way"],
            w["transfer_angle_deg"],
            "  (tof at edge of range)" if w["tof_at_edge"] else ""))
    vals = [w["dv_total_kms"] for w in ranked]
    print("per-tick best: min %.3f, 10th pct %.3f, median %.3f, max %.3f km/s over %d ticks"
          % (vals[0], vals[len(vals) // 10], vals[len(vals) // 2], vals[-1], len(vals)))
    print("ticks with a window under: " + "  ".join(
        "%g km/s: %d" % (t, sum(v < t for v in vals)) for t in thresholds)
        + "  (of %d scanned)" % args.ticks)
    edge = sum(1 for w in rows if w["tof_at_edge"])
    if edge:
        print("note: %d ticks have their cheapest tof at the edge of the range; "
              "widen --tof-min/--tof-max to be sure of those" % edge)
    return 0


if __name__ == "__main__":
    sys.exit(_main())
