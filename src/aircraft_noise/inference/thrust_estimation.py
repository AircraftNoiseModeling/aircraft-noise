"""
Thrust estimation: corrected net thrust from the observed motion (Doc 29 5th ed. Vol 2
Appendix B, §B1 "Flight path analysis").

One force balance along the flight path serves every airborne point:

    N·CNT / (W/δ) = R·cos γ / cos ε + sin γ + a/g

with γ the flight path angle relative to the air (sin γ = ROC / V_T), ε the bank angle
and a the acceleration of the true airspeed. The Appendix B step equations (B-21 Climb,
B-24 Accelerate, B-30 Level, B-40 Descend, B-41 Descend-Decel, B-63 Level-Decel...) are
this balance with constants in place of the terms a procedure does not give; radar data
measure them, and no point has to be classified into a step type.

On the runway the balance misses friction, brakes and reverse thrust: the ground roll
takes the rated take-off thrust (§3.6.2, eq. B-9 to B-12) and the Land / Decelerate step
percentages (eq. B-79, B-81).

Thrusts are in pounds per engine, accelerations in ft/s², angles in radians.
"""

import math
from dataclasses import dataclass
from itertools import pairwise

from aircraft_noise.anp.anp import ANP_Database
from aircraft_noise.anp.classes import ANP_Aircraft, ANP_JetCoeff, ANP_PropCoeff
from aircraft_noise.inference.atmospheric import temperature_ratio
from aircraft_noise.units import G_FTPS2, Distance, Speed, Temperature, Weight

BREAKPOINT_TEMPERATURE_C = 30.0  # default engine flat-rating breakpoint, eq. B-11
DEFAULT_LANDING_ROLL_THRUST_PCT = 10.0  # Doc 29 §3.6.3 lower bound of the 10–40 % range
MIN_CNT_LB = 1.0  # Doc 29 §3.6.1 footnote 13 / §4.2: thrust below one pound per engine is reset to one pound


# ---------------------------------------------------------------------------------
# Airborne segments
# ---------------------------------------------------------------------------------

@dataclass(frozen=True)
class ThrustEstimate:
    """Corrected net thrust per engine of one airborne segment and the flap it assumed ("" with a fixed-point R)."""

    cnt_lb: float
    flap_id: str
    R: float


def cnt_force_balance(
    weight_lb: float,
    pressure_ratio: float,
    n_engines: int,
    r: float,
    climb_angle_rad: float,
    bank_rad: float,
    accel_ftps2: float,
) -> float:
    """
    Corrected net thrust per engine from the force balance along the flight path:
    CNT = (W/δ)/N · (R·cos γ / cos ε + sin γ + a/g), with γ relative to the air (positive
    climbing) and a the acceleration of the true airspeed.
    """
    wd_lb = weight_lb / pressure_ratio
    return wd_lb / n_engines * (
        r * math.cos(climb_angle_rad) / math.cos(bank_rad) + math.sin(climb_angle_rad) + accel_ftps2 / G_FTPS2
    )


def r_force_balance(
    cnt_lb: float,
    weight_lb: float,
    pressure_ratio: float,
    n_engines: int,
    climb_angle_rad: float,
    accel_ftps2: float,
) -> float:
    """Drag-over-lift ratio for which ``cnt_force_balance`` (wings level) returns ``cnt_lb``."""
    without_drag = cnt_force_balance(weight_lb, pressure_ratio, n_engines, 0.0, climb_angle_rad, 0.0, accel_ftps2)
    per_unit_r = cnt_force_balance(weight_lb, pressure_ratio, n_engines, 1.0, climb_angle_rad, 0.0, accel_ftps2) - without_drag
    return (cnt_lb - without_drag) / per_unit_r


# ---------------------------------------------------------------------------------
# Rated thrust (take-off roll) and landing roll
# ---------------------------------------------------------------------------------

def calculate_jet_thrust(coefficients: ANP_JetCoeff, cal_air_speed: Speed, pressure_alti: Distance, air_temperature: Temperature) -> float:
    """Rated corrected net thrust per engine of a jet (eq. B-9)."""
    return (
        coefficients.E +
        coefficients.F * cal_air_speed.to_knots() +
        coefficients.Ga * pressure_alti.to_feet() +
        coefficients.Gb * (pressure_alti.to_feet() ** 2) +
        coefficients.H * air_temperature.to_celsius()
    )


def calculate_propeller_thrust(coefficients: ANP_PropCoeff, true_air_speed: Speed, pressure_ratio: float) -> float:
    """Corrected net thrust per engine of a propeller aircraft (eq. B-12)."""
    return ( 326 * coefficients.prop_efficiency * coefficients.installed_power / true_air_speed.to_knots() ) / pressure_ratio


_HIGH_TEMP_RATING = {
    "MaxTakeoff": "MaxTkoffHiTemp",
    "ReduceTakeoff": "ReduTkoffHiTemp",
    "MaxClimb": "MaxClimbHiTemp",
    "ReduceClimb": "ReduceClimbHiTemp",
    "MaxContinuous": "MaxContHiTemp",
    "IdleApproach": "IdleApproachHiTemp",
}


def rated_jet_cnt(
    anp: ANP_Database,
    aircraft: ANP_Aircraft,
    thrust_rating: str,
    cas: Speed,
    pressure_altitude: Distance,
    air_temperature: Temperature,
) -> float:
    """
    Rated corrected net thrust per engine of a jet (§B4.1): the smaller of eq. B-9 with the
    rating's coefficients and eq. B-10 with its high-temperature coefficients. Without
    high-temperature coefficients, a departure rating takes the flat-rating approximation
    of eq. B-11 (breakpoint 30 °C).
    """
    coeffs = anp.get_jet_coefficient(aircraft.aircraft_id, thrust_rating)
    if coeffs is None:
        raise ValueError(f"No jet coefficients for aircraft {aircraft.aircraft_id!r}, rating {thrust_rating!r}")
    cnt = calculate_jet_thrust(coeffs, cas, pressure_altitude, air_temperature)

    hi_rating = _HIGH_TEMP_RATING.get(thrust_rating)
    hi_coeffs = anp.get_jet_coefficient(aircraft.aircraft_id, hi_rating) if hi_rating else None
    if hi_coeffs is not None:
        cnt_high = calculate_jet_thrust(hi_coeffs, cas, pressure_altitude, air_temperature)
    elif thrust_rating in ("MaxTakeoff", "ReduceTakeoff", "MaxClimb", "ReduceClimb"):
        t = air_temperature.to_celsius()
        t_b = BREAKPOINT_TEMPERATURE_C
        cnt_high = coeffs.F * cas.to_knots() + (coeffs.E + coeffs.H * t_b) * (1.0 - 0.006 * t) / (1.0 - 0.006 * t_b)
    else:
        cnt_high = cnt  # B4.1: high temperature estimation is not relevant for approach ratings
    return min(cnt, cnt_high)


def takeoff_roll_cnt(
    anp: ANP_Database,
    aircraft: ANP_Aircraft,
    cas: Speed,
    tas: Speed,
    pressure_altitude: Distance,
    air_temperature: Temperature,
    *,
    pressure_ratio: float = 1.0,
    weight: Weight | None = None,
) -> float:
    """
    Thrust per engine during the take-off ground roll, with the air temperature and
    pressure ratio on the runway.

    Aircraft with jet coefficients take the rated MaxTakeoff thrust at the CAS (§B4.1):
    linear in CAS, it rises along the roll as the constant thrust step per speed step of
    §3.6.2. Propeller aircraft take eq. B-12 at the TAS, not below the initial climb speed
    (§B4.2): the CAS C·√W of eq. B-15, converted to TAS with eq. B-7.
    """
    if anp.get_jet_coefficients(aircraft.aircraft_id):
        return rated_jet_cnt(anp, aircraft, "MaxTakeoff", cas, pressure_altitude, air_temperature)

    prop = anp.get_prop_coefficient(aircraft.aircraft_id, "MaxTakeoff")
    if prop is None:
        raise ValueError(f"No MaxTakeoff jet or propeller coefficients for aircraft {aircraft.aircraft_id!r}")
    floor_kt = 0.0
    if weight is not None:
        takeoff_aero = anp.get_aero_coefficient(aircraft.aircraft_id, "D", takeoff_flap_id(anp, aircraft.aircraft_id))
        if takeoff_aero.C is not None:
            density_ratio = pressure_ratio / temperature_ratio(air_temperature, Distance(0.0))
            floor_kt = takeoff_aero.C * math.sqrt(weight.to_pounds()) / math.sqrt(density_ratio)
    tas_kt = max(tas.to_knots(), floor_kt)
    if tas_kt <= 0.0:
        raise ValueError("Propeller thrust (eq. B-12) needs a non-zero airspeed; pass the aircraft weight to derive the initial climb speed")
    return calculate_propeller_thrust(prop, Speed.from_knots(tas_kt), pressure_ratio)


def takeoff_flap_id(anp: ANP_Database, aircraft_id: str) -> str:
    """
    Flap of the Takeoff step of the default departure; without one, the departure flap
    with a ground-roll coefficient B, highest R if several.
    """
    rows = anp.get_aero_coefficients(aircraft_id, "D")
    if not rows:
        raise ValueError(f"No 'D' aerodynamic coefficients for aircraft {aircraft_id!r}")
    known_flaps = {r.flap_id for r in rows}
    for step in anp.get_departure_profile(aircraft_id):
        if step.step_type == "Takeoff" and step.flap_id in known_flaps:
            return step.flap_id
    candidates = [r for r in rows if r.B is not None] or rows
    return max(candidates, key=lambda r: r.R).flap_id


def landing_roll_cnt_schedule(
    anp: ANP_Database,
    aircraft: ANP_Aircraft,
    touchdown_cnt: float | None,
    profile_id: str = "DEFAULT",
) -> tuple[list[float], list[float]]:
    """
    Thrust per engine along the landing roll, as break points (distance from touchdown in
    ft, CNT in lb) to interpolate linearly, from the ANP approach steps:

    * touchdown: ``touchdown_cnt``, the last airborne thrust (Doc 29 uses the final-approach
      force balance of eq. B-76); left out when ``None``;
    * end of the Land step: the start thrust of the first Decelerate step (eq. B-79);
    * end of each Decelerate step: the start thrust of the next one (eq. B-81).

    Without Land / Decelerate steps, 10 % of the maximum static thrust all along, the low
    end of the reverse thrust range of §3.6.3.
    """
    def pct_of_max_static(pct: float) -> float:
        return pct / 100.0 * aircraft.max_static_thrust

    steps = _land_and_decelerate_steps(anp, aircraft, profile_id)
    if steps is None:
        return [0.0], [pct_of_max_static(DEFAULT_LANDING_ROLL_THRUST_PCT)]
    land, decelerate = steps

    distances = [land.touchdown_roll.to_feet() if land.touchdown_roll else 0.0]
    cnts = [pct_of_max_static(decelerate[0].start_thrust)]
    for step, following in pairwise(decelerate):
        distances.append(distances[-1] + (step.rollout_distance.to_feet() if step.rollout_distance else 0.0))
        cnts.append(pct_of_max_static(following.start_thrust))
    if touchdown_cnt is not None:
        distances.insert(0, 0.0)
        cnts.insert(0, touchdown_cnt)
    return distances, cnts


def _land_and_decelerate_steps(anp: ANP_Database, aircraft: ANP_Aircraft, profile_id: str):
    """The Land step and the Decelerate steps with a start thrust; None when either is missing."""
    steps = anp.get_approach_profile(aircraft.aircraft_id, profile_id)
    land = next((s for s in steps if s.step_type == "Land"), None)
    decelerate = [s for s in steps if s.step_type == "Decelerate" and s.start_thrust is not None]
    return (land, decelerate) if land is not None and decelerate else None


def landing_roll_length_ft(anp: ANP_Database, aircraft: ANP_Aircraft, profile_id: str = "DEFAULT") -> float | None:
    """Touchdown-to-end distance of the ANP Land and Decelerate steps; None when the aircraft has none."""
    if _land_and_decelerate_steps(anp, aircraft, profile_id) is None:
        return None
    return landing_roll_cnt_schedule(anp, aircraft, None, profile_id)[0][-1]


def to_power_parameter(cnt_lb: float, aircraft: ANP_Aircraft) -> float:
    """
    The NPD power parameter of the aircraft from a corrected net thrust in lb per engine:
    pounds, or percent of the maximum static thrust (RPM parameters are not supported). A
    thrust below one pound is reset to one pound first (§3.6.1 footnote 13).
    """
    cnt_lb = max(cnt_lb, MIN_CNT_LB)
    if _power_is_percent(aircraft):
        return 100.0 * cnt_lb / aircraft.max_static_thrust
    return cnt_lb


def from_power_parameter(power: float, aircraft: ANP_Aircraft) -> float:
    """Inverse of ``to_power_parameter`` (without the one-pound floor): corrected net thrust in lb per engine."""
    if _power_is_percent(aircraft):
        return power / 100.0 * aircraft.max_static_thrust
    return power


def _power_is_percent(aircraft: ANP_Aircraft) -> bool:
    """Whether the NPD power parameter is a percentage of max static thrust (else lb); RPM is not supported."""
    param = (aircraft.power_param or "").lower()
    if "rpm" in param:
        raise NotImplementedError(f"Power parameter {aircraft.power_param!r} is not a corrected net thrust")
    return "%" in param
