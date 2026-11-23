"""
Curated ICAO type → ANP aircraft tables used by ``aircraft_noise.anp.mapping``.

``OVERRIDES`` maps an ICAO designator to ``(anp_id, delta_dep_db, delta_app_db, note)``. It
complements the EASA substitution workbook: it covers types the workbook lacks and, for the
ATR 72 family, replaces the workbook's HS748A proxy by the native ATR72 entry of ANP. Types
the workbook covers are left to it, so that its dB corrections apply. These proxies are
engineering choices, not EASA data: change them deliberately, with a note per entry.

The ``DROP_*`` tables name the categories ECAC Doc 29 does not cover: rotorcraft, gliders,
ULM and microlights, military types.
"""

OVERRIDES: dict[str, tuple[str, float, float, str]] = {
    # ---------- Airbus mainline ----------
    "A19N": ("A319-131", 0.0, 0.0, "A319neo → A319-131"),
    "A338": ("A330-301", 0.0, 0.0, "A330-800neo → A330-301"),
    "A339": ("A330-301", 0.0, 0.0, "A330-900neo → A330-301"),
    # ---------- Boeing mainline ----------
    "B37M": ("7378MAX", 0.2, 0.0, "B737 MAX 7 → 7378MAX"),
    "B39M": ("7378MAX", 0.2, 0.0, "B737 MAX 9 → 7378MAX"),
    "B3XM": ("7378MAX", 0.2, 0.0, "B737 MAX 10 → 7378MAX"),
    "B78X": ("7878R",   3.2, 2.8, "B787-10 → 7878R (B789 family)"),
    "B731": ("737N17",  0.0, 0.0, "B737-100 → 737N17"),
    # ---------- Embraer ----------
    "E290": ("EMB190",  0.0, 0.0, "E190-E2 → EMB190"),
    "E295": ("EMB195",  0.0, 0.0, "E195-E2 → EMB195"),
    "E35L": ("EMB145",  0.0, 0.0, "Legacy 600/650 → EMB145"),
    "E550": ("EMB145",  0.0, 0.0, "Legacy 500 → EMB145"),
    "E110": ("DHC830",  0.0, 0.0, "Embraer Bandeirante → DHC830"),
    "D228": ("DHC830",  0.0, 0.0, "Dornier 228 → DHC830"),
    "J328": ("EMB145",  0.0, 0.0, "Dornier 328 Jet → EMB145"),
    "SC7":  ("DHC830",  0.0, 0.0, "Shorts Skyvan → DHC830"),
    "AT72": ("ATR72",   0.0, 0.0, "ATR-72-200 → ATR72 (overrides legacy xlsx HS748A path)"),
    "AT73": ("ATR72",   0.0, 0.0, "ATR-72-210 → ATR72 (overrides legacy xlsx HS748A path)"),
    "AT75": ("ATR72",   0.0, 0.0, "ATR-72-500 → ATR72 (overrides legacy xlsx HS748A path)"),
    "AT76": ("ATR72",   0.0, 0.0, "ATR-72-600 → ATR72"),
    "AT46": ("ATR72",   0.0, 0.0, "ATR-42-600 → ATR72"),
    # ---------- Gulfstream large biz-jets ----------
    "GL7T": ("GV",      0.0, 0.0, "Global 7500 → GV (no xlsx; closest large biz-jet)"),
    "GA5C": ("GV",      0.0, 0.0, "Gulfstream G500 → GV"),
    "GA6C": ("GV",      0.0, 0.0, "Gulfstream G600 → GV"),
    "GA7C": ("GV",      0.0, 0.0, "Gulfstream G700/G800 → GV"),
    # ---------- Bombardier biz-jets ----------
    "CL35": ("CL601",   0.0, 0.0, "Challenger 350 → CL601 (CL60 family)"),
    # ---------- Pilatus ----------
    "PC24": ("CNA560XL",0.0, 0.0, "PC-24 light jet → CNA560XL"),
    "PC12": ("CNA208",  0.0, 0.0, "PC-12 turboprop → CNA208"),
    "PC6T": ("CNA208",  0.0, 0.0, "PC-6 Turbo → CNA208"),
    # ---------- Cessna Citations beyond xlsx ----------
    "C25C": ("CNA525C", 0.0, 0.0, "CitationJet CJ4 → CNA525C"),
    "C25M": ("CNA525C", 0.0, 0.0, "Citation M2 → CNA525C"),
    "C25P": ("CNA525C", 0.0, 0.0, "CitationJet → CNA525C"),
    "C68A": ("CNA680",  0.0, 0.0, "Citation Latitude → CNA680"),
    "C700": ("CNA750",  0.0, 0.0, "Citation Longitude → CNA750"),
    # ---------- Cessna pistons (single) ----------
    "C150": ("CNA172",  0.0, 0.0, "Cessna 150 → CNA172"),
    "C152": ("CNA172",  0.0, 0.0, "Cessna 152 → CNA172"),
    "C162": ("CNA172",  0.0, 0.0, "Cessna 162 → CNA172"),
    "C170": ("CNA172",  0.0, 0.0, "Cessna 170 → CNA172"),
    "C172": ("CNA172",  0.0, 0.0, "Cessna 172 → CNA172"),
    "C175": ("CNA172",  0.0, 0.0, "Cessna 175 → CNA172"),
    "C177": ("CNA182",  0.0, 0.0, "Cessna 177 → CNA182"),
    "C180": ("CNA182",  0.0, 0.0, "Cessna 180 → CNA182"),
    "C182": ("CNA182",  0.0, 0.0, "Cessna 182 → CNA182"),
    "C185": ("CNA182",  0.0, 0.0, "Cessna 185 → CNA182"),
    "C195": ("CNA182",  0.0, 0.0, "Cessna 195 → CNA182"),
    "C205": ("CNA206",  0.0, 0.0, "Cessna 205 → CNA206"),
    "C206": ("CNA206",  0.0, 0.0, "Cessna 206 → CNA206"),
    "C207": ("CNA206",  0.0, 0.0, "Cessna 207 → CNA206"),
    "C208": ("CNA208",  0.0, 0.0, "Cessna 208 Caravan → CNA208"),
    "C210": ("CNA20T",  0.0, 0.0, "Cessna 210 → CNA20T"),
    # ---------- Cessna pistons (twin) ----------
    "C310": ("BEC58P",  0.0, 0.0, "Cessna 310 → BEC58P"),
    "C337": ("BEC58P",  0.0, 0.0, "Cessna 337 Skymaster → BEC58P"),
    "C340": ("BEC58P",  0.0, 0.0, "Cessna 340 → BEC58P"),
    "C402": ("BEC58P",  0.0, 0.0, "Cessna 402 → BEC58P"),
    "C404": ("BEC58P",  0.0, 0.0, "Cessna 404 → BEC58P"),
    "C414": ("BEC58P",  0.0, 0.0, "Cessna 414 → BEC58P"),
    "C421": ("BEC58P",  0.0, 0.0, "Cessna 421 → BEC58P"),
    "C425": ("DHC830",  0.0, 0.0, "Cessna Conquest I → DHC830"),
    "C441": ("DHC830",  0.0, 0.0, "Cessna Conquest II → DHC830"),
    # ---------- Piper ----------
    "PA28": ("CNA172",  0.0, 0.0, "Piper PA-28 (alias) → CNA172"),
    "P28A": ("CNA172",  0.0, 0.0, "Piper PA-28-160/180 → CNA172"),
    "P28B": ("CNA172",  0.0, 0.0, "Piper PA-28 → CNA172"),
    "P28R": ("CNA172",  0.0, 0.0, "Piper Arrow → CNA172"),
    "P28S": ("CNA172",  0.0, 0.0, "Piper PA-28 Cherokee → CNA172"),
    "P28T": ("CNA172",  0.0, 0.0, "Piper Turbo Arrow → CNA172"),
    "P28U": ("CNA172",  0.0, 0.0, "Piper PA-28 → CNA172"),
    "PA32": ("CNA182",  0.0, 0.0, "Piper Cherokee Six → CNA182"),
    "PA34": ("PA30",    0.0, 0.0, "Piper Seneca → PA30"),
    "PA38": ("CNA172",  0.0, 0.0, "Piper Tomahawk → CNA172"),
    "PA44": ("PA30",    0.0, 0.0, "Piper Seminole → PA30"),
    "PA46": ("CNA20T",  0.0, 0.0, "Piper Malibu (piston) → CNA20T"),
    "P46T": ("CNA208",  0.0, 0.0, "Piper Meridian (turbine) → CNA208"),
    "P210": ("CNA20T",  0.0, 0.0, "Cessna P210 → CNA20T"),
    # ---------- Beechcraft pistons ----------
    "BE23": ("BEC58P",  0.0, 0.0, "Beech Sundowner → BEC58P"),
    "BE33": ("BEC58P",  0.0, 0.0, "Beech Debonair → BEC58P"),
    "BE35": ("BEC58P",  0.0, 0.0, "Beech Bonanza 35 → BEC58P"),
    "BE36": ("BEC58P",  0.0, 0.0, "Beech Bonanza 36 → BEC58P"),
    "BE55": ("BEC58P",  0.0, 0.0, "Beech Baron 55 → BEC58P"),
    "BE58": ("BEC58P",  0.0, 0.0, "Beech Baron 58 (A-1 direct override)"),
    "BE76": ("PA30",    0.0, 0.0, "Beech Duchess → PA30"),
    # ---------- Beechcraft turboprops ----------
    "BE20": ("DHC830",  0.0, 0.0, "King Air 200 → DHC830"),
    "BE9L": ("DHC830",  0.0, 0.0, "King Air 90 → DHC830"),
    "B190": ("DHC830",  0.0, 0.0, "Beech 1900 → DHC830"),
    "B350": ("DHC830",  0.0, 0.0, "King Air 350 → DHC830"),
    "B36T": ("CNA208",  0.0, 0.0, "Beech Bonanza Turbine → CNA208"),
    # ---------- Cirrus ----------
    "SR20": ("CNA172",  0.0, 0.0, "Cirrus SR20 → CNA172"),
    "SR22": ("CNA182",  0.0, 0.0, "Cirrus SR22 → CNA182"),
    "S22T": ("CNA182",  0.0, 0.0, "Cirrus SR22T → CNA182"),
    "SF50": ("CNA510",  0.0, 0.0, "Cirrus Vision Jet → CNA510"),
    # ---------- Diamond ----------
    "DA20": ("CNA172",  0.0, 0.0, "Diamond DA20 → CNA172"),
    "DA40": ("CNA172",  0.0, 0.0, "Diamond DA40 → CNA172"),
    "DA42": ("PA30",    0.0, 0.0, "Diamond DA42 → PA30"),
    "DA50": ("CNA182",  0.0, 0.0, "Diamond DA50 → CNA182"),
    "DA62": ("PA30",    0.0, 0.0, "Diamond DA62 → PA30"),
    # ---------- Robin DR ----------
    "DR30": ("CNA172",  0.0, 0.0, "Robin DR300 → CNA172"),
    "DR40": ("CNA172",  0.0, 0.0, "Robin DR400 → CNA172"),
    # ---------- Mooney ----------
    "M20P": ("CNA182",  0.0, 0.0, "Mooney piston → CNA182"),
    "M20T": ("CNA20T",  0.0, 0.0, "Mooney turbo → CNA20T"),
    # ---------- Tecnam ----------
    "P208": ("CNA172",  0.0, 0.0, "Tecnam P2008 → CNA172"),
    "P92":  ("CNA172",  0.0, 0.0, "Tecnam P92 → CNA172"),
    "P96":  ("CNA172",  0.0, 0.0, "Tecnam P96 → CNA172"),
    # ---------- Socata / Daher ----------
    "TB10": ("CNA172",  0.0, 0.0, "Socata TB10 → CNA172"),
    "TB20": ("CNA182",  0.0, 0.0, "Socata TB20 → CNA182"),
    "TB21": ("CNA20T",  0.0, 0.0, "Socata TB21 → CNA20T"),
    "TBM7": ("CNA208",  0.0, 0.0, "TBM 700 → CNA208"),
    "TBM8": ("CNA208",  0.0, 0.0, "TBM 800/850 → CNA208"),
    "TBM9": ("CNA208",  0.0, 0.0, "TBM 900/910/930/940 → CNA208"),
    # ---------- Piaggio ----------
    "P166": ("BEC58P",  0.0, 0.0, "Piaggio P.166 → BEC58P"),
    "P180": ("DHC830",  0.0, 0.0, "Piaggio Avanti → DHC830"),
    # ---------- Aero Commander ----------
    "AC50": ("DHC830",  0.0, 0.0, "Aero Commander 500 → DHC830"),
    "AC68": ("DHC830",  0.0, 0.0, "Aero Commander 680 → DHC830"),
    "AC80": ("DHC830",  0.0, 0.0, "Aero Commander 690 → DHC830"),
    "AC90": ("DHC830",  0.0, 0.0, "Aero Commander 980 → DHC830"),
    # ---------- Dassault Falcon ----------
    "FA8X": ("CRJ9-ER", 1.0, 0.2, "Falcon 8X → CRJ9-ER (FA7X family)"),
    "FA6X": ("CRJ9-ER", 1.0, 0.2, "Falcon 6X → CRJ9-ER (FA7X family)"),
    "FA30": ("FAL20",   0.0, 0.0, "Falcon 30 → FAL20"),
    "FA40": ("FAL20",   0.0, 0.0, "Falcon 40 → FAL20"),
    "FA90": ("FAL20",   0.0, 0.0, "Falcon 900 → FAL20"),
    "F2TX": ("CL601",   4.1, -0.2, "Falcon 2000EX → CL601 (mirrors F2TH PW xlsx entry)"),
    # ---------- Learjet older ----------
    "LJ24": ("LEAR35",  0.0, 0.0, "Learjet 24 → LEAR35"),
    "LJ25": ("LEAR35",  0.0, 0.0, "Learjet 25 → LEAR35"),
    "LJ28": ("LEAR35",  0.0, 0.0, "Learjet 28 → LEAR35"),
    "LJ40": ("LEAR35",  0.0, 0.0, "Learjet 40 → LEAR35"),
    "LJ70": ("LEAR35",  0.0, 0.0, "Learjet 70 → LEAR35"),
    "LJ75": ("LEAR35",  0.0, 0.0, "Learjet 75 → LEAR35"),
    # ---------- Small Citation extras / late additions ----------
    "C55B": ("CNA55B",  0.0, 0.0, "Citation Bravo → CNA55B"),
    "M600": ("CNA208",  0.0, 0.0, "Piper M600 SLS → CNA208"),
    "M700": ("CNA208",  0.0, 0.0, "Piper M700 → CNA208"),
    "C10T": ("CNA208",  0.0, 0.0, "Cessna T303 → CNA208"),
    "EPIC": ("CNA208",  0.0, 0.0, "Epic LT → CNA208"),
    "K100": ("CNA208",  0.0, 0.0, "Kestrel K-350 → CNA208"),
    "AT8T": ("DHC830",  0.0, 0.0, "Air Tractor turbine → DHC830"),
    "AT5T": ("DHC830",  0.0, 0.0, "Air Tractor turbine → DHC830"),
    "PAY1": ("DHC830",  0.0, 0.0, "Piper Cheyenne I → DHC830"),
    "PAY2": ("DHC830",  0.0, 0.0, "Piper Cheyenne II → DHC830"),
    "BN2T": ("DHC830",  0.0, 0.0, "BN-2T Turbine Islander → DHC830"),
    "BN2P": ("BEC58P",  0.0, 0.0, "BN-2 Islander (piston) → BEC58P"),
    "A337": ("A330-301",0.0, 0.0, "A330 designator variant → A330-301"),
    "SW3":  ("DHC830",  0.0, 0.0, "Swearingen Merlin III → DHC830"),
    "SW4":  ("DHC830",  0.0, 0.0, "Swearingen Metro → DHC830"),
    # ---------- Last-mile coverage (commercial / regional rarities) ----------
    "BE10": ("DHC830",  0.0, 0.0, "Beech King Air 100 → DHC830"),
    "BE9T": ("DHC830",  0.0, 0.0, "Beech King Air F90 → DHC830"),
    "F50":  ("DHC830",  0.0, 0.0, "Fokker 50 turboprop → DHC830"),
    "F406": ("DHC830",  0.0, 0.0, "Cessna F406 Caravan II → DHC830"),
    "PAY3": ("DHC830",  0.0, 0.0, "Piper Cheyenne III → DHC830"),
    "PA31": ("BEC58P",  0.0, 0.0, "Piper Navajo (alias; BEC58P proxy)"),
    "B721": ("727EM2",  0.0, 0.0, "Boeing 727-100 → 727EM2"),
    "B703": ("707320",  0.0, 0.0, "Boeing 707 → 707320"),
    "BE4W": ("MU3001",  0.0, 0.0, "Beech 400XPi → MU3001"),
    "E500": ("CNA208",  0.0, 0.0, "Eclipse 500 → CNA208"),
    "AJET": ("LEAR35",  0.0, 0.0, "Dassault/Dornier AlphaJet → LEAR35 (small jet trainer)"),
    # ---------- Other types ----------
    "G200": ("IA1125",  0.0, 0.0, "Gulfstream G200/IAI Galaxy → IA1125 (Astra SPX-derived design, IAI family)"),
    "GA8C": ("CNA208",  0.0, 0.0, "Gippsland GA-8 Airvan → CNA208 (single-engine TP class)"),
}

# ICAO designators dropped unconditionally: rotorcraft, gliders, ULM / microlights and
# military-only types, which no ANP aircraft represents.
DROP_ICAO_TYPES: frozenset[str] = frozenset({
    # ---- Helicopters ----
    "EC20", "EC25", "EC30", "EC35", "EC45", "EC55", "EC75",
    "AS32", "AS50", "AS55", "AS65", "AS3B",
    "A109", "A119", "A139", "A149", "A169", "A189",
    "B06", "B06T", "B212", "B214", "B222", "B230", "B407", "B412",
    "B427", "B429", "B430", "B505", "B525",
    "EH10", "H160", "H175", "H47", "H53", "H60", "H64", "H53E",
    "R22", "R44", "R66",
    "S58T", "S61", "S64", "S70", "S76", "S92",
    "G2CA", "G280H", "MD60",
    "NH90", "PUMA", "AW09", "AW139", "AW149", "AW169", "AW189",
    "EXPL", "EXEC", "GAZL", "TIGR",
    # ---- Gliders, balloons, ULM / microlights ----
    "GLID", "ULAC", "PARA", "BALL",
    "SIRA", "VL3", "BR23", "CRUZ", "WT9", "NG5", "PIVI", "SLG2", "EVSS",
    "FDCT", "PNR3", "AAT3", "LXR", "S12", "ZZZZ",
    # ---- Military-only types ----
    "C30J", "C17", "C5", "C130", "C40", "B52", "B1", "B2",
    "F15", "F16", "F18", "F22", "F35", "EUFI", "RFAL",
    "P3", "P8", "E3CF", "E737", "KC10", "KC30", "KC46",
    "PC21", "PC9", "L39", "L29", "TB30",
    # ---- Other types outside Doc 29 ----
    "VTOR", "A660",
})

# Short-type (ICAO Doc 8643) prefixes always dropped: "H" helicopter, "T" tilt-rotor.
DROP_SHORT_TYPE_PREFIXES: tuple[str, ...] = ("H", "T")

# Short types always dropped: unpowered (L0-, A0-, S0-), amphibians and gyrocopters.
DROP_SHORT_TYPE_EXACT: frozenset[str] = frozenset({
    "L0-", "A0-", "S0-",
    "A1P", "A1T", "A2P", "A2T",
    "G1P", "G1T", "G2P", "G2T",
})

# Short types of small single-engine aircraft dropped when the ICAO type resolves to no ANP
# aircraft: an unknown light aircraft is more likely a ULM or an experimental type than an
# aircraft ANP represents.
DROP_SHORT_TYPE_IF_UNRESOLVED: frozenset[str] = frozenset({
    "L1P", "L2P", "L1-", "L1E",
})
