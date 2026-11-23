import io
import urllib.request
import warnings
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
from platformdirs import user_cache_dir

from aircraft_noise.anp.classes import (
    ANP_AeroCoeff,
    ANP_Aircraft,
    ANP_ApproachProfile,
    ANP_DefaultWeight,
    ANP_DepartureProfile,
    ANP_FixPointProfile,
    ANP_JetCoeff,
    ANP_NPDCurve,
    ANP_PropCoeff,
    ANP_SpectralClass,
    ANP_Substitution,
)
from aircraft_noise.units import Distance, Speed, Weight

_ANP_DOWNLOAD_URL = "https://www.easa.europa.eu/en/downloads/138164/en"
_SUBSTITUTIONS_DOWNLOAD_URL = "https://www.easa.europa.eu/en/downloads/138165/en"
_CACHE_DIR_NAME = "aircraft_noise"
_ANP_SUBDIR = "anp"
_MARKER_FILE = ".anp_ready"

AIRCRAFT_FILE_NAME = "ANP2.3_Aircraft.csv"
JET_ENGINE_COEFFICIENTS_FILE_NAME = "ANP2.3_Jet_engine_coefficients.csv"
PROPELLER_ENGINE_COEFFICIENTS_FILE_NAME = "ANP2.3_Propeller_engine_coefficients.csv"
AERODYNAMIC_COEFFICIENTS_FILE_NAME = "ANP2.3_Aerodynamic_coefficients.csv"
DEFAULT_WEIGHTS_FILE_NAME = "ANP2.3_Default_weights.csv"
NPD_DATA_FILE_NAME = "ANP2.3_NPD_data.csv"

APPROACH_PROFILE_FILE_NAME = "ANP2.3_Default_approach_procedural_steps.csv"
DEPARTURE_PROFILE_FILE_NAME = "ANP2.3_Default_departure_procedural_steps.csv"
FIX_POINT_PROFILE_FILE_NAME = "ANP2.3_Default_fixed_point_profiles.csv"

NPD_CURVE_FILE_NAME = "ANP2.3_NPD_curves.csv"
SPECTRAL_CLASSES_FILE_NAME = "ANP2.3_Spectral_classes.csv"

SUBSTITUTIONS_FILE_NAME = "ANP_aircraft_substitutions.xlsx"
"""EASA aircraft substitution tables (jets and heavy props, 22/02/2018), a separate download"""


class AircraftNoiseMissingDataError(Exception):
    """Raised when required ANP data files are missing and cannot be downloaded."""


def _clean_str(value) -> str:
    """Strip surrounding whitespace from a CSV string cell; empty/NaN cells become ""."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    return str(value).strip()


def _opt(value, ctor=float):
    """
    ``ctor(value)``, or ``None`` for an empty CSV cell: many procedural-step cells are empty
    (e.g. no end CAS on a Climb step), and a NaN quantity would pass unnoticed.
    """
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    return ctor(value)


def _read_anp_csv(path: Path) -> pd.DataFrame:
    """
    Read an ANP 2.3 CSV, tolerating the space-padded headers and cells an editor may have
    written to align the columns: padding is stripped, blank cells become NaN and the
    numeric conversion is run again, so that the types are those of the EASA file.
    """
    df = pd.read_csv(path, sep=";")
    df.columns = [str(c).strip() for c in df.columns]
    for column in df.columns:
        if df[column].dtype != object:
            continue
        cleaned = df[column].str.strip().replace("", np.nan)
        try:
            cleaned = pd.to_numeric(cleaned)
        except (ValueError, TypeError):
            pass
        df[column] = cleaned
    return df



def _default_cache_dir() -> Path:
    return Path(user_cache_dir(_CACHE_DIR_NAME)) / _ANP_SUBDIR


def _download(url: str, what: str, cache: Path) -> bytes:
    from aircraft_noise import (
        __version__,  # local import: the package __init__ imports this module
    )

    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": f"aircraft-noise/{__version__} (ANP database download)"},
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
            return resp.read()
    except Exception as e:
        raise AircraftNoiseMissingDataError(
            f"Failed to download the {what} from {url!r}.\n"
            f"Check your internet connection or copy the {what} manually to:\n"
            f"  {cache}"
        ) from e


def ensure_anp_database(cache_dir: str | None = None) -> Path:
    """Download and cache the EASA ANP v2.3 database if not already present."""
    cache = _default_cache_dir() if cache_dir is None else Path(cache_dir)
    if (cache / _MARKER_FILE).exists():
        return cache

    cache.mkdir(parents=True, exist_ok=True)
    data = _download(_ANP_DOWNLOAD_URL, "ANP CSV files", cache)

    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            for member in zf.namelist():
                if member.endswith("/"):
                    continue
                # Keep the bare file name: no path from the archive can leave the cache.
                (cache / Path(member).name).write_bytes(zf.read(member))
    except zipfile.BadZipFile as exc:
        raise AircraftNoiseMissingDataError(
            f"Downloaded content from {_ANP_DOWNLOAD_URL!r} is not a valid zip archive."
        ) from exc

    (cache / _MARKER_FILE).touch()
    return cache


def ensure_substitutions(cache_dir: str | None = None) -> Path:
    """Download and cache the EASA aircraft substitution workbook if not already present; its path."""
    cache = _default_cache_dir() if cache_dir is None else Path(cache_dir)
    path = cache / SUBSTITUTIONS_FILE_NAME
    if not path.exists():
        cache.mkdir(parents=True, exist_ok=True)
        data = _download(_SUBSTITUTIONS_DOWNLOAD_URL, f"substitution workbook {SUBSTITUTIONS_FILE_NAME}", cache)
        if not zipfile.is_zipfile(io.BytesIO(data)):  # an xlsx is a zip archive
            raise AircraftNoiseMissingDataError(
                f"Downloaded content from {_SUBSTITUTIONS_DOWNLOAD_URL!r} is not an xlsx workbook."
            )
        path.write_bytes(data)
    return path


def read_substitutions(xlsx_path: str | Path) -> dict[str, list[ANP_Substitution]]:
    """``icao_type -> variants`` from the "by ICAO code" sheet of the EASA substitution workbook."""
    with warnings.catch_warnings():  # the EASA workbook carries an Excel extension openpyxl drops
        warnings.filterwarnings("ignore", "Unknown extension is not supported", UserWarning)
        df = pd.read_excel(
            xlsx_path, sheet_name="by ICAO code", keep_default_na=False,
            usecols=["ICAO_CODE", "AIRCRAFT_VARIANT", "ANP_PROXY", "DELTA_DEP_dB", "DELTA_APP_dB"],
        )
    entries: dict[str, list[ANP_Substitution]] = {}
    for row in df.itertuples(index=False):
        icao, proxy = str(row.ICAO_CODE).strip().upper(), str(row.ANP_PROXY).strip()
        if icao and proxy:
            entries.setdefault(icao, []).append(ANP_Substitution(
                str(row.AIRCRAFT_VARIANT).strip(), proxy, float(row.DELTA_DEP_dB or 0.0), float(row.DELTA_APP_dB or 0.0),
            ))
    return entries


def get_substitutions(cache_dir: str | None = None) -> dict[str, list[ANP_Substitution]]:
    return read_substitutions(ensure_substitutions(cache_dir))


def get_anp_file(cache_dir: str | None, filename: str) -> Path:
    """Path of an ANP data file in the cache, downloaded first when needed."""
    cache = ensure_anp_database(cache_dir)
    path = cache / filename
    if not path.exists():
        available = ", ".join(
            p.name for p in cache.iterdir() if p.is_file() and p.suffix == ".csv"
        )
        raise AircraftNoiseMissingDataError(
            f"ANP file '{filename}' not found in the cache at {cache}.\n"
            f"Available CSV files: {available}"
        )
    return path


def get_aircrafts(cache_dir: str | None = None) -> list[ANP_Aircraft]:
    path = get_anp_file(cache_dir, AIRCRAFT_FILE_NAME)
    df = _read_anp_csv(path)
    aircrafts = []
    for row in df.to_dict("records"):
        aircrafts.append(ANP_Aircraft(
            aircraft_id=_clean_str(row["ACFT_ID"]),
            description=row["Description"],
            engine_type=_clean_str(row["Engine Type"]),
            num_engines=int(row["Number Of Engines"]),
            weight_class=row["Weight Class"],
            owner_category=row["Owner Category"],
            max_takeoff_weight=Weight.from_pounds(row["Max Gross Takeoff Weight (lb)"]),
            max_landing_weight=Weight.from_pounds(row["Max Gross Landing Weight (lb)"]),
            max_landing_distance=Distance.from_feet(row["Max Landing Distance (ft)"]),
            max_static_thrust=float(row["Max Sea Level Static Thrust (lb)"]),
            npd_id=_clean_str(row["NPD_ID"]),
            power_param=_clean_str(row["Power Parameter"]),
            approach_spectral=row["Approach Spectral Class ID"],
            departure_spectral=row["Departure Spectral Class ID"],
            lateral_directivity=row["Lateral Directivity Identifier"],
        ))
    return aircrafts


def get_jet_coeffs(cache_dir: str | None = None) -> list[ANP_JetCoeff]:
    path = get_anp_file(cache_dir, JET_ENGINE_COEFFICIENTS_FILE_NAME)
    df = _read_anp_csv(path)
    jet_coeffs = []
    for row in df.to_dict("records"):
        jet_coeffs.append(ANP_JetCoeff(
            aircraft_id=_clean_str(row["ACFT_ID"]),
            thrust_rating=_clean_str(row["Thrust Rating"]),
            E=row["E"],
            F=row["F"],
            Ga=row["Ga"],
            Gb=row["Gb"],
            H=row["H"],
            K1=_opt(row["K1"]),
            K2=_opt(row["K2"]),
            K3=_opt(row["K3"]),
            K4=_opt(row["K4"]),
        ))
    return jet_coeffs


def get_prop_coeffs(cache_dir: str | None = None) -> list[ANP_PropCoeff]:
    path = get_anp_file(cache_dir, PROPELLER_ENGINE_COEFFICIENTS_FILE_NAME)
    df = _read_anp_csv(path)
    prop_coeffs = []
    for row in df.to_dict("records"):
        prop_coeffs.append(ANP_PropCoeff(
            aircraft_id=_clean_str(row["ACFT_ID"]),
            thrust_rating=_clean_str(row["Thrust Rating"]),
            prop_efficiency=row["Propeller Efficiency"],
            installed_power=row["Installed Net Propulsive Power (hp)"],
        ))
    return prop_coeffs


def get_aero_coeffs(cache_dir: str | None = None) -> list[ANP_AeroCoeff]:
    path = get_anp_file(cache_dir, AERODYNAMIC_COEFFICIENTS_FILE_NAME)
    df = _read_anp_csv(path)
    aero_coeffs = []
    for row in df.to_dict("records"):
        aero_coeffs.append(ANP_AeroCoeff(
            aircraft_id=_clean_str(row["ACFT_ID"]),
            op_type=_clean_str(row["Op Type"]),
            flap_id=_clean_str(row["Flap_ID"]),
            B=_opt(row["B"]),
            C=_opt(row["C"]),
            D=_opt(row["D"]),
            R=float(row["R"]),
        ))
    return aero_coeffs


def get_default_weights(cache_dir: str | None = None) -> list[ANP_DefaultWeight]:
    path = get_anp_file(cache_dir, DEFAULT_WEIGHTS_FILE_NAME)
    df = _read_anp_csv(path)
    default_weights = []
    for row in df.to_dict("records"):
        default_weights.append(ANP_DefaultWeight(
            aircraft_id=_clean_str(row["ACFT_ID"]),
            op_type="D", # default weights are for departure
            stage_length=_clean_str(row["Stage Length"]),
            weight=Weight.from_pounds(row["Weight (lb)"]),
        ))
    return default_weights

def get_npd_curves(cache_dir: str | None = None) -> list[ANP_NPDCurve]:
    path = get_anp_file(cache_dir, NPD_DATA_FILE_NAME)
    df = _read_anp_csv(path)
    npd_curves = []
    for row in df.to_dict("records"):
        levels = {}
        for col, value in row.items():
            if col.startswith("L_"):
                distance = int(col[2:-2]) # Extract distance from column name, e.g., "L_1000ft" -> 1000
                levels[distance] = value
        npd_curves.append(ANP_NPDCurve(
            npd_id=row["NPD_ID"],
            noise_type=row["Noise Metric"],
            op_type=row["Op Mode"],
            power_setting=row["Power Setting"],
            distance_levels=levels
        ))
    return npd_curves

def get_spectral_classes(cache_dir: str | None = None) -> list[ANP_SpectralClass]:
    path = get_anp_file(cache_dir, SPECTRAL_CLASSES_FILE_NAME)
    df = _read_anp_csv(path)
    spectral_classes = []
    for row in df.to_dict("records"):
        levels = {}
        for col, value in row.items():
            if col.startswith("L_"):
                frequency = str(col[2:-2]) # Extract frequency from column name, e.g., "L_50Hz" -> 50
                levels[frequency] = value
        spectral_classes.append(ANP_SpectralClass(
            spectrum_id=row["Spectral Class ID"],
            op_type="A" if "Approach" in row["Op Type"] else "D",
            description=row["Description"],
            levels=levels
        ))
    return spectral_classes

def get_approach_profiles(cache_dir: str | None = None) -> list[ANP_ApproachProfile]:
    path = get_anp_file(cache_dir, APPROACH_PROFILE_FILE_NAME)
    df = _read_anp_csv(path)
    approach_profiles = []
    for row in df.to_dict("records"):
        approach_profiles.append(ANP_ApproachProfile(
            aircraft_id=_clean_str(row["ACFT_ID"]),
            profile_id=_clean_str(row["Profile_ID"]),
            step_number=int(row["Step Number"]),
            step_type=_clean_str(row["Step Type"]),
            flap_id=_clean_str(row["Flap_ID"]),
            start_altitude=_opt(row["Start Altitude(ft)"], Distance.from_feet),
            start_calibrated_airspeed=_opt(row["Start CAS (kt)"], Speed.from_knots),
            descent_angle=_opt(row["Descent Angle (deg)"]),
            touchdown_roll=_opt(row["Touchdown Roll (ft)"], Distance.from_feet),
            rollout_distance=_opt(row["Distance (ft)"], Distance.from_feet),
            start_thrust=_opt(row["Start Thrust"]),
        ))
    return approach_profiles

def get_departure_profiles(cache_dir: str | None = None) -> list[ANP_DepartureProfile]:
    path = get_anp_file(cache_dir, DEPARTURE_PROFILE_FILE_NAME)
    df = _read_anp_csv(path)
    departure_profiles = []
    for row in df.to_dict("records"):
        departure_profiles.append(ANP_DepartureProfile(
            aircraft_id=_clean_str(row["ACFT_ID"]),
            profile_id=_clean_str(row["Profile_ID"]),
            stage_length=_clean_str(row["Stage Length"]),
            step_number=int(row["Step Number"]),
            step_type=_clean_str(row["Step Type"]),
            thrust_rating=_clean_str(row["Thrust Rating"]),
            flap_id=_clean_str(row["Flap_ID"]),
            rate_of_climb=_opt(row["Rate Of Climb (ft/min)"], Speed.from_feet_per_minute),
            end_altitude=_opt(row["End Point Altitude (ft)"], Distance.from_feet),
            end_calibrated_airspeed=_opt(row["End Point CAS (kt)"], Speed.from_knots),
            acceleration_percentage=_opt(row["Accel Percentage (%)"]),
        ))
    return departure_profiles

def get_fix_point_profiles(cache_dir: str | None = None) -> list[ANP_FixPointProfile]:
    path = get_anp_file(cache_dir, FIX_POINT_PROFILE_FILE_NAME)
    df = _read_anp_csv(path)
    fix_point_profiles = []
    for row in df.to_dict("records"):
        fix_point_profiles.append(ANP_FixPointProfile(
            aircraft_id=_clean_str(row["ACFT_ID"]),
            op_type=_clean_str(row["Op Type"]),
            profile_id=_clean_str(row["Profile_ID"]),
            stage_length=_clean_str(row["Stage Length"]),
            point_number=int(row["Point Number"]),
            distance=Distance.from_feet(row["Distance (ft)"]),
            altitude=Distance.from_feet(row["Altitude AFE (ft)"]),
            true_airspeed=Speed.from_knots(row["TAS (kt)"]),
            power_setting=row["Power Setting"],
        ))
    return fix_point_profiles

def load_anp(cache_dir: str | None = None) -> dict:
    return {
        "aircrafts": get_aircrafts(cache_dir),
        "jet_coefficients": get_jet_coeffs(cache_dir),
        "prop_coefficients": get_prop_coeffs(cache_dir),
        "aero_coefficients": get_aero_coeffs(cache_dir),
        "default_weights": get_default_weights(cache_dir),
        "npd_curves": get_npd_curves(cache_dir),
        "spectral_classes": get_spectral_classes(cache_dir),
        "approach_profiles": get_approach_profiles(cache_dir),
        "departure_profiles": get_departure_profiles(cache_dir),
        "fix_point_profiles": get_fix_point_profiles(cache_dir),
        "substitutions": get_substitutions(cache_dir),
    }
