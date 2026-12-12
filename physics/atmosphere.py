"""Atmosphere, wind and drag -- PHYSICS_SPEC section 4.2, verbatim."""
import math

def _clamp(x, lo, hi):
    return lo if x < lo else (hi if x > hi else x)

def atmosphere(h_asl, body, atm_disp=1.0):
    """Returns (rho, p_amb, T, a_sound)."""
    atm_top = body["atm_top_m"]
    if atm_top <= 0.0 or h_asl >= atm_top:
        return 0.0, 0.0, body["temp0_k"], 300.0
    H_eff = 1.04 * body["H_scale"] if h_asl < 12000.0 else 0.90 * body["H_scale"]
    tau = _clamp((atm_top - h_asl) / 6000.0, 0.0, 1.0)
    decay = math.exp(-h_asl / H_eff)
    rho = body["rho0"] * decay * tau * atm_disp
    p = 101325.0 * decay * tau * atm_disp
    T = max(190.0, body["temp0_k"] - 0.0055 * min(h_asl, 12000.0))
    a = max(180.0, math.sqrt(body["gamma_R"] * T))
    return rho, p, T, a

def wind_shear(h_asl, body, live_wind_shear_ms, wind_disp):
    peak, width, amp = body["wind"]
    z = (h_asl - peak) / width
    g = math.exp(-0.5 * z * z)
    if live_wind_shear_ms != 0.0:
        sign = -1.0 if wind_disp < -0.15 else 1.0
        fade = _clamp((body["atm_top_m"] - h_asl) / 35000.0, 0.0, 1.0)
        return sign * live_wind_shear_ms * (0.32 + 0.68 * g) * fade * (1.0 + 0.10 * wind_disp)
    return wind_disp * amp * g

def drag_coefficient(mach, fairing_attached, f_ratio):
    cd_base = _clamp(0.34 / math.sqrt(f_ratio), 0.14, 0.34)
    cd_trans = 0.28 * math.exp(-(((mach - 1.05) / 0.32) ** 2))
    cd_sup = 0.13 / math.sqrt(max(0.3, mach * mach - 0.85)) if mach > 1.25 else 0.0
    return (cd_base + cd_trans + cd_sup) * (1.0 if fairing_attached else 2.75)

def ref_area(fairing_attached, diameter_m):
    # Spec: A_ref = pi*(max(1.0, D_fairing)/2)^2; 16.0 m^2 with f = 2.8 unfaired.
    if fairing_attached:
        return math.pi * (max(1.0, diameter_m) / 2.0) ** 2, None
    return 16.0, 2.8

def propulsion(p_amb, eps, isp_vac, n_eng, thrust_per_engine_kn, thrust_disp):
    """Returns (F_max_N, isp_eff_s). Spec section 4.2 nozzle backpressure."""
    loss = _clamp((p_amb / 101325.0) * (0.045 + 0.0072 * eps), 0.0, 0.72)
    eta_p = max(0.20, 1.0 - loss)
    f_max = n_eng * thrust_per_engine_kn * 1000.0 * eta_p * thrust_disp
    return f_max, isp_vac * eta_p
