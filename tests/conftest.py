"""Shared fixtures: the Doc 29 Vol 3 test workbook and the cached ANP 2.3 database, loaded once per session."""

import gzip
import json
import pathlib

import pytest

from aircraft_noise.airport import Airport, Runway
from aircraft_noise.anp import ANP_Database
from aircraft_noise.anp.loaders.anp23_loader import (
    SUBSTITUTIONS_FILE_NAME,
    _default_cache_dir,
)
from aircraft_noise.flight import RawPoint, from_geographic
from aircraft_noise.units import Distance

WORKBOOK = pathlib.Path(__file__).parent / "data" / "Doc29-5th_Edition-Volume_3_Part_1-Workbook.xlsx"


@pytest.fixture(scope="session")
def workbook_path() -> pathlib.Path:
    return WORKBOOK


@pytest.fixture(scope="session")
def workbook() -> ANP_Database:
    pytest.importorskip("openpyxl")
    return ANP_Database.from_test_workbook(str(WORKBOOK))


@pytest.fixture(scope="session")
def anp23() -> ANP_Database:
    cache = _default_cache_dir()
    if not (cache / ".anp_ready").exists() or not (cache / SUBSTITUTIONS_FILE_NAME).exists():
        pytest.skip("ANP 2.3 database not cached locally (no network access in tests)")
    return ANP_Database.from_anp23()


BELEVINGSVLUCHT = pathlib.Path(__file__).parent / "data" / "belevingsvlucht.json.gz"


_EHAM_RUNWAY_ENDS = [  # (name, latitude, longitude) of the two ends of each runway
    (("04", 52.3004, 4.78348), ("22", 52.3140, 4.80302)),
    (("06", 52.2879, 4.73402), ("24", 52.3046, 4.77752)),
    (("09", 52.3166, 4.74635), ("27", 52.3184, 4.79689)),
    (("18C", 52.3314, 4.74003), ("36C", 52.3018, 4.73750)),
    (("18L", 52.3213, 4.77996), ("36R", 52.2908, 4.77735)),
    (("18R", 52.3627, 4.71193), ("36L", 52.3286, 4.70884)),
]
EHAM = Airport(  # ISA, no wind
    "EHAM", 52.308601, 4.76389, elevation=Distance.from_feet(-11.0),
    runways=tuple(Runway(a[0], a[1], a[2], b[1], b[2]) for ends in _EHAM_RUNWAY_ENDS for a, b in (ends, ends[::-1])),
)


@pytest.fixture(scope="session")
def eham() -> Airport:
    """Schiphol, the airport whose frame the belevingsvlucht points are in."""
    return EHAM


@pytest.fixture(scope="session")
def belevingsvlucht() -> list[RawPoint]:
    """The belevingsvlucht sample (stored with `traffic` columns, epoch milliseconds) as raw points in the EHAM frame."""
    with gzip.open(BELEVINGSVLUCHT, "rt", encoding="utf-8") as fh:
        rows = json.load(fh)
    return [
        from_geographic(
            EHAM, r["timestamp"] / 1000.0, r["latitude"], r["longitude"], r["altitude"],
            groundspeed_kt=r["groundspeed"], track_deg=r["track"], vertical_rate_ftmin=r["vertical_rate"],
        )
        for r in rows
    ]
