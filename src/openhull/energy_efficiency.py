"""Energy efficiency: EEDI, EEXI and CII (2026-12-05).

Sources (whitelisted in AGENTS.md / AGENTS_zh.md section 5 the same
day; the seven resolution PDFs were downloaded from the IMO CDN on
2026-12-05 and read in full — formulas from 320 dpi page renders,
coefficient tables transcribed value by value against the text layer):

  EEDI    IMO Resolution MEPC.364(79), *2022 Guidelines on the method
          of calculation of the attained EEDI for new ships* -- §2.1
          formula (Annex 9 p.4), C_F table (§2.2.1, pp.4-5)
  EEXI    IMO Resolution MEPC.350(78), *2022 Guidelines on the method
          of calculation of the attained EEXI* -- §2.1 formula
          (Annex 12 p.4), §2.2 parameter rules
  required values
          IMO Resolution MEPC.328(76), *2021 Revised MARPOL Annex VI*
          -- Reg 24 (X factors, Table 2 reference lines), Reg 25
          (Y factors, Table 3), Reg 28 (required annual CII)
  CII     MEPC.352(78) G1 §4 (attained CII), MEPC.353(78) G2
          (reference lines, Table 1), MEPC.354(78) G4 (rating, Table 1),
          MEPC.338(76) G3 (reduction factors, Table 1)

WHAT THIS MODULE DOES
---------------------
EEDI and EEXI share one formula skeleton -- the EEXI guidelines say
their parameters follow the EEDI guidelines unless stated otherwise --
so ONE kernel serves both:

  numerator = (prod f_j) * P_ME * C_FME * SFC_ME + P_AE * C_FAE * SFC_AE
            + [(prod f_j) * P_PTI - P_AEeff] * C_FAE * SFC_AE
            - P_eff * C_FME * SFC_ME
  denominator = f_i * f_c * f_l * Capacity * f_w * V_ref * f_m

units: P [kW] * SFC [g/kWh] = g fuel/h; * C_F [t-CO2/t-fuel] = g CO2/h.
Capacity [t] * V_ref [kn = nm/h] = t*nm/h.  Ratio = g CO2/(t*nm).

WHAT THIS MODULE DELIBERATELY REFUSES
-------------------------------------
* Diesel-electric, turbine and hybrid propulsion -- the guidelines
  themselves note the formula may not apply to those arrangements
  (except cruise passenger and LNG carriers).  Refused, not guessed.
* GT-based capacities (cruise, ro-ro) -- OpenHull has no gross-tonnage
  chain; the module will not invent GT.
* required EEDI/EEXI reduction tables for ship types whose Reg 24/25
  rows were not transcribed -- only BULK CARRIER rows are registered
  (the project's calibrated type).  Other types are refused with the
  reason; filling them from memory would violate section 5.
* CII required values for 2027-2030 -- the Organization has not set
  the Z factors yet (G3 Table 1 prints "-").
* Dual-fuel f_DFgas (MEPC.364(79) §2.2.1) -- one fuel per call,
  declared.  The C_F table still covers LNG/methanol/ethanol as a
  single fuel.

DEFAULTS AND THEIR DIRECTION
----------------------------
The correction/ship-specific factors default to 1.0 (the guidelines'
value when no correction applies): f_j product 1, f_i, f_c, f_l, f_w,
f_m all 1.  P_PTI, P_AEeff and P_eff default to 0.  Every default is
echoed in the result's ``declarations`` so a report can say exactly
what was assumed.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Iterable

from .spec import SpecValidationError, require as _require

__all__ = [
    "CF_TABLE",
    "CII_RATING_VECTORS",
    "CII_REDUCTION_FACTORS",
    "CII_REFERENCE_LINES",
    "EEDI_REDUCTION_FACTORS",
    "EEDI_REFERENCE_LINES",
    "EEXI_REDUCTION_FACTORS",
    "MARPOL_SHIP_TYPES",
    "CiiResult",
    "EnergyIndexResult",
    "attained_cii",
    "attained_index",
    "cii",
    "cii_rating",
    "cii_required",
    "eedi",
    "eexi",
    "fuel_cf",
    "marpol_ship_type",
    "required_eedi",
    "required_eexi",
]

# ---------------------------------------------------------------------------
# Coefficient tables (every value transcribed from the archived PDFs;
# page anchors are quoted in the AGENTS.md section 5 entry)
# ---------------------------------------------------------------------------

#: MEPC.364(79) §2.2.1 Table (Annex 9 pp.4-5), transcribed verbatim.
#: key -> (display name, C_F in t-CO2/t-fuel)
CF_TABLE: dict[str, tuple[str, float]] = {
    "diesel_gas_oil": ("Diesel/Gas Oil (ISO 8217 DMX-DMB)", 3.206),
    "lfo": ("Light Fuel Oil (ISO 8217 RMA-RMD)", 3.151),
    "hfo": ("Heavy Fuel Oil (ISO 8217 RME-RMK)", 3.114),
    "lpg_propane": ("Liquefied Petroleum Gas - Propane", 3.000),
    "lpg_butane": ("Liquefied Petroleum Gas - Butane", 3.030),
    "ethane": ("Ethane", 2.927),
    "lng": ("Liquefied Natural Gas (LNG)", 2.750),
    "methanol": ("Methanol", 1.375),
    "ethanol": ("Ethanol", 1.913),
}

#: MEPC.328(76) Reg 24 Table 2, transcribed verbatim (NOTES.md §4).
#: key -> (a, b_cap, c); reference line = a * min(Capacity, b_cap)^(-c)
#: with b_cap None meaning "no cap" (b is the capacity itself).
EEDI_REFERENCE_LINES: dict[str, tuple[float, float | None, float]] = {
    "bulk_carrier": (961.79, 279_000.0, 0.477),
    "combination_carrier": (1_219.00, None, 0.488),
    "container_ship": (174.22, None, 0.201),
    "cruise_passenger_non_conventional": (170.84, None, 0.214),
    "gas_carrier": (1_120.00, None, 0.456),
    "general_cargo": (107.48, None, 0.216),
    "lng_carrier": (2_253.7, None, 0.474),
    "refrigerated_cargo": (227.01, None, 0.244),
    "ro_ro_cargo": (1_405.15, None, 0.498),
    "ro_ro_cargo_vehicle": (1_686.17, 17_000.0, 0.471),
    "ro_ro_passenger": (752.16, 10_000.0, 0.381),
    "tanker": (1_218.80, None, 0.488),
}

#: MEPC.328(76) Reg 24 Table 1 -- BULK CARRIER rows only (declared
#: scope); other types are refused by required_eedi/required_eexi.
#: Each row: (capacity_lo, capacity_hi, X_phase2, X_phase3); X is a
#: float, or a (lo_value, hi_value) pair linearly interpolated across
#: the size band; None = no required EEDI applies (n/a).
EEDI_REDUCTION_FACTORS: dict[
    str, tuple[tuple[float, float | None, Any, Any], ...]
] = {
    "bulk_carrier": (
        (20_000.0, None, 20.0, 30.0),
        (10_000.0, 20_000.0, (0.0, 20.0), (0.0, 30.0)),
    ),
}

#: MEPC.328(76) Reg 25 Table 3 -- BULK CARRIER rows only (declared).
#: Each row: (capacity_lo, capacity_hi, Y); Y is a float or a
#: (lo_value, hi_value) pair linearly interpolated across the band.
EEXI_REDUCTION_FACTORS: dict[
    str, tuple[tuple[float, float | None, Any], ...]
] = {
    "bulk_carrier": (
        (200_000.0, None, 15.0),
        (20_000.0, 200_000.0, 20.0),
        (10_000.0, 20_000.0, (0.0, 20.0)),
    ),
}

#: MEPC.353(78) G2 Table 1 -- key -> (a, c, capacity_cap, cap_mode).
#: The printed Capacity column is not always the ship's own capacity:
#: bulk carriers >=279,000 DWT use 279,000 (an upper clamp) and LNG
#: carriers <65,000 DWT use 65,000 (a lower clamp, because the printed
#: row is keyed at 65,000).  cap_mode is "min", "max" or None.
CII_REFERENCE_LINES: dict[str, tuple[float, float, float | None, str | None]] = {
    "bulk_carrier": (4_745.0, 0.622, 279_000.0, "min"),
    "gas_carrier_large": (14_405e7, 2.071, None, None),
    "gas_carrier_small": (8_104.0, 0.639, None, None),
    "tanker": (5_247.0, 0.610, None, None),
    "container_ship": (1_984.0, 0.489, None, None),
    "general_cargo_large": (31_948.0, 0.792, None, None),
    "general_cargo_small": (588.0, 0.3885, None, None),
    "refrigerated_cargo": (4_600.0, 0.557, None, None),
    "combination_carrier": (5_119.0, 0.622, None, None),
    "lng_carrier_large": (9.827, 0.000, None, None),
    "lng_carrier_mid": (14_479e10, 2.673, None, None),
    "lng_carrier_small": (14_779e10, 2.673, 65_000.0, "max"),
}

#: MEPC.354(78) G4 Table 1 -- exp(d1..d4) per ship-type family.
CII_RATING_VECTORS: dict[str, tuple[float, float, float, float]] = {
    "bulk_carrier": (0.86, 0.94, 1.06, 1.18),
    "gas_carrier_large": (0.81, 0.91, 1.12, 1.44),
    "gas_carrier_small": (0.85, 0.95, 1.06, 1.25),
    "tanker": (0.82, 0.93, 1.08, 1.19),
    "container_ship": (0.83, 0.94, 1.07, 1.19),
    "general_cargo": (0.83, 0.94, 1.06, 1.19),
    "refrigerated_cargo": (0.78, 0.91, 1.07, 1.20),
    "combination_carrier": (0.87, 0.96, 1.06, 1.14),
    "lng_carrier_large": (0.89, 0.98, 1.06, 1.13),
    "lng_carrier_small": (0.78, 0.92, 1.10, 1.37),
}

#: MEPC.338(76) G3 Table 1 -- annual reduction factor Z (%).
CII_REDUCTION_FACTORS: dict[int, float] = {
    2023: 5.0,
    2024: 7.0,
    2025: 9.0,
    2026: 11.0,
}

#: MARPOL Annex VI families this module carries a reference line for.
MARPOL_SHIP_TYPES: tuple[str, ...] = tuple(EEDI_REFERENCE_LINES)

#: The families whose CII reference line / rating vector is registered
#: with a DWT capacity (GT-based types are refused, see docstring).
_CII_DWT_FAMILIES: tuple[str, ...] = (
    "bulk_carrier",
    "gas_carrier",
    "tanker",
    "container_ship",
    "general_cargo",
    "refrigerated_cargo",
    "combination_carrier",
    "lng_carrier",
)

_FUEL_ALIASES: dict[str, str] = {
    "hfo": "hfo",
    "heavy_fuel_oil": "hfo",
    "rmk": "hfo",
    "lfo": "lfo",
    "light_fuel_oil": "lfo",
    "mdo": "diesel_gas_oil",
    "mgo": "diesel_gas_oil",
    "dgo": "diesel_gas_oil",
    "diesel": "diesel_gas_oil",
    "gas_oil": "diesel_gas_oil",
    "lng": "lng",
    "methanol": "methanol",
    "ethanol": "ethanol",
    "lpg": "lpg_propane",
    "propane": "lpg_propane",
    "butane": "lpg_butane",
    "ethane": "ethane",
}

_TYPE_ALIASES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("bulk_carrier", ("bulk_carrier", "ore_carrier")),
    ("tanker", ("tanker", "vlcc", "aframax", "handy", "bitumen")),
    ("container_ship", ("container", "teu")),
    ("general_cargo", ("general_cargo", "multipurpose")),
    ("lng_carrier", ("lng_carrier",)),
    ("gas_carrier", ("lpg_carrier", "gas_carrier")),
    ("ro_ro_passenger", ("pax_ro_ro", "ro_ro_passenger")),
    ("ro_ro_cargo_vehicle", ("vehicle_carrier",)),
    ("ro_ro_cargo", ("ro_ro",)),
    ("cruise_passenger_non_conventional", ("cruise",)),
    ("refrigerated_cargo", ("reefer", "refrigerated")),
    ("combination_carrier", ("combination",)),
)


# ---------------------------------------------------------------------------
# Input resolution
# ---------------------------------------------------------------------------


def marpol_ship_type(ship_type: str) -> str:
    """Resolve a task-book ship type onto the MARPOL Annex VI family.

    Accepts the family ids themselves (``tanker``, ``bulk_carrier``, ...)
    and the design-registry ids OpenHull already knows (``panamax_tanker``,
    ``container_2000_4000teu``, ``lpg_carrier`` ...).  Unknown families are
    refused: the EEDI/CII reference lines only exist for the categories
    of MARPOL Annex VI Reg 2, and inventing one would be a guess.
    """
    key = str(ship_type or "").strip().casefold().replace("-", "_").replace(" ", "_")
    if key in EEDI_REFERENCE_LINES:
        return key
    for canonical, needles in _TYPE_ALIASES:
        if any(needle in key for needle in needles):
            return canonical
    raise SpecValidationError(
        "ship_type", ship_type,
        "a MARPOL Annex VI ship-type family "
        f"({', '.join(MARPOL_SHIP_TYPES)}) or a task-book type that "
        "maps onto one",
        "the EEDI/CII reference lines and reduction tables exist only "
        "for the ship categories of MARPOL Annex VI regulation 2; a "
        "family outside that list (tug, barge, twin-hull craft ...) has "
        "no required EEDI/CII under the convention, and this module "
        "will not invent a reference line for it. Give a mapped type "
        "or run the energy module only for a ship that falls in scope.",
    )


def fuel_cf(fuel: str) -> tuple[str, float]:
    """Resolve a fuel name to (key, C_F), or refuse with the table list."""
    key = str(fuel or "").strip().casefold().replace("-", "_").replace(" ", "_")
    resolved = _FUEL_ALIASES.get(key)
    if resolved is None:
        raise SpecValidationError(
            "energy.fuel", fuel,
            f"one of {', '.join(sorted(CF_TABLE))}",
            "the carbon conversion factor C_F must come from the "
            "MEPC.364(79) §2.2.1 table (transcribed in the knowledge "
            "base); an unknown fuel has no whitelisted C_F, and "
            "inventing one would silently move the whole CO2 balance. "
            "Give one of the listed fuel keys (aliases such as mdo, "
            "mgo, rm k-style names resolve to the table rows).",
        )
    return resolved, CF_TABLE[resolved][1]


def _positive(name: str, value: float, unit: str, what: str) -> float:
    _require(
        isinstance(value, (int, float)) and math.isfinite(value) and value > 0.0,
        name, value, f"> 0 {unit}", f"{what} must be a finite, positive value.",
    )
    return float(value)


def _non_negative(name: str, value: float, unit: str, what: str) -> float:
    _require(
        isinstance(value, (int, float)) and math.isfinite(value) and value >= 0.0,
        name, value, f">= 0 {unit}", f"{what} must be finite and non-negative.",
    )
    return float(value)


def _pick_reduction(
    rows: tuple[tuple[float, float | None, Any, Any], ...],
    capacity: float,
    column: int,
    label: str,
    ship_type: str,
) -> float:
    """Pick and interpolate one reduction factor from a size-banded table."""
    for lo, hi, *values in rows:
        in_band = capacity >= lo and (hi is None or capacity < hi)
        if not in_band:
            continue
        value = values[column - 2] if len(values) > column - 2 else None
        if value is None:
            raise SpecValidationError(
                f"{label}.capacity", capacity,
                f"a size with a required {label} value",
                f"the Reg 24/25 table prints n/a (no required {label}) for "
                f"'{ship_type}' at this capacity: the convention does not "
                "apply a design index to this size, so there is nothing to "
                "compare against. The module refuses rather than inventing "
                "a reduction factor.",
            )
        if isinstance(value, tuple):
            lo_value, hi_value = value
            span = (hi if hi is not None else lo) - lo
            frac = 0.0 if span <= 0 else (capacity - lo) / span
            value = lo_value + frac * (hi_value - lo_value)
        return float(value)
    raise SpecValidationError(
        f"{label}.capacity", capacity,
        f"a capacity covered by the Reg 24/25 table for '{ship_type}'",
        f"the transcribed {label} reduction table has no row for this "
        "capacity; the convention's bands begin at 10,000 DWT for bulk "
        "carriers (or the type has no row registered yet). Refusing "
        "rather than extrapolating a regulatory reduction factor.",
    )


# ---------------------------------------------------------------------------
# The shared attained-index kernel
# ---------------------------------------------------------------------------


def attained_index(
    *,
    p_me_kw: float,
    sfc_me_g_per_kwh: float,
    cf_me: float,
    p_ae_kw: float,
    sfc_ae_g_per_kwh: float,
    cf_ae: float,
    capacity_t: float,
    v_ref_kn: float,
    f_j_product: float = 1.0,
    f_i: float = 1.0,
    f_c: float = 1.0,
    f_l: float = 1.0,
    f_w: float = 1.0,
    f_m: float = 1.0,
    p_pti_kw: float = 0.0,
    p_ae_eff_kw: float = 0.0,
    p_eff_kw: float = 0.0,
) -> dict[str, float]:
    """One evaluation of the EEDI/EEXI formula skeleton.

    Returns the total (g CO2/(t*nm)) plus every numerator/denominator
    term, so a calculation book can show the substitution line by line.
    """
    _positive("p_me_kw", p_me_kw, "kW", "main-engine power at the EEDI point")
    _positive("sfc_me_g_per_kwh", sfc_me_g_per_kwh, "g/kWh", "main-engine SFC")
    _positive("cf_me", cf_me, "t-CO2/t-fuel", "main-engine C_F")
    _non_negative("p_ae_kw", p_ae_kw, "kW", "auxiliary-engine power")
    _positive("sfc_ae_g_per_kwh", sfc_ae_g_per_kwh, "g/kWh", "auxiliary SFC")
    _positive("cf_ae", cf_ae, "t-CO2/t-fuel", "auxiliary C_F")
    _positive("capacity_t", capacity_t, "t", "Capacity (deadweight)")
    _positive("v_ref_kn", v_ref_kn, "kn", "reference speed")
    for name, value in (
        ("f_j_product", f_j_product), ("f_i", f_i), ("f_c", f_c),
        ("f_l", f_l), ("f_w", f_w), ("f_m", f_m),
    ):
        _positive(name, value, "-", "a correction factor")
    _non_negative("p_pti_kw", p_pti_kw, "kW", "shaft-motor power P_PTI")
    _non_negative("p_ae_eff_kw", p_ae_eff_kw, "kW", "innovative auxiliary power")
    _non_negative("p_eff_kw", p_eff_kw, "kW", "innovative mechanical power")

    main_term = f_j_product * p_me_kw * sfc_me_g_per_kwh * cf_me
    aux_term = p_ae_kw * sfc_ae_g_per_kwh * cf_ae
    pti_term = (f_j_product * p_pti_kw - p_ae_eff_kw) * sfc_ae_g_per_kwh * cf_ae
    eff_term = p_eff_kw * sfc_me_g_per_kwh * cf_me
    numerator = main_term + aux_term + pti_term - eff_term
    denominator = f_i * f_c * f_l * capacity_t * f_w * v_ref_kn * f_m
    _require(
        numerator > 0.0, "attained_index", numerator, "a positive numerator",
        "the (gear-constrained) corrections cannot drive the CO2 mass to "
        "zero or negative; check the P_eff / P_AEeff values against the "
        "installed power.",
    )
    return {
        "total_g_per_t_nm": numerator / denominator,
        "main_term_g_per_h": main_term,
        "aux_term_g_per_h": aux_term,
        "pti_term_g_per_h": pti_term,
        "eff_term_g_per_h": eff_term,
        "numerator_g_per_h": numerator,
        "denominator_t_nm_per_h": denominator,
        "f_j_product": f_j_product,
        "f_i": f_i, "f_c": f_c, "f_l": f_l, "f_w": f_w, "f_m": f_m,
    }


def _reference_line_eedi(family: str, capacity_t: float) -> float:
    a, b_cap, c = EEDI_REFERENCE_LINES[family]
    b = capacity_t if b_cap is None else min(capacity_t, b_cap)
    return a * b ** (-c)


def required_eedi(
    *, ship_type: str, capacity_t: float, phase: int = 3
) -> dict[str, float | str]:
    """Required EEDI = (1 - X/100) * a * b^(-c) (MEPC.328(76) Reg 24)."""
    family = marpol_ship_type(ship_type)
    rows = EEDI_REDUCTION_FACTORS.get(family)
    if rows is None:
        raise SpecValidationError(
            "energy.ship_type", ship_type,
            "a ship type whose Reg 24 Table 1 rows are transcribed",
            f"the required-EEDI reduction factors are transcribed for "
            f"bulk carriers only (the project's calibrated type); "
            f"'{family}' has no registered X rows yet. Add them to "
            "EEDI_REDUCTION_FACTORS from Reg 24 Table 1 before using "
            "required EEDI for this type -- the module refuses rather "
            "than guessing a regulatory reduction.",
        )
    _require(phase in (2, 3), "energy.phase", phase, "phase 2 or 3",
             "the implemented phases are 2 (2020-2024) and 3 (2022.4 "
             "onwards); earlier phases belong to history and the "
             "2025 variants are not transcribed.")
    column = 2 if phase == 2 else 3
    x = _pick_reduction(rows, capacity_t, column, "EEDI", family)
    reference = _reference_line_eedi(family, capacity_t)
    return {
        "reference_line": reference,
        "reduction_percent": x,
        "required": reference * (1.0 - x / 100.0),
    }


def required_eexi(*, ship_type: str, capacity_t: float) -> dict[str, float | str]:
    """Required EEXI = (1 - Y/100) * EEDI reference line (Reg 25)."""
    family = marpol_ship_type(ship_type)
    rows = EEXI_REDUCTION_FACTORS.get(family)
    if rows is None:
        raise SpecValidationError(
            "energy.ship_type", ship_type,
            "a ship type whose Reg 25 Table 3 rows are transcribed",
            f"the required-EEXI reduction factors are transcribed for "
            f"bulk carriers only; '{family}' has no registered Y rows "
            "yet. Add them from Reg 25 Table 3 before using required "
            "EEXI for this type.",
        )
    y = _pick_reduction(rows, capacity_t, 2, "EEXI", family)
    reference = _reference_line_eedi(family, capacity_t)
    return {
        "reference_line": reference,
        "reduction_percent": y,
        "required": reference * (1.0 - y / 100.0),
    }


# ---------------------------------------------------------------------------
# Result containers
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class EnergyIndexResult:
    """One attained-vs-required evaluation (EEDI or EEXI)."""

    label: str
    attained_g_per_t_nm: float
    required_g_per_t_nm: float | None
    reduction_percent: float | None
    reference_line_g_per_t_nm: float | None
    compliant: bool | None
    terms: dict[str, float]
    declarations: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "label": self.label,
            "attained_g_per_t_nm": float(self.attained_g_per_t_nm),
            "required_g_per_t_nm": (
                None if self.required_g_per_t_nm is None
                else float(self.required_g_per_t_nm)
            ),
            "reduction_percent": (
                None if self.reduction_percent is None
                else float(self.reduction_percent)
            ),
            "reference_line_g_per_t_nm": (
                None if self.reference_line_g_per_t_nm is None
                else float(self.reference_line_g_per_t_nm)
            ),
            "compliant": self.compliant,
            "terms": {k: float(v) for k, v in self.terms.items()},
            "declarations": dict(self.declarations),
        }


@dataclass(frozen=True)
class CiiResult:
    """One annual CII evaluation with the A-E rating."""

    attained_g_per_dwt_nm: float
    required_g_per_dwt_nm: float
    year: int
    z_percent: float
    reference_line_g_per_dwt_nm: float
    boundaries: dict[str, float]
    rating: str
    terms: dict[str, float]
    declarations: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "attained_g_per_dwt_nm": float(self.attained_g_per_dwt_nm),
            "required_g_per_dwt_nm": float(self.required_g_per_dwt_nm),
            "year": int(self.year),
            "z_percent": float(self.z_percent),
            "reference_line_g_per_dwt_nm": float(
                self.reference_line_g_per_dwt_nm
            ),
            "boundaries": {k: float(v) for k, v in self.boundaries.items()},
            "rating": self.rating,
            "terms": {k: float(v) for k, v in self.terms.items()},
            "declarations": dict(self.declarations),
        }


# ---------------------------------------------------------------------------
# Public EEDI / EEXI entries
# ---------------------------------------------------------------------------


def eedi(
    *,
    ship_type: str,
    capacity_t: float,
    v_ref_kn: float,
    mcr_kw: float,
    sfc_g_per_kwh: float,
    fuel: str,
    auxiliary_kw: float,
    phase: int = 3,
    sfc_auxiliary_g_per_kwh: float | None = None,
    p_pti_kw: float = 0.0,
    p_ae_eff_kw: float = 0.0,
    p_eff_kw: float = 0.0,
    f_j: Iterable[float] = (1.0,),
    f_i: float = 1.0,
    f_c: float = 1.0,
    f_l: float = 1.0,
    f_w: float = 1.0,
    f_m: float = 1.0,
) -> EnergyIndexResult:
    """Attained EEDI vs required EEDI (MEPC.364(79) §2.1 + Reg 24).

    P_ME is 75 % of MCR (no power limitation at the EEDI point).  The
    auxiliary SFC defaults to the main-engine value (the guidelines'
    §2.2.7 has a separate auxiliary SFC; when the caller does not have
    one, the declared default keeps the arithmetic honest and visible).
    """
    fuel_key, cf = fuel_cf(fuel)
    sfc_aux = (
        sfc_g_per_kwh if sfc_auxiliary_g_per_kwh is None
        else sfc_auxiliary_g_per_kwh
    )
    f_j_values = tuple(float(x) for x in f_j)
    _require(
        len(f_j_values) >= 1 and all(x > 0.0 for x in f_j_values),
        "energy.f_j", f_j_values, "at least one positive value",
        "f_j is the product of the ship-specific design elements; with "
        "no correction the guidelines' value is 1.0. A non-positive "
        "factor would erase the main-engine term.",
    )
    f_j_product = math.prod(f_j_values)
    terms = attained_index(
        p_me_kw=0.75 * mcr_kw,
        sfc_me_g_per_kwh=sfc_g_per_kwh,
        cf_me=cf,
        p_ae_kw=auxiliary_kw,
        sfc_ae_g_per_kwh=sfc_aux,
        cf_ae=cf,
        capacity_t=capacity_t,
        v_ref_kn=v_ref_kn,
        f_j_product=f_j_product,
        f_i=f_i, f_c=f_c, f_l=f_l, f_w=f_w, f_m=f_m,
        p_pti_kw=p_pti_kw, p_ae_eff_kw=p_ae_eff_kw, p_eff_kw=p_eff_kw,
    )
    required = required_eedi(
        ship_type=ship_type, capacity_t=capacity_t, phase=phase
    )
    attained = terms["total_g_per_t_nm"]
    declarations = {
        "p_me_kw": 0.75 * float(mcr_kw),
        "p_me_rule": "75 % of MCR (no overridable power limitation)",
        "fuel_key": fuel_key,
        "c_f": cf,
        "sfc_auxiliary_source": (
            "defaulted to the main-engine SFC" if sfc_auxiliary_g_per_kwh
            is None else "caller-provided"
        ),
        "phase": phase,
        "corrections": {
            "f_j_product": f_j_product, "f_i": f_i, "f_c": f_c,
            "f_l": f_l, "f_w": f_w, "f_m": f_m,
        },
        "dual_fuel": "not modelled (single fuel per call)",
    }
    return EnergyIndexResult(
        label="EEDI",
        attained_g_per_t_nm=attained,
        required_g_per_t_nm=float(required["required"]),
        reduction_percent=float(required["reduction_percent"]),
        reference_line_g_per_t_nm=float(required["reference_line"]),
        compliant=attained <= float(required["required"]),
        terms=terms,
        declarations=declarations,
    )


def eexi(
    *,
    ship_type: str,
    capacity_t: float,
    v_ref_kn: float,
    mcr_kw: float,
    sfc_g_per_kwh: float,
    fuel: str,
    auxiliary_kw: float,
    mcr_lim_kw: float | None = None,
    sfc_auxiliary_g_per_kwh: float | None = None,
    p_pti_kw: float = 0.0,
    p_ae_eff_kw: float = 0.0,
    p_eff_kw: float = 0.0,
    f_j: Iterable[float] = (1.0,),
    f_i: float = 1.0,
    f_c: float = 1.0,
    f_l: float = 1.0,
    f_w: float = 1.0,
    f_m: float = 1.0,
) -> EnergyIndexResult:
    """Attained EEXI vs required EEXI (MEPC.350(78) §2.1 + Reg 25).

    P_ME = min(83 % of the limited installed power, 75 % of the
    original MCR) when an overridable shaft/engine power limitation is
    installed; without one it is 75 % of MCR, same as EEDI.
    """
    fuel_key, cf = fuel_cf(fuel)
    sfc_aux = (
        sfc_g_per_kwh if sfc_auxiliary_g_per_kwh is None
        else sfc_auxiliary_g_per_kwh
    )
    f_j_values = tuple(float(x) for x in f_j)
    _require(
        len(f_j_values) >= 1 and all(x > 0.0 for x in f_j_values),
        "energy.f_j", f_j_values, "at least one positive value",
        "f_j is the product of the ship-specific design elements; with "
        "no correction the guidelines' value is 1.0.",
    )
    f_j_product = math.prod(f_j_values)
    seventy_five = 0.75 * float(mcr_kw)
    if mcr_lim_kw is None:
        p_me = seventy_five
        rule = "75 % of MCR (no overridable power limitation)"
    else:
        limited = 0.83 * float(mcr_lim_kw)
        p_me = min(limited, seventy_five)
        rule = (
            "min(83 % of MCR_lim, 75 % of MCR) - overridable power "
            "limitation installed"
        )
    terms = attained_index(
        p_me_kw=p_me,
        sfc_me_g_per_kwh=sfc_g_per_kwh,
        cf_me=cf,
        p_ae_kw=auxiliary_kw,
        sfc_ae_g_per_kwh=sfc_aux,
        cf_ae=cf,
        capacity_t=capacity_t,
        v_ref_kn=v_ref_kn,
        f_j_product=f_j_product,
        f_i=f_i, f_c=f_c, f_l=f_l, f_w=f_w, f_m=f_m,
        p_pti_kw=p_pti_kw, p_ae_eff_kw=p_ae_eff_kw, p_eff_kw=p_eff_kw,
    )
    required = required_eexi(ship_type=ship_type, capacity_t=capacity_t)
    attained = terms["total_g_per_t_nm"]
    declarations = {
        "p_me_kw": p_me,
        "p_me_rule": rule,
        "mcr_lim_kw": mcr_lim_kw,
        "fuel_key": fuel_key,
        "c_f": cf,
        "sfc_auxiliary_source": (
            "defaulted to the main-engine SFC" if sfc_auxiliary_g_per_kwh
            is None else "caller-provided"
        ),
        "corrections": {
            "f_j_product": f_j_product, "f_i": f_i, "f_c": f_c,
            "f_l": f_l, "f_w": f_w, "f_m": f_m,
        },
        "dual_fuel": "not modelled (single fuel per call)",
    }
    return EnergyIndexResult(
        label="EEXI",
        attained_g_per_t_nm=attained,
        required_g_per_t_nm=float(required["required"]),
        reduction_percent=float(required["reduction_percent"]),
        reference_line_g_per_t_nm=float(required["reference_line"]),
        compliant=attained <= float(required["required"]),
        terms=terms,
        declarations=declarations,
    )


# ---------------------------------------------------------------------------
# CII
# ---------------------------------------------------------------------------


def _cii_row(ship_type: str, capacity_t: float) -> str:
    """Pick the G2/G4 row key for a ship type and DWT."""
    family = marpol_ship_type(ship_type)
    if family not in _CII_DWT_FAMILIES:
        raise SpecValidationError(
            "energy.ship_type", ship_type,
            "a CII ship type whose Capacity is deadweight (DWT)",
            f"'{family}' is a GT-capacity type under G1: its CII needs "
            "gross tonnage, and OpenHull has no GT chain. Refusing "
            "rather than substituting DWT for GT (the two are not "
            "interchangeable and would move the rating).",
        )
    if family == "bulk_carrier":
        return "bulk_carrier"
    if family == "gas_carrier":
        return "gas_carrier_large" if capacity_t >= 65_000.0 else "gas_carrier_small"
    if family == "general_cargo":
        return "general_cargo_large" if capacity_t >= 20_000.0 else "general_cargo_small"
    if family == "lng_carrier":
        if capacity_t >= 100_000.0:
            return "lng_carrier_large"
        if capacity_t >= 65_000.0:
            return "lng_carrier_mid"
        return "lng_carrier_small"
    return family


def attained_cii(
    *,
    annual_fuel_t: float,
    fuel: str,
    capacity_t: float,
    annual_distance_nm: float,
) -> dict[str, float]:
    """Attained CII = M / W (G1 §4): M = FC * C_F, W = Capacity * D_t."""
    _positive("energy.annual_fuel_t", annual_fuel_t, "t", "annual fuel mass")
    _positive("energy.annual_distance_nm", annual_distance_nm, "nm",
              "annual distance travelled")
    _positive("capacity_t", capacity_t, "t", "Capacity (deadweight)")
    fuel_key, cf = fuel_cf(fuel)
    co2_g = annual_fuel_t * cf * 1e6
    transport_work = capacity_t * annual_distance_nm
    return {
        "attained_g_per_dwt_nm": co2_g / transport_work,
        "co2_g": co2_g,
        "transport_work_t_nm": transport_work,
        "c_f": cf,
        "fuel_key": fuel_key,  # type: ignore[dict-item]
    }


def cii_required(
    *, ship_type: str, capacity_t: float, year: int = 2025
) -> dict[str, float]:
    """Required CII = (1 - Z/100) * a * Capacity^(-c) (G2 + G3 + Reg 28)."""
    key = _cii_row(ship_type, capacity_t)
    a, c, cap, cap_mode = CII_REFERENCE_LINES[key]
    if cap is None:
        capacity_for_ref = float(capacity_t)
    elif cap_mode == "min":
        capacity_for_ref = min(float(capacity_t), cap)
    else:  # "max"
        capacity_for_ref = max(float(capacity_t), cap)
    reference = a * capacity_for_ref ** (-c)
    if year not in CII_REDUCTION_FACTORS:
        raise SpecValidationError(
            "energy.cii_year", year,
            "2023, 2024, 2025 or 2026",
            "MEPC.338(76) G3 Table 1 sets the annual reduction factor Z "
            "only for 2023-2026; the 2027-2030 rows print '-' (to be "
            "set after the short-term-measure review). Refusing rather "
            "than assuming a future Z.",
        )
    z = CII_REDUCTION_FACTORS[year]
    return {
        "reference_line": reference,
        "z_percent": z,
        "required": reference * (1.0 - z / 100.0),
        "capacity_for_reference": float(capacity_for_ref),
        "row": key,  # type: ignore[dict-item]
    }


def cii_rating(
    *, attained: float, required: float, ship_type: str, capacity_t: float
) -> dict[str, Any]:
    """Assign the A-E rating from the four dd boundaries (G4)."""
    key = _cii_row(ship_type, capacity_t)
    d1, d2, d3, d4 = CII_RATING_VECTORS[key]
    boundaries = {
        "superior": d1 * required,
        "lower": d2 * required,
        "upper": d3 * required,
        "inferior": d4 * required,
    }
    if attained <= boundaries["superior"]:
        rating = "A"
    elif attained <= boundaries["lower"]:
        rating = "B"
    elif attained <= boundaries["upper"]:
        rating = "C"
    elif attained <= boundaries["inferior"]:
        rating = "D"
    else:
        rating = "E"
    return {"boundaries": boundaries, "rating": rating}


def cii(
    *,
    ship_type: str,
    capacity_t: float,
    annual_fuel_t: float,
    fuel: str,
    annual_distance_nm: float,
    year: int = 2025,
) -> CiiResult:
    """Attained vs required annual CII plus the A-E rating."""
    attained = attained_cii(
        annual_fuel_t=annual_fuel_t,
        fuel=fuel,
        capacity_t=capacity_t,
        annual_distance_nm=annual_distance_nm,
    )
    required = cii_required(
        ship_type=ship_type, capacity_t=capacity_t, year=year
    )
    rating = cii_rating(
        attained=attained["attained_g_per_dwt_nm"],
        required=float(required["required"]),
        ship_type=ship_type,
        capacity_t=capacity_t,
    )
    declarations = {
        "year": year,
        "z_percent": float(required["z_percent"]),
        "row": required["row"],
        "capacity_for_reference": float(required["capacity_for_reference"]),
        "fuel_key": attained["fuel_key"],
        "c_f": float(attained["c_f"]),
        "single_fuel": "one fuel per call (multi-fuel DCS reporting not modelled)",
    }
    return CiiResult(
        attained_g_per_dwt_nm=float(attained["attained_g_per_dwt_nm"]),
        required_g_per_dwt_nm=float(required["required"]),
        year=int(year),
        z_percent=float(required["z_percent"]),
        reference_line_g_per_dwt_nm=float(required["reference_line"]),
        boundaries={k: float(v) for k, v in rating["boundaries"].items()},
        rating=str(rating["rating"]),
        terms={
            "co2_g": float(attained["co2_g"]),
            "transport_work_t_nm": float(attained["transport_work_t_nm"]),
        },
        declarations=declarations,
    )
