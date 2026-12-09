"""International tonnage (ITC 1969): gross and net tonnage.

The 1969 International Convention on Tonnage Measurement of Ships is
the statutory basis; the formulas and the three mandatory limits are
implemented exactly as transcribed in Lin Yan (ed.), *Ship Design
Principles*, 4th ed., section 3.5.1, Eqs.(3-30)/(3-31) (book pp.67-69,
visually verified against the scan, 2026-12-09; AGENTS.md section 5):

    GT = K1 * V,            K1 = 0.2 + 0.02 * lg(V)
    NT = K2 * Vc * (4T/3D)^2 + K3 * (N1 + N2/10)
    K2 = 0.2 + 0.021 * lg(Vc)
    K3 = 1.25 * (GT + 10000) / 10000

with (4T/3D)^2 <= 1, K2*Vc*(4T/3D)^2 >= 0.25*GT and NT >= 0.3*GT.
When N1 + N2 < 13 both passenger counts are zero (the book states it,
and the convention's intent is that small passenger numbers do not
earn net-tonnage credit).

Scope boundary: the volumes are DECLARED.  V is the total moulded
enclosed volume after the convention's exemptions (deckhouses, cargo
hatches, exempted open spaces ...); Vc is the total cargo-space volume.
A hull offsets table only carries the underwater body, so the helper
:func:`enclosed_volume_below_deck` extends the top tabulated waterline
WALL-SIDED to the declared tonnage deck and says so in its result -
that is an engineering approximation, never a surveyor's measurement.
The domestic-rule variant (Lin Yan section 3.5.2) is a different
statutory regime and is refused.

No GT chain is invented: the caller owns the measured volumes.
"""

from __future__ import annotations

import math

from .spec import SpecValidationError

__all__ = [
    "enclosed_volume_below_deck",
    "gross_tonnage",
    "net_tonnage",
    "tonnage",
    "tonnage_from_hull",
]


def _require(condition: bool, field: str, value: object,
             allowed: str, reason: str) -> None:
    if not condition:
        raise SpecValidationError(field, value, allowed, reason)


def _finite_positive(value: object, field: str) -> float:
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        raise SpecValidationError(
            field, value, "a finite number > 0",
            f"the tonnage formula reads {field} as a physical length or "
            "volume; a non-numeric value has no reading.",
        ) from None
    _require(math.isfinite(number) and number > 0.0, field, value,
             "finite > 0", f"{field} must be a positive physical quantity.")
    return number


def gross_tonnage(enclosed_volume_m3: float) -> dict:
    """GT = K1 * V with K1 = 0.2 + 0.02 lg V (ITC 1969, Eq.(3-30))."""
    volume = _finite_positive(enclosed_volume_m3, "enclosed_volume_m3")
    k1 = 0.2 + 0.02 * math.log10(volume)
    gt = k1 * volume
    _require(gt > 0.0, "gross_tonnage", gt, "> 0",
             "a positive enclosed volume cannot produce a non-positive GT.")
    return {
        "gt": float(gt),
        "k1": float(k1),
        "enclosed_volume_m3": float(volume),
    }


def net_tonnage(
    *,
    gross_tonnage_value: float,
    cargo_volume_m3: float,
    draft_m: float,
    depth_m: float,
    passengers_small: int = 0,
    passengers_other: int = 0,
) -> dict:
    """NT per ITC 1969 Eq.(3-31) with the three statutory limits.

    Args:
        gross_tonnage_value: GT already computed from the same V.
        cargo_volume_m3: Vc, total cargo-space volume.
        draft_m: T, moulded draft at the assigned load line.
        depth_m: D, moulded depth to the tonnage deck.
        passengers_small: N1, passengers in cabins with at most 8 berths.
        passengers_other: N2, all other passengers.

    Returns:
        The NT and every intermediate quantity, including the three
        caps actually applied.

    K2 itself is NOT capped: the book/convention formula
    ``K2 = 0.2 + 0.021 lg Vc`` runs straight through (Vc = 60 000 m³
    gives 0.300341, not 0.3).  The only caps are the three below: the
    (4T/3D)² ratio, the 0.25·GT cargo floor and the 0.3·GT net floor.
    """
    gt = _finite_positive(gross_tonnage_value, "gross_tonnage")
    vc = float(cargo_volume_m3)
    _require(math.isfinite(vc) and vc > 0.0, "cargo_volume_m3", vc,
             "finite > 0",
             "net tonnage is earned by cargo spaces; a non-positive Vc "
             "has no reading (a ship without cargo spaces has no NT).")
    draft = _finite_positive(draft_m, "draft_m")
    depth = _finite_positive(depth_m, "depth_m")
    for label, value in (("passengers_small", passengers_small),
                         ("passengers_other", passengers_other)):
        _require(isinstance(value, int) and value >= 0, label, value,
                 "an integer >= 0", "passenger counts are whole people.")
    if passengers_small + passengers_other < 13:
        # the book's explicit rule; recorded so the payload shows WHY a
        # declared passenger count did not enter the number
        n1 = 0
        n2 = 0
        passenger_rule = "N1 + N2 < 13 -> both counts zero"
    else:
        n1 = int(passengers_small)
        n2 = int(passengers_other)
        passenger_rule = "counted"

    raw_ratio = (4.0 * draft) / (3.0 * depth)
    ratio_sq = raw_ratio * raw_ratio
    ratio_used = min(ratio_sq, 1.0)
    k2 = 0.2 + 0.021 * math.log10(vc)
    k3 = 1.25 * (gt + 10000.0) / 10000.0

    cargo_term_raw = k2 * vc * ratio_used
    cargo_floor = 0.25 * gt
    cargo_term = max(cargo_term_raw, cargo_floor)
    passenger_term = k3 * (n1 + n2 / 10.0)
    nt_raw = cargo_term + passenger_term
    nt_floor = 0.3 * gt
    nt = max(nt_raw, nt_floor)

    return {
        "nt": float(nt),
        "gt": float(gt),
        "k2": float(k2),
        "k3": float(k3),
        "cargo_volume_m3": float(vc),
        "draft_m": float(draft),
        "depth_m": float(depth),
        "ratio_4t_3d_squared": float(ratio_sq),
        "ratio_used": float(ratio_used),
        "cargo_term_raw": float(cargo_term_raw),
        "cargo_term": float(cargo_term),
        "passenger_term": float(passenger_term),
        "passengers_small": n1,
        "passengers_other": n2,
        "passenger_rule": passenger_rule,
        "nt_raw": float(nt_raw),
        "caps": {
            "ratio_capped": bool(raw_ratio * raw_ratio > 1.0),
            "cargo_floor_0_25_gt_applied": bool(cargo_term_raw < cargo_floor),
            "nt_floor_0_30_gt_applied": bool(nt_raw < nt_floor),
        },
    }


def tonnage(
    *,
    enclosed_volume_m3: float,
    cargo_volume_m3: float | None = None,
    draft_m: float | None = None,
    depth_m: float | None = None,
    passengers_small: int = 0,
    passengers_other: int = 0,
) -> dict:
    """GT, and NT when its four inputs are complete.

    GT alone is a complete result; NT refuses rather than inventing a
    cargo volume or a draft.  The two tonnages are returned together
    with their coefficients so a calculation book can show the
    substitution.
    """
    gross = gross_tonnage(enclosed_volume_m3)
    doc: dict = {"ok": True, **gross, "nt": None}
    if cargo_volume_m3 is None:
        doc["nt_note"] = ("net tonnage needs the cargo-space volume, the "
                          "assigned draft and the moulded depth; GT only")
        return doc
    if draft_m is None or depth_m is None:
        raise SpecValidationError(
            "draft_m/depth_m",
            {"draft_m": draft_m, "depth_m": depth_m},
            "both positive lengths for a net-tonnage request",
            "NT = K2*Vc*(4T/3D)^2 + ...; without T and D the ratio has no "
            "reading. Supply both, or ask for GT only.",
        )
    _require(float(cargo_volume_m3) <= float(enclosed_volume_m3),
             "cargo_volume_m3", cargo_volume_m3,
             "<= enclosed_volume_m3",
             "cargo spaces are part of the enclosed volume; Vc > V is "
             "geometrically impossible.")
    net = net_tonnage(
        gross_tonnage_value=gross["gt"], cargo_volume_m3=cargo_volume_m3,
        draft_m=draft_m, depth_m=depth_m,
        passengers_small=passengers_small,
        passengers_other=passengers_other,
    )
    doc.update(net)
    doc["ok"] = True
    return doc


def enclosed_volume_below_deck(
    table,
    depth_m: float,
) -> dict:
    """Moulded volume below a declared tonnage deck, wall-sided above
    the top tabulated waterline.

    The packaged offsets tables carry the body only up to the design
    waterline.  For a tonne-of-volume survey the space between that
    waterline and the tonnage deck is needed.  This helper integrates
    the tabulated body to the top waterline, then extends the top ring
    WALL-SIDED to ``depth_m`` (the same declared assumption ``b2`` uses
    to close GZ sections at a deck).  The result carries the extension
    volume and a flag, so the caller can see how much of V is
    approximated rather than measured.
    """
    from .hydrostatics import hydrostatics_at, waterplane

    depth = _finite_positive(depth_m, "depth_m")
    top = float(table.waterlines[-1])
    _require(depth >= top, "depth_m", depth, f">= the top waterline {top:.3f} m",
             "the tonnage deck cannot sit below the tabulated body top; "
             "that would be a different (truncated) hull.")
    base = hydrostatics_at(table, top)
    aw_top, _lcf, _ix, _iyf = waterplane(table, top)
    extension = float(aw_top) * (depth - top)
    volume = float(base.displacement_volume) + extension
    return {
        "enclosed_volume_m3": volume,
        "volume_to_top_waterline_m3": float(base.displacement_volume),
        "top_waterline_m": top,
        "wall_sided_extension_m3": float(extension),
        "wall_sided_above_top": bool(depth > top),
        "depth_m": float(depth),
        "waterplane_area_top_m2": float(aw_top),
        "note": ("the volume above the top tabulated waterline is the "
                 "wall-sided extension declared by the caller, not a "
                 "surveyed volume"),
    }


def tonnage_from_hull(
    table,
    *,
    depth_m: float,
    draft_m: float,
    cargo_volume_m3: float | None = None,
    above_deck_volume_m3: float = 0.0,
    passengers_small: int = 0,
    passengers_other: int = 0,
) -> dict:
    """GT/NT from an offsets table plus declared volumes.

    The enclosed volume is the wall-sided body below the tonnage deck
    (:func:`enclosed_volume_below_deck`) plus any declared enclosed
    volume above that deck.  The helper's approximation flags are
    reported alongside the tonnages.
    """
    above = float(above_deck_volume_m3)
    _require(math.isfinite(above) and above >= 0.0,
             "above_deck_volume_m3", above_deck_volume_m3,
             "finite >= 0",
             "enclosed volume above the tonnage deck is an additive "
             "volume; a negative addition is unphysical.")
    body = enclosed_volume_below_deck(table, depth_m)
    total = body["enclosed_volume_m3"] + above
    doc = tonnage(
        enclosed_volume_m3=total,
        cargo_volume_m3=cargo_volume_m3,
        draft_m=draft_m, depth_m=depth_m,
        passengers_small=passengers_small,
        passengers_other=passengers_other,
    )
    doc["volume_breakdown"] = {
        "body_below_deck_m3": body["enclosed_volume_m3"],
        "above_deck_m3": above,
        "total_m3": total,
        "wall_sided_extension_m3": body["wall_sided_extension_m3"],
        "wall_sided_above_top": body["wall_sided_above_top"],
    }
    return doc
