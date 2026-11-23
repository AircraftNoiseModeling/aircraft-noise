from dataclasses import dataclass


@dataclass
class MeteoConditions:
    T_C: float
    p_kPa: float
    headwind_ms: float
    elevation_m: float
    do_humidity: str
    humidity: float
