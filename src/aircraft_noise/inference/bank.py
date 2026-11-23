"""
Bank angle from the ground track (Doc 29 5th ed. Vol 2 eq. B-14): in a steady, level turn
at constant speed,

    ε = atan(2.85 · V² / (r · g))

with V the ground speed in knots, r the turn radius in feet and g = 32.174 ft/s².

A positive bank angle is a left turn (§4.5.2). Headings are clockwise from north, so a
decreasing heading is a left turn.
"""

import math

from aircraft_noise.units import G_FTPS2, KT_TO_FTPS


def wrap_heading_delta_deg(heading_from_deg: float, heading_to_deg: float) -> float:
    """Signed heading change in degrees, wrapped to [-180, 180). Positive = clockwise (right)."""
    return (heading_to_deg - heading_from_deg + 180.0) % 360.0 - 180.0


def turn_radius_ft(arc_length_ft: float, heading_change_rad: float) -> float:
    """Radius of the circular arc of length ``arc_length_ft`` subtending ``heading_change_rad``."""
    if heading_change_rad == 0.0:
        return math.inf
    return arc_length_ft / abs(heading_change_rad)


def bank_angle_rad(groundspeed_kt: float, turn_radius_ft: float) -> float:
    """Unsigned bank angle from eq. B-14."""
    if not math.isfinite(turn_radius_ft) or turn_radius_ft <= 0.0:
        return 0.0
    return math.atan(2.85 * groundspeed_kt * groundspeed_kt / (turn_radius_ft * G_FTPS2))


def bank_angle_from_headings(
    groundspeed_kt: float,
    arc_length_ft: float,
    heading_from_deg: float,
    heading_to_deg: float,
    min_heading_change_deg: float = 1.0,
) -> float:
    """
    Signed bank angle (radians, positive = left turn) over a track element of length
    ``arc_length_ft`` along which the heading changes. A change below
    ``min_heading_change_deg`` is straight flight.
    """
    delta_deg = wrap_heading_delta_deg(heading_from_deg, heading_to_deg)
    if abs(delta_deg) < min_heading_change_deg or arc_length_ft <= 0.0:
        return 0.0
    radius = turn_radius_ft(arc_length_ft, math.radians(delta_deg))
    magnitude = bank_angle_rad(groundspeed_kt, radius)
    # clockwise (right) turn -> negative bank per the FlightSegment convention
    return -magnitude if delta_deg > 0.0 else magnitude


def bank_angle_from_turn_rate(groundspeed_kt: float, turn_rate_deg_s: float, min_turn_rate_deg_s: float = 0.1) -> float:
    """
    Signed bank angle (radians, positive = left turn) from the turn rate ω: eq. B-14 with
    the turn radius V / ω. A turn rate below ``min_turn_rate_deg_s`` is straight flight.
    """
    if not abs(turn_rate_deg_s) >= min_turn_rate_deg_s or groundspeed_kt <= 0.0:
        return 0.0
    radius = groundspeed_kt * KT_TO_FTPS / math.radians(abs(turn_rate_deg_s))
    magnitude = bank_angle_rad(groundspeed_kt, radius)
    # heading increasing (clockwise, right turn) -> negative bank per the FlightSegment convention
    return -magnitude if turn_rate_deg_s > 0.0 else magnitude
