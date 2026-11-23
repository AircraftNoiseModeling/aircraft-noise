"""
Settings of the movement processor, one per stage. A stage setting that is ``None``
switches the inference off: the quantity must then come with the raw points (or, for the
ground roll, every point is treated as flight).
"""

from __future__ import annotations

from dataclasses import dataclass

from aircraft_noise.inference.weight import (
    DEFAULT_LANDING_WEIGHT_FRACTION,
    DEFAULT_STAGE_LENGTH,
)
from aircraft_noise.units import Distance, Speed, Weight

GROUND_HEIGHT = Distance(10.0)
RUNWAY_DISTANCE = Distance(30.0)
LANDED_HEIGHT = Distance(30.0)
TAXI_SPEED = Speed.from_knots(5.0)
LEVEL_ROC = Speed.from_feet_per_minute(100.0)
MIN_NODE_DISTANCE = Distance(10.0)


@dataclass(frozen=True)
class ValidationConfig:
    """
    A raw point whose ground speed the positions contradict is dropped: the straight-line
    speed over the last ``window_s`` must reach ``min_speed_ratio`` of it. ADS-B surface
    reports can repeat a stale velocity for minutes after touchdown.
    """

    window_s: float = 10.0
    min_speed_ratio: float = 0.5


@dataclass(frozen=True)
class SmoothingConfig:
    """
    Local polynomial fit of order ``polyorder`` over ``±half_window_s``, which is also the
    delay of the stream. A window empty before or after the point takes the previous or the
    next point when at most ``max_neighbour_gap_s`` away.
    """

    half_window_s: float = 5.0
    polyorder: int = 2
    max_neighbour_gap_s: float = 30.0


@dataclass(frozen=True)
class BankConfig:
    """Bank from the turn rate (eq. B-14); turn rates below ``min_turn_rate_deg_s`` are straight flight."""

    min_turn_rate_deg_s: float = 0.1


@dataclass(frozen=True)
class GroundRollConfig:
    """
    A point below ``height`` and within ``runway_distance`` of a runway centre line is on
    the ground: it is put 1 m above the runway (Doc 29 5th ed. Vol 2 §3.5) and takes the
    ground thrust rules. Below ``height`` off the runways it is taxiing and is dropped
    (taxi noise is disregarded, §3.6.3). ``height`` allows for a pressure altitude in 25 ft
    steps. After a landing the aircraft stays on the ground while it is on the runway below
    ``landed_height``. The airport must have its runways.
    """

    height: Distance = GROUND_HEIGHT
    runway_distance: Distance = RUNWAY_DISTANCE
    landed_height: Distance = LANDED_HEIGHT


@dataclass(frozen=True)
class OperationTypeConfig:
    """
    Departure or arrival, per point: in the air from the mean vertical rate over the last
    ``roc_window_s``, on the ground from the mean acceleration over the last
    ``accel_window_s``. Within ``±level_roc`` or ``±level_accel_kt_s`` the previous type is
    kept. A point at or below ``taxi_speed`` is standing and is dropped.
    """

    taxi_speed: Speed = TAXI_SPEED
    roc_window_s: float = 60.0
    level_roc: Speed = LEVEL_ROC
    accel_window_s: float = 10.0
    level_accel_kt_s: float = 0.5


@dataclass(frozen=True)
class ResampleConfig:
    """A point is a node when at least ``min_dt_s`` after and ``min_distance`` away from the previous node (adapted from Doc 29 5th ed. Vol 2 §3.6.7, see ``Resample``)."""

    min_dt_s: float = 1.0
    min_distance: Distance = MIN_NODE_DISTANCE


@dataclass(frozen=True)
class ThrustConfig:
    """Operating weight (see ``resolve_operating_weight``) and stage length of the flap schedule."""

    weight: Weight | None = None
    stage_length: str | int = DEFAULT_STAGE_LENGTH
    landing_weight_fraction: float = DEFAULT_LANDING_WEIGHT_FRACTION


@dataclass(frozen=True)
class ProcessorConfig:
    validation: ValidationConfig | None = ValidationConfig()
    smoothing: SmoothingConfig | None = SmoothingConfig()
    bank: BankConfig | None = BankConfig()
    ground: GroundRollConfig | None = GroundRollConfig()
    operation: OperationTypeConfig | None = OperationTypeConfig()
    resample: ResampleConfig = ResampleConfig()
    thrust: ThrustConfig | None = ThrustConfig()


DEFAULT_CONFIG = ProcessorConfig()
