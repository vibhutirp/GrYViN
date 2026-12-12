# Site autonomy for a beamed-power satellite (frame_orbital + solar power
# transmitters + radiator). Runs once per tick on board, with no light-time lag.
# Python-subset VM source: == None not is, no lambda/class/try/with/del.
#
# Job, in priority order: stay alive, then earn.
#   1. dodge debris            evade_conjunction
#   2. ride out solar storms   drop the load, scrub memory, clear latch-ups
#   3. hold bus temperature    coolant loops, heater, shed load when hot
#   4. repair                  auto_repair from spare parts
#   5. otherwise beam at full duty
#
# Every reading is taken with telem.get and has a safe default: a missing or
# null key must never raise, because a VM error latches the last commands at
# full power draw. The thresholds are our own choices; the spec gives the bus
# limits (freeze < 218 K, nominal 238..345 K, throttle from 345 K, damage
# > 395 K) but not the hazard rules, so each one is a named constant below.

# They live inside the function: the VM grammar lists def, not module-level
# assignment, and nothing we have flown has tried one.

def step_site(telem, mem):
    RISK_EVADE_PCT = 1.2        # collision_risk_pct above which we manoeuvre
    HEALTH_REPAIR = 0.92        # start repairing below this
    T_COLD_K = 245.0            # heater on below this
    T_WARM_K = 335.0            # both coolant loops above this
    T_SHED_K = 345.0            # start shedding load (the spec throttles from here)
    T_OFF_K = 385.0             # no load at all (damage starts at 395 K)

    cmd = {"enabled": True}
    duty = 1.0

    health = telem.get("health", None)
    if health == None:
        health = 1.0
    if health > 1.5:                    # reported in percent
        health = health / 100.0

    # --- 1. debris ---------------------------------------------------------
    risk = telem.get("collision_risk_pct", None)
    if risk == None:
        risk = 0.0
    conj = telem.get("in_conjunction", None)
    if conj == True or risk > RISK_EVADE_PCT:
        cmd["evade_conjunction"] = True

    # --- 2. solar storm and radiation upsets --------------------------------
    flare = telem.get("flare_active", None)
    eta = telem.get("cme_eta_ticks", None)
    storm = flare == True
    if eta != None and eta >= 0 and eta <= 1:
        storm = True
    if storm:
        duty = 0.0
        cmd["edac_scrub"] = True
    seu = telem.get("edac_seu_count", None)
    if seu != None:
        if seu > mem.get("seu", 0):
            cmd["edac_scrub"] = True
        mem["seu"] = seu
    if telem.get("sel_latched", None) == True:
        cmd["avionics_power_cycle"] = True

    # --- 3. thermal ---------------------------------------------------------
    # Use loop A; if its pressure has collapsed against the best we have seen,
    # it is leaking, so move to loop B. Run both when the bus is warm.
    loop = 1
    pa = telem.get("loop_a_kpa", None)
    pb = telem.get("loop_b_kpa", None)
    if pa != None and pa > mem.get("pa_max", 0.0):
        mem["pa_max"] = pa
    if pb != None and pb > mem.get("pb_max", 0.0):
        mem["pb_max"] = pb
    a_bad = pa != None and mem.get("pa_max", 0.0) > 0.0 and pa < 0.6 * mem["pa_max"]
    b_bad = pb != None and mem.get("pb_max", 0.0) > 0.0 and pb < 0.6 * mem["pb_max"]
    if a_bad and not b_bad:
        loop = 2

    t_bus = telem.get("bus_temp_k", None)
    if t_bus != None and t_bus > 0.0:
        if t_bus > T_WARM_K and not a_bad and not b_bad:
            loop = 3
        if t_bus > T_SHED_K:
            duty = duty * clamp((T_OFF_K - t_bus) / (T_OFF_K - T_SHED_K), 0.0, 1.0)
        if t_bus < T_COLD_K:
            cmd["heater_kw"] = clamp(2.0 * (T_COLD_K - t_bus), 0.0, 40.0)
        else:
            cmd["heater_kw"] = 0.0
    cmd["coolant_loop"] = loop

    # --- 4. repair ----------------------------------------------------------
    need = telem.get("repair_parts_needed_t", None)
    fault = telem.get("has_active_fault", None)
    if health < HEALTH_REPAIR or fault == True or (need != None and need > 0.0):
        cmd["auto_repair"] = True

    # --- 5. power -----------------------------------------------------------
    # Do not run the bus flat in a long eclipse.
    batt = telem.get("battery_pct", None)
    if batt != None:
        if batt > 1.5:
            batt = batt / 100.0
        if batt < 0.10:
            duty = min(duty, 0.5)

    cmd["duty_cycle"] = clamp(duty, 0.0, 1.0)
    return cmd
