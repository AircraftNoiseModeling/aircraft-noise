"""
A noise study: one airport, the flights modelled around it and the receivers where their
noise is evaluated.

``Scene`` computes the single-event SEL and LAmax of every flight at every receiver
(Doc 29 5th ed. Vol 2 chapter 4) and their aggregate over the scene (chapter 5). The
airport gives the local frame, the ground plane (flat, at the airport level) and the
weather. Receivers are geographic; their height is above that ground plane.

A scene can also follow a live feed: ``Scene.add_point`` routes each ADS-B point to the
flight of its aircraft and ``Scene.update`` adds the contribution of the segments they
settled. A segment contributes once, when it is built: nothing is recomputed.
"""

from __future__ import annotations

import math
from bisect import bisect_left
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from operator import attrgetter

import numpy as np
import pandas as pd

from aircraft_noise.airport import Airport
from aircraft_noise.anp.anp import ANP_Database
from aircraft_noise.anp.mapping import AnpMapper
from aircraft_noise.flight import Flight, RawPoint, UnmodelledAircraft
from aircraft_noise.flight_segment import FlightSegment
from aircraft_noise.geometry import Point3D, Points3D, Segment3D
from aircraft_noise.meteo import MeteoConditions
from aircraft_noise.units import Distance, Speed

DEFAULT_RECEIVER_HEIGHT = Distance(4.0)
"""
Height of a receiver above the ground when not given: the usual assessment height of
strategic maps. Doc 29 5th ed. Vol 2 §2.5: measurements are made at 1.2 m, but event
levels are insensitive to the receiver height.
"""


@dataclass(frozen=True)
class SceneParameters:
    """
    Computation settings of a scene.

    ``segment_reach`` and ``max_segment_height`` are cut-offs for large grids: a segment is
    skipped at the receivers horizontally farther than ``segment_reach`` from its closest
    point, and everywhere when it is entirely above ``max_segment_height``. Both are
    approximations; ``None`` counts every segment. ``max_gap_s`` separates the flights of
    one aircraft in a live feed (see ``Scene.add_point``).
    """

    segment_reach: Distance | None = None
    max_segment_height: Distance | None = None
    max_gap_s: float = 600.0


DEFAULT_PARAMETERS = SceneParameters()


@dataclass(frozen=True)
class Receiver:
    """
    A point where noise levels are evaluated: position and height above the airport level,
    i.e. the ground elevation relative to the airport plus the height above the ground
    (Doc 29 5th ed. Vol 2 §3.3.4).
    """

    latitude: float
    longitude: float
    height: Distance = DEFAULT_RECEIVER_HEIGHT
    name: str | None = None


@dataclass
class SceneLevels:
    """
    Single-event levels of every flight at every receiver, and their aggregate.

    ``sel`` and ``lamax`` are ``(n_flights, n_receivers)`` arrays in dB(A), ``-inf`` where
    no segment of the flight reaches the receiver or while the flight has no segment yet.
    """

    airport: Airport
    flights: list[Flight]
    receivers: list[Receiver]
    sel: np.ndarray
    lamax: np.ndarray

    @property
    def sel_total(self) -> np.ndarray:
        """Exposure of all flights together at each receiver: the energy sum of the event SELs."""
        return _energy_sum(self.sel, axis=0)

    @property
    def lamax_total(self) -> np.ndarray:
        """Highest maximum level of any flight at each receiver."""
        if self.lamax.shape[0] == 0:
            return np.full(self.lamax.shape[1], -np.inf)
        return np.max(self.lamax, axis=0)

    def leq(self, duration_s: float, weights: Sequence[float] | None = None) -> np.ndarray:
        """
        Equivalent continuous level over ``duration_s`` at each receiver (Doc 29 5th ed.
        Vol 2 §5.1, eq. 5-1a with C = 0): 10 lg(Σ gᵢ·10^(L_E,i/10)) − 10 lg(T / 1 s), with
        ``weights`` the gᵢ of each flight (time-of-day multipliers, 1 when not given).
        """
        g = np.ones(len(self.flights)) if weights is None else np.asarray(weights, dtype=float)
        if g.shape != (len(self.flights),):
            raise ValueError(f"Expected one weight per flight ({len(self.flights)}), got {g.shape}")
        if duration_s <= 0.0:
            raise ValueError("duration_s must be positive")
        with np.errstate(divide="ignore"):  # a zero weight silences its flight
            weighted = self.sel + 10.0 * np.log10(g)[:, None]
        return _energy_sum(weighted, axis=0) - 10.0 * math.log10(duration_s)

    def to_dataframe(self) -> pd.DataFrame:
        """One row per receiver: name, position (geographic and in the airport frame), SEL and LAmax of the scene."""
        x, y = receiver_xy(self.airport, self.receivers)
        return pd.DataFrame({
            "name": [r.name for r in self.receivers],
            "latitude": [r.latitude for r in self.receivers],
            "longitude": [r.longitude for r in self.receivers],
            "height_m": [float(r.height) for r in self.receivers],
            "x_m": x,
            "y_m": y,
            "SEL": self.sel_total,
            "LAmax": self.lamax_total,
        })


@dataclass
class InstantaneousLevels:
    """
    A-weighted level of every flight at every receiver at one instant ``t_s`` (epoch
    seconds): ``la`` is a ``(n_flights, n_receivers)`` array in dB(A), ``-inf`` where the
    flight does not reach the receiver or when its settled path does not cover ``t_s``.
    """

    airport: Airport
    flights: list[Flight]
    receivers: list[Receiver]
    t_s: float
    la: np.ndarray

    @property
    def la_total(self) -> np.ndarray:
        """Level of all flights together at each receiver: the energy sum."""
        return _energy_sum(self.la, axis=0)


def _energy_sum(levels_db: np.ndarray, axis: int) -> np.ndarray:
    with np.errstate(divide="ignore"):
        return 10.0 * np.log10(np.sum(10.0 ** (np.asarray(levels_db) / 10.0), axis=axis))


def _to_db(energy: np.ndarray) -> np.ndarray:
    with np.errstate(divide="ignore"):
        return 10.0 * np.log10(energy)


def _within(distance_m: np.ndarray, reach: Distance | None) -> np.ndarray:
    """Indices of the receivers within reach (all of them without a reach cut-off)."""
    return np.arange(len(distance_m)) if reach is None else np.flatnonzero(distance_m <= reach)


def receiver_xy(airport: Airport, receivers: Iterable[Receiver]) -> tuple[np.ndarray, np.ndarray]:
    """East / north positions of the receivers in the airport frame, in metres."""
    receivers = list(receivers)
    if not receivers:
        return np.empty(0), np.empty(0)
    x, y = airport.projection([r.longitude for r in receivers], [r.latitude for r in receivers])
    return np.asarray(x, dtype=float), np.asarray(y, dtype=float)


@dataclass
class _FlightState:
    """The levels of one flight accumulated so far."""

    flight: Flight
    committed: int = 0  # leading segments whose contribution is in energy / lamax
    energy: np.ndarray = field(default_factory=lambda: np.zeros(0))
    lamax: np.ndarray = field(default_factory=lambda: np.zeros(0))


class Scene:
    """
    An airport, the flights modelled around it and the receivers where their noise is computed.

    Every flight must be built around the scene's airport, whose frame its segments are in.
    Receivers are given as geographic points or placed in the airport frame
    (``add_receiver_xy``, ``add_receiver_grid``). ``anp`` (and optionally ``mapper``) is
    only needed to create flights from a live feed with ``add_point``.
    """

    def __init__(
        self,
        airport: Airport,
        flights: Iterable[Flight] = (),
        receivers: Iterable[Receiver] = (),
        *,
        parameters: SceneParameters = DEFAULT_PARAMETERS,
        anp: ANP_Database | None = None,
        mapper: AnpMapper | None = None,
    ):
        self.airport = airport
        self.parameters = parameters
        self.anp = anp
        self.mapper = mapper
        self.flights: list[Flight] = []
        self.receivers: list[Receiver] = list(receivers)
        self.unmodelled: dict[str, str] = {}
        """icao24 of the aircraft whose points are dropped, with the reason (type not modelled)"""
        self._states: dict[int, _FlightState] = {}
        self._live: dict[str, Flight] = {}  # the current flight of each aircraft fed by add_point
        for flight in flights:
            self.add_flight(flight)

    def __repr__(self) -> str:
        return f"Scene({self.airport.icao}, {len(self.flights)} flights, {len(self.receivers)} receivers)"

    # ----------------------------------------------------------------- flights

    def add_flight(self, flight: Flight) -> Flight:
        """Add a complete flight modelled around the scene's airport (another airport means another frame)."""
        if flight.airport != self.airport:
            raise ValueError(f"Flight is modelled around {flight.airport.icao}, the scene around {self.airport.icao}")
        self.flights.append(flight)
        self._states[id(flight)] = _FlightState(flight)
        return flight

    # --------------------------------------------------------------- live feed

    @property
    def live_flights(self) -> dict[str, Flight]:
        """The current flight of every aircraft followed through ``add_point``, by icao24."""
        return dict(self._live)

    def add_point(self, point: RawPoint, icao24: str, **new_flight) -> Flight | None:
        """
        Feed one ADS-B point of aircraft ``icao24``. Returns its flight, or ``None`` when the
        point is dropped: invalid, not after the flight's last point, or an aircraft whose
        type cannot be modelled (listed in ``unmodelled``).

        A new flight starts with the aircraft's first point, the first after
        ``end_flight`` and the first more than ``parameters.max_gap_s`` after the flight's
        last node, or after its last point while it has no node. Taxiing produces no node:
        a turnaround separates two movements, and an aircraft taxiing to its take-off keeps
        its flight. ``new_flight`` goes to ``Flight.for_aircraft`` when a flight is created:
        exactly one of ``aircraft_id`` / ``icao_type`` and, optionally, ``config``,
        ``callsign``...
        """
        if not point.is_valid() or icao24 in self.unmodelled:
            return None
        flight = self._live.get(icao24)
        if flight is not None:
            last_s = flight.nodes[-1].t_s if flight.nodes else flight.points[-1].t_s
            if point.t_s - last_s > self.parameters.max_gap_s:
                flight = None
        if flight is None:
            if self.anp is None:
                raise ValueError("Scene(anp=...) is needed to create flights from a live feed")
            if new_flight.get("icao_type") is not None and self.mapper is None:
                self.mapper = AnpMapper(self.anp)
            try:
                flight = Flight.for_aircraft(self.anp, self.airport, icao24=icao24, mapper=self.mapper, **new_flight)
            except UnmodelledAircraft as err:
                self.unmodelled[icao24] = str(err)
                return None
            self._live[icao24] = self.add_flight(flight)
        return flight if flight.append(point) else None

    def end_flight(self, icao24: str) -> Flight | None:
        """The aircraft's current flight is over: its next point starts a new one."""
        return self._live.pop(icao24, None)

    def update(self) -> SceneLevels:
        """
        The levels with the points fed so far: the contribution of every new segment is
        added to its flight's accumulated levels. They trail the feed by the smoothing half
        window (5 s by default).
        """
        shape = (len(self.flights), len(self.receivers))
        sel, lamax = np.full(shape, -np.inf), np.full(shape, -np.inf)
        if self.receivers:
            receivers = self._receiver_positions()
            meteo = self.airport.meteo_conditions()
            for f, flight in enumerate(self.flights):
                energy, peak = self._accumulate(self._states[id(flight)], receivers, meteo)
                sel[f], lamax[f] = _to_db(energy), peak
        return SceneLevels(self.airport, list(self.flights), list(self.receivers), sel, lamax)

    # --------------------------------------------------------------- receivers

    def add_receiver(self, receiver: Receiver) -> Receiver:
        self.receivers.append(receiver)
        return receiver

    def add_receiver_xy(
        self, x_m: float, y_m: float, height: Distance = DEFAULT_RECEIVER_HEIGHT, name: str | None = None
    ) -> Receiver:
        """Add a receiver at east / north metres from the aerodrome reference point."""
        lon, lat = self.airport.projection.inverse(x_m, y_m)
        return self.add_receiver(Receiver(float(lat), float(lon), height, name))

    def add_receiver_grid(
        self,
        half_size: Distance,
        spacing: Distance,
        height: Distance = DEFAULT_RECEIVER_HEIGHT,
        centre_xy_m: tuple[float, float] = (0.0, 0.0),
    ) -> list[Receiver]:
        """
        Add a square grid of receivers, ``spacing`` apart, covering ``±half_size`` around
        ``centre_xy_m`` (airport frame; the reference point by default), in row-major order,
        east varying fastest: with ``n = round(2·half_size/spacing) + 1``,
        ``levels.reshape(n, n)`` restores the grid with north along the first axis.
        """
        if spacing <= 0.0 or half_size < 0.0:
            raise ValueError("spacing must be positive and half_size non-negative")
        axis = np.arange(-half_size, half_size + spacing / 2.0, spacing)
        xs, ys = np.meshgrid(centre_xy_m[0] + axis, centre_xy_m[1] + axis)
        lon, lat = self.airport.projection.inverse(xs.ravel(), ys.ravel())
        grid = [Receiver(float(la), float(lo), height) for la, lo in zip(lat, lon, strict=True)]
        self.receivers.extend(grid)
        return grid

    def receiver_xy(self) -> tuple[np.ndarray, np.ndarray]:
        """East / north positions of the receivers in the airport frame, in metres."""
        return receiver_xy(self.airport, self.receivers)

    def receiver_point(self, receiver: Receiver) -> Point3D:
        """The receiver in the airport frame: east, north and height above the ground plane."""
        x, y = self.airport.projection(receiver.longitude, receiver.latitude)
        return Point3D(float(x), float(y), receiver.height)

    def receiver_points(self) -> list[Point3D]:
        p = self._receiver_positions()
        return [Point3D(float(x), float(y), float(z)) for x, y, z in zip(p.x, p.y, p.z, strict=True)]

    def _receiver_positions(self) -> Points3D:
        """The receivers in the airport frame: east, north and height above the ground plane."""
        x, y = self.receiver_xy()
        return Points3D(x, y, np.array([r.height for r in self.receivers], dtype=float))

    # ------------------------------------------------------------------ levels

    def _segment_contribution(
        self,
        flight: Flight,
        segment: FlightSegment,
        receivers: Points3D,
        meteo: MeteoConditions,
        parameters: SceneParameters,
    ) -> tuple[np.ndarray, np.ndarray] | None:
        """
        SEL energy (linear) and LAmax of one segment at every receiver, ``None`` when the
        cut-offs skip the segment. Receivers out of reach get zero energy and ``-inf``.
        """
        geom = segment.geom
        if parameters.max_segment_height is not None and min(geom.start.z, geom.end.z) > parameters.max_segment_height:
            return None
        energy, lamax = np.zeros(len(receivers)), np.full(len(receivers), -np.inf)
        x, y = receivers.x, receivers.y
        # horizontal distance from each receiver to the closest point of the segment
        len2 = max(geom.dx * geom.dx + geom.dy * geom.dy, 1e-12)
        t = np.clip(((x - geom.start.x) * geom.dx + (y - geom.start.y) * geom.dy) / len2, 0.0, 1.0)
        r = _within(np.hypot(geom.start.x + t * geom.dx - x, geom.start.y + t * geom.dy - y), parameters.segment_reach)
        result = segment.noise_results(receivers.subset(r), flight.aircraft, flight.anp, meteo)
        energy[r] = np.where(np.isfinite(result.segment_SEL), 10.0 ** (result.segment_SEL / 10.0), 0.0)
        lamax[r] = np.where(np.isfinite(result.segment_Lmax), result.segment_Lmax, -np.inf)
        return energy, lamax

    def event_levels(self, flight: Flight, parameters: SceneParameters | None = None) -> tuple[np.ndarray, np.ndarray]:
        """
        Single-event SEL and LAmax of one flight at every receiver: the energy sum of the
        segment SELs and the highest segment LAmax (Doc 29 5th ed. Vol 2 §4.3.2), with the
        airport weather for the impedance adjustment. ``parameters`` default to the scene's.
        """
        parameters = parameters or self.parameters
        n = len(self.receivers)
        if not flight.segments or n == 0:
            return np.full(n, -np.inf), np.full(n, -np.inf)
        receivers = self._receiver_positions()
        meteo = self.airport.meteo_conditions()
        energy, peak = np.zeros(n), np.full(n, -np.inf)
        for segment in flight.segments:
            contribution = self._segment_contribution(flight, segment, receivers, meteo, parameters)
            if contribution is not None:
                energy += contribution[0]
                peak = np.maximum(peak, contribution[1])
        return _to_db(energy), peak

    def compute(self, parameters: SceneParameters | None = None) -> SceneLevels:
        """Levels of every flight at every receiver (see ``event_levels``), computed afresh."""
        shape = (len(self.flights), len(self.receivers))
        sel, lamax = np.full(shape, -np.inf), np.full(shape, -np.inf)
        for f, flight in enumerate(self.flights):
            sel[f], lamax[f] = self.event_levels(flight, parameters)
        return SceneLevels(self.airport, list(self.flights), list(self.receivers), sel, lamax)

    def _accumulate(
        self, state: _FlightState, receivers: Points3D, meteo: MeteoConditions
    ) -> tuple[np.ndarray, np.ndarray]:
        """Add the contribution of the segments built since the last call and return the flight's levels."""
        flight, n = state.flight, len(receivers)
        if state.energy.shape != (n,):  # the receivers changed: start over
            state.committed, state.energy, state.lamax = 0, np.zeros(n), np.full(n, -np.inf)
        for k in range(state.committed, len(flight.segments)):
            contribution = self._segment_contribution(flight, flight.segments[k], receivers, meteo, self.parameters)
            if contribution is not None:
                state.energy += contribution[0]
                np.maximum(state.lamax, contribution[1], out=state.lamax)
        state.committed = len(flight.segments)
        return state.energy, state.lamax

    # ------------------------------------------------------- instantaneous level

    def instantaneous_levels(self, t_s: float | None = None, hold_s: float = 0.0) -> InstantaneousLevels:
        """
        A-weighted level of every flight at every receiver at time ``t_s`` (epoch seconds;
        by default the latest settled instant of the scene).

        Each flight is a single source at the position its settled path gives at ``t_s``,
        interpolated linearly in time along the segment that spans it (see
        ``FlightSegment.get_end_point_levels``). A flight whose settled path ends less than
        ``hold_s`` before ``t_s`` is evaluated at its end, so that a live map shows every
        aircraft at its latest settled position. The cut-offs apply to the aircraft position.
        """
        if t_s is None:
            settled = [f.nodes[-1].t_s for f in self.flights if f.segments]
            t_s = max(settled) if settled else math.nan
        la = np.full((len(self.flights), len(self.receivers)), -np.inf)
        if self.receivers and math.isfinite(t_s):
            receivers = self._receiver_positions()
            meteo = self.airport.meteo_conditions()
            ceiling = self.parameters.max_segment_height
            for f, flight in enumerate(self.flights):
                t = t_s
                if flight.nodes and t_s - hold_s <= flight.nodes[-1].t_s < t_s:
                    t = flight.nodes[-1].t_s
                segment = self._segment_at(flight, t)
                if segment is None:
                    continue
                p = segment.geom.end
                if ceiling is not None and p.z > ceiling:
                    continue
                r = _within(np.hypot(receivers.x - p.x, receivers.y - p.y), self.parameters.segment_reach)
                la[f, r] = segment.get_end_point_levels(receivers.subset(r), flight.aircraft, flight.anp, meteo)
        return InstantaneousLevels(self.airport, list(self.flights), list(self.receivers), t_s, la)

    @staticmethod
    def _segment_at(flight: Flight, t_s: float) -> FlightSegment | None:
        """
        The part of the flight's path flown up to ``t_s``, ending at the aircraft position
        then (the segment spanning ``t_s``, cut and interpolated linearly in time); ``None``
        when the settled path does not cover ``t_s``.
        """
        if not flight.segments:
            return None
        k = bisect_left(flight.nodes, t_s, lo=1, key=attrgetter("t_s")) - 1  # segment k runs from node k to k + 1
        if k == len(flight.segments):
            return None
        a, b = flight.nodes[k], flight.nodes[k + 1]
        if a.t_s > t_s:
            return None
        segment = flight.segments[k]
        frac = (t_s - a.t_s) / (b.t_s - a.t_s)
        if frac >= 1.0:
            return segment
        frac = max(frac, 1e-3)  # keep a direction at the very start of the path

        def lerp(a: float, b: float) -> float:
            return a + frac * (b - a)

        start, end = segment.geom.start, segment.geom.end
        position = Point3D(lerp(start.x, end.x), lerp(start.y, end.y), lerp(start.z, end.z))
        return FlightSegment(
            geom=Segment3D(start, position),
            start_speed=segment.start_speed,
            end_speed=Speed(lerp(segment.start_speed, segment.end_speed)),
            start_power_setting=segment.start_power_setting,
            end_power_setting=lerp(segment.start_power_setting, segment.end_power_setting),
            start_bank_angle=segment.start_bank_angle,
            end_bank_angle=lerp(segment.start_bank_angle, segment.end_bank_angle),
            operation_type=segment.operation_type,
            level_adjustment_db=segment.level_adjustment_db,
        )

    # ---------------------------------------------------------------- plotting

    def plot_map(self, levels: SceneLevels | None = None):
        # TODO: map of the scene in the airport frame: runways, receivers, flight tracks and, when levels are
        # given, the SEL / LAmax contours (matplotlib, maybe a plotly variant like the notebook).
        pass

    def plot_flight(self, flight: Flight):
        # TODO: profiles of one flight along its track: height, speeds, thrust estimate and bank angle,
        # with the ground roll and the identified runway marked.
        pass
