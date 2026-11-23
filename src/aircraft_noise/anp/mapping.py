"""
ICAO aircraft type → ANP aircraft.

An ICAO type designator (``"B738"``, ``"AT72"``, …) is resolved to the ANP aircraft that
represents it, in this order:

1. the curated override table (``mapping_tables.OVERRIDES``, plus the caller's
   ``extra_overrides``);
2. the EASA substitution table (sheet "by ICAO code" of the substitution workbook): the
   one of the database (``ANP_Database.from_anp23`` downloads it with the ANP files), or
   the workbook given as ``icao_xlsx``;
3. the designator itself, when it is an ANP aircraft identifier (``"737800"``).

Rotorcraft, gliders, ULM and military types are dropped (``DROP_*`` tables). A proxy
without jet or propeller coefficients cannot be given a thrust and is unsupported.

Each resolution carries the EASA dB corrections of the proxy (``delta_dep_db``,
``delta_app_db``), which ``Flight.for_aircraft`` adds to the levels of the departure and
arrival segments.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from aircraft_noise.anp.anp import ANP_Database
from aircraft_noise.anp.classes import ANP_Substitution
from aircraft_noise.anp.loaders.anp23_loader import read_substitutions
from aircraft_noise.anp.mapping_tables import (
    DROP_ICAO_TYPES,
    DROP_SHORT_TYPE_EXACT,
    DROP_SHORT_TYPE_IF_UNRESOLVED,
    DROP_SHORT_TYPE_PREFIXES,
    OVERRIDES,
)

OverrideTable = Mapping[str, tuple[str, float, float, str]]
"""``icao_type -> (anp_id, delta_dep_db, delta_app_db, note)``"""

Source = Literal["override", "easa", "direct", "dropped", "unsupported"]


@dataclass(frozen=True)
class AnpResolution:
    """Outcome of resolving one ICAO type; ``anp_id`` is None when the type cannot be modelled."""

    icao_type: str
    anp_id: str | None
    delta_dep_db: float
    delta_app_db: float
    source: Source
    note: str

    @property
    def resolved(self) -> bool:
        return self.anp_id is not None


class AnpMapper:
    """
    Resolve ICAO type designators to ANP aircraft of ``anp``.

    ``extra_overrides`` take precedence over the built-in table. ``variant_preference``
    picks among the EASA variants of one type (case-insensitive substrings, e.g. engine
    names); otherwise the first variant is used. With ``strict``, an override or EASA entry
    that points to an aircraft ``anp`` lacks raises (see ``broken_references``).
    """

    def __init__(
        self,
        anp: ANP_Database,
        *,
        icao_xlsx: str | Path | None = None,
        extra_overrides: OverrideTable | None = None,
        variant_preference: Iterable[str] = (),
        strict: bool = False,
    ) -> None:
        self.aircraft_ids = {ac.aircraft_id for ac in anp.aircrafts}
        self.with_thrust_coefficients = {jc.aircraft_id for jc in anp.jet_coefficients} | {
            pc.aircraft_id for pc in anp.prop_coefficients
        }
        self.overrides = dict(OVERRIDES)
        self.overrides.update({k.strip().upper(): v for k, v in (extra_overrides or {}).items()})
        self.easa = read_substitutions(icao_xlsx) if icao_xlsx is not None else anp.substitutions
        self.variant_preference = tuple(p.strip().lower() for p in variant_preference if p.strip())
        self._cache: dict[str, AnpResolution] = {}
        if strict and (broken := self.broken_references()):
            raise ValueError("ANP references not in the aircraft table: " + ", ".join(broken))

    def broken_references(self) -> list[str]:
        """Override and EASA entries whose proxy is not in the ANP aircraft table, as ``ICAO→proxy``."""
        pairs = [(icao, anp_id) for icao, (anp_id, _, _, _) in self.overrides.items()]
        pairs += [(icao, e.anp_id) for icao, entries in self.easa.items() for e in entries]
        return [f"{icao}→{anp_id}" for icao, anp_id in pairs if anp_id not in self.aircraft_ids]

    def drop_reason(self, icao_type: str, *, short_type: str | None = None, is_military: bool = False) -> str | None:
        """Why the type is outside the scope of the noise model, or None when it is in scope."""
        key = icao_type.strip().upper()
        st = (short_type or "").strip().upper()
        if is_military:
            return "military aircraft"
        if st and st[0] in DROP_SHORT_TYPE_PREFIXES:
            return f"helicopter or tilt-rotor (short type {st})"
        if st in DROP_SHORT_TYPE_EXACT:
            return f"glider, amphibian or gyrocopter (short type {st})"
        if key in DROP_ICAO_TYPES:
            return f"{key} is a rotorcraft, glider, ULM or military type"
        return None

    def resolve(self, icao_type: str, *, short_type: str | None = None, is_military: bool = False) -> AnpResolution:
        """
        Resolve one designator. ``short_type`` (ICAO Doc 8643, e.g. ``"L2J"``, ``"H2T"``)
        and ``is_military`` come from an aircraft database when available and only
        serve the drop policy.
        """
        key = (icao_type or "").strip().upper()
        if not key:
            return AnpResolution("", None, 0.0, 0.0, "unsupported", "empty ICAO type")
        if reason := self.drop_reason(key, short_type=short_type, is_military=is_military):
            return AnpResolution(key, None, 0.0, 0.0, "dropped", reason)
        if key not in self._cache:
            self._cache[key] = self._lookup(key)
        resolution = self._cache[key]
        if not resolution.resolved and (short_type or "").strip().upper() in DROP_SHORT_TYPE_IF_UNRESOLVED:
            return AnpResolution(key, None, 0.0, 0.0, "dropped", f"unidentified small private aircraft ({resolution.note})")
        return resolution

    def _lookup(self, key: str) -> AnpResolution:
        if key in self.overrides:
            anp_id, delta_dep, delta_app, note = self.overrides[key]
            source: Source = "override"
        elif variants := self.easa.get(key):
            chosen = self._pick_variant(variants)
            anp_id, delta_dep, delta_app, note = chosen.anp_id, chosen.delta_dep_db, chosen.delta_app_db, chosen.variant
            source = "easa"
        elif key in self.aircraft_ids:
            anp_id, delta_dep, delta_app, note, source = key, 0.0, 0.0, "ANP aircraft identifier", "direct"
        else:
            tables = "the override table, the EASA table" if self.easa else "the override table (no EASA workbook loaded)"
            return AnpResolution(key, None, 0.0, 0.0, "unsupported", f"{key} is not in {tables} nor an ANP identifier")

        if anp_id not in self.aircraft_ids:
            return AnpResolution(key, None, 0.0, 0.0, "unsupported", f"proxy {anp_id} of {key} is not in the ANP aircraft table")
        if anp_id not in self.with_thrust_coefficients:
            return AnpResolution(key, None, 0.0, 0.0, "unsupported", f"ANP aircraft {anp_id} has no jet or propeller coefficients")
        return AnpResolution(key, anp_id, delta_dep, delta_app, source, note)

    def _pick_variant(self, variants: list[ANP_Substitution]) -> ANP_Substitution:
        for preference in self.variant_preference:
            for entry in variants:
                if preference in entry.variant.lower():
                    return entry
        return variants[0]
