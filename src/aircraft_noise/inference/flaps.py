"""
Flap setting of a radar point.

The force balance (Doc 29 5th ed. Vol 2 Appendix B) needs the drag-over-lift ratio ``R`` of
the flap configuration, which radar data do not carry. A ``FlapSchedule`` gives it from the
height above the aerodrome and the calibrated airspeed, built from the aircraft's ANP
default profile for the operation type:

* its procedural steps, with ``R`` of the flap of each step. Departure ``Climb`` steps end
  at an altitude and ``Accelerate`` steps at a CAS; approach steps start at an altitude and
  a CAS. A step without a flap (approach idle steps) keeps the flap of the previous step,
  the clean flap (lowest ``R``) when there is none;
* without procedural steps, its fixed-point profile: one stage per airborne segment, with
  ``R`` back-calculated from the profile thrust (``fixed_point_drag_ratios``).
"""

import math
from dataclasses import dataclass, replace
from itertools import pairwise
from typing import Literal

from aircraft_noise.anp.anp import ANP_Database
from aircraft_noise.inference.atmospheric import pressure_ratio, tas_to_cas
from aircraft_noise.inference.thrust_estimation import (
    from_power_parameter,
    r_force_balance,
)
from aircraft_noise.inference.weight import (
    DEFAULT_STAGE_LENGTH,
    resolve_operating_weight,
)
from aircraft_noise.units import STANDARD_SEA_LEVEL_PRESSURE, Distance, Temperature

_AIRBORNE_APPROACH_STEPS = ("Descend", "Descend-Decel", "Descend-Idle", "Level", "Level-Decel", "Level-Idle")
_ISA_SEA_LEVEL_TEMPERATURE = Temperature.from_celsius(15.0)
_SEA_LEVEL = Distance(0.0)


@dataclass(frozen=True)
class FlapStage:
    """One stage of a ``FlapSchedule``, with its entry thresholds."""

    height_ft: float  # above the aerodrome
    cas_kt: float
    flap_id: str  # "" for a fixed-point profile stage
    R: float


@dataclass(frozen=True)
class FlapSchedule:
    """(height, CAS) → flap stage lookup; ``stages`` follow the profile order."""

    op_type: Literal["A", "D"]
    stages: tuple[FlapStage, ...]
    source: Literal["procedural steps", "fixed-point profile"]

    def stage_for(self, height_ft: float, cas_kt: float) -> FlapStage:
        """
        The last stage the point has entered; the first stage when none.

        A departure stage is entered at or above both its height and its CAS thresholds. An
        arrival stage is entered at or below its CAS threshold: real arrivals do not level
        off or slow down at the ANP altitudes, so the height only decides between
        consecutive stages of the same CAS (its threshold is infinite otherwise).
        """
        sign = 1.0 if self.op_type == "D" else -1.0
        current = self.stages[0]
        for stage in self.stages[1:]:
            if sign * (height_ft - stage.height_ft) >= 0.0 and sign * (cas_kt - stage.cas_kt) >= 0.0:
                current = stage
        return current


def fixed_point_drag_ratios(
    anp: ANP_Database,
    aircraft_id: str,
    op_type: Literal["A", "D"],
    stage_length: str | int = DEFAULT_STAGE_LENGTH,
    profile_id: str = "DEFAULT",
) -> list[FlapStage]:
    """
    Drag-over-lift ratio of every airborne segment of the ANP fixed-point profile, one
    stage per segment, entered at its start point (``flap_id`` is "").

    The force balance is solved for R (``r_force_balance``) with the mean thrust of the
    segment, γ from the profile geometry, a = Δ(V_T²) / (2·path length), δ in ISA with the
    aerodrome at sea level, and the default operating weight: thrust estimation along the
    profile then returns the profile thrust. On thrust transitions (cutback, flare) the
    mean thrust does not match the motion and R is off by about N·δ·ΔCNT/W.
    """
    points = anp.get_fixed_point_profile(aircraft_id, op_type, stage_length, profile_id)
    if not points:
        return []
    aircraft = anp.get_aircraft_by_id(aircraft_id)
    weight_lb = resolve_operating_weight(anp, aircraft, op_type, stage_length=stage_length).to_pounds()
    cnts = [from_power_parameter(p.power_setting, aircraft) for p in points]
    stages: list[FlapStage] = []
    for (p, cnt_p), (q, cnt_q) in pairwise(zip(points, cnts, strict=True)):
        dx_ft = abs(q.distance.to_feet() - p.distance.to_feet())
        dz_ft = q.altitude.to_feet() - p.altitude.to_feet()
        if (p.altitude <= 0.0 and q.altitude <= 0.0) or dx_ft <= 0.0:
            continue
        vp, vq = p.true_airspeed.to_feet_per_second(), q.true_airspeed.to_feet_per_second()
        delta = pressure_ratio(STANDARD_SEA_LEVEL_PRESSURE, Distance(0.5 * (p.altitude + q.altitude)))
        r = r_force_balance(
            0.5 * (cnt_p + cnt_q), weight_lb, delta, aircraft.num_engines,
            math.atan2(dz_ft, dx_ft), (vq**2 - vp**2) / (2.0 * math.hypot(dx_ft, dz_ft)),
        )
        cas = tas_to_cas(p.true_airspeed, STANDARD_SEA_LEVEL_PRESSURE, p.altitude, _ISA_SEA_LEVEL_TEMPERATURE, _SEA_LEVEL)
        stages.append(FlapStage(p.altitude.to_feet(), cas.to_knots(), "", r))
    return stages


def _cumulative(stages: list[FlapStage], op_type: Literal["A", "D"]) -> list[FlapStage]:
    """
    Make the entry thresholds cumulative, a running maximum (departure) or minimum
    (arrival), and give an arrival stage whose CAS is below the previous one an infinite
    height threshold (see ``FlapSchedule.stage_for``).
    """
    pick = max if op_type == "D" else min
    out: list[FlapStage] = []
    for s in stages:
        if out:
            prev = out[-1]
            s = replace(s, height_ft=pick(s.height_ft, prev.height_ft), cas_kt=pick(s.cas_kt, prev.cas_kt))
            if op_type == "A" and s.cas_kt < prev.cas_kt:
                s = replace(s, height_ft=math.inf)
        out.append(s)
    return out


def _departure_step_stages(steps, r_by_flap: dict[str, float], clean: str) -> list[FlapStage]:
    """One stage per airborne step, entered at the end altitude / CAS of the previous Climb / Accelerate step."""
    stages: list[FlapStage] = []
    height_ft = cas_kt = 0.0
    flap = clean
    for step in steps:
        flap = step.flap_id if step.flap_id in r_by_flap else flap
        if step.step_type != "Takeoff":
            stages.append(FlapStage(height_ft, cas_kt, flap, r_by_flap[flap]))
        if step.step_type == "Climb" and step.end_altitude is not None:
            height_ft = step.end_altitude.to_feet()
        if step.step_type == "Accelerate" and step.end_calibrated_airspeed is not None:
            cas_kt = step.end_calibrated_airspeed.to_knots()
    return stages


def _approach_step_stages(steps, r_by_flap: dict[str, float], clean: str) -> list[FlapStage]:
    """One stage per airborne step, entered at its start altitude / CAS."""
    stages: list[FlapStage] = []
    flap = clean
    for step in steps:
        if step.step_type not in _AIRBORNE_APPROACH_STEPS:
            continue
        flap = step.flap_id if step.flap_id in r_by_flap else flap
        height_ft = step.start_altitude.to_feet() if step.start_altitude is not None else math.inf
        cas_kt = step.start_calibrated_airspeed.to_knots() if step.start_calibrated_airspeed is not None else math.inf
        stages.append(FlapStage(height_ft, cas_kt, flap, r_by_flap[flap]))
    return stages


def build_flap_schedule(
    anp: ANP_Database,
    aircraft_id: str,
    op_type: Literal["A", "D"],
    stage_length: str | int = DEFAULT_STAGE_LENGTH,
    profile_id: str = "DEFAULT",
) -> FlapSchedule:
    """
    The flap schedule of an aircraft for one operation type: from its ANP procedural steps
    when it has some (only the flaps of the aerodynamic coefficients table are used), else
    from its fixed-point profile. ``ValueError`` when it has neither.
    """
    rows = anp.get_aero_coefficients(aircraft_id, op_type)
    if op_type == "D":
        steps = anp.get_departure_profile(aircraft_id, stage_length, profile_id)
    else:
        steps = anp.get_approach_profile(aircraft_id, profile_id)
    if steps and rows:
        r_by_flap = {r.flap_id: r.R for r in rows}
        clean = min(rows, key=lambda r: r.R).flap_id
        stages = (_departure_step_stages if op_type == "D" else _approach_step_stages)(steps, r_by_flap, clean)
        if stages:
            return FlapSchedule(op_type, tuple(_cumulative(stages, op_type)), "procedural steps")

    stages = fixed_point_drag_ratios(anp, aircraft_id, op_type, stage_length, profile_id)
    if not stages:
        raise ValueError(
            f"Aircraft {aircraft_id!r} has neither {op_type!r} procedural steps (with aerodynamic coefficients) "
            "nor an airborne fixed-point profile: no drag-over-lift ratio can be inferred"
        )
    return FlapSchedule(op_type, tuple(_cumulative(stages, op_type)), "fixed-point profile")
