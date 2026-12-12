# Ascent guidance for bp_starter_lifter_mk1.
# Python-subset VM source: no is/lambda/class/try/with/del, no //= %= **=.
# Closed-loop throughout: every decision is a test on measured state, never a
# timer. The throttle 0.0 below is what puts us in orbit; the live 18.3 server
# also ends the ascent itself after 2 s inside the insertion box, which is fine.
#
# Only five readings are required: r_m, v_radial_ms, v_tangential_ms,
# stage_fuel_t, stage_idx. Every other key is read with telem.get and has a
# derived or conservative fallback, because a missing key is a script_error at
# T+0 (the first paid stand run died that way on body_mu_m3_s2).

def step(telem, mem):
    r = telem["r_m"]
    # The live VM (schema 18.3.0) has no body_mu_m3_s2: derive mu from local
    # gravity, which is mu / r^2, and fall back to Earth's constant.
    mu = telem.get("body_mu_m3_s2", None)
    if mu == None or mu <= 0.0:
        g_here = telem.get("local_g_ms2", None)
        if g_here != None and g_here > 0.0:
            mu = g_here * r * r
        else:
            mu = 3.986004418e14
    vr = telem["v_radial_ms"]
    vt = telem["v_tangential_ms"]
    fuel = telem["stage_fuel_t"]
    stage = telem["stage_idx"]
    rb = telem.get("body_radius_m", None)
    if rb == None or rb <= 0.0:
        rb = 6371000.0
    alt = telem.get("alt_m", None)
    if alt == None:
        alt = r - rb
    q = telem.get("dyn_pressure_pa", None)
    if q == None:
        q = 0.0
    qmax = telem.get("max_q_limit_pa", None)
    if qmax == None or qmax <= 0.0:
        qmax = 52000.0
    vrel_t = telem.get("v_rel_tangential_ms", None)
    if vrel_t == None:
        # Not sent: on the pad v_tangential is exactly the ground's rotation
        # speed, so remember the first value and subtract it.
        if mem.get("vrot", None) == None:
            mem["vrot"] = vt
        vrel_t = vt - mem["vrot"] * r / rb
    v_air = telem.get("v_air_ms", None)
    if v_air == None:
        v_air = hypot(vr, vrel_t)
    g_load = telem.get("g_load", None)
    if g_load == None:
        g_load = 0.0
    fairing_on = telem.get("fairing_attached", None)
    if fairing_on == None:
        fairing_on = True

    # The spec floors the target at atm_top + 35 km before using it.
    target_alt = telem.get("target_alt_m", None)
    if target_alt == None:
        target_alt = 400000.0
    if target_alt < 145000.0:
        target_alt = 145000.0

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

    # --- SECO: the one command that decides whether this flight counts ------
    # The spec box is periapsis >= 145 km, e < 0.22, apoapsis < 4 * target_alt.
    if mem.get("seco", 0) == 1:
        return {"throttle": 0.0, "pitch_deg": 0.0}
    # Normal cutoff: well inside the box on all three sides.
    if peri >= 200000.0 and apo <= 3.4 * target_alt and ecc < 0.19:
        mem["seco"] = 1
        return {"throttle": 0.0, "pitch_deg": 0.0}
    # Last-chance cutoff: already a valid orbit, and about to stop being one
    # (apoapsis or eccentricity running away, or the tank nearly dry). A thin
    # valid orbit beats holding out for margin and burning to escape.
    if peri >= 150000.0 and apo < 3.9 * target_alt and ecc < 0.21:
        if apo > 3.0 * target_alt or ecc > 0.17 or (stage >= 1 and fuel < 1.0):
            mem["seco"] = 1
            return {"throttle": 0.0, "pitch_deg": 0.0}

    cmd = {}

    # --- staging and fairing -----------------------------------------------
    if fuel <= 0.4 and stage == 0:
        cmd["stage_sep"] = True
    if fairing_on and alt > 100000.0 and q < 200.0:
        cmd["fairing_jettison"] = True

    if alt < 300.0:
        # Clear the pad vertically. Nothing clever happens here.
        cmd["throttle"] = 1.0
        cmd["pitch_deg"] = 90.0
        return cmd

    # --- throttle: protect max Q and the 13 g axial limit -------------------
    thr = 1.0
    if q > 0.86 * qmax:
        thr = 0.62
    if q > 0.95 * qmax:
        thr = 0.40
    if g_load > 11.0:
        thr = 0.55
    if g_load > 12.2:
        thr = 0.35
    # Within 3% of circular speed: ease off so cutoff lands on a fine step.
    if alt > 150000.0 and vt * vt * r > 0.9409 * mu:
        thr = 0.32
    if thr < 0.32:
        thr = 0.32

    # --- pitch -------------------------------------------------------------
    if alt > 68000.0:
        # Above the air: climb to a 230 km parking altitude, level off there,
        # and build tangential speed until periapsis comes up. Flying level
        # keeps apoapsis pinned at 230 km, so the orbit stays compact and the
        # cutoff window is tens of seconds wide for any target shell (the spec
        # only bounds apoapsis from above). The old law could not cancel the
        # climb rate and let apoapsis run away on targets above 400 km.
        g_net = mu / (r * r) - vt * vt / r          # gravity not yet carried by speed
        f_kn = telem.get("max_thrust_kn", None)
        m_t = telem.get("mass_t", None)
        if f_kn != None and m_t != None and f_kn > 0.0 and m_t > 0.0:
            acc = thr * f_kn / m_t                  # kN / t = m/s^2
        else:
            acc = g_load * 9.80665                  # measured, one step old
        if acc < 0.5:
            acc = 0.5
        # Climb rate that arrives at 230 km with none left (3 m/s^2 slow-down).
        dh = 230000.0 - alt
        if dh > 0.0:
            vr_want = sqrt(6.0 * dh)
        else:
            vr_want = -sqrt(-6.0 * dh)
        s = clamp((0.10 * (vr_want - vr) + g_net) / acc, -0.5, 0.82)
        pitch = degrees(asin(s))
    else:
        sp = hypot(vr, vrel_t)
        if sp < 60.0:
            pitch = 90.0
        else:
            x = (sp - 60.0) / 2140.0
            x = clamp(x, 0.0, 1.0)
            pitch = 90.0 - 90.0 * pow(x, 0.72)
        # Keep angle of attack small while there is air to break us.
        if q > 6000.0:
            if v_air > 15.0:
                fpa = degrees(atan2(vr, vrel_t))
            else:
                fpa = 90.0
            pitch = clamp(pitch, fpa - 5.0, fpa + 5.0)
    pitch = clamp(pitch, -90.0, 90.0)

    cmd["throttle"] = thr
    cmd["pitch_deg"] = pitch
    return cmd
