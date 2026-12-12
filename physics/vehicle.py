"""Starter Lifter Mk-I, built from the published blueprint table + the
dry-mass floor in PHYSICS_SPEC section 3."""
import math
from constants import PROPELLANTS

def _clamp(x, lo, hi):
    return lo if x < lo else (hi if x > hi else x)

def dry_mass_floor(m_prop_t, propellant, eps, n_eng, f_total_kn,
                   reusable, vacuum_built=False):
    tmf = PROPELLANTS[propellant]["tank_mass_frac"]
    if propellant == "lh2_ntp":
        m_eng = 3.2 + f_total_kn / 95.0
    elif propellant == "xenon_hall":
        m_eng = 0.8 + 0.45 * f_total_kn
    else:
        m_eng = max(f_total_kn / 1150.0, 0.08 * n_eng)
    m_reuse = min(4.5, 0.6 + 0.012 * m_prop_t) if reusable else 0.0
    base = (m_prop_t * tmf * (0.82 if vacuum_built else 1.0)
            + m_eng + 0.004 * (eps - 8) + m_reuse + 0.45)
    return max(0.6, base)

class Stage:
    def __init__(self, name, propellant, prop_t, n_eng, thrust_kn, eps, reusable):
        self.name = name
        self.propellant = propellant
        self.prop_t = prop_t
        self.n_eng = n_eng
        self.thrust_per_engine_kn = thrust_kn
        self.eps = eps
        self.reusable = reusable
        self.f_total_kn = n_eng * thrust_kn
        self.dry_t = dry_mass_floor(prop_t, propellant, eps, n_eng,
                                    self.f_total_kn, reusable)
        eps_norm = _clamp(math.log(eps / 8.0) / math.log(15.0), 0.0, 1.0)
        self.isp_vac = PROPELLANTS[propellant]["isp_base"] * (0.91 + 0.13 * eps_norm)

    @property
    def wet_t(self):
        return self.dry_t + self.prop_t

# ASSUMPTION: the published blueprint table gives no fairing mass. 2.0 t is a
# physically sane figure for a 4.8 m x 12.5 m composite fairing. The vehicle
# has ~5 km/s of margin, so this does not change whether we reach orbit --
# but replace it if the real number turns up in a receipt or the HITL trace.
FAIRING_MASS_T = 2.0

def starter_lifter(payload_t=0.0):
    """bp_starter_lifter_mk1, exactly as published in the quickstart table."""
    return {
        "name": "bp_starter_lifter_mk1",
        "stages": [
            Stage("Booster-S1", "methalox", 410.0, 9, 890.0, 16.0, True),
            Stage("Upper-S2", "hydrolox", 110.0, 2, 580.0, 78.0, False),
        ],
        "fairing": {"diameter_m": 4.8, "length_m": 12.5,
                    "mass_t": FAIRING_MASS_T, "max_q_pa": 54000.0},
        "payload_t": payload_t,
    }
