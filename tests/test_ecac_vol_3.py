
import math
import pathlib

import numpy as np
import pandas as pd
import pytest

from aircraft_noise.anp import ANP_Database
from aircraft_noise.geometry import Point2D, Point3D, Points3D, Segment3D
from aircraft_noise.segmentation.ground_track import GroundTrack, create_from_routes
from aircraft_noise.segmentation.merge import merge_profile_with_track
from aircraft_noise.segmentation.profile import (
    create_profile_from_fixpoints,
)
from aircraft_noise.units import (
    FT_TO_M,
)

WORKBOOK = pathlib.Path(__file__).parent / "data" / "Doc29-5th_Edition-Volume_3_Part_1-Workbook.xlsx"

ROUTE_SHEET = "A-11_Routes"
B2_SHEET = "B-2_Segment_Results"
B1_SHEET = "B-1_SEL_Results"
RECEIVERS_SHEET = "A-12_Receptors"
B3_GRID_SHEET = "B-3_Grid_Results"

@pytest.fixture
def anp(workbook) -> ANP_Database:
    return workbook


@pytest.fixture(scope="module")
def test_routes() -> list[dict]:
    df = pd.read_excel(WORKBOOK, sheet_name=ROUTE_SHEET, decimal=",")
    df.columns = [c.strip() for c in df.columns]
    # Convert to NM back to meters to match the apparent conversion error in the B-2 results (using 6076 instead of 6076.115...)
    df["X coordinate (m)"] = df["X coordinate (m)"] / 1852 * 6076 * FT_TO_M
    df["Y coordinate (m)"] = df["Y coordinate (m)"] / 1852 * 6076 * FT_TO_M
    return df.to_dict("records")


@pytest.fixture(scope="module")
def test_receivers() -> list[dict]:
    df = pd.read_excel(WORKBOOK, sheet_name=RECEIVERS_SHEET, decimal=",")
    df.columns = [c.strip() for c in df.columns]
    return df.to_dict("records")

@pytest.fixture(scope="module")
def test_grid() -> list[dict]:
    df = pd.read_excel(WORKBOOK, sheet_name=B3_GRID_SHEET, decimal=",")
    df.columns = [c.strip() for c in df.columns]
    return df.to_dict("records")


@pytest.fixture(scope="module")
def b2_results() -> list[dict]:
    df = pd.read_excel(WORKBOOK, sheet_name=B2_SHEET, decimal=",")
    df.columns = [c.strip() for c in df.columns]
    return df.to_dict("records")

@pytest.fixture(scope="module")
def b2_segments() -> list[dict]:
    df = pd.read_excel(WORKBOOK, sheet_name=B2_SHEET, decimal=",")
    df.columns = [c.strip() for c in df.columns]
    df = df[["case_ID", "segment_ID", "segment_start_x(ft)", "segment_start_y(ft)", "segment_start_z(ft)", "segment_end_x(ft)", "segment_end_y(ft)", "segment_end_z(ft)"]]
    df = df.drop_duplicates(subset=["case_ID", "segment_ID"])

    cases = []
    for case_id in df["case_ID"].unique():
        case_df = df[df["case_ID"] == case_id]
        segments = []
        for row in case_df.to_dict("records"):
            start = Point3D(
                x=float(row["segment_start_x(ft)"]) * FT_TO_M,
                y=float(row["segment_start_y(ft)"]) * FT_TO_M,
                z=float(row["segment_start_z(ft)"]) * FT_TO_M,
            )
            end = Point3D(
                x=float(row["segment_end_x(ft)"]) * FT_TO_M,
                y=float(row["segment_end_y(ft)"]) * FT_TO_M,
                z=float(row["segment_end_z(ft)"]) * FT_TO_M,
            )
            segments.append(Segment3D(start, end))
        cases.append({
            "case_id": case_id,
            "segments": segments
        })
    return cases

@pytest.fixture(scope="module")
def b1_results() -> list[dict]:
    df = pd.read_excel(WORKBOOK, sheet_name=B1_SHEET, decimal=",")
    df.columns = [c.strip() for c in df.columns]
    return df.to_dict("records")

@pytest.mark.parametrize("route_id", ["AC", "AS", "DC", "DS"])
def test_track_from_routes(test_routes: list[dict], route_id: str):
    routes = [r for r in test_routes if r["route_ID"].strip() == route_id]

    gt = create_from_routes([Point2D(r["X coordinate (m)"], r["Y coordinate (m)"]) for r in routes])

    print(f"Ground track for route {route_id}:")
    for p in gt.points:
        print(f"distance: {p.distance}, geom: ({p.geom.x}, {p.geom.y})")

    assert Point2D(0.0, 0.0) in [p.geom for p in gt.points]


@pytest.mark.parametrize("aircraft_id", ["JETF", "JETW", "PROP"])
@pytest.mark.parametrize("operation_type", ["A", "D"])
def test_profile_from_anp(aircraft_id: str, operation_type: str, anp: ANP_Database):

    aircraft = anp.get_aircraft_by_id(aircraft_id)

    profile = create_profile_from_fixpoints(aircraft, anp, operation_type=operation_type, profile_id="FPP", stage_length="1")

    print(f"Profile for aircraft {aircraft_id} ({operation_type.upper()}):")
    for p in profile.points:
        print(f"distance: {p.distance}, altitude: {p.altitude}, speed: {p.speed}, power: {p.power}")

    assert True # TODO : add assertions


@pytest.mark.parametrize("aircraft_id", ["JETF", "JETW", "PROP"])
@pytest.mark.parametrize("route_id", ["AC", "AS", "DC", "DS"])
# @pytest.mark.parametrize("aircraft_id", ["PROP"])
# @pytest.mark.parametrize("route_id", ["AC"])
def test_merge(aircraft_id: str, route_id :str, anp: ANP_Database, test_routes: list[dict], test_receivers: list[dict], b2_segments: list[dict]):

    case_id = f"{aircraft_id}{route_id}"
    ref_case = next(b2 for b2 in b2_segments if b2["case_id"] == case_id)
    ref_segments: list[Segment3D] = ref_case["segments"]

    operation_type = "A" if route_id.startswith("A") else "D"

    routes = [r for r in test_routes if r["route_ID"].strip() == route_id]

    gt = create_from_routes([Point2D(r["X coordinate (m)"], r["Y coordinate (m)"]) for r in routes])

    if operation_type == "A":
        # For arrivals, post-threshold track points (distance > 0) are absent from the reference
        # segments. The Doc 29 model only covers the airborne path up to touchdown; the ground-roll
        # waypoint at (0, 1300) is intentionally excluded.
        pre_threshold_points = [p for p in gt.points if p.distance <= 0]
        gt = GroundTrack(points=pre_threshold_points)

    aircraft = anp.get_aircraft_by_id(aircraft_id)

    profile = create_profile_from_fixpoints(aircraft, anp, operation_type=operation_type, profile_id="FPP", stage_length="1")

    segments = merge_profile_with_track(profile, gt)

    assert len(segments) == len(ref_segments)

    for i, (seg, ref_seg) in enumerate(zip(segments, ref_segments)):
        relative_tolerance = 0.003
        assert (all([
            math.isclose(seg.geom.start.x, ref_seg.start.x, rel_tol=relative_tolerance),
            math.isclose(seg.geom.start.y, ref_seg.start.y, rel_tol=relative_tolerance),
            math.isclose(seg.geom.start.z, ref_seg.start.z, rel_tol=relative_tolerance),
            math.isclose(seg.geom.end.x, ref_seg.end.x, rel_tol=relative_tolerance),
            math.isclose(seg.geom.end.y, ref_seg.end.y, rel_tol=relative_tolerance),
            math.isclose(seg.geom.end.z, ref_seg.end.z, rel_tol=relative_tolerance)
        ])), (
            f"Segment geometry mismatch for case {case_id}:\nComputed: {seg.geom}\nReference: {ref_seg}"
        )


@pytest.mark.parametrize("aircraft_id", ["JETF", "JETW", "PROP"])
@pytest.mark.parametrize("route_id", ["AC", "AS", "DC", "DS"])
# @pytest.mark.parametrize("aircraft_id", ["JETF"])
# @pytest.mark.parametrize("route_id", ["AC"])
def test_b2_results(aircraft_id: str, route_id :str, anp: ANP_Database, test_routes: list[dict], test_receivers: list[dict], b2_results: list[dict]):

    case_id = f"{aircraft_id}{route_id}"
    b2_results = [b2 for b2 in b2_results.copy() if b2["case_ID"] == case_id]

    operation_type = "A" if route_id.startswith("A") else "D"

    routes = [r for r in test_routes if r["route_ID"].strip() == route_id]

    gt = create_from_routes([Point2D(r["X coordinate (m)"], r["Y coordinate (m)"]) for r in routes])

    if operation_type == "A":
        # For arrivals, post-threshold track points (distance > 0) are absent from the reference
        # segments. The Doc 29 model only covers the airborne path up to touchdown; the ground-roll
        # waypoint at (0, 1300) is intentionally excluded.
        pre_threshold_points = [p for p in gt.points if p.distance <= 0]
        gt = GroundTrack(points=pre_threshold_points)

    aircraft = anp.get_aircraft_by_id(aircraft_id)

    profile = create_profile_from_fixpoints(aircraft, anp, operation_type=operation_type, profile_id="FPP", stage_length="1")

    segments = merge_profile_with_track(profile, gt)

    for receiver in test_receivers:
        b2_results_receiver = [b2 for b2 in b2_results if b2["receptor_ID"] == receiver["receptor_ID"]]
        if len(b2_results_receiver) == 0:
            continue

        receiver_point = Point3D(
            x=receiver["X coordinate (m)"],
            y=receiver["Y coordinate (m)"],
            z=receiver["Height (m)"],
        )

        assert len(b2_results_receiver) == len(segments)

        for ref_result, segment in zip(b2_results_receiver, segments):

            result = segment.get_noise_results(
                receiver_point,
                aircraft,
                anp,
                meteo=None,
            )
            def _ft(key, ref_result=ref_result):
                return float(ref_result[key]) * FT_TO_M

            rows = [
                ("segment_start_x(m)",            result.segment_start_x,                _ft("segment_start_x(ft)")),
                ("segment_start_y(m)",            result.segment_start_y,                _ft("segment_start_y(ft)")),
                ("segment_start_z(m)",            result.segment_start_z,                _ft("segment_start_z(ft)")),
                ("segment_end_x(m)",              result.segment_end_x,                  _ft("segment_end_x(ft)")),
                ("segment_end_y(m)",              result.segment_end_y,                  _ft("segment_end_y(ft)")),
                ("segment_end_z(m)",              result.segment_end_z,                  _ft("segment_end_z(ft)")),
                ("segment_length(m)",             result.segment_length,                 _ft("segment_length(ft)")),
                ("slant_distance(m)",             result.slant_distance,                 _ft("slant_distance(ft)")),
                ("distance_d1(m)",                result.distance_d1,                    _ft("distance_d1(ft)")),
                ("distance_d2(m)",                result.distance_d2,                    _ft("distance_d2(ft)")),
                ("distance_q(m)",                 result.distance_q,                     _ft("distance_q(ft)")),
                ("lateral_displacement(m)",       result.lateral_displacement,           _ft("lateral_displacement(ft)")),
                ("npd_distance(m)",               result.npd_interpolation_distance,     _ft("NPD_interpolation_distance(ft)")),
                ("npd_thrust(lb/e)",              result.npd_interpolation_thrust,       float(ref_result["NPD_interpolation_thrust(lb/e)"])),
                ("angle_beta(°)",                 result.angle_beta,                     float(ref_result["angle_beta(°)"])),
                ("angle_gamma(°)",                result.angle_gamma,                    float(ref_result["angle_gamma(°)"])),
                ("angle_phi(°)",                  result.angle_phi,                      float(ref_result["angle_phi(°)"])),
                ("bank_angle(°)",                 result.bank_angle,                     float(ref_result["bank_angle(°)"])),
                ("engine_install_corr(dB)",       result.engine_install_correction,      float(ref_result["engine_Install_correction(dB)"])),
                ("lateral_attenuation(dB)",       result.lateral_attenuation,            float(ref_result["lateral_attenuation(dB)"])),
                ("baseline_SEL(dB)",              result.baseline_SEL,                   float(ref_result["baseline_SEL(dB)"])),
                ("speed_correction(dB)",          result.speed_correction,               float(ref_result["speed_corr(dB)"])),
                ("Lmax_noise_fraction",           result.Lmax_noise_fraction,            float(ref_result["Lmax_noise_fraction"])),
                ("noise_fraction",                result.noise_fraction,                 float(ref_result["noise_fraction"])),
                ("SOR_correction(dB)",            result.start_of_roll_correction,       float(ref_result["start_of_roll_correction(dB)"])),
                ("acoustic_impedance(dB)",        result.acoustic_impedance_adjustment,  float(ref_result["acoustic_impedance_adjustment(dB)"])),
                ("segment_SEL(dB)",               result.segment_SEL,                    float(ref_result["segment_SEL(dB)"])),
            ]
            assert math.isclose(
                result.segment_SEL, ref_result["segment_SEL(dB)"], abs_tol=0.06
            ), (
                f"Segment SEL mismatch for case {case_id}, segment id {ref_result['segment_ID']}, receiver {receiver['receptor_ID']} {receiver_point} ; ref_result {ref_result['segment_SEL(dB)']}, segment {result.segment_SEL}\n"
                "Computed vs reference values:\n" + "\n".join(f"{field}: {computed} vs {reference}, diff: {computed - reference:.4f}" for field, computed, reference in rows)
            )
            assert math.isclose(result.Lmax_noise_fraction, ref_result["Lmax_noise_fraction"], abs_tol=0.06), (
                f"Lmax_noise_fraction mismatch for case {case_id}, segment id {ref_result['segment_ID']}, receiver {receiver['receptor_ID']}: "
                f"{result.Lmax_noise_fraction} vs {ref_result['Lmax_noise_fraction']}"
            )


@pytest.mark.parametrize("aircraft_id", ["JETF", "JETW", "PROP"])
@pytest.mark.parametrize("route_id", ["AC", "AS", "DC", "DS"])
def test_b1_results(aircraft_id: str, route_id: str, anp: ANP_Database, test_routes: list[dict], test_receivers: list[dict], b1_results: list[dict]):
    """Table B-1: the SEL of each case at the receptors, the energy sum of its segment SELs."""
    case_id = f"{aircraft_id}{route_id}"
    operation_type = "A" if route_id.startswith("A") else "D"

    routes = [r for r in test_routes if r["route_ID"].strip() == route_id]
    gt = create_from_routes([Point2D(r["X coordinate (m)"], r["Y coordinate (m)"]) for r in routes])
    if operation_type == "A":
        gt = GroundTrack(points=[p for p in gt.points if p.distance <= 0])  # as in test_b3_results

    aircraft = anp.get_aircraft_by_id(aircraft_id)
    profile = create_profile_from_fixpoints(aircraft, anp, operation_type=operation_type, profile_id="FPP", stage_length="1")
    segments = merge_profile_with_track(profile, gt)

    receivers = {r["receptor_ID"]: r for r in test_receivers}
    references = [b1 for b1 in b1_results if b1["case_ID"] == case_id]
    assert references
    points = [receivers[b1["receptor_ID"]] for b1 in references]
    x = np.array([r["X coordinate (m)"] for r in points], dtype=float)
    y = np.array([r["Y coordinate (m)"] for r in points], dtype=float)
    z = np.array([r["Height (m)"] for r in points], dtype=float)
    energy = np.zeros(len(points))
    for segment in segments:
        energy += 10 ** (segment.noise_results(Points3D(x, y, z), aircraft, anp, meteo=None).segment_SEL / 10)

    for reference, sel in zip(references, 10 * np.log10(energy), strict=True):
        assert math.isclose(sel, reference["SEL(dB)"], abs_tol=0.03), (
            f"SEL mismatch for case {case_id}, receptor {reference['receptor_ID']}: "
            f"computed {sel}, reference {reference['SEL(dB)']}, diff {sel - reference['SEL(dB)']:.4f}"
        )


@pytest.mark.parametrize("aircraft_id", ["JETF", "JETW", "PROP"])
@pytest.mark.parametrize("route_id", ["AC", "AS", "DC", "DS"])
# @pytest.mark.parametrize("aircraft_id", ["JETF"])
# @pytest.mark.parametrize("route_id", ["AC"])
def test_b3_results(aircraft_id: str, route_id :str, anp: ANP_Database, test_routes: list[dict], test_grid: list[dict]):

    case_id = f"{aircraft_id}{route_id}"
    test_grid = [grid_point for grid_point in test_grid if grid_point["case_ID"] == case_id]

    operation_type = "A" if route_id.startswith("A") else "D"

    routes = [r for r in test_routes if r["route_ID"].strip() == route_id]

    gt = create_from_routes([Point2D(r["X coordinate (m)"], r["Y coordinate (m)"]) for r in routes])

    if operation_type == "A":
        # For arrivals, post-threshold track points (distance > 0) are absent from the reference
        # segments. The Doc 29 model only covers the airborne path up to touchdown; the ground-roll
        # waypoint at (0, 1300) is intentionally excluded.
        pre_threshold_points = [p for p in gt.points if p.distance <= 0]
        gt = GroundTrack(points=pre_threshold_points)

    aircraft = anp.get_aircraft_by_id(aircraft_id)

    profile = create_profile_from_fixpoints(aircraft, anp, operation_type=operation_type, profile_id="FPP", stage_length="1")

    segments = merge_profile_with_track(profile, gt)

    x = np.array([receiver["grid_x(m)"] for receiver in test_grid])
    y = np.array([receiver["grid_y(m)"] for receiver in test_grid])
    energy = np.zeros(len(test_grid))
    for segment in segments:
        result = segment.noise_results(Points3D(x, y, np.zeros_like(x)), aircraft, anp, meteo=None)
        energy += 10 ** (result.segment_SEL / 10)

    for receiver, sel in zip(test_grid, 10 * np.log10(energy), strict=True):
        assert math.isclose(
            sel, receiver["SEL(dB)"], abs_tol=0.03
        ), (
            f"Grid SEL mismatch for case {case_id}, receiver ({receiver['grid_x(m)']}, {receiver['grid_y(m)']}) ; ref_result {receiver['SEL(dB)']}, computed {sel}, diff: {sel - receiver['SEL(dB)']}\n"
        )