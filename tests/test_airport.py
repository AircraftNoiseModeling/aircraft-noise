"""The Airport: weather and levels, runway geometry and identification, operation type."""

import math

import numpy as np
import pytest

from aircraft_noise.airport import Airport, Runway
from aircraft_noise.projection import LocalProjection
from aircraft_noise.units import Distance, Pressure, Speed

EHAM = Airport("EHAM", 52.308601, 4.76389, elevation=Distance.from_feet(-11.0))

LAT0, LON0 = 52.0, 4.0
FRAME = LocalProjection(LAT0, LON0)


def _north(m: float) -> float:
    return float(FRAME.inverse(0.0, m)[1])


def _east(m: float) -> float:
    return float(FRAME.inverse(m, 0.0)[0])


# a 3 km north-south runway starting at the reference point, and a parallel one 1.5 km east
RWY_36 = Runway("36", LAT0, LON0, _north(3000.0), LON0)
RWY_18 = Runway("18", _north(3000.0), LON0, LAT0, LON0)
RWY_36R = Runway("36R", LAT0, _east(1500.0), _north(3000.0), _east(1500.0), elevation=Distance(40.0))
TEST = Airport("TEST", LAT0, LON0, elevation=Distance(0.0), runways=(RWY_36, RWY_18, RWY_36R))


def test_weather_and_levels():
    assert EHAM.pressure_altitude().to_feet() == pytest.approx(-11.0, abs=0.01)  # standard QNH
    high_qnh = Airport("EHAM", 52.3, 4.76, elevation=Distance.from_feet(-11.0), qnh=Pressure.from_pascals(102325.0))
    assert high_qnh.pressure_altitude().to_feet() == pytest.approx(-11.0 - 273.0, abs=5.0)  # about 27 ft per hPa
    assert TEST.elevation_at(RWY_36R) == 40.0 and TEST.elevation_at(RWY_36) == 0.0  # runway threshold when known

    windy = Airport("TEST", 52.0, 4.0, Distance(0.0), wind_from_deg=240.0, wind_speed=Speed.from_knots(20.0))
    def tas_kt(groundspeed_kt, track_deg):
        return windy.true_airspeed(Speed.from_knots(groundspeed_kt), track_deg).to_knots()
    assert tas_kt(140.0, 240.0) == pytest.approx(160.0)  # straight into the wind
    assert tas_kt(140.0, 60.0) == pytest.approx(120.0)
    assert tas_kt(140.0, 330.0) == pytest.approx(math.hypot(140.0, 20.0))  # pure crosswind
    def tas(t):  # accelerating at 2 kt/s while turning right at 3 deg/s, across the wind
        return tas_kt(140.0 + 2.0 * t, 300.0 + 3.0 * t)
    rate = windy.true_airspeed_rate_kt_s(Speed.from_knots(140.0), 300.0, 2.0, 3.0)
    assert rate == pytest.approx((tas(1e-4) - tas(-1e-4)) / 2e-4, rel=1e-6)

    meteo = EHAM.meteo_conditions()
    assert meteo.T_C == 15.0 and meteo.p_kPa == pytest.approx(101.325, rel=1e-3) and meteo.p_kPa > 101.325


def test_runway_geometry_and_identification():
    assert TEST.runway_length(RWY_36) == pytest.approx(3000.0, rel=1e-3)
    assert (TEST.runway_bearing_deg(RWY_36), TEST.runway_bearing_deg(RWY_18)) == pytest.approx((0.0, 180.0), abs=0.1)
    x, y = TEST.projection(np.array([LON0, _east(50.0), _east(200.0)]), np.array([_north(1000.0)] * 3))
    along, cross = TEST.runway_coordinates(RWY_36, x, y)
    assert np.allclose(along, 1000.0, atol=2.0) and np.allclose(np.abs(cross), [0.0, 50.0, 200.0], atol=2.0)
    assert [TEST.on_a_runway(xi, yi, Distance(75.0)) for xi, yi in zip(x, y, strict=True)] == [True, True, False]  # 200 m off: a parallel taxiway

    y = np.linspace(-5000.0, 0.0, 20)  # final approach from the south, on the 36 centre line
    x, height = np.full(y.shape, 20.0), np.linspace(260.0, 0.0, 20)
    assert TEST.identify_runway(x, y, np.zeros(y.shape), height) == RWY_36
    assert TEST.identify_runway(x, y, np.full(y.shape, 180.0), height) == RWY_18  # same line, other direction
    assert TEST.identify_runway(x + 1500.0, y, np.zeros(y.shape), height) == RWY_36R
    assert TEST.identify_runway(x, y, np.full(y.shape, 90.0), height) is None  # crossing, not aligned
    assert TEST.identify_runway(x, y, np.zeros(y.shape), height + 1000.0) is None  # too high


def test_from_traffic():
    pytest.importorskip("traffic")
    httpx = pytest.importorskip("httpx")
    try:
        eham = Airport.from_traffic("EHAM", wind_from_deg=240.0, wind_speed=Speed.from_knots(12.0))
    except httpx.HTTPError as error:  # traffic downloads ourairports.com on first use
        pytest.skip(f"ourairports.com unreachable: {error}")
    assert (eham.icao, eham.elevation.to_feet(), eham.wind_speed.to_knots()) == ("EHAM", pytest.approx(-11.0), pytest.approx(12.0))
    assert {"06", "24", "18R", "36L"} <= {r.name for r in eham.runways}
    rwy_24 = next(r for r in eham.runways if r.name == "24")
    assert eham.runway_bearing_deg(rwy_24) == pytest.approx(238.0, abs=1.0) and 3000.0 < eham.runway_length(rwy_24) < 4000.0
