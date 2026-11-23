"""
A single aircraft's radar track and the Doc 29 flight path built from it.

``Flight`` keeps the raw points it received, the nodes the ``MovementProcessor`` made of
them and the ``FlightSegment`` between consecutive nodes, ready for the acoustic calculation.
"""

from __future__ import annotations

import math
from collections.abc import Iterable

import numpy as np

from aircraft_noise.airport import Airport, Runway
from aircraft_noise.anp.anp import ANP_Database
from aircraft_noise.anp.classes import ANP_Aircraft
from aircraft_noise.anp.mapping import AnpMapper
from aircraft_noise.flight.config import DEFAULT_CONFIG, ProcessorConfig
from aircraft_noise.flight.points import ProcessedPoint, RawPoint, from_geographic
from aircraft_noise.flight.processor import MovementProcessor
from aircraft_noise.flight_segment import FlightSegment
from aircraft_noise.geometry import Point3D, Segment3D
from aircraft_noise.inference.thrust_estimation import to_power_parameter
from aircraft_noise.units import DistanceArray, SpeedArray


class UnmodelledAircraft(ValueError):
    """The aircraft type resolves to no ANP aircraft, so the flight cannot be modelled."""


def _make_segment(a: ProcessedPoint, b: ProcessedPoint, aircraft: ANP_Aircraft, delta_db: dict[str, float]) -> FlightSegment:
    """
    The segment between two consecutive nodes: TAS as speed, the aircraft's NPD power
    parameter, bank in degrees, the operation type of the end node and its substitution
    correction.
    """
    return FlightSegment(
        geom=Segment3D(start=Point3D(a.x_m, a.y_m, a.height), end=Point3D(b.x_m, b.y_m, b.height)),
        start_speed=a.tas,
        end_speed=b.tas,
        start_power_setting=to_power_parameter(a.cnt_lb, aircraft),
        end_power_setting=to_power_parameter(b.cnt_lb, aircraft),
        start_bank_angle=math.degrees(a.bank_rad),
        end_bank_angle=math.degrees(b.bank_rad),
        operation_type=b.operation_type,
        level_adjustment_db=delta_db[b.operation_type],
    )


class Flight:
    """
    One aircraft movement around ``airport``, modelled as ``aircraft`` with ``config``.

    ``points`` are the raw points received, ``nodes`` the processed points (they trail the
    raw points by the smoothing half window) and ``segments`` the segments between
    consecutive nodes. The arrays ``t_s``, ``x_m``, ``height``, ``tas``... are fields of the
    nodes, built on each access: distances as ``DistanceArray``, speeds as ``SpeedArray``.
    """

    def __init__(
        self,
        anp: ANP_Database | None,
        aircraft: ANP_Aircraft,
        airport: Airport,
        config: ProcessorConfig = DEFAULT_CONFIG,
        *,
        icao24: str | None = None,
        callsign: str | None = None,
        delta_dep_db: float = 0.0,
        delta_app_db: float = 0.0,
    ):
        self.anp = anp
        self.aircraft = aircraft
        self.airport = airport
        self.icao24 = icao24
        self.callsign = callsign
        self.delta_db = {"D": delta_dep_db, "A": delta_app_db}
        """EASA substitution corrections of the ANP proxy (dB) by operation type, added to the segment levels"""
        self.processor = MovementProcessor(airport, anp, aircraft, config)
        self.points: list[RawPoint] = []
        self.nodes: list[ProcessedPoint] = []
        self.segments: list[FlightSegment] = []

    def append(self, point: RawPoint) -> bool:
        """
        Feed a raw point and add the nodes and segments it settles. Returns whether it was
        kept: an invalid point or one not after the last point is dropped.
        """
        if not point.is_valid() or (self.points and point.t_s <= self.points[-1].t_s):
            return False
        self.points.append(point)
        for node in self.processor.push(point):
            if self.nodes:
                self.segments.append(_make_segment(self.nodes[-1], node, self.aircraft, self.delta_db))
            self.nodes.append(node)
        return True

    def _array(self, name: str) -> np.ndarray:
        return np.array([getattr(p, name) for p in self.nodes], dtype=float)

    t_s = property(lambda self: self._array("t_s"))
    x_m = property(lambda self: self._array("x_m"))
    y_m = property(lambda self: self._array("y_m"))
    height = property(lambda self: DistanceArray(self._array("height")))
    distance = property(lambda self: DistanceArray(self._array("distance")))
    groundspeed = property(lambda self: SpeedArray(self._array("groundspeed")))
    track_deg = property(lambda self: self._array("track_deg"))
    vertical_rate = property(lambda self: SpeedArray(self._array("vertical_rate")))
    tas = property(lambda self: SpeedArray(self._array("tas")))
    cas = property(lambda self: SpeedArray(self._array("cas")))
    delta = property(lambda self: self._array("delta"))
    bank_rad = property(lambda self: self._array("bank_rad"))
    cnt_lb = property(lambda self: self._array("cnt_lb"))

    @property
    def runway(self) -> Runway | None:
        """The runway direction the low nodes are aligned with (for reporting; the path does not depend on it)."""
        if not self.nodes:
            return None
        return self.airport.identify_runway(self.x_m, self.y_m, self.track_deg, self.height)

    # ------------------------------------------------------------ constructors

    @classmethod
    def from_points(
        cls,
        points: Iterable[RawPoint],
        anp: ANP_Database,
        airport: Airport,
        config: ProcessorConfig = DEFAULT_CONFIG,
        **kwargs,
    ) -> Flight:
        """A complete track, fed in one go; ``kwargs`` select the aircraft, see ``for_aircraft``."""
        flight = cls.for_aircraft(anp, airport, config, **kwargs)
        for point in points:
            flight.append(point)
        return flight

    @classmethod
    def for_aircraft(
        cls,
        anp: ANP_Database,
        airport: Airport,
        config: ProcessorConfig = DEFAULT_CONFIG,
        *,
        aircraft_id: str | None = None,
        icao_type: str | None = None,
        mapper: AnpMapper | None = None,
        **kwargs,
    ) -> Flight:
        """
        An empty flight of one aircraft, to be fed with ``append``.

        Give exactly one of ``aircraft_id`` (an ANP identifier) or ``icao_type`` (an ICAO
        type designator, resolved by ``AnpMapper``; ``UnmodelledAircraft`` when it resolves
        to no ANP aircraft). The EASA corrections of the resolved proxy (``delta_dep_db``,
        ``delta_app_db``) are added to the segment levels. Other keyword arguments go to
        ``Flight``.
        """
        if (aircraft_id is None) == (icao_type is None):
            raise ValueError("Give exactly one of aircraft_id or icao_type")
        if icao_type is not None:
            resolution = (mapper or AnpMapper(anp)).resolve(icao_type)
            if not resolution.resolved:
                raise UnmodelledAircraft(f"ICAO type {icao_type!r} cannot be modelled: {resolution.note}")
            aircraft_id = resolution.anp_id
            kwargs.setdefault("delta_dep_db", resolution.delta_dep_db)
            kwargs.setdefault("delta_app_db", resolution.delta_app_db)
        return cls(anp, anp.get_aircraft_by_id(aircraft_id), airport, config, **kwargs)

    @classmethod
    def from_traffic(cls, traffic_flight, anp: ANP_Database, airport: Airport, config: ProcessorConfig = DEFAULT_CONFIG, **kwargs) -> Flight:
        """
        A flight from a ``traffic.core.Flight``: its standard columns (timestamp, latitude,
        longitude, altitude, groundspeed, track, vertical_rate) become raw points; the
        aircraft is given as for ``from_points``.
        """
        points = [
            from_geographic(
                airport, row.timestamp.timestamp(), row.latitude, row.longitude, row.altitude,
                groundspeed_kt=row.groundspeed, track_deg=row.track, vertical_rate_ftmin=row.vertical_rate,
            )
            for row in traffic_flight.data.itertuples()
        ]
        kwargs.setdefault("icao24", traffic_flight.icao24)
        kwargs.setdefault("callsign", traffic_flight.callsign)
        return cls.from_points(points, anp, airport, config, **kwargs)
