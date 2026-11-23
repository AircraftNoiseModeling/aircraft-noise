from dataclasses import dataclass
from typing import Literal

from aircraft_noise.units import Distance, Speed, Weight


@dataclass
class ANP_Aircraft:
    aircraft_id: str
    description: str
    engine_type: Literal["Jet", "Turboprop", "Piston"]
    num_engines: int
    weight_class: Literal["Small", "Large", "Heavy"]
    owner_category: str
    max_takeoff_weight: Weight
    max_landing_weight: Weight
    max_landing_distance: Distance
    max_static_thrust: float
    npd_id: str
    power_param: str
    approach_spectral: str
    departure_spectral: str
    lateral_directivity: Literal["Wing", "Fuselage", "Prop"]

@dataclass
class ANP_JetCoeff:
    aircraft_id: str
    thrust_rating: Literal["MaxClimb", "MaxClimbHiTemp", "MaxTakeoff", "MaxTkoffHiTemp", "General", "IdleApproach"]
    E: float
    F: float
    Ga: float
    Gb: float
    H: float
    K1: float | None
    K2: float | None
    K3: float | None
    K4: float | None


@dataclass
class ANP_PropCoeff:
    aircraft_id: str
    thrust_rating: Literal["MaxClimb", "MaxTakeoff"]
    prop_efficiency: float
    installed_power: float

@dataclass
class ANP_AeroCoeff:
    aircraft_id: str
    op_type: Literal["A", "D"]
    flap_id: str
    B: float | None  # takeoff ground-roll coefficient, departure flaps only
    C: float | None  # takeoff speed coefficient, departure flaps only
    D: float | None  # landing speed coefficient, approach flaps only
    R: float

@dataclass
class ANP_DefaultWeight:
    aircraft_id: str
    op_type: Literal["A", "D"]
    stage_length: Literal["1", "2", "3", "4", "5", "6", "7", "8", "9", "M"]
    weight: Weight

@dataclass
class ANP_ApproachProfile:
    aircraft_id: str
    profile_id: str
    step_number: int
    step_type: Literal["Descend", "Descend-Decel", "Descend-Idle", "Level", "Level-Decel", "Level-Idle", "Land", "Decelerate"]
    flap_id: str  # "" when the step has no flap setting (e.g. idle steps)
    start_altitude: Distance | None
    start_calibrated_airspeed: Speed | None
    descent_angle: float | None # degrees
    touchdown_roll: Distance | None
    rollout_distance: Distance | None
    start_thrust: float | None # % of max thrust

@dataclass
class ANP_DepartureProfile:
    aircraft_id: str
    profile_id: str
    stage_length: Literal["1", "2", "3", "4", "5", "6", "7", "8", "9", "M"]
    step_number: int
    step_type: Literal["Takeoff", "Climb", "Accelerate"]
    thrust_rating: Literal["MaxClimb", "MaxClimbHiTemp", "MaxTakeoff", "MaxTkoffHiTemp", "General", "IdleApproach"]
    flap_id: str
    rate_of_climb: Speed | None
    end_altitude: Distance | None
    end_calibrated_airspeed: Speed | None
    acceleration_percentage: float | None

@dataclass
class ANP_FixPointProfile:
    aircraft_id: str
    op_type: Literal["A", "D"]
    profile_id: str
    stage_length: Literal["1", "2", "3", "4", "5", "6", "7", "8", "9", "M"]
    point_number: int
    distance: Distance
    altitude: Distance
    true_airspeed: Speed
    power_setting: float

@dataclass
class ANP_NPDCurve:
    npd_id: str
    noise_type: Literal["EPNL", "LAmax", "PNLTM", "SEL"]
    op_type: Literal["A", "D"]
    power_setting: float
    distance_levels: dict[int, float] # distance (ft) -> noise level (dB)

@dataclass
class ANP_SpectralClass:
    spectrum_id: str
    op_type: Literal["A", "D"]
    description: str
    levels: dict[str, float] # frequency (Hz) -> noise level (dB); normalized to 70 dB at 1000 Hz


@dataclass(frozen=True)
class ANP_Substitution:
    """One row of the EASA "by ICAO code" sheet: a variant of an ICAO type and its ANP proxy."""

    variant: str
    anp_id: str
    delta_dep_db: float
    delta_app_db: float
