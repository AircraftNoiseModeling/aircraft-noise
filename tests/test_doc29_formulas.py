"""Doc 29 Vol 2 Appendix B formulas, the local frame, and the noise-side corrections the thrust estimation feeds."""

import math

import numpy as np
import pytest
from pyproj import Geod

from aircraft_noise.anp import ANP_Database
from aircraft_noise.anp.classes import ANP_Aircraft, ANP_ApproachProfile
from aircraft_noise.corrections import (
    MIN_DF_DB,
    compute_noise_fractions,
    lateral_attenuation,
    lateral_directivity_correction,
    resolve_impedance_adjustment,
    start_of_roll_correction,
)
from aircraft_noise.flight_segment import FlightSegment
from aircraft_noise.geometry import Point3D, Points3D, Segment3D
from aircraft_noise.inference.atmospheric import (
    cas_to_tas,
    pressure_altitude,
    pressure_ratio,
    tas_to_cas,
    temperature_ratio,
)
from aircraft_noise.inference.bank import (
    bank_angle_from_headings,
    bank_angle_from_turn_rate,
)
from aircraft_noise.inference.thrust_estimation import (
    calculate_jet_thrust,
    cnt_force_balance,
    landing_roll_cnt_schedule,
    rated_jet_cnt,
    takeoff_roll_cnt,
    to_power_parameter,
)
from aircraft_noise.npd import NPD_DISTANCES_FT, npd_levels
from aircraft_noise.projection import LocalProjection
from aircraft_noise.units import (
    G_FTPS2,
    KT_TO_FTPS,
    STANDARD_SEA_LEVEL_PRESSURE,
    Distance,
    DistanceArray,
    Speed,
    Temperature,
    Weight,
)

ISA = Temperature(15.0)
SEA_LEVEL = Distance(0.0)


def _aircraft(power_param="CNT (lb)") -> ANP_Aircraft:
    return ANP_Aircraft(
        aircraft_id="TEST", description="test", engine_type="Jet", num_engines=2, weight_class="Large",
        owner_category="Commercial", max_takeoff_weight=Weight.from_pounds(174000), max_landing_weight=Weight.from_pounds(146300),
        max_landing_distance=Distance.from_feet(5000), max_static_thrust=26300.0, npd_id="TEST", power_param=power_param,
        approach_spectral="205", departure_spectral="103", lateral_directivity="Wing",
    )


def test_atmosphere_b2_to_b8():
    p0 = STANDARD_SEA_LEVEL_PRESSURE
    assert temperature_ratio(ISA, SEA_LEVEL) == pytest.approx(1.0) and pressure_ratio(p0, SEA_LEVEL) == pytest.approx(1.0)
    assert pressure_ratio(p0, Distance.from_feet(10000)) == pytest.approx(0.6877, abs=1e-3)  # ISA table
    assert pressure_altitude(p0, Distance.from_feet(3000)).to_feet() == pytest.approx(3000.0)  # standard QNH
    alt = Distance.from_feet(10000)
    cas = tas_to_cas(Speed.from_knots(300.0), p0, alt, ISA, SEA_LEVEL)
    assert cas.to_knots() < 300.0 and cas_to_tas(cas, p0, alt, ISA, SEA_LEVEL).to_knots() == pytest.approx(300.0)


def test_local_frame_is_azimuthal_equidistant():
    frame, wgs84 = LocalProjection(52.0, 4.0), Geod(ellps="WGS84")
    assert frame(4.0, 52.0) == pytest.approx((0.0, 0.0), abs=1e-6)
    for lon, lat in [(4.0, 52.01), (4.2, 52.1), (3.9, 51.95)]:
        az, _, dist = wgs84.inv(4.0, 52.0, lon, lat)
        assert frame(lon, lat) == pytest.approx((dist * math.sin(math.radians(az)), dist * math.cos(math.radians(az))), abs=1e-3)
    lon, lat = np.array([3.95, 4.05]), np.array([51.95, 52.05])
    assert np.allclose(frame.inverse(*frame(lon, lat)), (lon, lat), atol=1e-9)


def test_bank_angle_b14_is_signed_by_turn_direction():
    left = bank_angle_from_headings(200.0, 10000.0, 90.0, 0.0)  # heading decreasing: left turn, positive
    assert math.degrees(left) == pytest.approx(29.1, abs=0.1)
    assert bank_angle_from_headings(200.0, 10000.0, 0.0, 90.0) == pytest.approx(-left)
    assert bank_angle_from_headings(200.0, 10000.0, 350.0, 10.0) < 0.0  # right turn across north
    assert bank_angle_from_headings(200.0, 10000.0, 45.0, 45.5) == 0.0  # straight flight
    # the same turn given as a heading rate: 90 degrees over the time the 10000 ft arc takes at 200 kt
    rate_deg_s = -90.0 * 200.0 * KT_TO_FTPS / 10000.0
    assert bank_angle_from_turn_rate(200.0, rate_deg_s) == pytest.approx(left)
    assert bank_angle_from_turn_rate(200.0, -rate_deg_s) == pytest.approx(-left) and bank_angle_from_turn_rate(200.0, 0.05) == 0.0


def test_force_balance_reduces_to_the_doc29_step_equations():
    w, delta, n, r = 150000.0, 0.9, 2, 0.07
    wd = w / delta
    eps, gamma, a = math.radians(10.0), math.radians(3.0), -0.8
    assert cnt_force_balance(w, delta, n, r, 0.0, 0.0, 0.0) == pytest.approx(wd / n * r)  # B-30 / B-62, level
    assert cnt_force_balance(w, delta, n, r, 0.0, eps, a) == pytest.approx(wd / n * (r / math.cos(eps) + a / G_FTPS2))  # B-63
    b41 = wd / n * (r * math.cos(gamma) / math.cos(eps) - math.sin(gamma) + a / G_FTPS2)  # descent angle positive down
    assert cnt_force_balance(w, delta, n, r, -gamma, eps, a) == pytest.approx(b41)
    level = cnt_force_balance(w, delta, n, r, 0.0, 0.0, 0.0)
    assert cnt_force_balance(w, delta, n, r, gamma, 0.0, 0.0) > level > cnt_force_balance(w, delta, n, r, 0.0, 0.0, a)


def test_rated_thrust_on_the_take_off_roll(workbook):
    jetf, prop = workbook.get_aircraft_by_id("JETF"), workbook.get_aircraft_by_id("PROP")
    cas, h = Speed.from_knots(0.0), Distance(0.0)
    coeffs = workbook.get_jet_coefficient("JETF", "MaxTakeoff")
    cold = rated_jet_cnt(workbook, jetf, "MaxTakeoff", cas, h, ISA)
    assert cold == pytest.approx(calculate_jet_thrust(coeffs, cas, h, ISA))  # B-9
    assert rated_jet_cnt(workbook, jetf, "MaxTakeoff", cas, h, Temperature(40.0)) < calculate_jet_thrust(coeffs, cas, h, Temperature(40.0))  # B-11 cap
    assert takeoff_roll_cnt(workbook, jetf, cas, cas, h, ISA) == pytest.approx(cold)
    with pytest.raises(ValueError):
        takeoff_roll_cnt(workbook, prop, cas, cas, h, ISA)  # B-12 needs the weight for the speed floor
    weight = workbook.get_default_weight("PROP", 1)
    slow = takeoff_roll_cnt(workbook, prop, cas, cas, h, ISA, weight=weight)
    fast = Speed.from_knots(200.0)
    assert slow > takeoff_roll_cnt(workbook, prop, fast, fast, h, ISA, weight=weight) > 0.0
    # the B-15 floor is a CAS, converted to TAS with sigma = delta / theta (eq. B-5, B-7): B-12 gives CNT · sqrt(sigma) / delta
    hot_high = takeoff_roll_cnt(workbook, prop, cas, cas, h, Temperature(35.0), pressure_ratio=0.9, weight=weight)
    assert hot_high == pytest.approx(slow * math.sqrt(0.9 * 288.15 / 308.15) / 0.9, rel=1e-4)


def test_landing_roll_schedule_and_power_parameter(workbook):
    # Land and Decelerate steps shaped like the ANP 2.3 737800 default approach
    steps = [
        ANP_ApproachProfile("TEST", "DEFAULT", 7, "Land", "A_30", None, None, None, Distance.from_feet(393.8), None, None),
        ANP_ApproachProfile("TEST", "DEFAULT", 8, "Decelerate", "A_30", None, Speed.from_knots(139.0), None, None, Distance.from_feet(3837.5), 40.0),
        ANP_ApproachProfile("TEST", "DEFAULT", 9, "Decelerate", "A_30", None, Speed.from_knots(30.0), None, None, Distance.from_feet(0.0), 10.0),
    ]
    aircraft = _aircraft()
    anp = ANP_Database(aircrafts=[aircraft], approach_profiles=steps)
    distances, cnts = landing_roll_cnt_schedule(anp, aircraft, 3000.0)
    assert distances == pytest.approx([0.0, 393.8, 393.8 + 3837.5])  # touchdown, end of Land (B-79), end of Decelerate (B-81)
    assert cnts == pytest.approx([3000.0, 0.4 * 26300.0, 0.1 * 26300.0])
    assert landing_roll_cnt_schedule(workbook, workbook.get_aircraft_by_id("JETF"), 3000.0) == ([0.0], [0.1 * 25000.0])  # no steps

    assert to_power_parameter(13150.0, aircraft) == 13150.0
    assert to_power_parameter(13150.0, _aircraft("CNT (% of Max Static Thrust)")) == pytest.approx(50.0)
    assert to_power_parameter(-500.0, aircraft) == 1.0  # Doc 29 §3.6.1 fn 13: one pound per engine
    with pytest.raises(NotImplementedError):
        to_power_parameter(1.0, _aircraft("Other (RPM)"))


def test_depression_angle_and_far_noise_fraction():
    geom = Segment3D(Point3D(0.0, 0.0, 1000.0), Point3D(0.0, 2000.0, 1000.0))  # northbound, 20 deg left bank
    segment = FlightSegment(geom, Speed.from_knots(160.0), Speed.from_knots(160.0), 10000.0, 10000.0, 20.0, 20.0, "D")
    beta = 45.0  # observer 1000 m abeam, 1000 m below
    receivers = Points3D(np.array([1000.0, -1000.0]), np.array([1000.0, 1000.0]), np.zeros(2))
    phi = segment.get_geometry_situation(receivers).depression_angle_phi
    assert phi == pytest.approx([beta + 20.0, beta - 20.0])  # starboard, port
    # both terms of eq. E-9 nearly cancel far from a short segment: the fraction stays bounded
    assert compute_noise_fractions(DistanceArray([-1.0e7]), Distance(1.0), DistanceArray([10.0])) == MIN_DF_DB


def test_npd_levels_interpolate_the_table(workbook):
    curves = workbook.get_npd_data("JETW", "LAmax", "D")
    power = np.array([c.power_setting for c in curves for _ in NPD_DISTANCES_FT])
    distance = DistanceArray.from_feet(np.array([ft for _ in curves for ft in NPD_DISTANCES_FT], dtype=float))
    table = [c.distance_levels[ft] for c in curves for ft in NPD_DISTANCES_FT]
    assert npd_levels(workbook, "JETW", "LAmax", "D", power, distance) == pytest.approx(table, abs=1e-9)
    # eq. 4-3 and 4-4: linear in power, linear in log distance, here midway in both
    (c1, c2), (d1, d2) = curves[:2], NPD_DISTANCES_FT[3:5]
    midway = npd_levels(workbook, "JETW", "LAmax", "D", np.array([(c1.power_setting + c2.power_setting) / 2]),
                        DistanceArray.from_feet(np.array([math.sqrt(d1 * d2)])))
    corners = [c1.distance_levels[d1], c1.distance_levels[d2], c2.distance_levels[d1], c2.distance_levels[d2]]
    assert midway == pytest.approx([sum(corners) / 4], abs=1e-9)
    # the 30 m lower limit (§4.2)
    near = npd_levels(workbook, "JETW", "LAmax", "D", np.full(2, c1.power_setting), DistanceArray([1.0, 30.0]))
    assert near[0] == near[1]


@pytest.mark.parametrize("ground_roll", [False, True])
def test_end_point_levels_over_receivers(workbook, eham, ground_roll):
    """The array kernel against the single-position level written out per receiver with the scalar formulas."""
    z = 0.0 if ground_roll else 300.0
    geom = Segment3D(Point3D(0.0, -300.0, z), Point3D(100.0, 0.0, z))  # departure, heading north-north-east
    segment = FlightSegment(geom, Speed.from_knots(140.0), Speed.from_knots(150.0), 15000.0, 18000.0, 0.0, 10.0,
                            operation_type="D")
    aircraft, meteo = workbook.get_aircraft_by_id("JETW"), eham.meteo_conditions()
    x, y = (a.ravel() for a in np.meshgrid(np.linspace(-3000.0, 3000.0, 13), np.linspace(-3000.0, 3000.0, 13)))
    h = np.full_like(x, 4.0)
    levels = segment.get_end_point_levels(Points3D(x, y, h), aircraft, workbook, meteo)

    p = geom.end
    expected = []
    for xo, yo, zo in zip(x, y, h, strict=True):
        d = math.dist((xo, yo, zo), (p.x, p.y, p.z))
        ground = math.hypot(xo - p.x, yo - p.y)
        height = max(p.z - zo, 0.0)
        beta = math.degrees(math.asin(min(height / d, 1.0)))
        starboard = 1.0 if geom.dx * (yo - geom.start.y) - geom.dy * (xo - geom.start.x) < 0.0 else -1.0
        phi = beta + starboard * segment.end_bank_angle if height > 0.0 else 0.0
        level = (npd_levels(workbook, "JETW", "LAmax", "D", np.array([18000.0]), DistanceArray([d]))
                 + lateral_directivity_correction(aircraft, np.array([phi])) - lateral_attenuation(np.array([beta]), DistanceArray([ground]))
                 + resolve_impedance_adjustment(meteo))
        q = ((xo - p.x) * geom.dx + (yo - p.y) * geom.dy) / math.hypot(geom.dx, geom.dy)
        if ground_roll and q < 0.0:
            level += start_of_roll_correction(aircraft, DistanceArray([q]), DistanceArray([max(d, -q)]))
        expected.append(level[0])
    assert levels == pytest.approx(expected, abs=1e-9)
