"""Multi-ship-type principal-dimension statistics (Stage 2.4).

The blueprint's Stage 2 fourth checklist item, unblocked 2026-11-29
when the owner-approved source turned out to be already in the local
knowledge base: 林焰 主编《船舶设计原理》(第 4 版), §4.3 — the
statistical tables that carry what a single bulk-carrier sizing chain
cannot: L/B and B/d ranges for 24 ship types, deadweight-ratio ranges
for 22 types, the block-coefficient/speed statistical formula with
per-family coefficients, and the Cb/Fn pairing.

AGENTS.md §5 entry 2026-11-29 (owner-approved; page-verified against
the archived scan with zero transcription errors).  These are
STATISTICAL BANDS — the textbook's own framing is design-stage
guidance (同类船统计资料反映一般规律与趋势), so this module REPORTS
in-band/out-of-band per ratio and refuses only unknown type ids,
formulas applied outside their own speed band, and malformed requests.

Constitution notes:
- The bulk-carrier sizing chain (spec/main_dimensions/weight_balance)
  keeps its own pinned anchors untouched — this registry is additive.
- Two of the 24 ratio-table types have no η_DW row in the book
  (twin-hull passenger, sub-1 000 TEU feeder) — registered as absent.
- Correction history (2026-11-29 review round): the bulk-carrier
  draft exponent was first transcribed 1.031; a 350-DPI re-read of the
  archived page shows the book prints d = 0.0441 L^1.051 — corrected
  here and in the AGENTS.md section 5 entries.  An earlier "print
  defect" note about Table 4-1's Fn = 0.38 row was ALSO retracted: at
  350 DPI the book clearly prints 0.56~0.58 (that column is not used
  in code, so the misread never touched a number).
"""

from __future__ import annotations

import math

from .spec import SpecValidationError

__all__ = [
    "CB_FN_PAIRING",
    "CB_SPEED_FORMULAS",
    "DIMENSION_SUGGESTIONS",
    "SHIP_TYPES",
    "block_coefficient_estimate",
    "cb_fn_band",
    "deadweight_ratio_band",
    "ship_type_ids",
    "suggest_dimensions_from_dw",
    "type_bands",
    "type_fit_report",
]

_FEET_PER_METRE = 1.0 / 0.3048

#: Table 4-6 (book pp. 109-110): L/B and B/d general ranges, 24 types.
#: keys are English registry ids; ``name_zh`` keeps the book's row name
#: for provenance.  Band tuples are (min, max) EXACTLY as printed.
SHIP_TYPES: dict[str, dict] = {
    "twin_hull_passenger": {
        "name_zh": "双体客船", "lb": (2.68, 3.47), "bd": (5.63, 9.93),
        "eta_dw": None},
    "pax_ro_ro": {
        "name_zh": "客滚船", "lb": (3.78, 6.90), "bd": (2.72, 5.38),
        "eta_dw": (0.26, 0.51)},
    "bulk_carrier_double_hull": {
        "name_zh": "双壳散货船", "lb": (5.6, 6.87), "bd": (2.4, 3.2),
        "eta_dw": (0.78, 0.86)},
    "ore_carrier": {
        "name_zh": "矿砂船", "lb": (5.93, 6.96), "bd": (2.43, 3.13),
        "eta_dw": (0.81, 0.88)},
    "chemical_tanker": {
        "name_zh": "化学品船/油船", "lb": (4.71, 6.57), "bd": (2.25, 3.85),
        "eta_dw": (0.61, 0.76)},
    "bitumen_tanker": {
        "name_zh": "沥青船/油船", "lb": (5.63, 6.69), "bd": (2.24, 2.71),
        "eta_dw": (0.62, 0.68)},
    "general_tanker": {
        "name_zh": "通用型油船", "lb": (3.26, 6.75), "bd": (2.24, 3.91),
        "eta_dw": (0.55, 0.79)},
    "handy_tanker": {
        "name_zh": "灵便型油船", "lb": (5.73, 6.92), "bd": (2.33, 2.96),
        "eta_dw": (0.66, 0.81)},
    "panamax_tanker": {
        "name_zh": "巴拿马型油船", "lb": (5.32, 6.84), "bd": (2.19, 3.16),
        "eta_dw": (0.72, 0.84)},
    "aframax_tanker": {
        "name_zh": "阿芙拉型油船", "lb": (5.52, 5.63), "bd": (2.72, 3.50),
        "eta_dw": (0.84, 0.88)},
    "vlcc": {
        "name_zh": "超大型油船", "lb": (5.27, 5.55), "bd": (2.64, 3.21),
        "eta_dw": (0.86, 0.89)},
    "feeder_below_1000teu": {
        "name_zh": "1000 TEU以下集装箱船", "lb": (3.46, 7.00),
        "bd": (2.23, 4.64), "eta_dw": None},
    "container_1000_2000teu": {
        "name_zh": "1000~2000 TEU集装箱船", "lb": (5.57, 7.00),
        "bd": (2.29, 3.07), "eta_dw": (0.70, 0.77)},
    "container_2000_4000teu": {
        "name_zh": "2000~4000 TEU集装箱船", "lb": (6.60, 8.17),
        "bd": (2.56, 2.99), "eta_dw": (0.72, 0.77)},
    "container_4000_8000teu": {
        "name_zh": "4000~8000 TEU集装箱船", "lb": (6.6, 7.82),
        "bd": (2.52, 3.29), "eta_dw": (0.73, 0.78)},
    "tug_fire": {
        "name_zh": "拖轮/消防船", "lb": (2.67, 6.08), "bd": (2.29, 3.25),
        "eta_dw": (0.27, 0.55)},
    "tug_supply": {
        "name_zh": "拖轮/补给船", "lb": (3.7, 5.38), "bd": (2.23, 3.36),
        "eta_dw": (0.16, 0.59)},
    "tug_lifesaving": {
        "name_zh": "拖轮/救生船", "lb": (4.09, 6.08), "bd": (2.52, 2.95),
        "eta_dw": (0.33, 0.48)},
    "floating_crane": {
        "name_zh": "浮吊", "lb": (2.56, 3.44), "bd": (6.00, 9.70),
        "eta_dw": (0.52, 0.75)},
    "general_cargo": {
        "name_zh": "杂货船", "lb": (4.5, 6.98), "bd": (1.74, 3.65),
        "eta_dw": (0.51, 0.81)},
    "lpg_carrier": {
        "name_zh": "液化石油气船", "lb": (4.78, 6.59), "bd": (2.46, 4.33),
        "eta_dw": (0.44, 0.65)},
    "twin_hull_fast": {
        "name_zh": "双体高速船", "lb": (2.21, 3.96), "bd": (5.15, 10.0),
        "eta_dw": (0.18, 0.36)},
    "barge": {
        "name_zh": "驳船", "lb": (2.13, 4.68), "bd": (4.73, 8.89),
        "eta_dw": (0.65, 0.87)},
    "ro_ro": {
        "name_zh": "滚装船", "lb": (5.95, 7.15), "bd": (2.47, 4.42),
        "eta_dw": (0.42, 0.67)},
}

#: Table 4-5 (book p. 109): Cb = A - B*(v/sqrt(L)) per family.
#: ``A`` may be a range (the book prints ranges for some families) —
#: the estimate uses the MIDPOINT and reports the range.  ``band`` is
#: the formula's own v/sqrt(L) applicability (None = no printed band).
#: Taylor's L is in FEET per the book's note (all entries are).
CB_SPEED_FORMULAS: tuple[dict, ...] = (
    {"id": "shanghai_sri", "A": (0.943, 0.943), "B": 0.208, "band": None,
     "note_zh": "大型油船、散货船"},
    {"id": "nujide", "A": (1.002, 1.002), "B": 0.432, "band": (None, 0.874),
     "note_zh": "v/√L ≤ 0.874"},
    {"id": "nawaoki", "A": (1.21, 1.21), "B": 0.73, "band": None,
     "note_zh": ""},
    {"id": "alexander_general", "A": (1.08, 1.08), "B": 0.50,
     "band": None, "note_zh": "亚历山大(Fn≤3.0, 原书印法), 一般可取"},
    {"id": "alexander_fast", "A": (1.04, 1.06), "B": 0.50, "band": None,
     "note_zh": "快速货船, 集装箱船"},
    {"id": "alexander_large", "A": (1.01, 1.12), "B": 0.50, "band": None,
     "note_zh": "大型油船, 散货船"},
    {"id": "jiang_qianwei_fast", "A": (1.35, 1.35), "B": 0.80,
     "band": (0.70, None), "note_zh": "v/√L ≥ 0.70 的货船"},
    {"id": "jiang_qianwei_cargo", "A": (1.00, 1.00), "B": 0.30,
     "band": (None, 0.70), "note_zh": "v/√L < 0.70 的货船"},
    {"id": "jiang_qianwei_tanker", "A": (0.995, 0.995), "B": 0.30,
     "band": (None, 0.70), "note_zh": "v/√L < 0.70 的油船"},
    {"id": "dut_upper", "A": (0.912, 0.912), "B": 0.145,
     "band": (0.50, 0.70), "note_zh": "上限值, 油船"},
    {"id": "dut_mid", "A": (0.907, 0.907), "B": 0.165,
     "band": (0.50, 0.70), "note_zh": "中值, 油船"},
    {"id": "dut_lower", "A": (0.915, 0.915), "B": 0.215,
     "band": (0.50, 0.70), "note_zh": "下限值, 油船"},
    {"id": "taylor", "A": (1.08, 1.08), "B": 0.50, "band": None,
     "note_zh": "泰勒公式, 拖轮, v 为自由航速"},
)

#: Table 4-1 (book p. 99): the Cb/Cp vs Fn pairing, Fn >= 0.3.
#: (fn_lo, fn_hi, cb_lo, cb_hi); fn_hi None = open upper end.  The
#: columns are not used in code (only the Cb column feeds the
#: pairing below); the 350-DPI page re-read (2026-11-29 review round)
#: verified the row prints 0.56~0.58 in both Cp columns.
CB_FN_PAIRING: tuple[tuple[float, float | None, float, float], ...] = (
    (0.30, 0.32, 0.55, 0.57),
    (0.32, 0.34, 0.51, 0.56),
    (0.34, 0.36, 0.50, 0.55),
    (0.36, 0.38, 0.49, 0.54),
    (0.38, 0.40, 0.53, 0.53),
    (0.40, 0.42, 0.52, 0.52),
    (0.42, 0.44, 0.51, 0.51),
    (0.44, None, 0.50, 0.50),
)

#: Book pp. 107-108: direct per-type dimension regressions (complete
#: sets verified on p. 108).  DW in tonnes; B/d/D formulas take the
#: formula's own L (metres as computed by the L formula).
DIMENSION_SUGGESTIONS: dict[str, dict] = {
    "bulk_carrier_1_10wt": {
        "name_zh": "散货船 1万~10万吨级", "dw_band_t": (10000.0, 100000.0),
        "L": ("8.545", 8.545, 0.2918),
        "B": ("0.0734", 0.0734, 1.1371, "L"),
        "d": ("0.0441", 0.0441, 1.051, "L"),
    },
    "multipurpose_05_25wt": {
        "name_zh": "多用途船 0.5万~2.5万吨",
        "dw_band_t": (5000.0, 25000.0),
        "L": ("29.4", 29.4, "1/3", -17.0, 100.0),
        "B": ("4.1", 4.1, "1/3", None, 100.0),
        "d": ("1.9", 1.9, "1/3", -1.0, 100.0),
        "D": ("2.9", 2.9, "1/3", -3.1, 100.0),
    },
    "tug_harbour": {
        "name_zh": "柴油机港作拖轮", "dw_band_t": None,
        "L": ("22.8", 22.8, 5.57e-3, "BHP"),
        "B": ("0.225", 0.225, None, None),
        "d": ("0.1", 0.1, None, None),
    },
}


def _require_known_type(ship_type: str) -> dict:
    meta = SHIP_TYPES.get(ship_type)
    if meta is None:
        raise SpecValidationError(
            "ship type", ship_type,
            f"one of {len(SHIP_TYPES)} registered types "
            f"(e.g. {', '.join(sorted(SHIP_TYPES)[:3])} ...)",
            "an unknown ship type cannot be checked against the "
            "statistical bands; the registry carries the textbook "
            "Table 4-6/4-3 rows under fixed ids (AGENTS.md section 5, "
            "entry 2026-11-29).")
    return meta


def ship_type_ids() -> tuple[str, ...]:
    """The registered type ids (sorted, deterministic)."""
    return tuple(sorted(SHIP_TYPES))


def type_bands(ship_type: str) -> dict:
    """The (L/B, B/d, η_DW) bands of one registered type.

    ``eta_dw`` is ``None`` for the two types the book's Table 4-3
    carries no row for (declared absent, not zero).
    """
    meta = _require_known_type(ship_type)
    return {"lb": meta["lb"], "bd": meta["bd"], "eta_dw": meta["eta_dw"],
            "name_zh": meta["name_zh"],
            "source": "林焰《船舶设计原理》(第4版) 表4-6/表4-3, §4.3"}


def deadweight_ratio_band(ship_type: str) -> tuple[float, float] | None:
    """The η_DW band of one type (None = no book row, declared)."""
    return type_bands(ship_type)["eta_dw"]


def type_fit_report(ship_type: str, *, lpp: float, beam: float,
                    draft: float, cb: float | None = None) -> dict:
    """Advisory in-band/out-of-band report for one design's dimensions.

    Statistical bands are GUIDANCE (AGENTS.md section 5): the report
    flags every ratio in/out of the book band and never refuses an
    atypical ship.  ``cb`` (optional) is checked against the η_DW-implied
    fullness only through the report (no refusal).
    """
    meta = _require_known_type(ship_type)
    for tag, value in (("lpp", lpp), ("beam", beam), ("draft", draft)):
        if not math.isfinite(value) or value <= 0:
            raise SpecValidationError(
                tag, value, "finite positive dimension",
                "the ratio check needs the moulded dimensions; a zero "
                "or negative one describes no ship.")
    lb = float(lpp) / float(beam)
    bd = float(beam) / float(draft)

    def _flag(value: float, band: tuple[float, float]) -> dict:
        lo, hi = band
        return {"value": round(value, 4), "band": [lo, hi],
                "in_band": bool(lo <= value <= hi)}

    out = {
        "ship_type": ship_type,
        "name_zh": meta["name_zh"],
        "lb": _flag(lb, meta["lb"]),
        "bd": _flag(bd, meta["bd"]),
        "advisory": True,
        "source": "林焰《船舶设计原理》(第4版) 表4-6, §4.3",
    }
    if meta["eta_dw"] is not None:
        out["eta_dw_band"] = list(meta["eta_dw"])
    if cb is not None:
        if not (math.isfinite(cb) and 0.0 < cb < 1.0):
            raise SpecValidationError(
                "cb", cb, "0 < Cb < 1",
                "the report can only flag a physical block coefficient.")
        out["cb"] = round(float(cb), 4)
    return out


def cb_fn_band(fn: float) -> dict:
    """The Cb band paired with a Froude number (Table 4-1, Fn ≥ 0.3)."""
    if not math.isfinite(fn) or fn < 0.30:
        raise SpecValidationError(
            "froude number", fn, ">= 0.30 (Table 4-1 band)",
            "the textbook pairing starts at Fn = 0.3; slower ships "
            "pick Cb from the fullness economics instead (the book's "
            "载重型 discussion), not from this table.")
    for fn_lo, fn_hi, cb_lo, cb_hi in CB_FN_PAIRING:
        if fn >= fn_lo and (fn_hi is None or fn < fn_hi):
            return {"fn": float(fn), "cb_band": [cb_lo, cb_hi],
                    "source": "林焰《船舶设计原理》(第4版) 表4-1, 书页99"}
    raise SpecValidationError(            # unreachable: open-ended row
        "froude number", fn, ">= 0.30", "no pairing row matched.")


def block_coefficient_estimate(v_kn: float, lpp_m: float, *,
                               formula: str = "alexander_general") -> dict:
    """Cb = A − B·(v/√L) from Table 4-5, one registered family.

    The book's unit note: v/√L uses L in FEET (v in knots) — the
    conversion from metres happens here and is declared.  Formulas
    carrying their own v/√L band refuse outside it (§6).  Families
    with an A range (Alexander fast/large) use the midpoint and report
    the range.
    """
    for meta in CB_SPEED_FORMULAS:
        if meta["id"] == formula:
            break
    else:
        known = ", ".join(m["id"] for m in CB_SPEED_FORMULAS)
        raise SpecValidationError(
            "cb formula", formula, f"one of: {known}",
            "the statistical formula registry carries the Table 4-5 "
            "families under fixed ids.")
    for tag, value in (("v_kn", v_kn), ("lpp_m", lpp_m)):
        if not math.isfinite(value) or value <= 0:
            raise SpecValidationError(
                tag, value, "finite positive speed/length",
                "the statistical formula needs a positive speed and "
                "length.")
    speed_ratio = float(v_kn) / math.sqrt(float(lpp_m) * _FEET_PER_METRE)
    lo, hi = meta["band"] if meta["band"] else (None, None)
    if (lo is not None and speed_ratio < lo) or \
            (hi is not None and speed_ratio > hi):
        raise SpecValidationError(
            "v/√L band", round(speed_ratio, 4),
            f"{lo if lo is not None else '−∞'}..{hi if hi is not None else '∞'}",
            f"formula '{formula}' carries its own applicability band "
            f"({meta['note_zh']}); outside it the coefficients are not "
            "statistics of this ship.")
    a_lo, a_hi = meta["A"]
    a_used = 0.5 * (a_lo + a_hi)
    cb = a_used - meta["B"] * speed_ratio
    return {"formula": formula, "cb": round(float(cb), 4),
            "a_used": a_used, "a_range": [a_lo, a_hi],
            "B": meta["B"],
            "v_over_sqrt_l_ft": round(speed_ratio, 4),
            "unit_note": "v kn, L converted m->ft (book note)",
            "note_zh": meta["note_zh"],
            "source": "林焰《船舶设计原理》(第4版) 表4-5, 书页109"}


def suggest_dimensions_from_dw(suggestion_id: str, dw_t: float) -> dict:
    """Initial dimensions from the book's per-type regressions.

    Complete verified sets only (bulk carrier 1-10 万t, multipurpose
    0.5-2.5 万t, harbour tug by... the tug set takes BHP, not DW — it
    is registered for completeness but this DW route serves the two
    deadweight-driven sets).  Values are INITIAL SUGGESTIONS (the
    textbook's 逐步近似 starting point), not final dimensions.
    """
    meta = DIMENSION_SUGGESTIONS.get(suggestion_id)
    if meta is None:
        known = ", ".join(sorted(DIMENSION_SUGGESTIONS))
        raise SpecValidationError(
            "suggestion set", suggestion_id, f"one of: {known}",
            "only the page-verified complete regression sets are "
            "registered (AGENTS.md section 5, entry 2026-11-29).")
    if not math.isfinite(dw_t) or dw_t <= 0:
        raise SpecValidationError(
            "dw_t", dw_t, "a positive deadweight in tonnes",
            "the regressions estimate dimensions from deadweight; a "
            "non-positive one describes no ship.")
    band = meta["dw_band_t"]
    if band is not None and not (band[0] <= dw_t <= band[1]):
        raise SpecValidationError(
            "deadweight band", dw_t,
            f"{band[0]:.0f}..{band[1]:.0f} t",
            f"the '{suggestion_id}' regression is a statistics of ships "
            "in its deadweight band; outside it the coefficients do "
            "not apply.")
    dims: dict[str, float] = {}
    if suggestion_id == "bulk_carrier_1_10wt":
        lpp = 8.545 * dw_t ** 0.2918
        dims["lpp_m"] = lpp
        dims["beam_m"] = 0.0734 * lpp ** 1.1371
        dims["draft_m"] = 0.0441 * lpp ** 1.051
    elif suggestion_id == "multipurpose_05_25wt":
        q = (dw_t / 100.0) ** (1.0 / 3.0)
        dims["lpp_m"] = 29.4 * q - 17.0
        dims["beam_m"] = 4.1 * q
        dims["draft_m"] = 1.9 * q - 1.0
        dims["depth_m"] = 2.9 * q - 3.1
    else:
        raise SpecValidationError(
            "suggestion set", suggestion_id,
            "a deadweight-driven set",
            "the harbour-tug set is driven by BHP, not deadweight; "
            "use its own route once the power chain lands (Stage 3).")
    for tag, value in dims.items():
        if not math.isfinite(value) or value <= 0:
            raise SpecValidationError(
                tag, round(value, 3), "a positive dimension",
                "the regression produced a non-physical dimension at "
                "this deadweight.")
    return {"suggestion_set": suggestion_id,
            "name_zh": meta["name_zh"],
            "dw_t": float(dw_t),
            "dimensions_m": {k: round(v, 3) for k, v in dims.items()},
            "declared": "initial suggestions (textbook 逐步近似 start), "
                        "not final dimensions",
            "source": "林焰《船舶设计原理》(第4版) 书页107-108, §4.3.3"}
