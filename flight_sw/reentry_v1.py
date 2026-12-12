def step(telem, mem):
    # Capsule entry, closed loop on measured sink rate only (no timed schedule).
    # Hold full angle of attack for maximum lift. Bank that lift away as the
    # descent gets shallower than the reference; if the capsule starts to climb,
    # bank toward 180 deg (lift down) so it cannot skip back out.
    spd = telem["speed_ms"]
    if spd < 600.0:
        # subsonic-ish and low: fly neutral, chutes do the rest
        return {"aoa_cmd_deg": 0.0, "bank_deg": 0.0}
    vr = telem["v_radial_ms"]
    vr_ref = -40.0
    if telem["alt_m"] < 45000.0:
        vr_ref = -120.0
    bank = 0.0
    if vr > vr_ref:
        bank = clamp(2.0 * (vr - vr_ref), 0.0, 180.0)
    return {"aoa_cmd_deg": 30.0, "bank_deg": bank}
