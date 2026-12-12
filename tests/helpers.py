"""Shared paths, spec text and a traced flight loop for the tests. Stdlib only.

Run everything with:
    python3 -I -m unittest discover -s tests
"""
import math
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
for _d in ("physics", "flight_sw", "sim", "tools"):
    _p = os.path.join(ROOT, _d)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import run_ascent            # noqa: E402  (also installs the VM builtins on ascent_v1)
import ascent_v1             # noqa: E402
from rk4 import AscentSim, apsides   # noqa: E402
from vehicle import starter_lifter   # noqa: E402
from constants import EARTH, G0      # noqa: E402

CONTROLLER_PATH = os.path.join(ROOT, "flight_sw", "ascent_v1.py")
BAJA = run_ascent.BAJA

# Launch plans from the handoff: (target shell altitude, launch azimuth).
LEO_RETURN = {"target_alt": 400.0e3, "azimuth": 133.63, "inc_deg": 51.64}
LEO_FREEFLYER = {"target_alt": 560.0e3, "azimuth": 90.0, "inc_deg": 28.5}
SSO_POLAR = {"target_alt": 620.0e3, "azimuth": 188.87, "inc_deg": 97.6}


def read_doc(name):
    with open(os.path.join(ROOT, "docs", name), encoding="utf-8") as fh:
        return fh.read()


def spec_orbit_ok(apo_m, peri_m, ecc, target_alt_m, throttle):
    """PHYSICS_SPEC 4.3 insertion criteria for Earth, written out independently
    of physics/constants.py so a wrong constant there cannot hide here."""
    atm_top = 110.0e3
    target = max(target_alt_m, atm_top + 35.0e3)
    return (peri_m >= atm_top + 35.0e3 and ecc < 0.22
            and apo_m < 4.0 * target and throttle < 0.01)


def fly_traced(azimuth=90.0, target_alt=400.0e3, seed=None, wind=6.22,
               payload_t=0.0, max_steps=1800, telem_filter=None, setup=None):
    """Same loop as run_ascent.fly, but keeps what the tests need to inspect.

    telem_filter: optional function applied to the telem dict before the
    controller sees it. setup: optional function called with the fresh sim.
    The loop counts steps, not seconds, so it does not depend on DT.
    """
    sim = AscentSim(starter_lifter(payload_t), BAJA, target_alt_m=target_alt,
                    live_wind_shear_ms=wind, seed=seed,
                    launch_azimuth_deg=azimuth)
    if setup is not None:
        setup(sim)
    mem, e, last_thr = {}, None, 1.0
    cmds = []
    tr = {"max_aoa_load_frac": 0.0, "max_unfaired_heat_wm2": 0.0,
          "stage_sep_cmds": 0, "fairing_cmds": 0, "fairing_alt_m": None,
          "stage_sep_fuel_t": None, "seco_step": None, "spec_first_step": None}
    for i in range(max_steps):
        if sim.dead is not None:
            break
        telem = sim.telem(e)
        seen = telem if telem_filter is None else telem_filter(telem)
        cmd = ascent_v1.step(seen, mem)
        cmds.append(cmd)
        if cmd.get("stage_sep"):
            tr["stage_sep_cmds"] += 1
            if tr["stage_sep_fuel_t"] is None:
                tr["stage_sep_fuel_t"] = telem["stage_fuel_t"]
        if cmd.get("fairing_jettison"):
            tr["fairing_cmds"] += 1
            if tr["fairing_alt_m"] is None:
                tr["fairing_alt_m"] = telem["alt_m"]
        last_thr = float(cmd.get("throttle", 0.0))
        e = sim.advance(cmd)
        qmax = sim.max_q_limit()
        if e["q"] > 5000.0:
            tr["max_aoa_load_frac"] = max(tr["max_aoa_load_frac"],
                                          e["q"] * math.sin(e["aoa"]) / (0.30 * qmax))
        if not sim.fairing_attached:
            tr["max_unfaired_heat_wm2"] = max(
                tr["max_unfaired_heat_wm2"],
                EARTH["k_sg"] * math.sqrt(max(0.0, e["rho"]) / 1.5) * e["v_air"] ** 3)
        if tr["spec_first_step"] is None:
            a_m, p_m, ec = apsides(sim.r, sim.vr, sim.vt, EARTH["mu"], EARTH["R_m"])
            if spec_orbit_ok(a_m, p_m, ec, target_alt, 0.0):
                tr["spec_first_step"] = i       # cutting off here would have counted
        if mem.get("seco") == 1 and last_thr < 0.01:
            tr["seco_step"] = i
            break
        if sum(sim.prop_t) <= 1e-6 and last_thr > 0:
            sim.dead = sim.dead or "out of propellant before orbit"
    ok, apo, peri, ecc = sim.orbit_ok(last_thr)
    tr.update({"ok": ok and sim.dead is None, "dead": sim.dead, "t": sim.t,
               "apo_m": apo, "peri_m": peri, "ecc": ecc,
               "last_throttle": last_thr, "prop_left_t": sum(sim.prop_t),
               "max_q_pa": sim.max_q_seen, "max_g": sim.max_g_seen,
               "cmds": cmds, "mem": mem, "sim": sim})
    return tr


def stage2_dv_left_ms(sim):
    """Vacuum delta-v still in the upper stage (Tsiolkovsky, spec section 3)."""
    st = sim.vh["stages"][-1]
    m0 = sim.mass_t()
    mf = m0 - sim.prop_t[-1]
    return st.isp_vac * G0 * math.log(m0 / mf)
