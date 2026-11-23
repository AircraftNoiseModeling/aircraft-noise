"""
Operating weight used by thrust estimation.

Doc 29 5th ed. Vol 2 §2.5, reference conditions for aeroplane aerodynamic and engine data:
departures use the ANP default take-off weight for the trip (stage) length (Appendix G3.5,
used in Appendix B4.3 and the departure steps), arrivals use 90 % of the maximum landing
weight (Appendix B approach steps, Appendix G2).
"""

from typing import Literal

from aircraft_noise.anp.anp import ANP_Database
from aircraft_noise.anp.classes import ANP_Aircraft
from aircraft_noise.units import Weight

DEFAULT_LANDING_WEIGHT_FRACTION = 0.9
DEFAULT_STAGE_LENGTH = "1"


def resolve_operating_weight(
    anp: ANP_Database,
    aircraft: ANP_Aircraft,
    operation_type: Literal["A", "D"],
    *,
    weight: Weight | None = None,
    stage_length: str | int | None = None,
    landing_weight_fraction: float = DEFAULT_LANDING_WEIGHT_FRACTION,
) -> Weight:
    """
    The aircraft weight of a movement: ``weight`` when given; otherwise the ANP default
    take-off weight for ``stage_length`` (stage "1" by default) for a departure, and
    ``landing_weight_fraction`` of the maximum landing weight for an arrival.
    """
    if weight is not None:
        return weight
    if operation_type == "D":
        return anp.get_default_weight(aircraft.aircraft_id, DEFAULT_STAGE_LENGTH if stage_length is None else stage_length)
    return Weight(aircraft.max_landing_weight * landing_weight_fraction)
