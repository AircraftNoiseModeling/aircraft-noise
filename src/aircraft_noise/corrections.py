
import math

import numpy as np

from aircraft_noise.anp.classes import ANP_Aircraft
from aircraft_noise.meteo import MeteoConditions
from aircraft_noise.units import Distance, DistanceArray, Speed, SpeedArray

MIN_DF_DB = -150.0  # Recommended lower bound for ΔF [dB] (Doc 29)
NPD_REFERENCE_SPEED = Speed.from_knots(160)
"""Reference speed of the NPD data, 160 kt (Doc 29 5th ed. Vol 2 §4.5.1 and §4.5.6)."""

def compute_scaled_distance(
    raw_baseline_SEL_dB: np.ndarray,
    raw_baseline_LAmax_dB: np.ndarray,
    V_ref: Speed = NPD_REFERENCE_SPEED,
) -> DistanceArray:
    """
    Scaled distance dλ of the finite-segment correction, one per receiver (Doc 29 5th ed.
    Vol 2 §4.5.6, definitions under eq. 4-20; derivation in Appendix E):
    dλ = d0·10^((LE∞ − Lmax)/10) and d0 = (2/π)·V_ref·t0, with t0 = 1 s, both levels read
    from the NPD data and ``V_ref`` the NPD reference speed (160 kt, 270.05 ft/s).
    """
    d0 = (2.0 / math.pi) * V_ref  # m, with t0 = 1 s
    return DistanceArray(d0 * 10.0 ** (0.1 * (raw_baseline_SEL_dB - raw_baseline_LAmax_dB)))


def compute_noise_fractions(
    q: DistanceArray,
    segment_len: Distance,
    scaled_distance: DistanceArray,
) -> np.ndarray:
    """
    Finite-segment correction ΔF (dB) of exposure levels, one per receiver (Doc 29 5th ed.
    Vol 2 §4.5.6, eq. 4-20): ΔF = 10·lg(F), with F the fraction of the energy of the
    infinite flight path received from the segment, and a lower limit of −150 dB. ``q`` is
    the distance from the segment start to the closest point of approach, positive in the
    direction of flight.
    """
    a1 = -q / scaled_distance
    a2 = -(q - segment_len) / scaled_distance

    # Eq. 4-20: (1/π)[(a2/(1+a2²)+atan(a2)) − (a1/(1+a1²)+atan(a1))]
    t2 = (a2 / (1.0 + a2 * a2)) + np.arctan(a2)
    t1 = (a1 / (1.0 + a1 * a1)) + np.arctan(a1)
    Fsel = (1.0 / math.pi) * (t2 - t1)

    # far from a short segment both terms nearly cancel and Fsel can round to <= 0
    positive = Fsel > 0.0
    dF_sel_dB = np.full_like(Fsel, MIN_DF_DB)
    dF_sel_dB[positive] = np.maximum(10.0 * np.log10(Fsel[positive]), MIN_DF_DB)
    return dF_sel_dB


def lateral_directivity_correction(ac: ANP_Aircraft, phi_deg: np.ndarray) -> np.ndarray:
    """
    Engine installation correction ΔI (dB) at each depression angle φ (deg), Doc 29 5th ed.
    Vol 2 §4.5.3, eq. 4-15 and 4-16; for a negative φ, ΔI(φ) = ΔI(0). The coefficients follow
    the aircraft's ``lateral_directivity``: fuselage- or wing-mounted engines; propeller
    aircraft and unrecognised values get no correction.
    """
    coefficients = _installation_coefficients(ac)
    if coefficients is None:
        return np.zeros_like(phi_deg, dtype=float)
    a, b, c_val = coefficients
    phi_rad = np.radians(np.maximum(phi_deg, 0.0))
    numerator = (a * (np.cos(phi_rad)**2) + np.sin(phi_rad)**2)**b
    denominator = c_val * (np.sin(2 * phi_rad)**2) + (np.cos(2 * phi_rad)**2)
    return 10.0 * np.log10(numerator / denominator)


def _installation_coefficients(ac: ANP_Aircraft) -> tuple[float, float, float] | None:
    """a, b, c of eq. 4-15 for the aircraft's installation; ``None``: no correction."""
    direct_str = ac.lateral_directivity.lower()
    if "prop" in direct_str:
        return None
    if "fuselage" in direct_str:
        return 0.1225, 0.329, 1.0
    if "wing" in direct_str:
        return 0.0039, 0.062, 0.8786
    return None


def lateral_attenuation(beta_deg: np.ndarray, lateral_distance: DistanceArray) -> np.ndarray:
    """
    Lateral attenuation Λ(β, ℓ) = Γ(ℓ)·Λ(β) (dB) at each pair of elevation angle β (deg) and
    lateral distance ℓ from the receiver to the ground track, Doc 29 5th ed. Vol 2 §4.5.4,
    eq. 4-18 and 4-19a to 4-19d. A negative β counts as 0 (Λ(β) = 10.857, as recommended);
    above 50°, Λ(β) = 0.
    """
    gamma_val = np.where(lateral_distance <= 914.0, 1.089 - 1.089 * np.exp(-0.00274 * lateral_distance), 1.0)
    beta_deg = np.maximum(beta_deg, 0.0)
    lambda_beta = np.where(beta_deg <= 50.0, 1.137 - 0.0229 * beta_deg + 9.72 * np.exp(-0.142 * beta_deg), 0.0)
    return gamma_val * lambda_beta


def duration_correction_for_SEL(speed: SpeedArray, V_ref: Speed = NPD_REFERENCE_SPEED) -> np.ndarray:
    """
    Duration correction ΔV = 10·lg(V_ref / V) (dB) of exposure levels at each segment speed
    (Doc 29 5th ed. Vol 2 §4.5.1, eq. 4-14); ``V_ref`` is the NPD reference speed, 160 kt.
    """
    if np.any(speed <= 0.0):
        raise ValueError("Speed must be greater than zero to compute duration correction.")
    return 10.0 * np.log10(V_ref / speed)


def start_of_roll_correction(ac: ANP_Aircraft, q: DistanceArray, d_SOR: DistanceArray) -> np.ndarray:
    """
    Start-of-roll directivity correction ΔSOR (dB), Doc 29 5th ed. Vol 2 §4.5.7, eq. 4-22 to
    4-25, at each pair of along-track distance q and distance dSOR. Zero ahead of the
    aircraft (q ≥ 0) and at dSOR = 0. Whether the correction applies is the caller's decision.
    """
    behind = (q < 0.0) & (d_SOR != 0.0)
    if np.any(behind & (-q > d_SOR)):
        raise ValueError("Invalid geometry: |q| cannot be greater than d_SOR.")
    psi = np.degrees(np.arccos(q[behind] / d_SOR[behind]))  # ψ in degrees (90°–180°)

    # --- ΔSOR₀(ψ), eq. 4-24a / 4-24b ---
    if (ac.engine_type or "").lower().startswith("jet"):
        deltaSOR0 = dsor0_jet(psi)
    else:
        deltaSOR0 = dsor0_prop(psi)

    # Scaling relative to the Doc 29 reference distance dSOR0 = 2500 ft (≈ 762 m)
    dSOR0 = Distance.from_feet(2500.0)
    deltaSOR = np.zeros(q.shape)
    deltaSOR[behind] = deltaSOR0 * np.minimum(dSOR0 / d_SOR[behind], 1.0)
    return deltaSOR


def dsor0_jet(psi: np.ndarray) -> np.ndarray:
    """
    ΔSOR₀(ψ) of turbofan aircraft, ψ in degrees between 90 and 180 (Doc 29 5th ed. Vol 2
    eq. 4-24a). Negative values are kept.
    """
    chi = np.pi * psi / 180.0          # χ = (π·ψ)/180
    ln_chi = np.log(chi)

    return (
        2329.44
        - 8.0573 * psi
        + 11.51 * np.exp(chi)
        - (3.4601 * psi) / ln_chi
        - (17403338.3 * ln_chi) / (psi ** 2)
    )


def dsor0_prop(psi: np.ndarray) -> np.ndarray:
    """
    ΔSOR₀(ψ) of turboprop aircraft, ψ in degrees between 90 and 180 (Doc 29 5th ed. Vol 2
    eq. 4-24b); also used for piston aircraft, which Doc 29 does not cover. The coefficients
    carry more digits than the printed equation.
    """
    inv = 1.0 / psi
    inv2 = inv * inv
    inv3 = inv2 * inv
    inv4 = inv2 * inv2
    inv5 = inv4 * inv
    inv6 = inv3 * inv3
    inv7 = inv4 * inv3

    return (
        -34643.898
        + 30722161.987 * inv
        - 11491573930.510 * inv2
        + 2349285669062.0 * inv3
        - 283584441904272.0 * inv4   # Coefficient per Doc 29 Vol. 2 Eq. (4-24b)
        + 20227150391251300.0 * inv5
        - 790084471305203000.0 * inv6
        + 13050687178273800000.0 * inv7
    )


def resolve_impedance_adjustment(meteo: MeteoConditions = None) -> float:
    """
    Acoustic impedance adjustment (dB), Doc 29 5th ed. Vol 2 §4.2.1, eq. 4-6 and 4-7, from
    the aerodrome pressure and temperature; without ``meteo``, 101.325 kPa and 15 °C.
    """
    p_kPa = 101.325
    T_C = 15.0
    if meteo:
        p_kPa = meteo.p_kPa
        T_C = meteo.T_C

    delta = p_kPa / 101.325
    theta = (T_C + 273.15) / (15 + 273.15)
    impedance = 416.86 * (delta / math.sqrt(theta))  # Acoustic impedance (Z) under pressure/temperature scaling
    return 10.0 * math.log10(impedance / 409.81)