"""Fly ascent_v1 against the local twin. Zero dollars, unlimited runs."""
import sys, os, math
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "physics"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "flight_sw"))

from rk4 import AscentSim, apsides
from vehicle import starter_lifter
import ascent_v1

# clamp/sqrt/... are VM builtins; the twin supplies them the same way.
for _n in ("sqrt", "sin", "cos", "tan", "asin", "acos", "atan", "atan2",
           "hypot", "exp", "log", "log10", "pow", "degrees", "radians",
           "floor", "ceil", "fabs", "isnan", "isinf"):
    setattr(ascent_v1, _n, getattr(math, _n))
ascent_v1.clamp = lambda x, lo, hi: lo if x < lo else (hi if x > hi else x)

BAJA = {"id": "earth_baja", "lat_deg": 30.97, "elevation_m": 45.0,
        "min_azimuth_deg": 80.0, "max_azimuth_deg": 200.0}


def fly(seed=None, wind=6.22, target_alt=400000.0, verbose=False, max_s=900.0,
        azimuth=90.0, payload_t=0.0):
    sim = AscentSim(starter_lifter(payload_t), BAJA, target_alt_m=target_alt,
                    live_wind_shear_ms=wind, seed=seed,
                    launch_azimuth_deg=azimuth)
    mem, last_thr, e = {}, 1.0, None
    while sim.t < max_s and sim.dead is None:
        cmd = ascent_v1.step(sim.telem(e), mem)
        last_thr = float(cmd.get("throttle", 0.0))
        e = sim.advance(cmd)
        if verbose and int(sim.t * 2) % 40 == 0:
            a, p, ec = apsides(sim.r, sim.vr, sim.vt, sim.body["mu"], sim.body["R_m"])
            print(f"  t={sim.t:6.1f} alt={sim.telem(e)['alt_m']/1000:7.1f}km "
                  f"q={e['q']/1000:6.2f}kPa m={sim.mass_t():6.1f}t "
                  f"apo={a/1000:9.1f} peri={p/1000:9.1f} e={ec:.3f}")
        if mem.get("seco") == 1 and last_thr < 0.01:
            break
        if sum(sim.prop_t) <= 1e-6 and last_thr > 0:
            sim.dead = sim.dead or "out of propellant before orbit"
    ok, apo, peri, ecc = sim.orbit_ok(last_thr)
    return {"ok": ok and sim.dead is None, "dead": sim.dead, "t": sim.t,
            "apo_km": apo / 1000.0, "peri_km": peri / 1000.0, "ecc": ecc,
            "prop_left_t": sum(sim.prop_t), "max_q_kpa": sim.max_q_seen / 1000.0,
            "max_g": sim.max_g_seen}


if __name__ == "__main__":
    r = fly(seed=None, verbose=True)
    print()
    for k, v in r.items():
        print(f"{k:14s} {v}")
