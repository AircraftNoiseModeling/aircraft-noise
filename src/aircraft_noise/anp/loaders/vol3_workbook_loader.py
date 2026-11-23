import pandas as pd

from aircraft_noise.anp.classes import (
    ANP_AeroCoeff,
    ANP_Aircraft,
    ANP_DefaultWeight,
    ANP_FixPointProfile,
    ANP_JetCoeff,
    ANP_NPDCurve,
    ANP_PropCoeff,
    ANP_SpectralClass,
)
from aircraft_noise.units import Distance, Speed, Weight

AIRCRAFT_SHEET = "A-1_Aircraft"
JET_ENGINE_COEFFICIENTS_SHEET = "A-2_Jet_Coefficients"
PROPELLER_ENGINE_COEFFICIENTS_SHEET = "A-3_Propeller_Coefficients"
AERODYNAMIC_COEFFICIENTS_SHEET = "A-4_Aerodynamic_Coefficients"
DEFAULT_WEIGHTS_SHEET = "A-5_Default_Weights"
FIX_POINT_PROFILE_SHEET = "A-6_Fixed_Point_Profiles"
NPD_DATA_SHEET = "A-7_NPD_Curves"
SPECTRAL_CLASSES_SHEET = "A-8_Spectral_Class"

def get_aircrafts(workbook_path: str) -> list[ANP_Aircraft]:
    df = pd.read_excel(workbook_path, sheet_name=AIRCRAFT_SHEET)
    aircrafts = []
    for idx, row in df.iterrows():
        aircrafts.append(ANP_Aircraft(
            aircraft_id=row["Aircraft Identifier"],
            description=row["Description"],
            engine_type=row["Engine Type"],
            num_engines=int(row["Number of Engines"]),
            weight_class=row["Weight Class"],
            owner_category="Commercial",
            max_takeoff_weight=Weight.from_pounds(row["Maximum Gross Takeoff Weight (lb)"]),
            max_landing_weight=Weight.from_pounds(row["Maximum Gross Landing Weight (lb)"]),
            max_landing_distance=Distance.from_feet(row["Maximum Landing Distance (ft)"]),
            max_static_thrust=float(row["Maximum Sea Level Static Thrust (lb)"]),  # lb, same convention as anp23_loader
            npd_id=row["NPD Identifier"],
            power_param=row["Power Parameter"],
            approach_spectral=row["Approach Spectral Class Identifier"],
            departure_spectral=row["Departure Spectral Class Identifier"],
            lateral_directivity=row["Lateral Directivity Identifier"],
        ))
    return aircrafts


# The workbook spells "MaxTakeOff"; ANP 2.3 (and the rest of the code) spells "MaxTakeoff".
_RATING_SPELLING = {"MaxTakeOff": "MaxTakeoff"}


def _rating(name: str) -> str:
    return _RATING_SPELLING.get(name.strip(), name.strip())


def get_jet_coeffs(workbook_path: str) -> list[ANP_JetCoeff]:
    df = pd.read_excel(workbook_path, sheet_name=JET_ENGINE_COEFFICIENTS_SHEET)
    jet_coeffs = []
    for idx, row in df.iterrows():
        jet_coeffs.append(ANP_JetCoeff(
            aircraft_id=row["Aircraft Identifier"],
            thrust_rating=_rating(row["Thurst Rating"]),  # sic: the workbook column header
            E=row["E (lb)"],
            F=row["F (lb/kt)"],
            Ga=row["Ga (lb/ft)"],
            Gb=row["Gb (lb/ft2)"],
            H=row["H (lb/degC)"],
            K1=None,
            K2=None,
            K3=None,
            K4=None
        ))
    return jet_coeffs


def get_prop_coeffs(workbook_path: str) -> list[ANP_PropCoeff]:
    df = pd.read_excel(workbook_path, sheet_name=PROPELLER_ENGINE_COEFFICIENTS_SHEET)
    prop_coeffs = []
    for idx, row in df.iterrows():
        prop_coeffs.append(ANP_PropCoeff(
            aircraft_id=row["Aircraft Identifier"],
            thrust_rating=_rating(row["Thrust Rating"]),
            prop_efficiency=row["Propeller Efficiency"],
            installed_power=row["Installed Net Propulsive Power (hp)"],
        ))
    return prop_coeffs


def get_aero_coeffs(workbook_path: str) -> list[ANP_AeroCoeff]:
    df = pd.read_excel(workbook_path, sheet_name=AERODYNAMIC_COEFFICIENTS_SHEET)
    aero_coeffs = []
    for idx, row in df.iterrows():
        c_d = pd.to_numeric(row["C/D (kt/sqrt(lb))"], errors="coerce")
        b = pd.to_numeric(row["B"], errors="coerce")
        # "-" cells are coerced to NaN; store None so callers can test for absence
        c_d = None if pd.isna(c_d) else float(c_d)
        b = None if pd.isna(b) else float(b)
        aero_coeffs.append(ANP_AeroCoeff(
            aircraft_id=str(row["Aircraft Identifier"]).strip(),
            op_type=row["Operation Type"],
            flap_id=str(row["Flap Identifier"]).strip(),
            B=b,
            C=c_d if row["Operation Type"] == "D" else None, # C only applies to departure
            D=c_d if row["Operation Type"] == "A" else None, # D only applies to approach
            R=row["R"],
        ))
    return aero_coeffs


def get_default_weights(workbook_path: str) -> list[ANP_DefaultWeight]:
    df = pd.read_excel(workbook_path, sheet_name=DEFAULT_WEIGHTS_SHEET)
    default_weights = []
    for idx, row in df.iterrows():
        default_weights.append(ANP_DefaultWeight(
            aircraft_id=str(row["Aircraft Identifier"]).strip(),
            op_type=row["Operation"],
            stage_length=str(row["Stage Length"]).strip(),
            weight=Weight.from_pounds(row["Weight (lb)"]),
        ))
    return default_weights

def get_npd_curves(workbook_path: str) -> list[ANP_NPDCurve]:
    df = pd.read_excel(workbook_path, sheet_name=NPD_DATA_SHEET)
    npd_curves = []
    for idx, row in df.iterrows():
        levels = {}
        for col, value in row.items():
            if col.startswith("L_"):
                distance = int(col[2:-5]) # Extract distance from column name, e.g., "L_1000 (ft)" -> 1000
                levels[distance] = value
        npd_curves.append(ANP_NPDCurve(
            npd_id=row["Aircraft Identifier"],
            noise_type=row["Noise Descriptor"],
            op_type=row["Operation Mode"],
            power_setting=row["Power Setting (lb)"],
            distance_levels=levels
        ))
    return npd_curves

def get_spectral_classes(workbook_path: str) -> list[ANP_SpectralClass]:
    df = pd.read_excel(workbook_path, sheet_name=SPECTRAL_CLASSES_SHEET)
    spectral_classes = []
    for idx, row in df.iterrows():
        levels = {}
        for col, value in row.items():
            if col.startswith("L_"):
                frequency = str(col[2:-2]) # Extract frequency from column name, e.g., "L_50Hz" -> 50
                levels[frequency] = value
        spectral_classes.append(ANP_SpectralClass(
            spectrum_id=row["Spectral Class Identifier"],
            op_type="A" if "Approach" in row["Operation Mode"] else "D",
            description=row["Description"],
            levels=levels
        ))
    return spectral_classes

def get_fix_point_profiles(workbook_path: str) -> list[ANP_FixPointProfile]:
    df = pd.read_excel(workbook_path, sheet_name=FIX_POINT_PROFILE_SHEET)
    fix_point_profiles = []
    df["Aircraft Identifier"] = df["Aircraft Identifier"].str.strip() # Remove leading/trailing whitespace from aircraft identifier
    for idx, row in df.iterrows():
        fix_point_profiles.append(ANP_FixPointProfile(
            aircraft_id=row["Aircraft Identifier"],
            op_type=row["Operation mode"],
            profile_id=row["Profile identifier"],
            stage_length=str(row["Stage Length"]).strip(),
            point_number=int(row["Point Number"]),
            distance=Distance.from_meters(row["Distance (m)"]),
            altitude=Distance.from_meters(row["Altitude (m)"]),
            true_airspeed=Speed.from_meters_per_second(row["True Airspeed (m/s)"]),
            power_setting=row["Corrected Net Thrust (lb or % per engine)"],
        ))
    return fix_point_profiles

def load_anp(workbook_path: str) -> dict:
    return {
        "aircrafts": get_aircrafts(workbook_path),
        "jet_coefficients": get_jet_coeffs(workbook_path),
        "prop_coefficients": get_prop_coeffs(workbook_path),
        "aero_coefficients": get_aero_coeffs(workbook_path),
        "default_weights": get_default_weights(workbook_path),
        "npd_curves": get_npd_curves(workbook_path),
        "spectral_classes": get_spectral_classes(workbook_path),
        "approach_profiles": [], # absent from workbook
        "departure_profiles": [], # absent from workbook
        "fix_point_profiles": get_fix_point_profiles(workbook_path),
    }
