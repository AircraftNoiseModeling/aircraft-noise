"""The points that go into the movement processor and the nodes that come out of it."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

from aircraft_noise.airport import Airport
from aircraft_noise.units import Distance, Speed

OperationType = Literal["A", "D"]

_NOT_YET_SPEED = Speed(math.nan)  # a field a later stage fills in
_NOT_YET_DISTANCE = Distance(math.nan)


@dataclass(frozen=True)
class RawPoint:
    """
    One radar / ADS-B point in the airport frame: epoch seconds, east and north in metres,
    height above the airport, ground speed and track in degrees (ADS-B positions are too
    noisy to compute the velocity from them). The other fields are optional: a given rate is
    smoothed, a missing one computed from the track. ``operation_type``, ``bank_deg``
    (positive for a left turn, Doc 29 5th ed. Vol 2 §4.5.2) and ``cnt_lb`` are used as given.
    """

    t_s: float
    x_m: float
    y_m: float
    height: Distance
    groundspeed: Speed
    track_deg: float
    vertical_rate: Speed | None = None
    groundspeed_rate_kt_s: float | None = None
    turn_rate_deg_s: float | None = None
    bank_deg: float | None = None
    operation_type: OperationType | None = None
    cnt_lb: float | None = None

    def is_valid(self) -> bool:
        """Time, position and velocity are known (ADS-B messages may lack some of them)."""
        return all(math.isfinite(v) for v in (self.t_s, self.x_m, self.y_m, self.height, self.groundspeed, self.track_deg))


def from_geographic(
    airport: Airport,
    t_s: float,
    latitude: float,
    longitude: float,
    altitude_ft: float,
    groundspeed_kt: float,
    track_deg: float,
    vertical_rate_ftmin: float | None = None,
    **optional,
) -> RawPoint:
    """
    A raw point from what ADS-B gives, in its units: geographic coordinates, a pressure
    altitude (ft), the ground speed (kt) and the vertical rate (ft/min). The position is
    projected into the airport frame and the height taken from the field pressure altitude.
    ``optional`` are the other optional fields of ``RawPoint``.

    An optional value that is NaN (a missing value in ``traffic`` / pandas) becomes
    ``None``: a NaN would spread through the smoothing window.
    """
    def missing_if_nan(value):
        return None if isinstance(value, float) and math.isnan(value) else value

    x, y = airport.projection(longitude, latitude)
    height = Distance.from_feet(altitude_ft - airport.pressure_altitude().to_feet())
    vertical_rate_ftmin = missing_if_nan(vertical_rate_ftmin)
    vertical_rate = None if vertical_rate_ftmin is None else Speed.from_feet_per_minute(vertical_rate_ftmin)
    optional = {name: missing_if_nan(value) for name, value in optional.items()}
    return RawPoint(
        t_s, float(x), float(y), height, Speed.from_knots(groundspeed_kt), track_deg,
        vertical_rate=vertical_rate, **optional,
    )


@dataclass(frozen=True)
class ProcessedPoint:
    """
    One node of the flight path, filled in stage by stage and complete when it leaves the
    processor. Positions in metres (airport frame); quantities without a unit class in
    knots per second, pounds and radians.
    """

    raw: RawPoint
    # Smoother: smoothed values and rates
    t_s: float
    x_m: float
    y_m: float
    height: Distance
    groundspeed: Speed
    track_deg: float
    vertical_rate: Speed
    groundspeed_rate_kt_s: float
    turn_rate_deg_s: float
    # Kinematics
    tas: Speed = _NOT_YET_SPEED
    tas_rate_kt_s: float = math.nan
    cas: Speed = _NOT_YET_SPEED
    delta: float = math.nan  # pressure ratio
    bank_rad: float = math.nan  # positive left
    on_ground: bool = False
    # Operation
    operation_type: OperationType | None = None
    # Resample
    distance: Distance = _NOT_YET_DISTANCE  # along the path from its first node
    # Thrust
    cnt_lb: float = math.nan  # per engine
    flap_id: str = ""  # what the force balance assumed ("" on the ground or when given)
    R: float = math.nan
