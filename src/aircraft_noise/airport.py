"""
The airport a noise study revolves around: position, elevation, runways and weather.

Every flight of a study is modelled relative to one ``Airport``. It gives the local planar
frame (centred on the aerodrome reference point), the runways, the level that separates
ground roll from flight, and the weather of the performance equations: temperature, QNH
and a wind vector.
"""

import math
from dataclasses import dataclass
from functools import cached_property

import numpy as np

from aircraft_noise.inference.atmospheric import pressure_altitude, pressure_ratio
from aircraft_noise.inference.bank import wrap_heading_delta_deg
from aircraft_noise.meteo import MeteoConditions
from aircraft_noise.projection import LocalProjection
from aircraft_noise.units import (
    STANDARD_SEA_LEVEL_PRESSURE,
    Distance,
    Pressure,
    Speed,
    Temperature,
)

RUNWAY_END_MARGIN = Distance(300.0)
"""
Paved runway beyond the thresholds that still counts as runway (displaced thresholds,
starter extensions).
"""
IDENTIFICATION_MAX_HEIGHT = Distance(300.0)
"""
Runway identification looks at points below this height: the ground roll, the final
approach and the initial climb, before turns.
"""
ALIGNED_CROSS_TRACK = Distance(150.0)
"""Lateral tolerance for a point to be aligned with a runway: distance from its centre line."""
ALIGNED_TRACK_DEG = 10.0
"""Heading tolerance (degrees) for a point to be aligned with a runway."""
MIN_ALIGNED_POINTS = 3
"""Fewer aligned points than this do not identify a runway."""
DEFAULT_TEMPERATURE = Temperature(15.0)
"""
Default air temperature: the reference temperature of the ANP aerodynamic and engine data
(Doc 29 5th ed. Vol 2 §2.5).
"""
NO_WIND = Speed(0.0)
"""Default wind speed: no wind."""


@dataclass(frozen=True)
class Runway:
    """
    One runway direction, e.g. "24": aircraft take off and land heading from
    ``threshold`` towards ``end`` (the threshold of the opposite direction, "06").
    ``elevation`` is the threshold elevation above mean sea level; the airport elevation
    is used when it is not known (``traffic`` does not provide it).
    """

    name: str
    threshold_lat: float
    threshold_lon: float
    end_lat: float
    end_lon: float
    elevation: Distance | None = None


@dataclass(frozen=True)
class Airport:
    """
    An aerodrome, its runways and its weather.

    ``latitude`` / ``longitude`` are the aerodrome reference point, ``elevation`` the field
    elevation above mean sea level, ``qnh`` the aerodrome QNH (P_apt of Doc 29 5th ed. Vol 2
    eq. B-4). The wind blows from ``wind_from_deg`` (degrees from true north, as in METARs).

    The NPD data apply to near-surface average conditions with an air temperature below
    30 °C, a product of air temperature (°C) and relative humidity (%) above 500 and a wind
    speed below 8 m/s (§2.5). This is not checked, and the conversion of NPD data to other
    conditions (Appendix D) is not implemented: ``humidity_pct`` is informative only.
    """

    icao: str
    latitude: float
    longitude: float
    elevation: Distance
    runways: tuple[Runway, ...] = ()
    temperature: Temperature = DEFAULT_TEMPERATURE
    qnh: Pressure = STANDARD_SEA_LEVEL_PRESSURE
    wind_from_deg: float = 0.0
    wind_speed: Speed = NO_WIND
    humidity_pct: float = 70.0

    @classmethod
    def from_traffic(cls, icao: str, **weather) -> "Airport":
        """
        Reference point, elevation and runway thresholds from ``traffic.data.airports``;
        ``weather`` sets the remaining fields (temperature, qnh, wind_from_deg, wind_speed,
        humidity_pct). Needs the optional ``traffic`` package.
        """
        from traffic.data import airports

        airport = airports[icao]
        if airport is None:
            raise ValueError(f"Unknown airport {icao!r}")
        thresholds = airport.runways.list if airport.runways is not None else []
        runways = []
        for a, b in zip(thresholds[0::2], thresholds[1::2], strict=True):  # the two ends of each runway
            runways.append(Runway(a.name, a.latitude, a.longitude, b.latitude, b.longitude))
            runways.append(Runway(b.name, b.latitude, b.longitude, a.latitude, a.longitude))
        elevation = Distance.from_feet(float(airport.altitude))
        return cls(airport.icao, airport.latitude, airport.longitude, elevation, tuple(runways), **weather)

    @cached_property
    def projection(self) -> LocalProjection:
        """Local east/north frame in metres, centred on the aerodrome reference point."""
        return LocalProjection(self.latitude, self.longitude)

    # ------------------------------------------------------------------ levels

    def elevation_at(self, runway: Runway | None = None) -> Distance:
        """Elevation of the runway threshold when known, else of the airport."""
        if runway is not None and runway.elevation is not None:
            return runway.elevation
        return self.elevation

    def pressure_altitude(self, runway: Runway | None = None) -> Distance:
        """Pressure altitude of the runway (eq. B-6 with the QNH): what a transponder reports on it."""
        return pressure_altitude(self.qnh, self.elevation_at(runway))

    # ----------------------------------------------------------------- runways

    def _runway_axis(self, runway: Runway) -> tuple[float, float, float, float, float]:
        """Threshold position, unit vector towards the far end and length (m), in the local frame."""
        x0, y0 = self.projection(runway.threshold_lon, runway.threshold_lat)
        x1, y1 = self.projection(runway.end_lon, runway.end_lat)
        length = math.hypot(x1 - x0, y1 - y0)
        return x0, y0, (x1 - x0) / length, (y1 - y0) / length, length

    def runway_coordinates(self, runway: Runway, x_m: np.ndarray, y_m: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """
        Position relative to the runway: distance along it from the threshold (positive
        towards the far end) and distance from its centre line, in metres.
        """
        x0, y0, ux, uy, _ = self._runway_axis(runway)
        dx, dy = np.asarray(x_m) - x0, np.asarray(y_m) - y0
        return dx * ux + dy * uy, dx * uy - dy * ux

    def runway_length(self, runway: Runway) -> Distance:
        return Distance(self._runway_axis(runway)[4])

    def runway_bearing_deg(self, runway: Runway) -> float:
        """Direction of the runway in the local frame, degrees clockwise from north."""
        _, _, ux, uy, _ = self._runway_axis(runway)
        return math.degrees(math.atan2(ux, uy)) % 360.0

    @cached_property
    def _runway_axes(self) -> tuple[tuple[float, float, float, float, float], ...]:
        return tuple(self._runway_axis(runway) for runway in self.runways)

    def on_a_runway(self, x_m: float, y_m: float, half_width: Distance) -> bool:
        """
        Whether the position (local frame, m) lies on one of the runways: within
        ``half_width`` of its centre line, between its ends (± ``RUNWAY_END_MARGIN``).
        """
        for x0, y0, ux, uy, length in self._runway_axes:
            dx, dy = x_m - x0, y_m - y0
            if abs(dx * uy - dy * ux) <= half_width and -RUNWAY_END_MARGIN <= dx * ux + dy * uy <= length + RUNWAY_END_MARGIN:
                return True
        return False

    def identify_runway(
        self, x_m: np.ndarray, y_m: np.ndarray, track_deg: np.ndarray, height_m: np.ndarray
    ) -> Runway | None:
        """
        The runway direction the track takes off from or lands on: the one most low points
        are aligned with, i.e. heading along it within ``ALIGNED_TRACK_DEG`` and within
        ``ALIGNED_CROSS_TRACK`` of its centre line. ``None`` without such points.
        """
        x_m, y_m, track_deg = np.asarray(x_m), np.asarray(y_m), np.asarray(track_deg)
        low = (np.asarray(height_m) < IDENTIFICATION_MAX_HEIGHT) & np.isfinite(track_deg)
        best, best_count = None, MIN_ALIGNED_POINTS - 1
        for runway in self.runways:
            _, cross = self.runway_coordinates(runway, x_m[low], y_m[low])
            heading_error = wrap_heading_delta_deg(self.runway_bearing_deg(runway), track_deg[low])
            count = int(np.sum((np.abs(cross) <= ALIGNED_CROSS_TRACK) & (np.abs(heading_error) <= ALIGNED_TRACK_DEG)))
            if count > best_count:
                best, best_count = runway, count
        return best

    # ----------------------------------------------------------------- weather

    def _air_velocity_kt(self, groundspeed: Speed, track_deg: float) -> tuple[float, float]:
        """East and north components of the air velocity (kt): the ground velocity minus the wind velocity."""
        track, wind_from = math.radians(track_deg), math.radians(self.wind_from_deg)
        groundspeed_kt, wind_kt = groundspeed.to_knots(), self.wind_speed.to_knots()
        # the wind blows towards wind_from + 180°, so subtracting it adds a vector pointing to wind_from
        east = groundspeed_kt * math.sin(track) + wind_kt * math.sin(wind_from)
        north = groundspeed_kt * math.cos(track) + wind_kt * math.cos(wind_from)
        return east, north

    def true_airspeed(self, groundspeed: Speed, track_deg: float) -> Speed:
        """True airspeed from the ground velocity and the wind vector."""
        return Speed.from_knots(math.hypot(*self._air_velocity_kt(groundspeed, track_deg)))

    def true_airspeed_rate_kt_s(
        self, groundspeed: Speed, track_deg: float, groundspeed_rate_kt_s: float, turn_rate_deg_s: float
    ) -> float:
        """
        Rate of change of the true airspeed (kt/s) with a constant wind: the component,
        along the air velocity, of the rate of change of the ground velocity.
        """
        east, north = self._air_velocity_kt(groundspeed, track_deg)
        tas = math.hypot(east, north)
        if tas == 0.0:
            return groundspeed_rate_kt_s
        groundspeed_kt = groundspeed.to_knots()
        track, omega = math.radians(track_deg), math.radians(turn_rate_deg_s)
        d_east = groundspeed_rate_kt_s * math.sin(track) + groundspeed_kt * omega * math.cos(track)
        d_north = groundspeed_rate_kt_s * math.cos(track) - groundspeed_kt * omega * math.sin(track)
        return (east * d_east + north * d_north) / tas

    def meteo_conditions(self) -> MeteoConditions:
        """Aerodrome weather for the impedance adjustment (Doc 29 5th ed. Vol 2 §4.2.1)."""
        p_kpa = STANDARD_SEA_LEVEL_PRESSURE / 1000.0 * pressure_ratio(self.qnh, self.elevation)
        return MeteoConditions(
            T_C=self.temperature.to_celsius(), p_kPa=p_kpa, headwind_ms=0.0, elevation_m=self.elevation.to_meters(),
            do_humidity="no", humidity=self.humidity_pct,
        )
