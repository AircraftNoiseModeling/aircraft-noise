"""ANP database getters, operating weight and flap selection from the procedural steps."""

import pytest

from aircraft_noise.anp import ANP_Database
from aircraft_noise.anp.classes import (
    ANP_AeroCoeff,
    ANP_ApproachProfile,
    ANP_DepartureProfile,
)
from aircraft_noise.inference.flaps import build_flap_schedule
from aircraft_noise.inference.thrust_estimation import takeoff_flap_id
from aircraft_noise.inference.weight import resolve_operating_weight
from aircraft_noise.units import Distance, Speed, Weight

AC = "A320-232"


def _dep(step, step_type, flap, end_cas=None, end_alt=None):
    return ANP_DepartureProfile(
        aircraft_id=AC, profile_id="ICAO_A", stage_length="1", step_number=step, step_type=step_type,
        thrust_rating="MaxClimb", flap_id=flap, rate_of_climb=None,
        end_altitude=None if end_alt is None else Distance.from_feet(end_alt),
        end_calibrated_airspeed=None if end_cas is None else Speed.from_knots(end_cas),
        acceleration_percentage=None,
    )


def _app(step, step_type, flap, start_cas=None, start_alt=None, start_thrust=None):
    return ANP_ApproachProfile(
        aircraft_id=AC, profile_id="DEFAULT", step_number=step, step_type=step_type, flap_id=flap,
        start_altitude=None if start_alt is None else Distance.from_feet(start_alt),
        start_calibrated_airspeed=None if start_cas is None else Speed.from_knots(start_cas),
        descent_angle=None, touchdown_roll=None, rollout_distance=None, start_thrust=start_thrust,
    )


@pytest.fixture(scope="module")
def a320() -> ANP_Database:
    """A320-232 procedural steps and aerodynamic coefficients (Doc 29 Vol 2 Tables G-4, G-6, G-7 / ANP 2.3)."""
    aero = [
        ANP_AeroCoeff(AC, "D", "1+F", 0.007858, 0.3983, None, 0.0725),
        ANP_AeroCoeff(AC, "D", "1", None, None, None, 0.0615),
        ANP_AeroCoeff(AC, "D", "ZERO", None, None, None, 0.0539),
        ANP_AeroCoeff(AC, "A", "ZERO_A", None, None, None, 0.0543),
        ANP_AeroCoeff(AC, "A", "1_A", None, None, None, 0.0591),
        ANP_AeroCoeff(AC, "A", "FULL_D", None, None, 0.35, 0.1211),
    ]
    departure = [
        _dep(1, "Takeoff", "1+F"),
        _dep(2, "Climb", "1+F", end_alt=1500),
        _dep(3, "Accelerate", "1+F", end_cas=187.3),
        _dep(4, "Accelerate", "1", end_cas=201.6),
        _dep(5, "Accelerate", "ZERO", end_cas=226.9),
        _dep(6, "Climb", "ZERO", end_alt=5500),
    ]
    approach = [
        _app(1, "Descend-Idle", "", start_cas=250.0, start_alt=6000),
        _app(2, "Level-Idle", "", start_cas=198.7, start_alt=3000),
        _app(3, "Descend-Idle", "", start_cas=142.2, start_alt=2033),
        _app(4, "Descend", "FULL_D", start_cas=133.8, start_alt=1819),
        _app(5, "Land", "FULL_D"),
        _app(6, "Decelerate", "", start_cas=130.8, start_thrust=40.0),
    ]
    return ANP_Database(aero_coefficients=aero, departure_profiles=departure, approach_profiles=approach)


def test_getters_and_operating_weights(workbook):
    jetw, jetf = workbook.get_aircraft_by_id("JETW"), workbook.get_aircraft_by_id("JETF")
    assert workbook.get_jet_coefficient("JETF", "MaxTakeoff") is not None  # the workbook spells "MaxTakeOff"
    assert workbook.get_prop_coefficient("PROP", "MaxTakeoff") is not None and not workbook.get_jet_coefficients("PROP")
    assert workbook.get_aero_coefficient("JETF", "D", "5").R == pytest.approx(0.07)
    assert {a.flap_id for a in workbook.get_aero_coefficients("JETF", "A")} == {"15", "25", "30"}
    assert workbook.get_departure_profile("JETF") == [] and workbook.get_approach_profile("JETF") == []
    with pytest.raises(ValueError, match="Available flaps"):
        workbook.get_aero_coefficient("JETF", "D", "40")

    assert resolve_operating_weight(workbook, jetw, "D", stage_length=1).to_pounds() == pytest.approx(165347.0)  # ANP stage 1
    assert resolve_operating_weight(workbook, jetw, "D").to_pounds() == pytest.approx(165347.0)  # stage 1 by default
    assert resolve_operating_weight(workbook, jetf, "A").to_pounds() == pytest.approx(0.9 * jetf.max_landing_weight.to_pounds())
    assert resolve_operating_weight(workbook, jetf, "D", weight=Weight.from_pounds(123456.0)).to_pounds() == pytest.approx(123456.0)
    with pytest.raises(ValueError, match="Available stage lengths"):
        resolve_operating_weight(workbook, jetf, "D", stage_length=7)


def test_flap_schedule_from_procedural_steps(a320):
    departure = build_flap_schedule(a320, AC, "D", profile_id="ICAO_A")
    assert departure.source == "procedural steps"
    # Climb steps end at an altitude, Accelerate steps at a CAS: a step applies once both earlier thresholds are passed
    lookups = {(800, 200): "1+F", (2000, 180): "1+F", (2000, 195): "1", (2000, 210): "ZERO", (6000, 250): "ZERO"}
    assert {k: departure.stage_for(*k).flap_id for k in lookups} == lookups
    assert departure.stage_for(2000, 195).R == pytest.approx(0.0615)
    assert build_flap_schedule(a320, AC, "D", profile_id="NOPE").stages == departure.stages  # first profile when absent

    approach = build_flap_schedule(a320, AC, "A")  # on CAS only; idle steps carry no flap: clean until the first flapped step
    lookups = {(7000, 260): "ZERO_A", (1500, 140): "ZERO_A", (2500, 130): "FULL_D", (1500, 130): "FULL_D"}
    assert {k: approach.stage_for(*k).flap_id for k in lookups} == lookups

    assert takeoff_flap_id(a320, AC) == "1+F"


def test_flap_schedule_from_fixed_point_profile(workbook, a320):
    # the Vol 3 aircraft have no procedural steps: R is back-calculated from the fixed-point profile thrust,
    # and recovers the flaps the workbook profiles were computed with
    departure = build_flap_schedule(workbook, "JETF", "D")
    assert departure.source == "fixed-point profile" and departure.stages[0].flap_id == ""
    assert departure.stage_for(500, 166).R == pytest.approx(0.07, rel=0.05)  # flap 5
    assert departure.stage_for(5000, 250).R == pytest.approx(0.055, rel=0.05)  # ZERO
    approach = build_flap_schedule(workbook, "JETF", "A")
    assert approach.stage_for(2300, 165).R == pytest.approx(0.10, rel=0.05)  # flap 25
    assert approach.stage_for(1000, 137.4).R == pytest.approx(0.12, rel=0.07)  # flap 30
    with pytest.raises(ValueError, match="neither"):
        build_flap_schedule(ANP_Database(aero_coefficients=a320.aero_coefficients), AC, "A")
    with pytest.raises(ValueError):
        takeoff_flap_id(workbook, "NOPE")
