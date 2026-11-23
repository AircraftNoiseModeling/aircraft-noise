"""EASA substitution corrections of the ANP proxy are added to the segment levels of a flight resolved from an ICAO type."""

import numpy as np
import pytest

from aircraft_noise.flight import Flight
from aircraft_noise.geometry import Point3D, Points3D


def test_easa_delta_added_to_levels(anp23, eham, belevingsvlucht):
    by_type = Flight.from_points(belevingsvlucht, anp23, eham, icao_type="B738")  # EASA: 737800, +0.6 dep / +0.4 app
    by_id = Flight.from_points(belevingsvlucht, anp23, eham, aircraft_id="737800")
    assert by_type.delta_db == {"D": 0.6, "A": 0.4} and by_id.delta_db == {"D": 0.0, "A": 0.0}

    meteo = eham.meteo_conditions()
    receiver = Point3D(0.0, 0.0, 0.0)
    for a, b in zip(by_type.segments, by_id.segments):
        expected = by_type.delta_db.get(a.operation_type, 0.0)
        assert a.level_adjustment_db == expected
        ra = a.get_noise_results(receiver, by_type.aircraft, anp23, meteo)
        rb = b.get_noise_results(receiver, by_id.aircraft, anp23, meteo)
        assert ra.segment_SEL - rb.segment_SEL == pytest.approx(expected)
        assert ra.segment_Lmax - rb.segment_Lmax == pytest.approx(expected)
        nearby = Points3D(np.array([500.0]), np.array([200.0]), np.array([0.0]))
        diff = a.get_end_point_levels(nearby, by_type.aircraft, anp23, meteo) - b.get_end_point_levels(nearby, by_id.aircraft, anp23, meteo)
        assert diff[0] == pytest.approx(expected)
