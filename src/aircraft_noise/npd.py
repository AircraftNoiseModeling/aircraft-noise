import warnings
from functools import cache
from typing import Literal

import numpy as np

from aircraft_noise.anp.anp import ANP_Database
from aircraft_noise.units import FT_TO_M, Distance, DistanceArray


def get_segment_power_setting(
    segment_start_power: float,
    segment_end_power: float,
    q: DistanceArray,
    segment_length: Distance,
) -> np.ndarray:
    """
    NPD power parameter at the closest point of approach of each receiver (Doc 29 5th ed.
    Vol 2 §4.4.2, eq. 4-12): P² interpolated linearly along the segment, the value of the
    nearest end when the point lies outside the segment (q < 0 or q > L).
    """
    P1_sq = segment_start_power * segment_start_power
    P2_sq = segment_end_power * segment_end_power
    frac = np.clip(q / segment_length, 0.0, 1.0)  # q < 0: P1, q > L: P2
    return np.sqrt(np.maximum(P1_sq + frac * (P2_sq - P1_sq), 0.0))  # Eq. 4-12


NPD_DISTANCES_FT = (200, 400, 630, 1000, 2000, 4000, 6300, 10000, 16000, 25000)
"""Tabulated NPD distances, ft (ANP database)."""
_LOG_NPD_DISTANCES = np.log10(NPD_DISTANCES_FT)

MAX_POWER_EXTRAPOLATION_DB = 5.0
"""Doc 29 5th ed. Vol 2 §4.2: power extrapolation more than this far from the NPD envelope may be unrealistic."""


@cache
def _npd_table(anp: ANP_Database, ac_id: str, noise_type: str, op_type: str) -> tuple[np.ndarray, np.ndarray]:
    """Tabulated power settings (increasing) and levels (one row per power, one column per NPD distance)."""
    npd_curves = anp.get_npd_data(aircraft_id=ac_id, noise_type=noise_type, op_type=op_type)
    if len(npd_curves) < 2:
        raise ValueError(f"Cannot interpolate in power: {ac_id} {noise_type} {op_type} has a single NPD curve")
    powers = np.array([r.power_setting for r in npd_curves])
    table = np.array([[r.distance_levels[d] for d in NPD_DISTANCES_FT] for r in npd_curves])
    return powers, table


def npd_levels(
    anp: ANP_Database,
    ac_id: str,
    noise_type: Literal["SEL", "LAmax"],
    op_type: Literal["A", "D"],
    power_setting: np.ndarray,
    distance: DistanceArray,
) -> np.ndarray:
    """
    NPD level (SEL or LAmax) at each pair of power setting and slant distance (arrays of the
    same shape), Doc 29 5th ed. Vol 2 §4.2:

    - in power, linear interpolation between the two curves around the power (eq. 4-3) and
      extrapolation from the two nearest ones outside the table, with a warning beyond
      ``MAX_POWER_EXTRAPOLATION_DB`` from the envelope;
    - in distance, log-distance interpolation (eq. 4-4), extrapolation outside the table
      (eq. 4-5a / 4-5b) and a lower limit of 30 m.
    """
    powers, table = _npd_table(anp, ac_id, noise_type, op_type)

    # power: the interval containing the power, or the first / last one to extrapolate
    i = np.clip(np.searchsorted(powers, power_setting) - 1, 0, len(powers) - 2)
    frac_P = (power_setting - powers[i]) / (powers[i + 1] - powers[i])

    outside = (power_setting < powers[0]) | (power_setting > powers[-1])
    if outside.any():
        curves = table[i[outside]] + frac_P[outside, None] * (table[i[outside] + 1] - table[i[outside]])
        edges = np.where((power_setting[outside] < powers[0])[:, None], table[0], table[-1])
        if np.abs(curves - edges).max() > MAX_POWER_EXTRAPOLATION_DB:
            warnings.warn(
                f"NPD power extrapolation for {ac_id} {noise_type} {op_type} goes more than "
                f"{MAX_POWER_EXTRAPOLATION_DB:g} dB beyond the tabulated curves",
                stacklevel=2,
            )

    # distance: the interval containing the distance, or the first / last one to extrapolate
    log_d = np.log10(np.maximum(distance, 30.0) / FT_TO_M)
    j = np.clip(np.searchsorted(_LOG_NPD_DISTANCES, log_d) - 1, 0, len(NPD_DISTANCES_FT) - 2)
    frac_d = (log_d - _LOG_NPD_DISTANCES[j]) / (_LOG_NPD_DISTANCES[j + 1] - _LOG_NPD_DISTANCES[j])

    level_1 = table[i, j] + frac_P * (table[i + 1, j] - table[i, j])
    level_2 = table[i, j + 1] + frac_P * (table[i + 1, j + 1] - table[i, j + 1])
    return level_1 + (level_2 - level_1) * frac_d
