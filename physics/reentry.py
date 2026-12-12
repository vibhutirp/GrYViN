"""0.5 s polar 2D RK4 atmospheric-reentry twin.

Built from PHYSICS_SPEC 4.3 (Atmospheric Reentry) and the HITL defaults in
FLIGHT_VM_SPEC 4.1. Spec-exact parts:
  * Sutton-Graves convective and Tauber-Sutton radiative heating, R_n, A_s
  * ablation rate above 140 kW/m^2; burn-through RUD when the ablator is gone
    and q_dot > 220 kW/m^2
  * belly drag C_D = 1.35 + 0.95 |aoa|/30; vertical lift D * L/D * (aoa/30) * cos(bank)
  * limits: 14.5 g, touchdown <= 8.0 m/s, parachutes alone land <= 14.0 t
  * HITL entry defaults: 1.03 * v_circ(parking 220 km), -3.5 deg

ASSUMPTIONS -- the spec does not give these. One HITL atmospheric_reentry run
should confirm or correct each; they are all constructor arguments.
  A1 entry interface altitude = atm_top (110 km)           -> entry_alt_m
  A2 entry speed is surface-relative                        -> speed_is_inertial
  A3 chutes open automatically below 8 km and Mach 0.9      -> CHUTE_ALT_M, CHUTE_MACH
  A4 after the chutes open the descent is not integrated: touchdown speed is
     the terminal speed of a canopy sized so 14.0 t lands at exactly 8.0 m/s,
     i.e. 8 * sqrt(m / 14). Opening loads are assumed reefed (not in g_load).
  A5 2D only: lateral lift (bank != 0) is lost; only L * cos(bank) acts.
  A6 no retro-propulsion (capsule on chutes). Heavier than 14 t fails at A4.
"""
import math
from constants import EARTH, G0, DT
import atmosphere as atm

CHUTE_ALT_M = 8000.0
CHUTE_MACH = 0.9
CHUTE_MAX_MASS_T = 14.0
TOUCHDOWN_MAX_MS = 8.0
G_LIMIT = 14.5
ABLATE_ONSET_WM2 = 140000.0
BURN_THROUGH_WM2 = 220000.0
ABLATOR_HEAT_J_PER_KG = 1.8e7
PARKING_ALT_M = 220e3


def _clamp(x, lo, hi):
    return lo if x < lo else (hi if x > hi else x)


class Capsule:
    """Matches HeatshieldSpec: diameter_m, ablator_mass_t, lift_to_drag, has_chutes."""

    def __init__(self, mass_t, diameter_m=4.0, ablator_mass_t=0.6,
                 lift_to_drag=0.30, has_chutes=True):
        self.mass_t = mass_t
        self.diameter_m = diameter_m
        self.ablator_mass_t = ablator_mass_t
        self.lift_to_drag = _clamp(lift_to_drag, 0.0, 0.65)
        self.has_chutes = has_chutes


class ReentrySim:
    def __init__(self, cap, body=EARTH, entry_fpa_deg=-3.5, entry_speed_ms=None,
                 atm_disp=1.0, lat_deg=30.97, entry_alt_m=None,
                 speed_is_inertial=False):
        self.b = body
        self.cap = cap
        mu, R = body["mu"], body["R_m"]
        v = entry_speed_ms or 1.03 * math.sqrt(mu / (R + PARKING_ALT_M))
        fpa = math.radians(entry_fpa_deg)
        self.r = R + (entry_alt_m if entry_alt_m is not None else body["atm_top_m"])
        self.v_rot = body["rot_vel_eq"] * math.cos(math.radians(lat_deg))
        self.vr = v * math.sin(fpa)
        self.vt = v * math.cos(fpa) + (0.0 if speed_is_inertial else self.v_rot)
        self.m = cap.mass_t * 1000.0
        self.ablator_t = cap.ablator_mass_t
        self.Rn = max(0.5, 0.45 * cap.diameter_m)
        self.As = math.pi * (cap.diameter_m / 2.0) ** 2
        self.atm_disp = atm_disp
        self.t = 0.0
        self.dead = None
        self.landed = False
        self.chutes_deployed = False
        self.touchdown_ms = None
        self.max_g = self.max_q = self.max_qdot = 0.0
        self._last = self._env(self.r, self.vr, self.vt, 0.0, 0.0)

    # --- environment and forces --------------------------------------------
    def _env(self, r, vr, vt, aoa, bank):
        b = self.b
        h = r - b["R_m"]
        rho, p, T, a = atm.atmosphere(h, b, self.atm_disp)
        vt_air = vt - self.v_rot * (r / b["R_m"])
        v_air = math.sqrt(vr * vr + vt_air * vt_air)
        q = 0.5 * rho * v_air * v_air
        drag = q * (1.35 + 0.95 * abs(aoa) / 30.0) * self.As
        lift = drag * self.cap.lift_to_drag * (aoa / 30.0) * math.cos(math.radians(bank))
        q_conv = b["k_sg"] * math.sqrt(rho / self.Rn) * v_air ** 3
        q_rad = 0.0
        if v_air > 9500.0:
            q_rad = (1.6e4 * (rho / 0.002) ** 1.2
                     * ((v_air - 8500.0) / 1800.0) ** 5 * min(4.0, self.Rn))
        return {"h": h, "rho": rho, "p": p, "a": a, "v_air": v_air,
                "vt_air": vt_air, "q": q, "drag": drag, "lift": lift,
                "q_conv": q_conv, "q_rad": q_rad}

    def _deriv(self, s, aoa, bank):
        r, _, vr, vt = s
        e = self._env(r, vr, vt, aoa, bank)
        ar = -self.b["mu"] / (r * r) + vt * vt / r
        at = -vr * vt / r
        v = e["v_air"]
        if v > 1e-6:
            # drag opposes the air-relative velocity; lift is perpendicular to it
            ar += (-e["drag"] * vr + e["lift"] * e["vt_air"]) / (v * self.m)
            at += (-e["drag"] * e["vt_air"] - e["lift"] * vr) / (v * self.m)
        return (vr, vt / r, ar, at)

    # --- one 0.5 s step -----------------------------------------------------
    def advance(self, cmd):
        aoa = _clamp(float(cmd.get("aoa_cmd_deg", 0.0)), -30.0, 30.0)
        bank = _clamp(float(cmd.get("bank_deg", 0.0)), -180.0, 180.0)
        s = (self.r, 0.0, self.vr, self.vt)
        k1 = self._deriv(s, aoa, bank)
        k2 = self._deriv(tuple(s[i] + 0.5 * DT * k1[i] for i in range(4)), aoa, bank)
        k3 = self._deriv(tuple(s[i] + 0.5 * DT * k2[i] for i in range(4)), aoa, bank)
        k4 = self._deriv(tuple(s[i] + DT * k3[i] for i in range(4)), aoa, bank)
        self.r, _, self.vr, self.vt = (
            s[i] + DT / 6.0 * (k1[i] + 2 * k2[i] + 2 * k3[i] + k4[i]) for i in range(4))
        self.t += DT

        e = self._env(self.r, self.vr, self.vt, aoa, bank)
        self._last = e
        qdot = e["q_conv"] + e["q_rad"]
        g = math.hypot(e["drag"], e["lift"]) / (self.m * G0)
        self.max_g = max(self.max_g, g)
        self.max_q = max(self.max_q, e["q"])
        self.max_qdot = max(self.max_qdot, qdot)

        if qdot > ABLATE_ONSET_WM2:
            self.ablator_t -= (qdot - ABLATE_ONSET_WM2) * self.As / ABLATOR_HEAT_J_PER_KG * DT / 1000.0
        if self.ablator_t <= 0.0 and qdot > BURN_THROUGH_WM2:
            self.dead = "rud_burn_through"
        elif g > G_LIMIT:
            self.dead = "rud_g_load"
        elif (self.cap.has_chutes and e["h"] < CHUTE_ALT_M
              and e["v_air"] / e["a"] < CHUTE_MACH):
            self._touch_down(8.0 * math.sqrt(self.m / 1000.0 / CHUTE_MAX_MASS_T))
        elif e["h"] <= 0.0:
            self._touch_down(e["v_air"])
        elif e["h"] > self.b["atm_top_m"] + 5000.0 and self.vr > 0.0:
            self.dead = "skipped_out"
        return self.telem()

    def _touch_down(self, v):
        self.chutes_deployed = self.cap.has_chutes
        self.landed = True
        self.touchdown_ms = v
        if v > TOUCHDOWN_MAX_MS:
            self.dead = "rud_touchdown"

    @property
    def ok(self):
        return self.landed and self.dead is None

    # --- FLIGHT_VM_SPEC key names -------------------------------------------
    def telem(self):
        e = self._last
        b = self.b
        return {
            "phase": "atmospheric_reentry", "body_id": "earth", "t": self.t,
            "alt_m": e["h"], "r_m": self.r, "body_radius_m": b["R_m"],
            "body_mu_m3_s2": b["mu"], "body_g_ms2": b["g0"],
            "v_radial_ms": self.vr, "v_tangential_ms": self.vt,
            "v_rel_tangential_ms": e["vt_air"], "speed_ms": e["v_air"],
            "v_air_ms": e["v_air"], "mach": e["v_air"] / e["a"],
            "dyn_pressure_pa": e["q"], "atm_pressure_pa": e["p"],
            "heat_flux_wm2": e["q_conv"] + e["q_rad"],
            "convective_heat_wm2": e["q_conv"], "radiative_heat_wm2": e["q_rad"],
            "ablator_remaining_t": max(0.0, self.ablator_t),
            "g_load": math.hypot(e["drag"], e["lift"]) / (self.m * G0),
            "mass_t": self.m / 1000.0,
            "max_touchdown_speed_ms": TOUCHDOWN_MAX_MS,
            "chutes_deployed": self.chutes_deployed,
            "chute_max_mass_t": CHUTE_MAX_MASS_T if self.cap.has_chutes else 0.0,
        }
