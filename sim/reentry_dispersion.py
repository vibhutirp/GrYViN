"""Reentry sweep for flight_sw/reentry_v1.py.

Default: the qualification gate. We command entry_fpa_deg = -3.5 ourselves, so
the sweep disperses around that (+-0.5 deg execution error), plus density
+-15 %, entry speed +-1 %, and runs every case under each unverified twin
assumption (entry altitude 110 / 120 km, entry speed surface-relative or
inertial). Prints ALL PASS or NOT READY FOR HITL.

  --envelope   entry-angle table: our controller vs a ballistic capsule
  --mass 6,10  capsule masses in tonnes (default 6,10,14)
"""
import sys, os, math, random, argparse
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "physics"), os.path.join(HERE, "..", "flight_sw")]
from reentry import Capsule, ReentrySim
import reentry_v1

reentry_v1.clamp = lambda x, lo, hi: lo if x < lo else (hi if x > hi else x)
reentry_v1.math = math

FPA_CMD = -3.5
SEEDS = 40
ASSUMPTIONS = [(None, False), (120e3, False), (None, True), (120e3, True)]


def ballistic(telem, mem):
    return {"aoa_cmd_deg": 0.0, "bank_deg": 0.0}


def fly(mass_t, fpa, atm_disp=1.0, speed_scale=1.0, entry_alt_m=None,
        inertial=False, controller=reentry_v1.step, **cap_kw):
    sim = ReentrySim(Capsule(mass_t, **cap_kw), entry_fpa_deg=fpa,
                     atm_disp=atm_disp, entry_alt_m=entry_alt_m,
                     speed_is_inertial=inertial)
    if speed_scale != 1.0:
        sim.vr *= speed_scale
        sim.vt = (sim.vt - sim.v_rot) * speed_scale + sim.v_rot
    tel, mem = sim.telem(), {}
    while sim.t < 3000.0 and not sim.landed and not sim.dead:
        tel = sim.advance(controller(tel, mem))
    return sim


def gate(masses):
    all_ok = True
    for mass in masses:
        n = ok = 0
        g = qd = used = td = 0.0
        fails = {}
        for seed in range(SEEDS):
            rng = random.Random(seed)
            fpa = FPA_CMD + rng.uniform(-0.5, 0.5)
            ad, ss = rng.uniform(0.85, 1.15), rng.uniform(0.99, 1.01)
            for alt, inert in ASSUMPTIONS:
                s = fly(mass, fpa, ad, ss, alt, inert)
                n += 1
                if s.ok:
                    ok += 1
                    td = max(td, s.touchdown_ms)
                else:
                    fails[s.dead or "timeout"] = fails.get(s.dead or "timeout", 0) + 1
                g, qd = max(g, s.max_g), max(qd, s.max_qdot)
                used = max(used, s.cap.ablator_mass_t - s.ablator_t)
        all_ok &= ok == n
        print(f"{mass:5.1f} t  {ok:3}/{n} land   peak g {g:4.1f}   peak heat "
              f"{qd / 1e3:4.0f} kW/m2   ablator used <= {used:.2f} t   "
              f"touchdown <= {td:.1f} m/s   {fails or ''}")
    print("ALL PASS" if all_ok else "NOT READY FOR HITL")
    return all_ok


def envelope(mass):
    print(f"entry angle sweep, {mass:.0f} t, nominal atmosphere:")
    for fpa in (-1.5, -2.0, -2.5, -3.0, -3.5, -4.5, -5.5, -6.5, -7.5, -8.5):
        row = []
        for name, ctl in (("reentry_v1", reentry_v1.step), ("ballistic", ballistic)):
            s = fly(mass, fpa, controller=ctl)
            row.append(f"{name} {'land' if s.ok else s.dead:16} g {s.max_g:4.1f}")
        print(f"  {fpa:5.1f} deg   " + "   ".join(row))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--mass", default="6,10,14")
    ap.add_argument("--envelope", action="store_true")
    a = ap.parse_args()
    masses = [float(x) for x in a.mass.split(",")]
    if a.envelope:
        envelope(masses[len(masses) // 2])
    else:
        sys.exit(0 if gate(masses) else 1)
