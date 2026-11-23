"""
Atmospheric ratios, pressure altitude and TAS/CAS conversion, Doc 29 5th ed. Vol 2 Appendix B3
(eq. B-1 to B-8), in the International Standard Atmosphere (Appendix B4.4: validated for
aerodromes up to 6,000 ft above sea level and air temperatures up to 43 °C, not checked here).
"""

from aircraft_noise.units import (
    STANDARD_SEA_LEVEL_PRESSURE_INHG,
    Distance,
    Pressure,
    Speed,
    Temperature,
)


def temperature_at_altitude(ground_temperature: Temperature, altitude_agl: Distance) -> Temperature:
    """Air temperature at a height above the aerodrome, from the aerodrome air temperature (eq. B-2)."""
    temperature_at_altitude_fahrenheit = ground_temperature.to_fahrenheit() - 0.003566 * altitude_agl.to_feet()
    return Temperature.from_fahrenheit(temperature_at_altitude_fahrenheit)

def temperature_ratio(ground_temperature: Temperature, altitude_agl: Distance) -> float:
    """θ, the ratio of the air temperature at the aircraft to the standard temperature at mean sea level, 15 °C (eq. B-3)."""
    return (459.67 + temperature_at_altitude(ground_temperature, altitude_agl).to_fahrenheit()) / 518.67


def pressure_ratio(sea_level_pressure: Pressure, altitude_msl: Distance) -> float:
    """δ, the ratio of the air pressure at the aircraft to the standard pressure at mean sea level, 29.92 inHg (eq. B-4)."""
    return (
        (sea_level_pressure.to_inhg() / STANDARD_SEA_LEVEL_PRESSURE_INHG) ** (1 / 5.256)
        - (0.003566 * altitude_msl.to_feet() / 518.67)
        ) ** 5.256

def air_density_ratio(sea_level_pressure: Pressure, plane_altitude_msl: Distance, airport_temperature: Temperature, airport_altitude_msl: Distance) -> float:
    """σ = δ/θ, the ratio of the air density at the aircraft to its value at mean sea level (eq. B-5)."""
    # float arithmetic on unit subclasses returns a bare float: re-wrap explicitly
    plane_altitude_agl = Distance(plane_altitude_msl - airport_altitude_msl)
    return pressure_ratio(sea_level_pressure, plane_altitude_msl) / temperature_ratio(airport_temperature, plane_altitude_agl)

def pressure_altitude(sea_level_pressure: Pressure, altitude_msl: Distance) -> Distance:
    """Pressure altitude of a point at ``altitude_msl`` (eq. B-6)."""
    return Distance.from_feet(
        (518.67 / 0.003566) * (1 - pressure_ratio(sea_level_pressure, altitude_msl) ** (1 / 5.256))
    )

def tas_to_cas(true_air_speed: Speed, sea_level_pressure: Pressure, plane_altitude_msl: Distance, airport_temperature: Temperature, airport_altitude_msl: Distance) -> Speed:
    """Calibrated airspeed from the true airspeed: V_C = V_T·√σ (eq. B-8)."""
    return Speed.from_knots(true_air_speed.to_knots() * (air_density_ratio(sea_level_pressure, plane_altitude_msl, airport_temperature, airport_altitude_msl) ** 0.5))

def cas_to_tas(calibrated_air_speed: Speed, sea_level_pressure: Pressure, plane_altitude_msl: Distance, airport_temperature: Temperature, airport_altitude_msl: Distance) -> Speed:
    """True airspeed from the calibrated airspeed: V_T = V_C/√σ (eq. B-7)."""
    return Speed.from_knots(calibrated_air_speed.to_knots() / (air_density_ratio(sea_level_pressure, plane_altitude_msl, airport_temperature, airport_altitude_msl) ** 0.5))
