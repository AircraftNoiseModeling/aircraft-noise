"""
From raw points to smoothed values and rates.

``Smoother`` fits, around each point, a least-squares polynomial in time to the points
within ``half_window_s`` of it (Savitzky-Golay on irregular sampling): the constant term is
the smoothed value, the linear term the rate. Position, ground speed and track are always
fitted. An optional column (vertical rate, ground speed rate, turn rate) is fitted when the
window holds enough of its values for the polynomial order; otherwise the rate is the
slope of the height, of the ground speed or of the track.

A window with no point before the point takes the previous one, and a window with no point
after it the next one, when at most ``max_neighbour_gap_s`` away: a track with a point
every 5 to 20 s keeps its rates.

A point comes out once the points up to ``half_window_s`` after it have arrived. Nothing is
flushed at the end of a track: its last ``half_window_s`` never come out.

``Differences`` is the stage without smoothing: values as given, missing ones from
backward differences with the previous point.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right

import numpy as np
from numpy.polynomial import polynomial as P

from aircraft_noise.flight.config import SmoothingConfig
from aircraft_noise.flight.points import ProcessedPoint, RawPoint
from aircraft_noise.inference.bank import wrap_heading_delta_deg
from aircraft_noise.units import Distance, Speed


def _time(point: RawPoint) -> float:
    return point.t_s


class Smoother:
    def __init__(self, config: SmoothingConfig):
        self.config = config
        self._buffer: list[RawPoint] = []  # the points a coming window may need
        self._next = 0  # index in the buffer of the next point to come out

    def push(self, point: RawPoint) -> list[ProcessedPoint]:
        h = self.config.half_window_s
        self._buffer.append(point)
        out = []
        while self._next < len(self._buffer) and self._buffer[self._next].t_s + h <= point.t_s:
            out.append(self._fit(self._next))
            self._next += 1
        oldest_needed = (self._buffer[self._next].t_s if self._next < len(self._buffer) else point.t_s) - h
        drop = max(bisect_left(self._buffer, oldest_needed, key=_time) - 1, 0)  # the point before the window stays: it may be its neighbour
        del self._buffer[:drop]
        self._next -= drop
        return out

    def _fit(self, index: int) -> ProcessedPoint:
        raw = self._buffer[index]
        t0, h, gap = raw.t_s, self.config.half_window_s, self.config.max_neighbour_gap_s
        buffer = self._buffer
        first = bisect_left(buffer, t0 - h, key=_time)
        last = bisect_right(buffer, t0 + h, key=_time) - 1
        if first == index and index > 0 and t0 - buffer[index - 1].t_s <= gap:
            first -= 1  # no point before in the window: the previous one
        if last == index and index + 1 < len(buffer) and buffer[index + 1].t_s - t0 <= gap:
            last += 1  # no point after in the window: the next one, which let this point out
        window = buffer[first : last + 1]

        def fit(points: list[RawPoint], values) -> tuple[np.ndarray, np.ndarray]:
            """Value and rate at t₀ (constant and linear coefficients) of a least-squares fit on τ = t − t₀."""
            tau = np.array([p.t_s - t0 for p in points])
            deg = min(self.config.polyorder, len(points) - 1)
            c = P.polyfit(tau, np.asarray(values, dtype=float), deg).reshape(deg + 1, -1)
            return c[0], (c[1] if deg >= 1 else np.zeros(c.shape[1]))

        def column(attr: str) -> float | None:
            """Smoothed value of an optional column from the points that have it; None when too few for the order."""
            points = [p for p in window if getattr(p, attr) is not None]
            if len(points) < self.config.polyorder + 1:
                return None
            return float(fit(points, [[float(getattr(p, attr))] for p in points])[0][0])

        track = np.degrees(np.unwrap(np.radians([p.track_deg for p in window])))
        value, rate = fit(window, [(p.x_m, p.y_m, p.height, p.groundspeed.to_knots(), trk) for p, trk in zip(window, track, strict=True)])
        x, y, z, gs_kt, track = value
        _, _, vz, gs_rate, turn_rate = rate  # m/s, kt/s, °/s
        vr = column("vertical_rate")  # m/s
        given_gs_rate = column("groundspeed_rate_kt_s")
        given_turn_rate = column("turn_rate_deg_s")
        return ProcessedPoint(
            raw=raw,
            t_s=t0,
            x_m=float(x),
            y_m=float(y),
            height=Distance(z),
            groundspeed=Speed.from_knots(gs_kt),
            track_deg=float(track % 360.0),
            vertical_rate=Speed(vr if vr is not None else vz),
            groundspeed_rate_kt_s=given_gs_rate if given_gs_rate is not None else float(gs_rate),
            turn_rate_deg_s=given_turn_rate if given_turn_rate is not None else float(turn_rate),
        )


class Differences:
    """No smoothing: values as given, the missing ones from backward differences (zero for the first point)."""

    def __init__(self):
        self._previous: ProcessedPoint | None = None

    def push(self, point: RawPoint) -> list[ProcessedPoint]:
        prev = self._previous
        if prev is None:
            vr, gs_rate, turn_rate = Speed(0.0), 0.0, 0.0
        else:
            dt = point.t_s - prev.t_s
            vr = Speed((point.height - prev.height) / dt)
            gs_rate = (point.groundspeed.to_knots() - prev.groundspeed.to_knots()) / dt
            turn_rate = wrap_heading_delta_deg(prev.track_deg, point.track_deg) / dt
        p = ProcessedPoint(
            raw=point,
            t_s=point.t_s,
            x_m=point.x_m,
            y_m=point.y_m,
            height=point.height,
            groundspeed=point.groundspeed,
            track_deg=point.track_deg,
            vertical_rate=_given_or(point.vertical_rate, vr),
            groundspeed_rate_kt_s=_given_or(point.groundspeed_rate_kt_s, gs_rate),
            turn_rate_deg_s=_given_or(point.turn_rate_deg_s, turn_rate),
        )
        self._previous = p
        return [p]


def _given_or(given: float | None, derived: float) -> float:
    return derived if given is None else given
