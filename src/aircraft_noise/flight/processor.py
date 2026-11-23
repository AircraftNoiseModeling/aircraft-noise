"""
From radar points to noise-ready nodes: the stream of one aircraft movement.

``MovementProcessor`` is six stages in a row. Each takes one point and returns the points
it settles (none, one, or several when the smoother's window closes over a gap):

1. ``Validation``: drops the points whose reported ground speed the positions contradict;
2. ``Smoother``: values and rates from a local polynomial fit, ``half_window_s`` late
   (``Differences`` without smoothing);
3. ``Kinematics``: airspeeds, pressure ratio, bank, on-ground flag; drops the taxi;
4. ``Operation``: departure or arrival, per point; drops the standing points;
5. ``Resample``: node spacing and distance along the path;
6. ``Thrust``: corrected net thrust at the node.

The only latency is the smoother's half window; nothing is flushed when a track ends. A
batch track is the live feed fed in one go (``MovementProcessor.process``), so the two
give the same nodes.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator

from aircraft_noise.airport import Airport
from aircraft_noise.anp.anp import ANP_Database
from aircraft_noise.anp.classes import ANP_Aircraft
from aircraft_noise.flight.config import DEFAULT_CONFIG, ProcessorConfig
from aircraft_noise.flight.points import ProcessedPoint, RawPoint
from aircraft_noise.flight.smoother import Differences, Smoother
from aircraft_noise.flight.stages import (
    Kinematics,
    Operation,
    Resample,
    Thrust,
    Validation,
)


class MovementProcessor:
    """
    Raw points of one movement in (in time order), noise-ready nodes out.

    ``airport`` gives the frame level and the weather, ``anp`` and ``aircraft`` the thrust
    model (``anp`` may be ``None`` when ``config.thrust`` is, i.e. the thrust is given).
    """

    def __init__(self, airport: Airport, anp: ANP_Database | None, aircraft: ANP_Aircraft, config: ProcessorConfig = DEFAULT_CONFIG):
        self.stages = [
            Validation(config.validation),
            Smoother(config.smoothing) if config.smoothing is not None else Differences(),
            Kinematics(airport, config.bank, config.ground),
            Operation(config.operation),
            Resample(config.resample),
            Thrust(anp, aircraft, airport, config.thrust),
        ]

    def push(self, point: RawPoint) -> list[ProcessedPoint]:
        """Feed one point; the nodes it settles, in time order."""
        items = [point]
        for stage in self.stages:
            items = [q for item in items for q in stage.push(item)]
        return items

    def process(self, points: Iterable[RawPoint]) -> Iterator[ProcessedPoint]:
        """A complete track: every point pushed in turn, the nodes as they settle."""
        for point in points:
            yield from self.push(point)
