"""Floodable length from the tangent limit-damage waterlines.

Source: Sheng Zhenbang & Liu Yingzhong, *Ship Theory*, vol. 1, 2nd ed.,
sections 6-4/6-5 (book pp.133-137, margin line and Eq.(6-2) visually
verified against the scanned original, 2026-12-09; AGENTS.md section 5).

The method implemented here is the book's:

* the margin line is the bulkhead-deck edge minus 76 mm;
* a limit-damage waterline is a plane tangent to the margin line and
  below it everywhere (Eq.(6-2)'s ``grad1`` and ``M1`` are integrated
  under that plane);
* the lost buoyancy is ``v_i = grad1 - grad`` and its longitudinal
  centre is ``x_i = (M1 - M) / v_i`` (Eq.(6-2));
* the compartment holding that lost buoyancy is found from the
  section-area curve under the margin line: a length ``l`` whose gross
  volume equals ``v_i / mu`` and whose centroid is ``x_i``;
* the permissible length is ``l * F`` when a subdivision factor is
  declared (the factor itself is statutory; the book only gives the
  one/two/three-compartment ranges, so it is never derived here).

The tabulated offsets stop at the design waterline.  The sections above
that waterline are closed WALL-SIDED to the declared deck profile (the
same declared assumption ``b2`` uses to close GZ sections).  This is
reported in every result; a deck profile that dips below the tabulated
top is refused, not extrapolated.

A flat deck produces ONE tangent waterline (the horizontal one), so the
result is a single floodable length plus the end-limited cases - the
full l(x) fan needs a sheer/deck profile, which the caller must supply.
"""

from __future__ import annotations

import math

import numpy as np

from .spec import SpecValidationError

__all__ = ["floodable_length"]

_MARGIN_MM = 76.0


def _require(ok: bool, field: str, value: object, allowed: str,
             reason: str) -> None:
    if not ok:
        raise SpecValidationError(field, value, allowed, reason)


def _section_area(row: np.ndarray, waterlines: np.ndarray, z: float) -> float:
    """One station's immersed area up to ``z``, wall-sided above the top
    tabulated waterline.  Piecewise-linear exact integration."""
    if z <= 0.0:
        return 0.0
    total = 0.0
    for i in range(waterlines.size - 1):
        z0 = float(waterlines[i])
        z1 = float(waterlines[i + 1])
        if z <= z0:
            break
        zz = min(float(z), z1)
        y0 = float(row[i])
        if zz >= z1:
            y1 = float(row[i + 1])
        else:
            y1 = y0 + (float(row[i + 1]) - y0) * (zz - z0) / (z1 - z0)
        total += 0.5 * (y0 + y1) * (zz - z0)
    top = float(waterlines[-1])
    if z > top:
        total += float(row[-1]) * (z - top)
    return 2.0 * total


def _integrate(values: np.ndarray, x: np.ndarray) -> float:
    """Simpson when the grid is uniform and odd, trapezoid otherwise."""
    from .hydrostatics import simpson

    if values.size >= 3 and values.size % 2 == 1:
        dx = float(x[1] - x[0])
        if np.allclose(np.diff(x), dx, rtol=0.0, atol=1e-9):
            return float(simpson(values, dx))
    return _trapezoid(values, x)


def _trapezoid(y: np.ndarray, x: np.ndarray) -> float:
    return float(np.sum(0.5 * (y[1:] + y[:-1]) * np.diff(x)))


def _cumulative(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    seg = 0.5 * (y[1:] + y[:-1]) * np.diff(x)
    return np.concatenate(([0.0], np.cumsum(seg)))


def _deck_curve(table, depth_m: float | None,
                deck_profile) -> tuple[np.ndarray, np.ndarray]:
    x = np.asarray(table.stations, dtype=float)
    if deck_profile is None:
        _require(depth_m is not None, "depth_m", None,
                 "the moulded deck height in m, or a deck profile",
                 "the margin line needs a deck; pass --deck-height or a "
                 "deck profile.")
        z_deck = np.full_like(x, float(depth_m))
    else:
        profile = np.asarray(deck_profile, dtype=float)
        _require(profile.ndim == 2 and profile.shape[1] == 2
                 and profile.shape[0] >= 2,
                 "deck_profile", deck_profile.shape if profile.ndim else None,
                 "an (N, 2) array of (x_m, z_deck_m) points",
                 "the deck profile is a polyline along the length.")
        xp = profile[:, 0]
        zp = profile[:, 1]
        _require(np.all(np.diff(xp) > 0.0), "deck_profile.x", xp.tolist(),
                 "strictly increasing x",
                 "the deck profile must be single-valued along the length.")
        _require(xp[0] <= x[0] and xp[-1] >= x[-1],
                 "deck_profile.x", (float(xp[0]), float(xp[-1])),
                 f"covering [0, {float(x[-1]):.3f}] m",
                 "the profile must span the hull's stations.")
        z_deck = np.interp(x, xp, zp)
    z_margin = z_deck - _MARGIN_MM / 1000.0
    top = float(table.waterlines[-1])
    _require(np.all(z_margin >= top - 1e-9),
             "deck/margin line", float(z_margin.min()),
             f"at or above the tabulated hull top {top:.3f} m",
             "the margin line dips below the tabulated body; the hull "
             "above the top waterline is not in the table, so the "
             "wall-sided closure cannot reach it.")
    return x, z_margin


def _compartment(x: np.ndarray, area_margin: np.ndarray,
                 target_volume: float, target_centroid: float) -> dict:
    """Find [a, b] with the target gross volume and centroid."""
    total = float(_trapezoid(area_margin, x))
    if target_volume >= total:
        return {
            "a_m": float(x[0]), "b_m": float(x[-1]),
            "length_m": float(x[-1] - x[0]),
            "gross_volume_m3": total,
            "centroid_m": float(_trapezoid(area_margin * x, x) / total),
            "end_limited": True,
            "whole_ship_below_limit": True,
        }

    dens_x = np.linspace(float(x[0]), float(x[-1]), 1201)
    dens_a = np.interp(dens_x, x, area_margin)
    cum_v = _cumulative(dens_x, dens_a)
    cum_m = _cumulative(dens_x, dens_a * dens_x)

    def solve_at(a_left: float) -> tuple[float, float, float]:
        va = float(np.interp(a_left, dens_x, cum_v))
        ma = float(np.interp(a_left, dens_x, cum_m))
        vb = va + target_volume
        b_right = float(np.interp(vb, cum_v, dens_x))
        mb = float(np.interp(b_right, dens_x, cum_m))
        volume_actual = float(np.interp(b_right, dens_x, cum_v)) - va
        if volume_actual <= 1e-12:
            centroid = float(x[-1])
        else:
            centroid = (mb - ma) / volume_actual
        return b_right, centroid, a_left

    a_max = float(x[-1]) - 1e-9
    b0, c0, _ = solve_at(float(x[0]))
    if c0 >= target_centroid:
        return {
            "a_m": float(x[0]), "b_m": b0,
            "length_m": b0 - float(x[0]),
            "gross_volume_m3": target_volume,
            "centroid_m": c0, "end_limited": True,
            "whole_ship_below_limit": False,
        }
    b1, c1, _ = solve_at(a_max)
    if c1 <= target_centroid:
        a1 = float(np.interp(
            float(np.interp(float(x[-1]), dens_x, cum_v)) - target_volume,
            cum_v, dens_x))
        return {
            "a_m": a1, "b_m": float(x[-1]),
            "length_m": float(x[-1]) - a1,
            "gross_volume_m3": target_volume,
            "centroid_m": c1, "end_limited": True,
            "whole_ship_below_limit": False,
        }

    lo, hi = float(x[0]), a_max
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        _b, c_mid, _a = solve_at(mid)
        if c_mid < target_centroid:
            lo = mid
        else:
            hi = mid
    a_left = 0.5 * (lo + hi)
    b_right, centroid, _ = solve_at(a_left)
    return {
        "a_m": float(a_left), "b_m": float(b_right),
        "length_m": float(b_right - a_left),
        "gross_volume_m3": target_volume,
        "centroid_m": float(centroid), "end_limited": False,
        "whole_ship_below_limit": False,
    }


def floodable_length(
    table,
    *,
    design_draft_m: float,
    depth_m: float | None = None,
    deck_profile=None,
    permeability: float = 1.0,
    subdivision_factor: float | None = None,
) -> dict:
    """Tonnage-style floodable length from the margin-line tangent fan.

    Args:
        table: offsets grid (stations x waterlines).
        design_draft_m: intact even-keel draft, m (within the grid).
        depth_m: moulded deck-at-side height for a flat deck, m.
        deck_profile: optional (N, 2) deck-at-side polyline; overrides
            ``depth_m`` when given.
        permeability: volume permeability mu in (0, 1]; the compartment's
            GROSS volume is v_i/mu.
        subdivision_factor: optional F in (0, 1]; permissible length =
            l*F.  Statutory, never derived.

    Returns:
        ``records`` (one per tangent limit waterline, with the
        compartment found), the flat-deck ``floodable_length_m`` when
        only one record exists, and the wall-sided declaration.
    """
    draft = float(design_draft_m)
    _require(math.isfinite(draft) and draft > 0.0,
             "design_draft_m", design_draft_m, "finite > 0",
             "the intact draft anchors the lost-buoyancy volume.")
    top = float(table.waterlines[-1])
    _require(draft <= top + 1e-9, "design_draft_m", draft,
             f"<= the top tabulated waterline {top:.3f} m",
             "the table carries the body only to its top waterline.")
    mu = float(permeability)
    _require(math.isfinite(mu) and 0.0 < mu <= 1.0,
             "permeability", permeability, "0 < mu <= 1",
             "the gross compartment volume is v_i/mu; mu outside (0, 1] "
             "has no reading.")
    factor = None
    if subdivision_factor is not None:
        factor = float(subdivision_factor)
        _require(math.isfinite(factor) and 0.0 < factor <= 1.0,
                 "subdivision_factor", subdivision_factor, "0 < F <= 1",
                 "permissible length = l*F; F is the statutory "
                 "subdivision factor and lies in (0, 1].")

    x = np.asarray(table.stations, dtype=float)
    wl = np.asarray(table.waterlines, dtype=float)
    half = np.asarray(table.half_breadths, dtype=float)
    _x, z_margin = _deck_curve(table, depth_m, deck_profile)

    from .hydrostatics import hydrostatics_at

    intact = hydrostatics_at(table, draft)
    grad0 = float(intact.displacement_volume)
    lpp = float(table.lpp)
    xb0 = lpp / 2.0 + float(intact.lcb) / 100.0 * lpp
    m0 = grad0 * xb0

    area_margin = np.array([_section_area(half[i], wl, z_margin[i])
                            for i in range(x.size)])

    # Tangent slopes: the horizontal one always; a deck profile adds its
    # local slopes, each made tangent from below by the minimum intercept.
    slopes = [0.0]
    if deck_profile is not None or np.ptp(z_margin) > 1e-12:
        dz = np.gradient(z_margin, x)
        for value in dz:
            if abs(value) > 1e-9:
                slopes.append(float(value))
    unique: list[float] = []
    for slope in slopes:
        if not any(abs(slope - seen) < 1e-6 for seen in unique):
            unique.append(slope)

    records = []
    for slope in unique:
        intercept = float(np.min(z_margin - slope * x))
        tangent_x = float(x[int(np.argmin(z_margin - slope * x))])
        z_w = intercept + slope * x
        if np.any(z_w > z_margin + 1e-9):
            continue
        areas = np.array([_section_area(half[i], wl, z_w[i])
                          for i in range(x.size)])
        grad1 = _integrate(areas, x)
        m1 = _integrate(areas * x, x)
        v_lost = grad1 - grad0
        if v_lost <= 1e-6:
            continue
        x_centroid = (m1 - m0) / v_lost
        if not (-1e-6 <= x_centroid <= lpp + 1e-6):
            continue
        target = v_lost / mu
        comp = _compartment(x, area_margin, target, x_centroid)
        record = {
            "trim_slope": float(slope),
            "trim_angle_deg": float(math.degrees(math.atan(slope))),
            "tangent_x_m": tangent_x,
            "limit_waterline_intercept_m": intercept,
            "lost_buoyancy_m3": float(v_lost),
            "lost_centroid_m": float(x_centroid),
            "target_gross_volume_m3": float(target),
            **comp,
        }
        if factor is not None:
            record["permissible_length_m"] = float(comp["length_m"] * factor)
        records.append(record)

    _require(bool(records), "floodable length", 0,
             "at least one tangent limit waterline with v_i > 0",
             "the margin line leaves no positive lost-buoyancy volume; "
             "the ship has no freeboard above the design draft.")

    records.sort(key=lambda row: row["lost_centroid_m"])
    doc: dict = {
        "ok": True,
        "design_draft_m": draft,
        "permeability": mu,
        "subdivision_factor": factor,
        "wall_sided_above_top": bool(depth_m is not None
                                     or deck_profile is not None),
        "top_waterline_m": top,
        "margin_mm": _MARGIN_MM,
        "n_records": len(records),
        "records": records,
        "declaration": (
            "sections above the top tabulated waterline are wall-sided "
            "to the declared deck/margin line; the full l(x) fan needs a "
            "deck sheer profile (a flat deck gives one tangent line)"),
    }
    if len(records) == 1:
        doc["floodable_length_m"] = records[0]["length_m"]
        doc["compartment"] = {
            "a_m": records[0]["a_m"], "b_m": records[0]["b_m"],
            "centroid_m": records[0]["centroid_m"],
        }
        if factor is not None:
            doc["permissible_length_m"] = records[0]["permissible_length_m"]
    return doc
