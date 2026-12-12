# Ascent guidance for bp_starter_lifter_mk1.
# Python-subset VM source: no is/lambda/class/try/with/del, no //= %= **=.
# Closed-loop throughout: every decision is a test on measured state, never a
# timer. There is no auto-SECO -- the throttle 0.0 below is what puts us in orbit.

def step(telem, mem):
    r = telem["r_m"]
    mu = telem["body_mu_m3_s2"]
    rb = telem["body_radius_m"]
    vr = telem["v_radial_ms"]
    vt = telem["v_tangential_ms"]
    alt = telem["alt_m"]
    q = telem["dyn_pressure_pa"]
    qmax = telem["max_q_limit_pa"]
    fuel = telem["stage_fuel_t"]
    stage = telem["stage_idx"]
    vrel_t = telem["v_rel_tangential_ms"]
    v_air = telem["v_air_ms"]

    target_alt = telem["target_alt_m"]
    if target_alt == None:
        target_alt = 400000.0
    if target_alt < 160000.0:
        target_alt = 400000.0

    # --- vis-viva: the server gives no apsides, so derive them every step ---
    v2 = vr * vr + vt * vt
    energy = 0.5 * v2 - mu / r
    h = r * vt
    ecc2 = 1.0 + 2.0 * energy * h * h / (mu * mu)
    if ecc2 < 0.0:
        ecc2 = 0.0
    ecc = sqrt(ecc2)
    if energy < 0.0:
        sma = -mu / (2.0 * energy)
        apo = sma * (1.0 + ecc) - rb
        peri = sma * (1.0 - ecc) - rb
    else:
        p = h * h / mu
        apo = 1.0e12
        peri = p / (1.0 + ecc) - rb

    # Insertion target. The gate is the spec's, not the node altitude:
    # periapsis >= 145 km, e < 0.22, apoapsis < 4 * target_alt. Aim well
    # inside that box so the SECO window is many steps wide, not one.
    peri_goal = 200000.0
    apo_cap = 3.4 * target_alt
    ecc_cap = 0.19

    # --- SECO: the one command that decides whether this flight counts ------
    if mem.get("seco", 0) == 1:
        return {"throttle": 0.0, "pitch_deg": 0.0}
    if peri >= peri_goal and apo <= apo_cap and ecc < ecc_cap:
        mem["seco"] = 1
        return {"throttle": 0.0, "pitch_deg": 0.0}

    cmd = {}

    # --- staging and fairing -----------------------------------------------
    if fuel <= 0.4 and stage == 0:
        cmd["stage_sep"] = True
    if telem["fairing_attached"] and alt > 100000.0 and q < 200.0:
        cmd["fairing_jettison"] = True

    # --- flight path angle from air-relative motion -------------------------
    if v_air > 15.0:
        fpa = degrees(atan2(vr, vrel_t))
    else:
        fpa = 90.0

    # --- pitch -------------------------------------------------------------
    sp = hypot(vr, vrel_t)
    if alt < 300.0:
        # Clear the pad vertically. Nothing clever happens here.
        cmd["throttle"] = 1.0
        cmd["pitch_deg"] = 90.0
        return cmd
    if alt > 68000.0:
        # Above the air: fly a radial-velocity profile that arrives at the
        # insertion altitude with vr near zero, then let tangential speed
        # close the orbit.
        # Raise apoapsis to the target shell, then hold it and let the
        # tangential burn walk periapsis up into the insertion box.
        if apo < target_alt:
            pitch = clamp(0.0012 * (target_alt - apo), 0.0, 24.0)
        else:
            pitch = clamp(-0.05 * vr, -14.0, 14.0)
    else:
        if sp < 60.0:
            pitch = 90.0
        else:
            x = (sp - 60.0) / 2140.0
            x = clamp(x, 0.0, 1.0)
            pitch = 90.0 - 90.0 * pow(x, 0.72)
        # Keep angle of attack small while there is air to break us.
        if q > 6000.0:
            pitch = clamp(pitch, fpa - 5.0, fpa + 5.0)
    pitch = clamp(pitch, -90.0, 90.0)

    # --- throttle: protect max Q and the 13 g axial limit -------------------
    thr = 1.0
    if q > 0.86 * qmax:
        thr = 0.62
    if q > 0.95 * qmax:
        thr = 0.40
    if telem["g_load"] > 11.0:
        thr = 0.55
    if telem["g_load"] > 12.2:
        thr = 0.35
    # Near insertion, throttle down so the SECO window is wide enough to hit.
    if apo > 0.75 * target_alt and alt > 150000.0:
        if thr > 0.32:
            thr = 0.32
    if thr < 0.32:
        thr = 0.32

    cmd["throttle"] = thr
    cmd["pitch_deg"] = pitch
    return cmd
