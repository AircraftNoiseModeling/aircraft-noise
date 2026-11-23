"""
The stages around the smoother. Each takes one point and returns it filled in, or nothing
when the point is not part of the path; see ``aircraft_noise.flight.processor``. Equations
are those of Doc 29 5th ed. Vol 2.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import replace

import numpy as np

from aircraft_noise.airport import Airport
from aircraft_noise.anp.anp import ANP_Database
from aircraft_noise.anp.classes import ANP_Aircraft
from aircraft_noise.flight.config import (
    BankConfig,
    GroundRollConfig,
    OperationTypeConfig,
    ResampleConfig,
    ThrustConfig,
    ValidationConfig,
)
from aircraft_noise.flight.points import OperationType, ProcessedPoint, RawPoint
from aircraft_noise.inference.atmospheric import pressure_ratio, tas_to_cas
from aircraft_noise.inference.bank import bank_angle_from_turn_rate
from aircraft_noise.inference.flaps import build_flap_schedule
from aircraft_noise.inference.thrust_estimation import (
    cnt_force_balance,
    landing_roll_cnt_schedule,
    takeoff_roll_cnt,
)
from aircraft_noise.inference.weight import resolve_operating_weight
from aircraft_noise.units import (
    KT_TO_FTPS,
    STANDARD_SEA_LEVEL_PRESSURE,
    Distance,
)

GROUND_NODE_HEIGHT = Distance(1.0)
"""
Height of the nodes on the runway: the minimum height of a noise source above the
aerodrome level (Doc 29 5th ed. Vol 2 §3.5), as in the Vol 3 reference cases.
"""


class Validation:
    """
    Drops the raw points whose reported ground speed the positions contradict: the
    straight-line speed over the last ``window_s`` is below ``min_speed_ratio`` of it. The
    check is skipped while less than half the window has been received (start of a track,
    after a gap). Without a config every point is kept.
    """

    def __init__(self, config: ValidationConfig | None):
        self.config = config
        self._recent: deque[RawPoint] = deque()  # the points received within window_s

    def push(self, point: RawPoint) -> list[RawPoint]:
        if self.config is None:
            return [point]
        recent = self._recent
        while recent and recent[0].t_s < point.t_s - self.config.window_s:
            recent.popleft()
        reference = recent[0] if recent else None
        recent.append(point)
        if reference is not None and point.t_s - reference.t_s >= 0.5 * self.config.window_s:
            implied = math.hypot(point.x_m - reference.x_m, point.y_m - reference.y_m) / (point.t_s - reference.t_s)  # m/s
            if implied < self.config.min_speed_ratio * point.groundspeed:
                return []
        return [point]


class Kinematics:
    """
    Air-relative motion from the ground motion and the airport weather: true airspeed and
    its rate (ground velocity minus the wind), calibrated airspeed (eq. B-8), pressure
    ratio (eq. B-4) and bank angle (eq. B-14, zero on the ground).

    A point below the ground height and on a runway is on the ground and is put at
    ``GROUND_NODE_HEIGHT``; off the runways it is taxiing and is dropped. A ground point
    after a point in flight is a landing: the aircraft then stays on the ground while it
    is on the runway below the landed height.
    """

    def __init__(self, airport: Airport, bank: BankConfig | None, ground: GroundRollConfig | None):
        if ground is not None and not airport.runways:
            raise ValueError(f"Airport {airport.icao} has no runway: the ground roll needs them (or GroundRollConfig None: every point is flight)")
        self.airport = airport
        self.bank = bank
        self.ground = ground
        self.field_altitude = airport.pressure_altitude()
        self.temperature = airport.temperature
        self._flying = False  # the previous point was in flight
        self._landed = False  # on the runway since a landing

    def push(self, p: ProcessedPoint) -> list[ProcessedPoint]:
        ground = self.ground
        low = ground is not None and p.height <= ground.height
        over_runway = ground is not None and p.height <= ground.landed_height and self.airport.on_a_runway(p.x_m, p.y_m, ground.runway_distance)
        self._landed = over_runway and (self._landed or (low and self._flying))
        on_ground = over_runway and (low or self._landed)
        self._flying = not low and not on_ground
        if low and not on_ground:
            return []
        height = GROUND_NODE_HEIGHT if on_ground else p.height
        altitude = Distance(self.field_altitude + height)
        tas = self.airport.true_airspeed(p.groundspeed, p.track_deg)
        cas = tas_to_cas(tas, STANDARD_SEA_LEVEL_PRESSURE, altitude, self.temperature, self.field_altitude)
        if p.raw.bank_deg is not None:
            bank = math.radians(p.raw.bank_deg)
        elif self.bank is None:
            raise ValueError("bank_deg must be given when BankConfig is None")
        elif on_ground:
            bank = 0.0
        else:
            bank = bank_angle_from_turn_rate(p.groundspeed.to_knots(), p.turn_rate_deg_s, self.bank.min_turn_rate_deg_s)
        return [replace(
            p,
            height=height,
            tas=tas,
            tas_rate_kt_s=self.airport.true_airspeed_rate_kt_s(p.groundspeed, p.track_deg, p.groundspeed_rate_kt_s, p.turn_rate_deg_s),
            cas=cas,
            delta=pressure_ratio(STANDARD_SEA_LEVEL_PRESSURE, altitude),
            bank_rad=bank,
            on_ground=on_ground,
        )]


class Operation:
    """
    Departure or arrival, per point. A point at or below the taxi speed is standing and is
    dropped (here and not before the smoother: it lets the last points of a landing roll
    out of it). A type given on the raw point is used as is. Otherwise a ground point is a
    departure when it accelerates and an arrival when it decelerates, an airborne point a
    departure when it climbs and an arrival when it descends, on the mean over a trailing
    window. Inside the dead band the previous type is kept; without one the point is dropped.
    """

    def __init__(self, config: OperationTypeConfig | None):
        self.config = config
        self._previous: OperationType | None = None
        self._accel: deque[tuple[float, float]] = deque()  # (t, ground acceleration) of recent ground points
        self._roc: deque[tuple[float, float]] = deque()  # (t, vertical rate) of recent airborne points

    def push(self, p: ProcessedPoint) -> list[ProcessedPoint]:
        if self.config is not None and p.groundspeed <= self.config.taxi_speed:
            return []
        op = p.raw.operation_type
        if op is None:
            if self.config is None:
                raise ValueError("operation_type must be given when OperationTypeConfig is None")
            op = self._infer(p)
        if op is None:
            return []
        self._previous = op
        return [replace(p, operation_type=op)]

    def _infer(self, p: ProcessedPoint) -> OperationType | None:
        if p.on_ground:
            mean = self._mean(self._accel, p.t_s, p.groundspeed_rate_kt_s, self.config.accel_window_s)
            level = self.config.level_accel_kt_s
        else:
            mean = self._mean(self._roc, p.t_s, p.vertical_rate, self.config.roc_window_s)
            level = self.config.level_roc
        if mean >= level:
            return "D"
        if mean <= -level:
            return "A"
        return self._previous

    @staticmethod
    def _mean(window: deque, t: float, value: float, span_s: float) -> float:
        window.append((t, value))
        while window[0][0] < t - span_s:
            window.popleft()
        return sum(v for _, v in window) / len(window)


class Resample:
    """
    Keeps a point as a node when it is far enough in time and space from the previous node,
    and measures the path. Adapted from Doc 29 5th ed. Vol 2 §3.6.7, which removes a point
    within 10 m of the previous one only when the speeds and thrusts are the same: here it
    is removed whatever they are, and also when less than ``min_dt_s`` after.
    """

    def __init__(self, config: ResampleConfig):
        self.config = config
        self._last: ProcessedPoint | None = None

    def push(self, p: ProcessedPoint) -> list[ProcessedPoint]:
        last = self._last
        if last is None:
            node = replace(p, distance=Distance(0.0))
        else:
            step = math.hypot(p.x_m - last.x_m, p.y_m - last.y_m)
            if p.t_s - last.t_s < self.config.min_dt_s or step < self.config.min_distance:
                return []
            node = replace(p, distance=Distance(last.distance + step))
        self._last = node
        return [node]


class Thrust:
    """
    Corrected net thrust per engine at the node. In the air, the force balance of Appendix B
    (§B1) with the node's own rates: N·CNT/(W/δ) = R·cos γ/cos ε + sin γ + a/g. On the
    ground, where the balance misses brakes and friction, a departure takes the rated
    MaxTakeoff thrust (§3.6.2, eq. B-9 to B-12) and an arrival the landing-roll schedule by
    distance from touchdown (eq. B-79, B-81), starting from the last airborne thrust. Weight
    and flap schedule follow the node's operation type.
    """

    def __init__(self, anp: ANP_Database | None, aircraft: ANP_Aircraft, airport: Airport, config: ThrustConfig | None):
        self.anp = anp
        self.aircraft = aircraft
        self.airport = airport
        self.config = config
        self.field_altitude = airport.pressure_altitude()
        self.weight = {}
        self.flaps = {}
        if config is not None:
            for op in ("A", "D"):
                self.weight[op] = resolve_operating_weight(
                    anp, aircraft, op, weight=config.weight, stage_length=config.stage_length,
                    landing_weight_fraction=config.landing_weight_fraction,
                )
                self.flaps[op] = build_flap_schedule(anp, aircraft.aircraft_id, op, config.stage_length)
        self._last_airborne_cnt: float | None = None
        self._touchdown: tuple[Distance, tuple[list[float], list[float]]] | None = None  # distance, landing-roll schedule

    def push(self, p: ProcessedPoint) -> list[ProcessedPoint]:
        flap_id, r = "", math.nan
        if p.raw.cnt_lb is not None:
            cnt = p.raw.cnt_lb
        elif self.config is None:
            raise ValueError("cnt_lb must be given when ThrustConfig is None")
        elif p.on_ground:
            cnt = self._ground_cnt(p)
        else:
            cnt, flap_id, r = self._balance(p)
        if not p.on_ground:
            self._last_airborne_cnt = cnt
            self._touchdown = None  # a touch-and-go lands again
        return [replace(p, cnt_lb=cnt, flap_id=flap_id, R=r)]

    def _balance(self, p: ProcessedPoint) -> tuple[float, str, float]:
        stage = self.flaps[p.operation_type].stage_for(p.height.to_feet(), p.cas.to_knots())
        sin_gamma = p.vertical_rate / p.tas if p.tas > 0.0 else 0.0
        cnt = cnt_force_balance(
            self.weight[p.operation_type].to_pounds(),
            p.delta,
            self.aircraft.num_engines,
            stage.R,
            math.asin(max(-1.0, min(1.0, sin_gamma))),
            p.bank_rad,
            KT_TO_FTPS * p.tas_rate_kt_s,
        )
        return cnt, stage.flap_id, stage.R

    def _ground_cnt(self, p: ProcessedPoint) -> float:
        if p.operation_type == "D":
            return takeoff_roll_cnt(
                self.anp, self.aircraft, p.cas, p.tas, self.field_altitude,
                self.airport.temperature, pressure_ratio=p.delta, weight=self.weight["D"],
            )
        if self._touchdown is None:
            self._touchdown = (p.distance, landing_roll_cnt_schedule(self.anp, self.aircraft, self._last_airborne_cnt))
        touchdown, (distances_ft, cnts) = self._touchdown
        return float(np.interp(Distance(p.distance - touchdown).to_feet(), distances_ft, cnts))
