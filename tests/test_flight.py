"""
Flight: a radar track turned into Doc 29 segments with estimated thrust, through the six
stages of the movement processor (see docs/movement_processor.md). Synthetic tracks check
one idea each; the belevingsvlucht sample (Transavia TRA051, EHAM, 2018-05-30) checks the
whole chain on real data.
"""

import math
from dataclasses import replace

import numpy as np
import pytest

from aircraft_noise.airport import Airport, Runway
from aircraft_noise.anp import ANP_Database
from aircraft_noise.anp.classes import (
    ANP_AeroCoeff,
    ANP_Aircraft,
    ANP_ApproachProfile,
    ANP_DefaultWeight,
    ANP_DepartureProfile,
    ANP_JetCoeff,
)
from aircraft_noise.flight import (
    Flight,
    OperationTypeConfig,
    ProcessorConfig,
    RawPoint,
    ResampleConfig,
    SmoothingConfig,
    from_geographic,
)
from aircraft_noise.inference.atmospheric import pressure_ratio
from aircraft_noise.inference.thrust_estimation import (
    DEFAULT_LANDING_ROLL_THRUST_PCT,
)
from aircraft_noise.units import (
    FT_TO_M,
    KT_TO_FTPS,
    KT_TO_MPS,
    STANDARD_SEA_LEVEL_PRESSURE,
    Distance,
    Speed,
    Weight,
)

AC = "TESTJET"
W_LB = 150000.0
R_TO = 0.07
N_ENG = 2
MAX_STATIC_THRUST_LB = 26300.0
CNT_CLIMB = 15000.0
AIRPORT = Airport("TEST", 52.0, 4.0, elevation=Distance(0.0), runways=(Runway("36", 52.0, 4.0, 52.036, 4.0),))  # ISA, no wind, a 4 km runway due north
H = 5.0  # the smoothing half window: the delay of the stream
TAXI_SPEED_KT = OperationTypeConfig().taxi_speed.to_knots()
T0 = 1_600_000_000.0


@pytest.fixture(scope="module")
def jet() -> ANP_Database:
    """A synthetic twin jet: one take-off flap, one clean flap, one landing flap, no Land / Decelerate steps."""
    aircraft = ANP_Aircraft(
        aircraft_id=AC, description="synthetic", engine_type="Jet", num_engines=N_ENG, weight_class="Large",
        owner_category="Commercial", max_takeoff_weight=Weight.from_pounds(174000), max_landing_weight=Weight.from_pounds(146300),
        max_landing_distance=Distance.from_feet(5000), max_static_thrust=MAX_STATIC_THRUST_LB, npd_id=AC, power_param="CNT (lb)",
        approach_spectral="205", departure_spectral="103", lateral_directivity="Wing",
    )
    return ANP_Database(
        aircrafts=[aircraft],
        jet_coefficients=[ANP_JetCoeff(AC, "MaxTakeoff", 24000.0, -25.0, 0.3, 0.0, -15.0, None, None, None, None)],
        aero_coefficients=[
            ANP_AeroCoeff(AC, "D", "5", 0.0075, 0.4, None, R_TO),
            ANP_AeroCoeff(AC, "D", "ZERO", None, None, None, 0.055),
            ANP_AeroCoeff(AC, "A", "30", None, None, 0.35, 0.12),
        ],
        default_weights=[ANP_DefaultWeight(AC, "D", "1", Weight.from_pounds(W_LB))],
        departure_profiles=[  # flap 5 for the whole climb
            ANP_DepartureProfile(AC, "DEFAULT", "1", 1, "Takeoff", "MaxTakeoff", "5", None, None, None, None),
            ANP_DepartureProfile(AC, "DEFAULT", "1", 2, "Climb", "MaxTakeoff", "5", None, Distance.from_feet(10000), None, None),
        ],
        approach_profiles=[
            ANP_ApproachProfile(AC, "DEFAULT", 1, "Descend", "30", Distance.from_feet(6000), Speed.from_knots(250), 3.0, None, None, None),
        ],
    )


def point(t, north_m, z_m, gs_kt, vr=None, **optional) -> RawPoint:
    """A point due north of the reference point, heading north (height in m, speed in kt, vertical rate in ft/min)."""
    vertical_rate = None if vr is None else Speed.from_feet_per_minute(vr)
    return RawPoint(T0 + t, 0.0, north_m, Distance(z_m), Speed.from_knots(gs_kt), 0.0, vertical_rate=vertical_rate, **optional)


def climb():
    """Forward force balance in still air: a 200 s climb at 180 kt TAS and CNT_CLIMB with flap 5, then 100 s level, type given."""
    points, z_ft, north, v_ftps = [], 1000.0, 0.0, 180.0 * KT_TO_FTPS
    for t in range(301):
        if t <= 200:
            delta = pressure_ratio(STANDARD_SEA_LEVEL_PRESSURE, Distance.from_feet(z_ft))
            x = N_ENG * CNT_CLIMB / (W_LB / delta)  # = sin γ + R cos γ
            sin_gamma = math.sin(math.asin(x / math.hypot(1.0, R_TO)) - math.atan(R_TO))
        else:
            sin_gamma = 0.0
        points.append(point(t, north, z_ft * FT_TO_M, 180.0, vr=v_ftps * sin_gamma * 60.0, operation_type="D"))
        z_ft += v_ftps * sin_gamma
        north += v_ftps * math.sqrt(1 - sin_gamma**2) * FT_TO_M
    return points


def take_off():
    """20 s of taxi at 10 kt, a 40 s roll accelerating to 150 kt, then a climb-out at 3000 ft/min."""
    pts = [point(t, 10.0 * KT_TO_MPS * t, 0.0, 10.0, vr=0.0) for t in range(-20, 0)]
    north = 0.0
    for t in range(40):
        gs = 10.0 + (150.0 - 10.0) * t / 40.0
        pts.append(point(t, north, 0.0, gs, vr=0.0))
        north += gs * KT_TO_MPS
    for t in range(40, 100):
        pts.append(point(t, north + 77.0 * (t - 39), 50.0 * (t - 39) * FT_TO_M, 150.0, vr=3000.0))
    return pts


def landing(stale_tail_s=0):
    """A 3° final at 140 kt, a landing roll down to a stop, then (optionally) a crawl with the speed frozen at 135 kt."""
    pts = [point(t, -72.0 * (60 - t), 742.0 / 60.0 * (60 - t) * FT_TO_M, 140.0, vr=-742.0) for t in range(60)]
    north = 0.0
    for t in range(60, 130):
        gs = max(140.0 - 2.5 * (t - 60), 0.0)
        north += gs * KT_TO_MPS
        pts.append(point(t, north, 0.0, gs, vr=0.0))
    for t in range(130, 130 + stale_tail_s):  # taxiing at 8 kt while the transponder repeats 135 kt
        north += 8.0 * KT_TO_MPS
        pts.append(point(t, north, 0.0, 135.0, vr=0.0))
    return pts


def test_nodes_come_out_half_a_window_late_and_the_live_stream_equals_the_batch(jet):
    pts = climb()
    batch = Flight.from_points(pts, jet, AIRPORT, aircraft_id=AC)
    live = Flight(jet, jet.get_aircraft_by_id(AC), AIRPORT)
    for k, p in enumerate(pts):
        assert live.append(p)
        assert len(live.nodes) == max(0, k - round(H) + 1)  # 1 s points: a node per point, H seconds late
        assert live.nodes == batch.nodes[: len(live.nodes)]  # settled nodes never change
    assert live.nodes == batch.nodes and len(batch.segments) == len(batch.nodes) - 1
    assert batch.nodes[-1].t_s == pts[-1].t_s - H  # the last H seconds of a track never come out (no flush)
    assert not live.append(pts[-1]) and not live.append(point(999.0, 0.0, math.nan, 150.0))  # not after the last; invalid


def test_thrust_at_a_node_is_the_force_balance_of_its_own_rates(jet):
    f = Flight.from_points(climb(), jet, AIRPORT, aircraft_id=AC)
    t = f.t_s - T0
    climbing, level = (t > 10) & (t < 170), t > 230  # away from the transition, which the window blurs
    assert np.allclose(f.cnt_lb[climbing], CNT_CLIMB, rtol=0.01) and all(n.flap_id == "5" for n in f.nodes)
    assert np.allclose(f.cnt_lb[level], W_LB / f.delta[level] / N_ENG * R_TO, rtol=1e-6)  # (W/δ)/N · R
    seg = f.segments[20]  # TAS as speed, lb per engine as power, degrees as bank, the end node's type
    assert seg.start_speed.to_knots() == pytest.approx(180.0, abs=0.5) and seg.end_power_setting == pytest.approx(CNT_CLIMB, rel=0.01)
    assert seg.start_bank_angle == 0.0 and seg.operation_type == "D"


def test_a_point_alone_in_its_window_takes_its_neighbours(jet):
    sparse = climb()[::8]  # a point every 8 s: each one alone in its ±5 s window
    f = Flight.from_points(sparse, jet, AIRPORT, aircraft_id=AC)
    climbing = (f.t_s - T0 > 10) & (f.t_s - T0 < 170)
    assert np.allclose(f.cnt_lb[climbing], CNT_CLIMB, rtol=0.01)  # the previous and the next point give the rates
    assert len(f.nodes) == len(sparse) - 1  # each point comes out with the next one: no added delay
    alone = Flight.from_points(sparse, jet, AIRPORT, ProcessorConfig(smoothing=SmoothingConfig(max_neighbour_gap_s=0.0)), aircraft_id=AC)
    assert np.allclose(alone.cnt_lb, W_LB / alone.delta / N_ENG * R_TO, rtol=1e-6)  # without them: no rates, level-flight thrust


def test_operation_type_is_decided_per_point(jet):
    def types(pts):
        return [n.operation_type for n in Flight.from_points(pts, jet, AIRPORT, aircraft_id=AC).nodes]

    assert set(types([replace(p, operation_type=None) for p in climb()])) == {"D"}  # climbing, then level: D kept
    descent = [point(t, 92.6 * t, (6000.0 - 20.0 * t) * FT_TO_M, 180.0, vr=-1200.0) for t in range(120)]
    assert set(types(descent)) == {"A"}
    assert set(types(take_off())) == {"D"}  # accelerating on the ground, then climbing
    assert set(types(landing())) == {"A"}  # descending, then decelerating on the ground
    # a go-around: descending, then climbing hard; the type turns once the window holds enough climb
    go_around = descent[:60] + [point(60 + t, 92.6 * (60 + t), (6000.0 - 1200.0 + 50.0 * t) * FT_TO_M, 180.0, vr=3000.0) for t in range(90)]
    seq = types(go_around)
    assert seq[0] == "A" and seq[-1] == "D" and seq.index("D") > 60 and "A" not in seq[seq.index("D"):]
    # a given type is used as is
    assert set(types([replace(p, operation_type="A") for p in climb()])) == {"A"}


def test_taxi_and_stale_speeds_are_dropped(jet):
    f = Flight.from_points(take_off(), jet, AIRPORT, aircraft_id=AC)
    ground = [n for n in f.nodes if n.on_ground]
    assert ground and f.nodes[: len(ground)] == ground  # the roll leads the path
    assert min(n.groundspeed.to_knots() for n in ground) > TAXI_SPEED_KT and ground[0].t_s - T0 < 10.0  # the steady taxi is gone, the roll starts as the aircraft speeds up
    assert ground[0].cnt_lb > ground[-1].cnt_lb > 0.0  # rated MaxTakeoff thrust at the node CAS, falling with speed (B-9, F < 0)

    g = Flight.from_points(landing(), jet, AIRPORT, aircraft_id=AC)
    roll = [n for n in g.nodes if n.on_ground]
    assert roll and g.nodes[-len(roll):] == roll
    assert TAXI_SPEED_KT < roll[-1].groundspeed.to_knots() < TAXI_SPEED_KT + 5.0  # the roll ends as the aircraft stops: the standing points let its last points out of the smoother
    landing_roll_cnt = DEFAULT_LANDING_ROLL_THRUST_PCT / 100.0 * MAX_STATIC_THRUST_LB  # no ANP Land / Decelerate steps: a flat rate
    assert all(n.cnt_lb == pytest.approx(landing_roll_cnt) for n in roll)

    h = Flight.from_points(landing(stale_tail_s=120), jet, AIRPORT, aircraft_id=AC)
    # the frozen 135 kt contradicts the positions: those points never enter the path
    assert np.array_equal(h.t_s, g.t_s) and np.array_equal(h.cnt_lb, g.cnt_lb)


def test_a_roll_point_one_altitude_step_up_is_on_the_ground(jet):
    step_m = 25.0 * FT_TO_M  # the resolution of an ADS-B pressure altitude
    f = Flight.from_points([replace(p, height=Distance(step_m)) if 15 <= p.t_s - T0 < 30 else p for p in take_off()], jet, AIRPORT, aircraft_id=AC)
    up = [k for k, n in enumerate(f.nodes) if 20 < n.t_s - T0 < 25]
    assert up and all(f.nodes[k].on_ground and f.nodes[k].height == 1.0 for k in up)  # still the roll, put 1 m above the runway
    assert all(f.segments[k].is_ground_roll() for k in up[:-1])  # for the noise too


def test_a_landed_aircraft_stays_on_the_ground_until_it_flies_again(jet):
    two_steps_m = 50.0 * FT_TO_M  # the pressure altitude can step up during a landing roll
    f = Flight.from_points([replace(p, height=Distance(two_steps_m)) if 70 <= p.t_s - T0 < 85 else p for p in landing()], jet, AIRPORT, aircraft_id=AC)
    assert all(n.on_ground and n.height == 1.0 for n in f.nodes if n.t_s - T0 > 62)  # still the roll

    go = landing()[:70]  # touch-and-go: 10 s of roll, then a climb at 3000 ft/min
    go += [replace(go[-1], t_s=go[-1].t_s + t, y_m=go[-1].y_m + 60.0 * t, height=Distance.from_feet(50.0 * t), vertical_rate=Speed.from_feet_per_minute(3000.0)) for t in range(1, 31)]
    g = Flight.from_points(go, jet, AIRPORT, aircraft_id=AC)
    climbing = [n for n in g.nodes if n.t_s - T0 > 75]
    assert climbing and not any(n.on_ground for n in climbing) and climbing[-1].height > 300.0  # above the landed height: in flight again


def test_a_low_point_off_the_runways_is_taxiing(jet):
    g = Flight.from_points(landing(), jet, AIRPORT, aircraft_id=AC)
    stop = landing()[-1]
    taxi = [  # back along a taxiway 200 m east of the centre line, at 35 kt
        replace(stop, t_s=stop.t_s + t, x_m=200.0, y_m=stop.y_m - 35.0 * KT_TO_MPS * t, groundspeed=Speed.from_knots(35.0), track_deg=180.0)
        for t in range(1, 61)
    ]
    f = Flight.from_points(landing() + taxi, jet, AIRPORT, aircraft_id=AC)
    assert np.array_equal(f.t_s, g.t_s)  # the path ends with the roll
    with pytest.raises(ValueError, match="no runway"):
        Flight.from_points(landing(), jet, replace(AIRPORT, runways=()), aircraft_id=AC)


def test_given_fields_are_used_and_missing_ones_derived(jet):
    pts = climb()
    f = Flight.from_points(pts, jet, AIRPORT, aircraft_id=AC)
    g = Flight.from_points([replace(p, vertical_rate=None) for p in pts], jet, AIRPORT, aircraft_id=AC)
    assert np.allclose(g.vertical_rate[10:150], f.vertical_rate[10:150], atol=Speed.from_feet_per_minute(5.0))  # from the slope of the height
    assert np.allclose(g.cnt_lb[10:170], CNT_CLIMB, rtol=0.02)

    given = Flight.from_points([replace(p, cnt_lb=1234.0) for p in pts], jet, AIRPORT, aircraft_id=AC)
    assert set(given.cnt_lb) == {1234.0} and {n.flap_id for n in given.nodes} == {""}
    with pytest.raises(ValueError, match="cnt_lb"):  # thrust inference off: the thrust must come with the points
        Flight.from_points(pts, jet, AIRPORT, ProcessorConfig(thrust=None), aircraft_id=AC)

    raw = Flight.from_points(pts, jet, AIRPORT, ProcessorConfig(smoothing=None), aircraft_id=AC)
    assert len(raw.nodes) == len(pts) and raw.nodes[-1].t_s == pts[-1].t_s  # no smoothing: no delay, values as given
    windy = replace(AIRPORT, wind_from_deg=0.0, wind_speed=Speed.from_knots(20.0))
    assert np.allclose(Flight.from_points(pts, jet, windy, aircraft_id=AC).tas.to_knots(), 200.0)  # northbound into a 20 kt headwind


def test_belevingsvlucht_departure(belevingsvlucht, eham, anp23):
    """The first 8 minutes of the sample, nodes 4 s apart: the numbers of docs/movement_processor.md."""
    t0 = belevingsvlucht[0].t_s
    pts = [p for p in belevingsvlucht if p.t_s - t0 <= 480.0]
    f = Flight.from_points(pts, anp23, eham, ProcessorConfig(resample=ResampleConfig(min_dt_s=4.0)), aircraft_id="737800")
    assert {n.operation_type for n in f.nodes} == {"D"}  # inferred: climbing, then level
    assert 110 <= len(f.segments) <= 120 and not any(n.on_ground for n in f.nodes)  # the sample starts airborne
    assert 4000.0 < f.cnt_lb.min() < f.cnt_lb.max() < 18000.0 and all(n.flap_id for n in f.nodes)  # a flap from the 737800 schedule


def test_nan_optional_fields_from_adsb_are_missing():
    """traffic / pandas mark a missing value with NaN: from_geographic makes it None, so that it is derived, not spread."""
    p = from_geographic(AIRPORT, T0, 52.0, 4.0, 1000.0, 150.0, 0.0, vertical_rate_ftmin=math.nan, turn_rate_deg_s=math.nan, cnt_lb=math.nan)
    assert p.vertical_rate is None and p.turn_rate_deg_s is None and p.cnt_lb is None
    q = from_geographic(AIRPORT, T0, 52.0, 4.0, 1000.0, 150.0, 0.0, vertical_rate_ftmin=600.0)
    assert q.vertical_rate == pytest.approx(Speed.from_feet_per_minute(600.0)) and q.height == pytest.approx(Distance.from_feet(1000.0))
