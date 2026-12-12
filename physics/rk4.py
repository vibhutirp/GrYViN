"""0.5 s polar 2D RK4 ascent twin -- PHYSICS_SPEC sections 4.1-4.3.

Known divergence from the server: mass is advanced with the step-start mdot
rather than inside the RK4 tableau (the spec states the integrator state as
(r, theta, v_r, v_t) only). Over dt = 0.5 s this is small, but it is exactly
why flight software must close the loop on measured apsides instead of
following a timed schedule.
"""
import math
from constants import EARTH, G0, DT, RUD, ORBIT
import atmosphere as atm


def _clamp(x, lo, hi):
    return lo if x < lo else (hi if x > hi else x)


def apsides(r, vr, vt, mu, R):
    """Vis-viva, exactly as the flight computer must do it onboard."""
    v2 = vr * vr + vt * vt
    E = 0.5 * v2 - mu / r
    h = r * vt
    ecc = math.sqrt(max(0.0, 1.0 + 2.0 * E * h * h / (mu * mu)))
    if E < 0.0:
        a = -mu / (2.0 * E)
        return a * (1.0 + ecc) - R, a * (1.0 - ecc) - R, ecc
    p = h * h / mu
    return float("inf"), p / (1.0 + ecc) - R, ecc


class AscentSim:
    def __init__(self, vehicle, spaceport, target_alt_m=400000.0,
                 live_wind_shear_ms=0.0, seed=None, body=EARTH,
                 launch_azimuth_deg=90.0):
        self.body = body
        self.vh = vehicle
        self.sp = spaceport
        self.target_alt_m = target_alt_m
        self.live_wind = live_wind_shear_ms
        # PHYSICS_SPEC section 2: v_rot = 465.1 * cos(lat) * sin(az). The default
        # of 90 deg (due east) gives the full cos(lat) assist; pass the real
        # launch azimuth, because 133.63 deg from Baja keeps only 72% of it.
        self.launch_azimuth_deg = launch_azimuth_deg
        self.v_rot = (body["rot_vel_eq"] * math.cos(math.radians(spaceport["lat_deg"]))
                      * math.sin(math.radians(launch_azimuth_deg)))

        if seed is None:
            self.atm_disp, self.thrust_disp, self.wind_disp = 1.0, 1.0, 0.0
        else:
            rng = _Lcg(seed)
            self.atm_disp = 0.985 + rng.next() * 0.030
            self.thrust_disp = 0.990 + rng.next() * 0.020
            self.wind_disp = -1.0 + rng.next() * 2.0

        self.r = body["R_m"]
        self.theta = 0.0
        self.vr = 0.0
        self.vt = self.v_rot
        self.t = 0.0
        self.stage_idx = 0
        self.prop_t = [s.prop_t for s in vehicle["stages"]]
        self.fairing_attached = True
        self.seco = False
        self.dead = None
        self.max_q_seen = 0.0
        self.max_g_seen = 0.0

    # -- masses -------------------------------------------------------------
    def mass_t(self):
        m = self.vh["payload_t"] + self.vh.get("fixed_t", 0.0)
        if self.fairing_attached:
            m += self.vh["fairing"]["mass_t"]
        for i in range(self.stage_idx, len(self.vh["stages"])):
            m += self.vh["stages"][i].dry_t + self.prop_t[i]
        return m

    def max_q_limit(self):
        base = self.vh["fairing"]["max_q_pa"]
        if not self.fairing_attached and self._in_atmosphere():
            return RUD["max_q_unfaired_in_atm_pa"]
        return base

    def _in_atmosphere(self):
        return (self.r - self.body["R_m"]) < self.body["atm_top_m"]

    # -- forces -------------------------------------------------------------
    def _env(self, r, vr, vt, pitch_deg, throttle, active_engines):
        b, st = self.body, self.vh["stages"][self.stage_idx]
        alt = r - b["R_m"]
        h_asl = max(0.0, alt) + max(0.0, self.sp["elevation_m"])
        rho, p_amb, T, a_snd = atm.atmosphere(h_asl, b, self.atm_disp)
        v_wind = atm.wind_shear(h_asl, b, self.live_wind, self.wind_disp)
        v_air_t = vt - self.v_rot * (r / b["R_m"]) - v_wind
        v_air = math.hypot(vr, v_air_t)
        mach = v_air / a_snd if a_snd > 0 else 0.0
        q = 0.5 * rho * v_air * v_air

        pitch = math.radians(pitch_deg)
        fpa = math.atan2(vr, v_air_t) if v_air > 15.0 else math.pi / 2.0
        aoa = min(math.pi, abs(pitch - fpa)) if v_air > 40.0 else 0.0

        a_ref, f_over = atm.ref_area(self.fairing_attached,
                                     self.vh["fairing"]["diameter_m"])
        if f_over is None:
            f_over = _clamp(self.vh["fairing"]["length_m"]
                            / self.vh["fairing"]["diameter_m"], 1.5, 12.0)
        cd = atm.drag_coefficient(mach, self.fairing_attached, f_over)
        drag = 0.5 * rho * v_air * v_air * cd * a_ref
        if v_air > 1e-6:
            d_r, d_t = -drag * vr / v_air, -drag * v_air_t / v_air
        else:
            d_r = d_t = 0.0

        f_max, isp_eff = atm.propulsion(p_amb, st.eps, st.isp_vac, st.n_eng,
                                        st.thrust_per_engine_kn, self.thrust_disp)
        if throttle > 0.0 and self.prop_t[self.stage_idx] > 1e-6:
            thr = _clamp(throttle, 0.32, 1.0) * (active_engines / st.n_eng)
            F = f_max * thr
        else:
            F = 0.0
        mdot = -F / (isp_eff * G0) if F > 0 else 0.0
        return {"F_r": F * math.sin(pitch), "F_t": F * math.cos(pitch),
                "D_r": d_r, "D_t": d_t, "mdot": mdot, "q": q, "mach": mach,
                "rho": rho, "p_amb": p_amb, "v_air": v_air, "v_air_t": v_air_t,
                "aoa": aoa, "F": F, "isp_eff": isp_eff, "f_max": f_max,
                "alt": alt, "h_asl": h_asl}

    def _deriv(self, r, theta, vr, vt, m_kg, pitch_deg, throttle, active):
        b = self.body
        e = self._env(r, vr, vt, pitch_deg, throttle, active)
        return (vr,
                vt / r - self.v_rot / b["R_m"],
                (e["F_r"] + e["D_r"]) / m_kg - b["mu"] / (r * r) + vt * vt / r,
                (e["F_t"] + e["D_t"]) / m_kg - (vr * vt) / r), e

    # -- one 0.5 s step -----------------------------------------------------
    def advance(self, cmd):
        throttle = float(cmd.get("throttle", 0.0))
        pitch = _clamp(float(cmd.get("pitch_deg", 90.0)), -90.0, 90.0)
        st = self.vh["stages"][self.stage_idx]
        active = int(cmd.get("active_engines", st.n_eng))
        active = max(1, min(active, st.n_eng))
        if throttle > 0.0:
            throttle = _clamp(throttle, 0.32, 1.0)

        if cmd.get("fairing_jettison") and self.fairing_attached:
            self.fairing_attached = False
        if cmd.get("stage_sep") and self.stage_idx < len(self.vh["stages"]) - 1:
            self.stage_idx += 1
            st = self.vh["stages"][self.stage_idx]
            active = min(active, st.n_eng)

        m_kg = self.mass_t() * 1000.0
        y = (self.r, self.theta, self.vr, self.vt)
        k1, e1 = self._deriv(*y, m_kg, pitch, throttle, active)
        y2 = tuple(y[i] + 0.5 * DT * k1[i] for i in range(4))
        k2, _ = self._deriv(*y2, m_kg, pitch, throttle, active)
        y3 = tuple(y[i] + 0.5 * DT * k2[i] for i in range(4))
        k3, _ = self._deriv(*y3, m_kg, pitch, throttle, active)
        y4 = tuple(y[i] + DT * k3[i] for i in range(4))
        k4, _ = self._deriv(*y4, m_kg, pitch, throttle, active)

        self.r, self.theta, self.vr, self.vt = tuple(
            y[i] + DT / 6.0 * (k1[i] + 2 * k2[i] + 2 * k3[i] + k4[i]) for i in range(4))
        self.t += DT

        burned_t = -e1["mdot"] * DT / 1000.0
        self.prop_t[self.stage_idx] = max(0.0, self.prop_t[self.stage_idx] - burned_t)

        # RUD checks (section 4.3)
        q, qmax = e1["q"], self.max_q_limit()
        self.max_q_seen = max(self.max_q_seen, q)
        a_ng = math.hypot(e1["F_r"] + e1["D_r"], e1["F_t"] + e1["D_t"]) / m_kg / G0
        self.max_g_seen = max(self.max_g_seen, a_ng)
        if q > qmax:
            self.dead = "RUD max_q %.0f > %.0f Pa" % (q, qmax)
        elif q > RUD["aoa_q_floor_pa"] and q * math.sin(e1["aoa"]) > RUD["aoa_q_frac"] * qmax:
            self.dead = "RUD aoa load at q=%.0f Pa, aoa=%.1f deg" % (q, math.degrees(e1["aoa"]))
        elif a_ng > RUD["axial_g"]:
            self.dead = "RUD axial %.1f g" % a_ng
        elif not self.fairing_attached:
            qdot = self.body["k_sg"] * math.sqrt(max(0.0, e1["rho"]) / 1.5) * e1["v_air"] ** 3
            if qdot > RUD["unfaired_qdot_wm2"]:
                self.dead = "RUD unfaired heating %.0f W/m2" % qdot
        if self.r <= self.body["R_m"] - 1.0:
            self.dead = self.dead or "impact"
        return e1

    # -- telemetry the onboard VM sees -------------------------------------
    def telem(self, e=None):
        b = self.body
        st = self.vh["stages"][self.stage_idx]
        alt = self.r - b["R_m"]
        if e is None:
            e = self._env(self.r, self.vr, self.vt, 90.0, 0.0, st.n_eng)
        f_max, isp_eff = atm.propulsion(e["p_amb"], st.eps, st.isp_vac, st.n_eng,
                                        st.thrust_per_engine_kn, self.thrust_disp)
        m_t = self.mass_t()
        return {
            "phase": "ascent", "body_id": b["id"], "t": self.t,
            "alt_m": alt, "r_m": self.r,
            "body_radius_m": b["R_m"], "body_mu_m3_s2": b["mu"],
            "body_g_ms2": b["g0"], "gravity_ms2": b["g0"],
            "local_g_ms2": b["mu"] / (self.r * self.r),
            "rot_vel_ms": self.v_rot,
            "escape_vel_ms": math.sqrt(2.0 * b["mu"] / self.r),
            "target_alt_m": self.target_alt_m,
            "downrange_m": self.theta * b["R_m"], "pad_error_m": 0.0,
            "v_radial_ms": self.vr, "v_tangential_ms": self.vt,
            "v_rel_tangential_ms": self.vt - self.v_rot * (self.r / b["R_m"]),
            "v_surface_ms": math.hypot(self.vr, self.vt - self.v_rot * (self.r / b["R_m"])),
            "v_air_ms": e["v_air"], "wind_shear_ms": self.live_wind,
            "orbital_speed_ms": math.sqrt(b["mu"] / self.r),
            "speed_ms": math.hypot(self.vr, self.vt),
            "mach": e["mach"], "dyn_pressure_pa": e["q"],
            "max_q_limit_pa": self.max_q_limit(),
            "aoa_deg": math.degrees(e["aoa"]), "atm_pressure_pa": e["p_amb"],
            "heat_flux_wm2": b["k_sg"] * math.sqrt(max(0.0, e["rho"]) / 1.5) * e["v_air"] ** 3,
            "g_load": math.hypot(e["F_r"] + e["D_r"], e["F_t"] + e["D_t"]) / (m_t * 1000.0) / G0,
            "mass_t": m_t, "stage_idx": self.stage_idx,
            "stage_fuel_t": self.prop_t[self.stage_idx],
            "engine_count": st.n_eng,
            "single_engine_thrust_kn": st.thrust_per_engine_kn,
            "min_throttle": 0.32, "max_thrust_kn": f_max / 1000.0,
            "isp_eff_s": isp_eff, "nozzle_eps": st.eps,
            "fairing_attached": self.fairing_attached,
        }

    # -- success criterion (section 4.3) -----------------------------------
    def orbit_ok(self, last_throttle):
        b = self.body
        apo, peri, ecc = apsides(self.r, self.vr, self.vt, b["mu"], b["R_m"])
        target = max(self.target_alt_m, b["atm_top_m"] + 35000.0)
        min_peri = b["atm_top_m"] + ORBIT["atmospheric_peri_margin_m"]
        ok = (peri >= min_peri and ecc < ORBIT["e_max"]
              and apo < ORBIT["apo_factor"] * target
              and last_throttle < ORBIT["seco_throttle"])
        return ok, apo, peri, ecc


class _Lcg:
    """Deterministic local PRNG so a seed means the same sweep on every laptop."""
    def __init__(self, seed):
        self.s = (seed * 6364136223846793005 + 1442695040888963407) & ((1 << 64) - 1)
    def next(self):
        self.s = (self.s * 6364136223846793005 + 1442695040888963407) & ((1 << 64) - 1)
        return ((self.s >> 11) & ((1 << 53) - 1)) / float(1 << 53)
