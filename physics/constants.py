"""Constants copied verbatim from PHYSICS_SPEC.md (/docs/physics).

Nothing in this file is invented. If a number here disagrees with the spec,
the spec wins -- fix it here rather than working around it.
"""

G0 = 9.80665
DT = 0.5                      # RK4 step, seconds
P_SEA_LEVEL = 101325.0

# --- Earth (planetary constants table, section 4.3) -------------------------
EARTH = {
    "id": "earth",
    "g0": 9.80665,
    "R_m": 6371.0e3,
    "mu": 3.986004418e14,
    "rot_vel_eq": 465.1,      # m/s, scaled by cos(lat)
    "temp0_k": 288.0,
    "rho0": 1.225,
    "H_scale": 8400.0,
    "atm_top_m": 110.0e3,
    "k_sg": 1.7415e-4,
    "parking_alt_m": 220.0e3,
    "min_safe_peri_m": 145.0e3,
    "v_circ": 7772.5,
    "gamma_R": 401.8,
    # jet-stream / synoptic wind shear triple (peak_alt_m, width_m, amp_ms)
    "wind": (11500.0, 4200.0, 26.0),
}

# --- Propellants (section 3 table) ------------------------------------------
PROPELLANTS = {
    "kerolox":  {"isp_base": 342.0, "tank_mass_frac": 0.042, "lox_frac": 0.720},
    "methalox": {"isp_base": 378.0, "tank_mass_frac": 0.048, "lox_frac": 0.780},
    "hydrolox": {"isp_base": 455.0, "tank_mass_frac": 0.075, "lox_frac": 0.857},
    "lh2_ntp":  {"isp_base": 880.0, "tank_mass_frac": 0.115, "lox_frac": 0.000},
    "xenon_hall": {"isp_base": 2900.0, "tank_mass_frac": 0.110, "lox_frac": 0.000},
}

# --- Earth orbital shells (section 2) ---------------------------------------
EARTH_SHELLS = {
    "leo_equatorial": {"alt_m": 400.0e3, "a_km": 6778.0, "inc_deg": 2.5},
    "leo_return":     {"alt_m": 400.0e3, "a_km": 6778.0, "inc_deg": 51.64},
    "leo_freeflyer":  {"alt_m": 560.0e3, "a_km": 6938.0, "inc_deg": 28.5},
    "sso_polar":      {"alt_m": 620.0e3, "a_km": 6998.0, "inc_deg": 97.6},
    "meo_ring":       {"alt_m": 20200.0e3, "a_km": 26578.0, "inc_deg": 55.0},
    "geo_ring":       {"alt_m": 35786.0e3, "a_km": 42164.0, "inc_deg": 0.2},
}

# --- Seeded dispersion ranges (section 4.2) ---------------------------------
DISPERSION = {
    "atm_disp": (0.985, 1.015),
    "thrust_disp": (0.990, 1.010),
    "wind_disp": (-1.0, 1.0),
}

# --- Ascent RUD limits (section 4.3) ----------------------------------------
RUD = {
    "max_q_default_pa": 52000.0,
    "max_q_unfaired_in_atm_pa": 14000.0,
    "aoa_q_floor_pa": 5000.0,
    "aoa_q_frac": 0.30,
    "unfaired_qdot_wm2": 280000.0,
    "axial_g": 13.0,
}

# Orbit insertion criteria (section 4.3)
ORBIT = {
    "e_max": 0.22,
    "apo_factor": 4.0,
    "atmospheric_peri_margin_m": 35.0e3,
    "seco_throttle": 0.01,
}
