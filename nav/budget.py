"""Delta-v and propellant bookkeeping.

PHYSICS_SPEC section 3 (docs/docs_physics.txt):

    dv = Isp_vac * 9.80665 * ln(m_0 / m_f)
    m_prop = m_0 * (1 - exp(-dv / (Isp_vac * 9.80665)))
    dv_oberth = sqrt(v_inf^2 + v_esc^2) - v_circ,  v_esc = sqrt(2) * v_circ

Masses in tonnes, Isp in seconds, delta-v in m/s unless the name says km/s.
Stdlib only; run with `python3 -I`.
"""
import math

G0_MS2 = 9.80665


def tsiolkovsky_dv_ms(isp_s, m0_t, mf_t):
    """Delta-v from burning down from m0_t to mf_t."""
    if mf_t <= 0.0 or m0_t < mf_t:
        raise ValueError("need m0 >= mf > 0, got m0=%r mf=%r" % (m0_t, mf_t))
    return isp_s * G0_MS2 * math.log(m0_t / mf_t)


def propellant_for_dv_t(isp_s, m0_t, dv_ms):
    """Propellant burned by a stage of initial mass m0_t to deliver dv_ms."""
    if dv_ms < 0.0:
        raise ValueError("dv must be >= 0, got %r" % (dv_ms,))
    return m0_t * (1.0 - math.exp(-dv_ms / (isp_s * G0_MS2)))


def can_afford(isp_s, dry_t, prop_t, payload_t, dv_ms):
    """Margin in m/s: delta-v available with all propellant, minus dv_ms.

    Positive means the burn fits; negative is the shortfall.
    """
    mf = dry_t + payload_t
    return tsiolkovsky_dv_ms(isp_s, mf + prop_t, mf) - dv_ms


def oberth_dv_kms(v_inf_kms, mu, r_p_km):
    """Burn from a circular parking orbit of radius r_p_km to reach v_inf_kms."""
    v_circ = math.sqrt(mu / r_p_km)
    return math.sqrt(v_inf_kms * v_inf_kms + 2.0 * v_circ * v_circ) - v_circ
