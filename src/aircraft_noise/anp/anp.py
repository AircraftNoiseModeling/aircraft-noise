from functools import cache

from aircraft_noise.units import Weight

from .classes import (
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
from .loaders.anp23_loader import load_anp as load_anp23
from .loaders.vol3_workbook_loader import load_anp as load_vol3_workbook


class ANP_Database:
    def __init__(
        self,
        aircrafts: list[ANP_Aircraft] | None = None,
        jet_coefficients: list[ANP_JetCoeff] | None = None,
        prop_coefficients: list[ANP_PropCoeff] | None = None,
        aero_coefficients: list[ANP_AeroCoeff] | None = None,
        default_weights: list[ANP_DefaultWeight] | None = None,
        approach_profiles: list[ANP_ApproachProfile] | None = None,
        departure_profiles: list[ANP_DepartureProfile] | None = None,
        fix_point_profiles: list[ANP_FixPointProfile] | None = None,
        npd_curves: list[ANP_NPDCurve] | None = None,
        spectral_classes: list[ANP_SpectralClass] | None = None,
        substitutions: dict[str, list[ANP_Substitution]] | None = None,
    ):
        self.aircrafts = aircrafts if aircrafts is not None else []
        self.jet_coefficients = jet_coefficients if jet_coefficients is not None else []
        self.prop_coefficients = prop_coefficients if prop_coefficients is not None else []
        self.aero_coefficients = aero_coefficients if aero_coefficients is not None else []
        self.default_weights = default_weights if default_weights is not None else []
        self.approach_profiles = approach_profiles if approach_profiles is not None else []
        self.departure_profiles = departure_profiles if departure_profiles is not None else []
        self.fix_point_profiles = fix_point_profiles if fix_point_profiles is not None else []
        self.npd_curves = npd_curves if npd_curves is not None else []
        self.spectral_classes = spectral_classes if spectral_classes is not None else []
        self.substitutions = substitutions if substitutions is not None else {}
        """EASA substitution table, ICAO type -> variants and their proxies (empty for a test workbook)"""

    @classmethod
    def from_anp23(cls, cache_dir: str | None = None) -> "ANP_Database":
        return cls(**load_anp23(cache_dir))

    @classmethod
    def from_test_workbook(cls, workbook_path: str) -> "ANP_Database":
        return cls(**load_vol3_workbook(workbook_path))

    def get_aircraft_by_id(self, aircraft_id: str) -> ANP_Aircraft:
        for aircraft in self.aircrafts:
            if aircraft.aircraft_id == aircraft_id:
                return aircraft
        raise ValueError(f"Aircraft with ID {aircraft_id} not found")

    # The NPD look-up runs three times per segment and receptor: cache it. The cache keeps the
    # database alive (ruff B019), which is fine for the one or two databases a study loads.
    @cache  # noqa: B019
    def get_npd_data(self, aircraft_id: str, noise_type: str | None = None, op_type: str | None = None) -> tuple[ANP_NPDCurve, ...]:
        """NPD curves of the aircraft, sorted by increasing power setting."""
        npd_id = self.get_aircraft_by_id(aircraft_id).npd_id
        results = []
        for npd in self.npd_curves:
            # Filter records that match aircraft ID
            if npd.npd_id != npd_id:
                continue
            # if noise_type is provided, filter by noise type
            if noise_type and npd.noise_type != noise_type:
                continue
            # if op_type is provided, filter by operation mode
            if op_type and npd.op_type != op_type:
                continue
            results.append(npd)
        if not results:
            raise ValueError(f"No NPD data found for aircraft ID {aircraft_id} with noise type '{noise_type}' and operation mode '{op_type}'")
        return tuple(sorted(results, key=lambda c: c.power_setting))

    def get_jet_coefficients(self, aircraft_id: str) -> list[ANP_JetCoeff]:
        return [jc for jc in self.jet_coefficients if jc.aircraft_id == aircraft_id]

    def get_prop_coefficients(self, aircraft_id: str) -> list[ANP_PropCoeff]:
        return [pc for pc in self.prop_coefficients if pc.aircraft_id == aircraft_id]

    def get_jet_coefficient(self, aircraft_id: str, thrust_rating: str) -> ANP_JetCoeff | None:
        """Jet coefficients for one thrust rating (ANP 2.3 spelling), or None if not tabulated."""
        return _by_rating(self.jet_coefficients, aircraft_id, thrust_rating)

    def get_prop_coefficient(self, aircraft_id: str, thrust_rating: str) -> ANP_PropCoeff | None:
        """Propeller coefficients for one thrust rating (ANP 2.3 spelling), or None if not tabulated."""
        return _by_rating(self.prop_coefficients, aircraft_id, thrust_rating)

    def get_aero_coefficients(self, aircraft_id: str, op_type: str | None = None) -> list[ANP_AeroCoeff]:
        return [
            ac for ac in self.aero_coefficients
            if ac.aircraft_id == aircraft_id and (op_type is None or ac.op_type == op_type)
        ]

    def get_aero_coefficient(self, aircraft_id: str, op_type: str, flap_id: str) -> ANP_AeroCoeff:
        for ac in self.aero_coefficients:
            if ac.aircraft_id == aircraft_id and ac.op_type == op_type and ac.flap_id == flap_id:
                return ac
        available = sorted({ac.flap_id for ac in self.get_aero_coefficients(aircraft_id, op_type)})
        raise ValueError(
            f"No aerodynamic coefficients for aircraft {aircraft_id!r}, op_type {op_type!r}, "
            f"flap {flap_id!r}. Available flaps: {available}"
        )

    def get_default_weight(self, aircraft_id: str, stage_length: str | int, op_type: str = "D") -> Weight:
        """Default take-off weight for a stage length ("1".."9" or "M")."""
        wanted = str(stage_length).strip()
        for dw in self.default_weights:
            if dw.aircraft_id == aircraft_id and dw.op_type == op_type and str(dw.stage_length).strip() == wanted:
                return dw.weight
        available = sorted(
            {str(dw.stage_length).strip() for dw in self.default_weights
             if dw.aircraft_id == aircraft_id and dw.op_type == op_type}
        )
        raise ValueError(
            f"No default weight for aircraft {aircraft_id!r}, stage length {wanted!r}, "
            f"op_type {op_type!r}. Available stage lengths: {available}"
        )

    def get_departure_profile(
        self, aircraft_id: str, stage_length: str | int = "1", profile_id: str = "DEFAULT"
    ) -> list[ANP_DepartureProfile]:
        """
        Departure procedural steps sorted by step number; [] if the aircraft has none. When
        ``profile_id`` is not tabulated, the first profile id (alphabetically) is used: the
        ANP default profile is not always named "DEFAULT" (e.g. "ICAO_A", "STANDARD").
        """
        wanted_stage = str(stage_length).strip()
        steps = [
            dp for dp in self.departure_profiles
            if dp.aircraft_id == aircraft_id and str(dp.stage_length).strip() == wanted_stage
        ]
        return _pick_profile(steps, profile_id)

    def get_approach_profile(self, aircraft_id: str, profile_id: str = "DEFAULT") -> list[ANP_ApproachProfile]:
        """Approach procedural steps sorted by step number; [] if the aircraft has none."""
        return _pick_profile([ap for ap in self.approach_profiles if ap.aircraft_id == aircraft_id], profile_id)

    def get_fixed_point_profile(
        self, aircraft_id: str, op_type: str, stage_length: str | int = "1", profile_id: str = "DEFAULT"
    ) -> list[ANP_FixPointProfile]:
        """
        Fixed-point profile points sorted by point number; [] if the aircraft has none.

        Arrival profiles are not split by stage length. Like the procedural steps, the first
        profile id (alphabetically) is used when ``profile_id`` is not tabulated.
        """
        points = [fp for fp in self.fix_point_profiles if fp.aircraft_id == aircraft_id and fp.op_type == op_type]
        if op_type == "D":
            wanted_stage = str(stage_length).strip()
            points = [fp for fp in points if str(fp.stage_length).strip() == wanted_stage]
        return _pick_profile(points, profile_id, order="point_number")


def _by_rating(rows, aircraft_id: str, thrust_rating: str):
    return next((r for r in rows if r.aircraft_id == aircraft_id and r.thrust_rating == thrust_rating), None)


def _pick_profile(steps, profile_id: str, order: str = "step_number"):
    """Steps of ``profile_id`` sorted by ``order``; the first profile id (alphabetically) when it is not tabulated."""
    if not steps:
        return []
    profile_ids = sorted({step.profile_id for step in steps})
    chosen = profile_id if profile_id in profile_ids else profile_ids[0]
    return sorted((step for step in steps if step.profile_id == chosen), key=lambda step: getattr(step, order))
