# Doc 29 5th ed. Vol 2 Appendix I: conversion of units

from typing import Self

import numpy as np
from numpy.typing import ArrayLike

FT_TO_M = 0.3048000
M_TO_FT = 1 / FT_TO_M
NM_TO_KM = 1.852000
KM_TO_NM = 1 / NM_TO_KM

KT_TO_KMPH = 1.852
KMPH_TO_KT = 1 / KT_TO_KMPH
KT_TO_MPS = 0.5144
KT_TO_FTPS = 1.68781  # Doc 29 5th ed. Vol 2 Appendix B2.2 ("k")

LB_TO_KG = 0.4535924
KG_TO_LB = 1 / LB_TO_KG

INHG_TO_PA = 3386.531  # Appendix B2.2: makes 101.325 kPa exactly the 29.92 inHg reference
STANDARD_SEA_LEVEL_PRESSURE_INHG = 29.92  # p0 of eq. B-4
G_FTPS2 = 32.174  # standard gravitational acceleration, Appendix B2.1

class Temperature(float):
    """Temperature in degrees Celsius."""

    def __new__(cls, celsius: float):
        return super().__new__(cls, celsius)

    @classmethod
    def from_celsius(cls, celsius: float) -> "Temperature":
        return cls(celsius)

    @classmethod
    def from_fahrenheit(cls, fahrenheit: float) -> "Temperature":
        return cls((fahrenheit - 32.0) * 5.0 / 9.0)

    def to_celsius(self) -> float:
        return self  # already in degrees Celsius

    def to_fahrenheit(self) -> float:
        return (self * 9.0 / 5.0) + 32.0

class _UnitArray(np.ndarray):
    """
    Array of values in one unit. As with the float unit classes, a computation returns a
    plain value (here a plain ``np.ndarray``): the unit labels what a function takes or
    returns, it is not carried through formulas.
    """

    def __new__(cls, values: ArrayLike) -> Self:
        return np.asarray(values, dtype=float).view(cls)

    def __array_ufunc__(self, ufunc, method, *inputs, out=None, **kwargs):
        inputs = tuple(i.view(np.ndarray) if isinstance(i, _UnitArray) else i for i in inputs)
        if out is not None:
            kwargs["out"] = tuple(o.view(np.ndarray) if isinstance(o, _UnitArray) else o for o in out)
        return getattr(ufunc, method)(*inputs, **kwargs)


class Distance(float):
    """Distance in metres."""

    def __new__(cls, meters: float):
        return super().__new__(cls, meters)

    @classmethod
    def from_feet(cls, feet: float) -> "Distance":
        return cls(feet * FT_TO_M)

    @classmethod
    def from_meters(cls, meters: float) -> "Distance":
        return cls(meters)

    @classmethod
    def from_nautic_miles(cls, nautic_miles: float) -> "Distance":
        return cls(nautic_miles * NM_TO_KM * 1000)

    def to_feet(self) -> float:
        return self * M_TO_FT  # convert m to ft

    def to_nautic_miles(self) -> float:
        return self / 1000 * KM_TO_NM # convert m to km, then to NM

    def to_meters(self) -> float:
        return self  # already in meters


class DistanceArray(_UnitArray):
    """Distances in metres: the array counterpart of ``Distance``."""

    @classmethod
    def from_feet(cls, feet: np.ndarray) -> "DistanceArray":
        return cls(feet * FT_TO_M)

    @classmethod
    def from_meters(cls, meters: np.ndarray) -> "DistanceArray":
        return cls(meters)

    def to_feet(self) -> np.ndarray:
        return self * M_TO_FT  # convert m to ft

    def to_meters(self) -> np.ndarray:
        return self.view(np.ndarray)  # already in meters


class Speed(float):
    """Speed in metres per second."""

    def __new__(cls, meters_per_second: float):
        return super().__new__(cls, meters_per_second)

    @classmethod
    def from_knots(cls, knots: float) -> "Speed":
        return cls(knots * KT_TO_MPS)

    @classmethod
    def from_feet_per_second(cls, ftps: float) -> "Speed":
        return cls(ftps * FT_TO_M)  # convert ft/s to m/s

    @classmethod
    def from_feet_per_minute(cls, ftmin: float) -> "Speed":
        return cls(ftmin * FT_TO_M / 60)  # convert ft/min to m/s

    @classmethod
    def from_meters_per_second(cls, mps: float) -> "Speed":
        return cls(mps)

    def to_knots(self) -> float:
        return self / KT_TO_MPS  # convert m/s to kt

    def to_feet_per_second(self) -> float:
        return self * M_TO_FT  # convert m/s to ft/s

    def to_meters_per_second(self) -> float:
        return self  # already in m/s


class SpeedArray(_UnitArray):
    """Speeds in metres per second: the array counterpart of ``Speed``."""

    @classmethod
    def from_knots(cls, knots: np.ndarray) -> "SpeedArray":
        return cls(knots * KT_TO_MPS)

    @classmethod
    def from_meters_per_second(cls, mps: np.ndarray) -> "SpeedArray":
        return cls(mps)

    def to_knots(self) -> np.ndarray:
        return self / KT_TO_MPS  # convert m/s to kt

    def to_feet_per_second(self) -> np.ndarray:
        return self * M_TO_FT  # convert m/s to ft/s

    def to_meters_per_second(self) -> np.ndarray:
        return self.view(np.ndarray)  # already in m/s


class Weight(float):
    """Weight in kilograms."""

    def __new__(cls, kilograms: float):
        return super().__new__(cls, kilograms)

    @classmethod
    def from_pounds(cls, pounds: float) -> "Weight":
        return cls(pounds * LB_TO_KG)

    @classmethod
    def from_kilograms(cls, kilograms: float) -> "Weight":
        return cls(kilograms)

    def to_pounds(self) -> float:
        return self * KG_TO_LB  # convert kg to lb

    def to_kilograms(self) -> float:
        return self  # already in kg

class Pressure(float):
    """Pressure in pascals."""

    def __new__(cls, pascals: float):
        return super().__new__(cls, pascals)

    @classmethod
    def from_inhg(cls, inhg: float) -> "Pressure":
        return cls(inhg * INHG_TO_PA)  # convert inHg to Pa

    @classmethod
    def from_pascals(cls, pascals: float) -> "Pressure":
        return cls(pascals)

    def to_inhg(self) -> float:
        return self / INHG_TO_PA  # convert Pa to inHg

    def to_pascals(self) -> float:
        return self  # already in Pa


STANDARD_SEA_LEVEL_PRESSURE = Pressure.from_inhg(STANDARD_SEA_LEVEL_PRESSURE_INHG)
