"""
Scene: an airport, its flights and the receivers where the single-event levels of each
flight and their aggregate over the scene are computed, in one go or following a live
feed. The belevingsvlucht departure with the Doc 29 Vol 3 test workbook (aircraft JETW) is
the sample flight.
"""

import math
from dataclasses import replace

import numpy as np
import pytest

from aircraft_noise.flight import Flight, RawPoint
from aircraft_noise.scene import (
    DEFAULT_RECEIVER_HEIGHT,
    Receiver,
    Scene,
    SceneParameters,
)
from aircraft_noise.units import Distance, Speed

ICAO24 = "484506"
JETW = {"aircraft_id": "JETW"}
CUT_OFFS = SceneParameters(segment_reach=Distance(25_000.0), max_segment_height=Distance(4_000.0))


@pytest.fixture(scope="module")
def records(belevingsvlucht) -> list[RawPoint]:
    t0 = belevingsvlucht[0].t_s
    return [p for p in belevingsvlucht if p.t_s - t0 <= 400.0]  # the first 400 s: climb, then level


@pytest.fixture(scope="module")
def departure(records, workbook, eham) -> Flight:
    return Flight.from_points(records, workbook, eham, aircraft_id="JETW")


def test_receivers_are_placed_in_the_airport_frame(eham):
    scene = Scene(eham)
    mic = scene.add_receiver_xy(1000.0, -2000.0, name="mic")
    point = scene.receiver_point(mic)
    assert (point.x, point.y, point.z) == pytest.approx((1000.0, -2000.0, DEFAULT_RECEIVER_HEIGHT), abs=0.01)
    assert scene.add_receiver(Receiver(eham.latitude, eham.longitude, Distance(1.2), "ARP")) is scene.receivers[1]
    grid = scene.add_receiver_grid(Distance(2000.0), Distance(1000.0), height=Distance(0.0))
    assert len(grid) == 25 and len(scene.receivers) == 27
    x, y = scene.receiver_xy()
    assert np.allclose(x[2:7], [-2000.0, -1000.0, 0.0, 1000.0, 2000.0], atol=0.01)  # east varies fastest
    assert np.allclose(y[2::5], [-2000.0, -1000.0, 0.0, 1000.0, 2000.0], atol=0.01)
    with pytest.raises(ValueError):
        scene.add_receiver_grid(Distance(1000.0), Distance(0.0))


def test_levels_are_the_doc29_aggregates_of_the_segment_levels(departure, workbook, eham):
    empty = Flight(departure.anp, departure.aircraft, eham)  # no points yet: no segment
    scene = Scene(eham, flights=[departure, departure, empty])
    seg = departure.segments[10]
    scene.add_receiver_xy(seg.geom.start.x + 1000.0, seg.geom.start.y, name="abeam")
    scene.add_receiver_xy(60_000.0, 60_000.0, name="far")
    levels = scene.compute()
    assert levels.sel.shape == levels.lamax.shape == (3, 2)

    # one flight at one receiver: energy sum of the segment SELs, maximum of the segment LAmax, each with its own type
    point = scene.receiver_point(scene.receivers[0])
    results = [s.get_noise_results(point, departure.aircraft, workbook, eham.meteo_conditions()) for s in departure.segments]
    sel = 10.0 * math.log10(sum(10.0 ** (r.segment_SEL / 10.0) for r in results if math.isfinite(r.segment_SEL)))
    lamax = max(r.segment_Lmax for r in results if math.isfinite(r.segment_Lmax))
    assert levels.sel[0, 0] == pytest.approx(sel) and levels.lamax[0, 0] == pytest.approx(lamax) and sel > 60.0
    assert np.all(np.isinf(levels.sel[2])) and levels.sel[0, 0] > levels.sel[0, 1]

    # two identical events and a silent one: +3 dB on the exposure, the same maximum; Leq per eq. 5-1
    assert levels.sel_total[0] == pytest.approx(sel + 10.0 * math.log10(2.0)) and levels.lamax_total[0] == pytest.approx(lamax)
    assert levels.leq(3600.0, weights=[1.0, 10.0, 0.0])[0] == pytest.approx(sel + 10.0 * math.log10(11.0) - 10.0 * math.log10(3600.0))
    assert list(levels.to_dataframe()["name"]) == ["abeam", "far"]

    # the cut-offs only drop remote contributions
    approx = scene.compute(CUT_OFFS)
    assert np.all(approx.sel <= levels.sel + 1e-9) and approx.sel[0, 0] == pytest.approx(levels.sel[0, 0], abs=0.5)
    with pytest.raises(ValueError, match="LFPG"):
        scene.add_flight(Flight(departure.anp, departure.aircraft, replace(eham, icao="LFPG", latitude=49.0097, longitude=2.5479, elevation=Distance.from_feet(392.0))))


def test_live_feed_routes_points_to_flights_and_splits_them_on_silence(records, workbook, eham):
    scene = Scene(eham, anp=workbook, parameters=SceneParameters(max_gap_s=120.0))
    flight = scene.add_point(records[0], ICAO24, **JETW)
    assert flight is not None and scene.live_flights == {ICAO24: flight} and flight.aircraft.aircraft_id == "JETW"
    assert all(scene.add_point(r, ICAO24, **JETW) is flight for r in records[1:50])  # the flight exists: kwargs ignored
    assert scene.add_point(records[49], ICAO24, **JETW) is None and len(flight.points) == 50  # not after the last point

    # a silence longer than max_gap_s since the last point that produced a node, or end_flight(), starts a new flight
    later = replace(records[50], t_s=records[50].t_s + 121.0)
    second = scene.add_point(later, ICAO24, **JETW)
    assert second is not flight and scene.live_flights == {ICAO24: second}
    assert scene.end_flight(ICAO24) is second and scene.live_flights == {}
    third = scene.add_point(records[51], ICAO24, **JETW)
    assert len(scene.flights) == 3 and third not in (flight, second)

    # a flight with no node yet is kept while its points keep coming: replacing it would lose the points waiting in its smoother
    taxi = [RawPoint(records[0].t_s - 360.0 + t, 0.0, 0.0, Distance(0.0), Speed.from_knots(10.0), 0.0) for t in range(0, 300, 2)]  # 5 min of taxi, then 1 min of silence
    taxiing = Scene(eham, anp=workbook, parameters=SceneParameters(max_gap_s=120.0))
    assert len({id(taxiing.add_point(p, ICAO24, **JETW)) for p in taxi + records[:20]}) == 1 and taxiing.flights[0].nodes

    # an aircraft whose type cannot be modelled is remembered and its points dropped
    assert scene.add_point(records[0], "abc123", icao_type="ZZ99") is None and "ZZ99" in scene.unmodelled["abc123"]
    assert scene.add_point(records[1], "abc123", aircraft_id="JETW") is None and len(scene.flights) == 3
    with pytest.raises(ValueError, match="anp"):
        Scene(eham).add_point(records[0], ICAO24, **JETW)


def test_live_update_matches_the_batch_computation(records, departure, workbook, eham):
    live = Scene(eham, anp=workbook, parameters=CUT_OFFS)
    batch = Scene(eham, flights=[departure], parameters=CUT_OFFS)
    seg = departure.segments[10]
    for scene in (live, batch):
        scene.add_receiver_xy(seg.geom.start.x + 1000.0, seg.geom.start.y, name="abeam")
        scene.add_receiver_xy(0.0, 0.0, name="ARP")
    for k, record in enumerate(records):  # fed in chunks, with the levels updated after each one; a receiver added on the way
        flight = live.add_point(record, ICAO24, **JETW)
        if k % 7 == 6:
            assert live.update().sel.shape == (1, len(live.receivers))
        if k == 150:
            live.add_receiver_xy(60_000.0, 60_000.0, name="far")
    levels = live.update()
    batch.add_receiver_xy(60_000.0, 60_000.0, name="far")
    expected = batch.compute()
    assert flight.nodes == departure.nodes
    assert np.allclose(levels.sel, expected.sel, atol=1e-6) and np.allclose(levels.lamax, expected.lamax, atol=1e-6)
    assert np.array_equal(live.update().sel, levels.sel)  # nothing new: nothing changes


def test_operation_type_is_inferred_per_point_and_kept_when_the_feed_levels_off(departure):
    types = [n.operation_type for n in departure.nodes]
    assert set(types) == {"D"} and departure.nodes[-1].vertical_rate < Speed.from_feet_per_minute(100.0)  # level at the end, still a departure
    assert all(s.operation_type == "D" for s in departure.segments)


def test_instantaneous_level_follows_the_aircraft(departure, eham):
    scene = Scene(eham, flights=[departure])
    seg = departure.segments[40]
    for dx in (300.0, 1000.0, 3000.0):
        scene.add_receiver_xy(seg.geom.start.x + dx, seg.geom.start.y)
    t = departure.t_s
    now = scene.instantaneous_levels()
    assert now.t_s == t[-1] and now.la.shape == (1, 3)  # by default: the latest settled instant
    assert np.all(np.isinf(scene.instantaneous_levels(t[0] - 10.0).la))  # before the path: silent
    # the peak of the instantaneous level over the flight is the Doc 29 maximum level of the flight
    peaks = np.max([scene.instantaneous_levels(ti).la_total for ti in np.arange(t[0], t[-1], 0.5)], axis=0)
    assert peaks == pytest.approx(scene.compute().lamax_total, abs=0.3) and peaks[0] > peaks[1] > peaks[2]


def test_instantaneous_level_holds_a_flight_at_its_latest_settled_position(departure, eham):
    scene = Scene(eham, flights=[departure])
    end = departure.segments[-1].geom.end
    scene.add_receiver_xy(end.x + 500.0, end.y)
    t_end = departure.t_s[-1]
    held = scene.instantaneous_levels(t_end + 5.0, hold_s=10.0)
    assert held.la == pytest.approx(scene.instantaneous_levels(t_end).la)  # evaluated at the end of its path
    assert np.all(np.isinf(scene.instantaneous_levels(t_end + 5.0).la))  # without hold: past its path, silent
    assert np.all(np.isinf(scene.instantaneous_levels(t_end + 15.0, hold_s=10.0).la))  # older than the hold
