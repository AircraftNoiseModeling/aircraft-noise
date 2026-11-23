import math
from dataclasses import dataclass
from itertools import pairwise
from typing import Literal

from aircraft_noise.anp.anp import ANP_Database
from aircraft_noise.anp.classes import ANP_Aircraft
from aircraft_noise.units import Distance, Speed

OLMSTEAD_HEIGHTS = [Distance.from_feet(h_ft) for h_ft in [62, 136, 224, 335, 484, 705, 1099, 2000, 4231]]
"""Sub-segment heights of the initial climb and final approach, Doc 29 5th ed. Vol 2 §3.6.4."""
DV_MAX = Speed.from_meters_per_second(10.0)
"""Speed step of the ground roll and airborne sub-segments, Doc 29 5th ed. Vol 2 eq. 3-3a, 3-3f and 3-5."""

@dataclass
class ProfilePoint:
    distance: Distance        # along-track from profile origin
    altitude: Distance
    # True airspeed (TAS) of the ANP fixed-point profile (Doc 29 5th ed. Vol 2 Appendix B: altitude AFE,
    # TAS, CNT), not the calibrated airspeed (CAS) of the ANP procedural steps. Doc 29 §3.6.1 and the
    # duration correction (§4.5.1) use the ground speed: equal to the TAS without wind, as in Vol 3.
    speed: Speed
    power: float

@dataclass
class SubdividedProfile:
    aircraft_id: str
    op_type: Literal["A", "D"]
    points: list[ProfilePoint]   # after Olmstead + ΔV subdivision


def create_profile_from_fixpoints(
    aircraft: ANP_Aircraft,
    anp: ANP_Database,
    operation_type: Literal["A", "D"],
    profile_id: str,
    stage_length: str,
) -> SubdividedProfile:
    """
    The ANP fixed-point profile ``profile_id`` / ``stage_length`` of the aircraft for the
    operation type, sub-segmented as in Doc 29 5th ed. Vol 2 §3.6.2 to §3.6.5, an arrival
    put relative to the landing threshold, and no point below 1.0 m (§3.5).
    """

    profile_points = []
    for fix_profile in anp.fix_point_profiles:
        if (fix_profile.aircraft_id == aircraft.aircraft_id and fix_profile.op_type == operation_type
                and fix_profile.profile_id == profile_id and fix_profile.stage_length == stage_length):
            profile_points.append(ProfilePoint(
                distance=fix_profile.distance,
                altitude=fix_profile.altitude,
                speed=fix_profile.true_airspeed,
                power=fix_profile.power_setting
            ))
    if not profile_points:
        raise ValueError(
            f"No fixed-point profile {profile_id} / stage {stage_length} for {aircraft.aircraft_id} {operation_type}"
        )
    profile_points = sorted(profile_points, key=lambda p: p.distance)

    profile_points = _apply_height_subdivision(profile_points)

    profile_points = _apply_dv_subdivision(profile_points)

    if operation_type == "A":
       profile_points = _apply_arrival_shift(profile_points)

    for p in profile_points:
        p.altitude = max(p.altitude, Distance(1.0)) # ensure no altitude below 1m

    return SubdividedProfile(aircraft_id=aircraft.aircraft_id, op_type=operation_type, points=profile_points)

def _apply_arrival_shift(points: list[ProfilePoint]) -> list[ProfilePoint]:
    """
    Shift an arrival profile from the ANP origin, the touchdown point (Doc 29 5th ed. Vol 2
    Appendix B), to the origin of arrival ground tracks, the landing threshold (§3.4): the last
    airborne point of the sub-segmented profile. Doc 29 does not state this rule; it is the one
    of the Vol 3 reference cases: the 50 ft point for the jets (15.2 m, touchdown 290 m further),
    the lowest §3.6.4 sub-segment point for the turboprop (17.2 m, touchdown 328 m further).
    """
    for p1, p2 in pairwise(points):
        if p1.altitude > 0.0 and p2.altitude <= 0.0:
            threshold = p1.distance
            for p in points:
                p.distance = Distance(p.distance - threshold)
            return points
    raise ValueError("The arrival profile does not reach the ground")


def _apply_height_subdivision(points: list[ProfilePoint]) -> list[ProfilePoint]:
    """Sub-segment the climb and approach segments below 4231 ft at the heights of Doc 29 5th ed. Vol 2 §3.6.4 (eq. 3-4)."""
    if len(points) < 2:
        return points
    result = [points[0]]
    for i in range(1, len(points)):
        p1, p2 = result[-1], points[i]
        subsegment_points = _subsegment_height_between(p1, p2)
        result.extend(subsegment_points[1:]) # skip p1 since it's already in result
    return result

def _subsegment_height_between(p1: ProfilePoint, p2: ProfilePoint) -> list[ProfilePoint]:
    z1, z2 = p1.altitude, p2.altitude
    if z1 == z2:
        return [p1, p2]
    if z1 < 0.0 and z2 < 0.0:
        return [p1, p2]
    if z1 > OLMSTEAD_HEIGHTS[-1] and z2 > OLMSTEAD_HEIGHTS[-1]:
        return [p1, p2]

    is_climbing = (z2 > z1)

    z_ref = z2 if is_climbing else z1
    z_ref = min(z_ref, OLMSTEAD_HEIGHTS[-1]) # cap reference altitude at max Olmstead height

    # closest absolute distance to reference altitude among Olmstead heights
    zN = min(OLMSTEAD_HEIGHTS, key=lambda height: abs(height - z_ref))

    z_primes = [zz for zz in OLMSTEAD_HEIGHTS if zz <= zN]
    scaled = [z_ref * (zz / zN) for zz in z_primes]

    if is_climbing:
        targets = [z for z in scaled if z1 < z < z2]
        targets.sort()
    else:
        targets = [z for z in scaled if z2 < z < z1]
        targets.sort(reverse=True)

    if not targets:
        return [p1, p2]

    result = [p1]
    for zt in targets:
        frac = (zt - z1) / (z2 - z1)
        frac = max(0.0, min(1.0, frac))
        distance = p1.distance + (p2.distance - p1.distance) * frac
        speed = math.sqrt(p1.speed**2 + (p2.speed**2 - p1.speed**2) * frac)  # eq. 3-2b
        # eq. 3-2d; ANP fixed-point powers are positive (eq. 3-2e to 3-2g not needed, Vol 2 footnote 13)
        power = math.sqrt(p1.power**2 + (p2.power**2 - p1.power**2) * frac)
        result.append(ProfilePoint(distance=Distance(distance), altitude=Distance(zt), speed=Speed(speed), power=power))
    result.append(p2)
    return result

def _apply_dv_subdivision(points: list[ProfilePoint]) -> list[ProfilePoint]:
    """
    Sub-segment the ground roll (Doc 29 5th ed. Vol 2 §3.6.2) and the airborne segments
    (§3.6.5) whose speed changes by ``DV_MAX`` or more into steps of at most ``DV_MAX``.
    §3.6.5 says "greater than 20 knots" (10.29 m/s): a change between 10 and 10.29 m/s is split here
    and not by the text (no such segment in Vol 3, 7 in the ANP 2.3 fixed-point profiles).
    """
    if len(points) < 2:
        return points
    result = [points[0]]
    for i in range(1, len(points)):
        p1, p2 = result[-1], points[i]
        subsegment_points = _subsegment_speed_between(p1, p2)
        result.extend(subsegment_points[1:]) # skip p1 since it's already in result
    return result

def _kinematic_fraction(v1: float, v2: float, v: float) -> float:
    denom = (v2 * v2 - v1 * v1)
    if abs(denom) < 1e-12:
        return 0.0
    return (v * v - v1 * v1) / denom

def _subsegment_speed_between(
    p1: ProfilePoint, p2: ProfilePoint
) -> list[ProfilePoint]:
    """
    Doc 29 5th ed. Vol 2 eq. 3-3f to 3-3i (3-5 for airborne segments): n = int(1 + |V2 - V1| / 10)
    sub-segments of equal speed step at constant acceleration. The end of sub-segment j, where
    V² - V1² is the fraction (Vj² - V1²) / (V2² - V1²) of the segment, is the cumulative sum of
    the lengths of eq. 3-3i.
    """
    dv = p2.speed - p1.speed
    n = int(1 + abs(dv) / DV_MAX)
    if n <= 1:
        return [p1, p2]

    out = [p1]
    for j in range(1, n):
        vj = p1.speed + dv * (j / n)
        frac = _kinematic_fraction(p1.speed, p2.speed, vj)
        frac = max(0.0, min(1.0, frac))

        sj = p1.distance + (p2.distance - p1.distance) * frac

        if abs(p2.distance - p1.distance) <= 0.0:
            alpha = 0.0
        else:
            alpha = (sj - p1.distance) / (p2.distance - p1.distance)

        zj = p1.altitude + (p2.altitude - p1.altitude) * alpha
        # constant power step per sub-segment (eq. 3-3e), the same for airborne segments (§3.6.5)
        pj = p1.power + (p2.power - p1.power) * (j / n)

        out.append(ProfilePoint(distance=Distance(sj), altitude=Distance(zj), speed=Speed(vj), power=pj))
    out.append(p2)
    return out