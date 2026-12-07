"""Production multi-view CAD lines-plan layout engine (ISO A3/A2 DXF & SVG, Stage 3 closure).

Produces unified-scale naval lines plans with exact projection alignment:
  * **Body Plan** (left, aft left / fore right) shares its exact ``z = 0``
    baseline Y-coordinate and vertical metre scale with **Sheer Plan**
    (top right), so waterline heights trace edge-to-edge across views.
  * **Half-Breadth Plan** (bottom right) shares exact ``x = 0 (AP)``..``x = Lpp (FP)``
    station alignment and longitudinal scale with **Sheer Plan**.
  * One shared neutral sheet model emits both **R2018 layered DXF** and
    printable **vector SVG**, including ISO title block, principal particulars
    table, overall dimension lines (``Lpp``, ``B``, ``T``), and datum grids.

Preserves :func:`openhull.drawing.save_lines_plan_dxf` untouched so legacy
byte-pin anchors remain verbatim.
"""

from __future__ import annotations

from dataclasses import dataclass
import html as _html
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from typing import Any, Sequence

import numpy as np

from .geometry import OffsetsTable
from .intersections import (
    CutCurve,
    curves_for_drawing,
    cut_all,
    parse_plane_spec,
    skin_mesh,
)
from .spec import SpecValidationError, require
from .surface import fit_offsets_surface

__all__ = [
    "SHEET_SIZES_MM",
    "STANDARD_SCALES",
    "LinesSheetSpec",
    "convert_dxf_to_dwg",
    "dwg_converter_status",
    "save_engineering_lines_dwg",
    "save_engineering_lines_dxf",
    "save_engineering_lines_pdf",
    "save_engineering_lines_svg",
]

SHEET_SIZES_MM: dict[str, tuple[float, float]] = {
    "A3": (420.0, 297.0),
    "A2": (594.0, 420.0),
    "A1": (841.0, 594.0),
}

STANDARD_SCALES: tuple[int, ...] = (
    25, 40, 50, 60, 75, 80, 100, 120, 125, 150, 175, 200, 225, 250, 300, 350, 400, 500, 600, 750, 1000, 1250, 1500, 2000,
)

_CAD_LAYERS: dict[str, tuple[int, str, float]] = {
    # name -> (ACI color, SVG stroke hex, SVG width px/mm)
    "FRAME": (7, "#111111", 0.35),
    "TITLE_BLOCK": (7, "#111111", 0.30),
    "PRINCIPAL_TABLE": (7, "#111111", 0.25),
    "GRID": (253, "#cbd5e1", 0.16),
    "DIMENSIONS": (3, "#334155", 0.22),
    "DWL": (5, "#0369a1", 0.45),
    "DECK": (7, "#0f172a", 0.42),
    "SECTIONS": (7, "#111827", 0.30),
    "WATERLINES": (7, "#0f766e", 0.26),
    "BUTTOCKS": (7, "#b45309", 0.26),
    "DIAGONALS": (6, "#7e22ce", 0.22),
    "LABELS": (7, "#111827", 0.20),
}

#: DXF lineweight values allowed by the format, in 1/100 mm (ISO 128
#: series).  AutoCAD rejects arbitrary values, so each layer's design
#: width snaps to the nearest entry.
_DXF_LINEWEIGHTS = (0, 5, 9, 13, 15, 18, 20, 25, 30, 35, 40, 50, 53,
                    60, 70, 80, 90, 100, 106, 120, 140, 158, 200)


def _dxf_lineweight(width_mm: float) -> int:
    """Snap a design line width (mm) to the nearest DXF lineweight.

    Ties round to the heavier line (ISO 128 prefers the heavier of two
    adjacent weights for a principal line): 0.45 mm -> 0.50 mm.
    """
    target = int(round(width_mm * 100.0))
    return min(_DXF_LINEWEIGHTS, key=lambda v: (abs(v - target), -v))


@dataclass(frozen=True)
class LinesSheetSpec:
    """Layout metadata returned after emitting an engineering DXF/SVG lines plan."""

    path: str
    format: str
    sheet: str
    width_mm: float
    height_mm: float
    scale_denom: int
    scale_label: str
    aligned_views: bool
    title: str
    principals: dict[str, float]
    layers: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "format": self.format,
            "sheet": self.sheet,
            "width_mm": float(self.width_mm),
            "height_mm": float(self.height_mm),
            "scale_denom": int(self.scale_denom),
            "scale_label": self.scale_label,
            "aligned_views": bool(self.aligned_views),
            "title": self.title,
            "principals": dict(self.principals),
            "layers": list(self.layers),
        }


def _default_curves_for_table(table: OffsetsTable) -> dict[str, list[dict]]:
    lpp = float(table.lpp)
    half_b = float(table.beam) / 2.0
    z_top = float(table.waterlines[-1])
    st_fracs = (0.01, 0.05, 0.10, 0.20, 0.30, 0.40, 0.50, 0.60, 0.70, 0.80, 0.90, 0.95, 0.99)
    wl_fracs = (0.05, 0.20, 0.40, 0.60, 0.80, 0.995)
    bt_fracs = (0.005, 0.20, 0.45, 0.70, 0.90)
    dg_fracs = (0.35, 0.65)
    tokens = (
        [f"station@{lpp * f:.3f}" for f in st_fracs]
        + [f"waterline@{z_top * f:.3f}" for f in wl_fracs]
        + [f"buttock@{half_b * f:.3f}" for f in bt_fracs]
        + [f"diagonal@{z_top * f:.3f}@45" for f in dg_fracs]
    )
    planes = parse_plane_spec(",".join(tokens), table)
    mesh = skin_mesh(fit_offsets_surface(table), nu=120, nv=48)
    return curves_for_drawing(cut_all(mesh, planes, mirror=True))


def _extract_profile_and_deck(
    table: OffsetsTable | None,
    grouped: dict[str, list[dict]],
    lpp: float,
    z_max: float,
) -> tuple[list[tuple[float, float]], list[tuple[float, float, float]]]:
    """Extract crisp centerline profile (Sheer Plan) and outer deck sheer rail (all views)."""
    cl_bts = [
        np.asarray(rec["points"], dtype=float)
        for rec in grouped.get("buttocks", ())
        if abs(float(rec["value"])) <= 0.08 * max(1.0, lpp * 0.05) and len(rec.get("points", ())) >= 2
    ]
    if table is not None and not cl_bts:
        surf = fit_offsets_surface(table)
        s_mesh = skin_mesh(surf, nu=100, nv=40)
        pts = np.asarray(s_mesh.points, dtype=float)
        # Starboard deck edge j = -1 (top rail along x = 0..Lpp)
        deck_rail = [(float(p[0]), float(p[1]), float(p[2])) for p in pts[:, -1, :]]
        # Centerline outer silhouette in Sheer Plan: aft transom + keel + stem curve + deck back
        prof: list[tuple[float, float]] = [
            (float(pts[0, 0, 0]), float(pts[0, 0, 2])),
            *[(float(p[0]), float(p[2])) for p in pts[:, 0, :]],
            *[(float(p[0]), float(p[2])) for p in pts[-1, :, :]],
            *[(float(p[0]), float(p[2])) for p in pts[::-1, -1, :]],
            (float(pts[0, 0, 0]), float(pts[0, 0, 2])),
        ]
        return prof, deck_rail

    # Trace station upper/lower envelope + deck rail from true cut curves, merging multi-island stations
    # (e.g. a bulbous bow section at x=0.99*Lpp where the bulb lobe sits below the flared forecastle).
    by_x: dict[float, tuple[float, float, float, float]] = {}  # round_x -> (xv, z_min, z_max, y_top)
    for rec in grouped.get("stations", ()):
        arr = np.asarray(rec.get("points", ()), dtype=float)
        if arr.shape[0] < 2:
            continue
        xv = float(rec["value"])
        xk = round(xv, 4)
        z_lo_r = float(arr[:, 2].min())
        z_hi_r = float(arr[:, 2].max())
        top_mask = arr[:, 2] >= z_hi_r - 0.06 * max(z_max, 1.0)
        y_top_r = float(np.abs(arr[top_mask, 1]).max()) if np.any(top_mask) else float(np.abs(arr[:, 1]).max())
        prev = by_x.get(xk)
        if prev is None:
            by_x[xk] = (xv, z_lo_r, z_hi_r, y_top_r)
        else:
            pxv, pz_lo, pz_hi, py_top = prev
            by_x[xk] = (
                pxv,
                min(pz_lo, z_lo_r),
                max(pz_hi, z_hi_r),
                y_top_r if z_hi_r >= pz_hi else py_top,
            )

    keel_pts: list[tuple[float, float]] = []
    sheer_pts: list[tuple[float, float]] = []
    deck_rail: list[tuple[float, float, float]] = []
    for _xk, (xv, z_lo, z_hi, y_top) in sorted(by_x.items()):
        keel_pts.append((xv, z_lo))
        sheer_pts.append((xv, z_hi))
        deck_rail.append((xv, y_top, z_hi))

    prof: list[tuple[float, float]] = []
    if cl_bts:
        best_cl = max(cl_bts, key=lambda a: float(a[:, 0].max() - a[:, 0].min()))
        prof = [(float(p[0]), float(p[2])) for p in best_cl]
        # Extend deck rail smoothly to centerline bow stemhead when cl buttock reaches further forward
        if deck_rail:
            upper_cl = best_cl[best_cl[:, 2] >= deck_rail[-1][2] - 0.08 * max(z_max, 1.0)]
            if upper_cl.shape[0] >= 1:
                idx_bow = int(np.argmax(upper_cl[:, 0]))
                bow_x = float(upper_cl[idx_bow, 0])
                bow_z = float(upper_cl[idx_bow, 2])
                if bow_x > deck_rail[-1][0] + 1e-4:
                    deck_rail.append((bow_x, 0.0, bow_z))
    elif keel_pts and sheer_pts:
        prof = [*keel_pts, *reversed(sheer_pts), keel_pts[0]]
    return prof, deck_rail


def _clean_body_station_half(pts3: np.ndarray) -> list[tuple[float, float]]:
    """Extract one clean starboard half-section contour (keel -> bilge -> sheer).

    Avoids double-tracing full port+starboard closed rings or interior vertical
    centerline closing chords back down to the keel.
    """
    if pts3.shape[0] < 2:
        return []
    # Prefer positive-y side if the curve includes both sides
    has_pos = bool((pts3[:, 1] > 1e-4).any())
    has_neg = bool((pts3[:, 1] < -1e-4).any())
    if has_pos and has_neg:
        half = pts3[pts3[:, 1] >= -1e-4]
    else:
        half = pts3
    if half.shape[0] < 2:
        return []

    # Drop interior centerline closure tail (consecutive y ~ 0 vertices returning along CL)
    # while preserving true keel (z_min) and sheer/deck points.
    z_min, z_max = float(half[:, 2].min()), float(half[:, 2].max())
    z_span = max(z_max - z_min, 1e-6)
    out: list[tuple[float, float]] = []
    for p in half:
        y_abs = abs(float(p[1]))
        zv = float(p[2])
        if y_abs < 1e-4 and (z_min + 0.03 * z_span < zv < z_max - 0.03 * z_span):
            # Keep only if very small mesh (no interior chord jump), i.e., check neighbor distance below
            continue
        out.append((y_abs, zv))

    # Deduplicate near-identical consecutive points & orient from bottom keel -> sheer
    dedup: list[tuple[float, float]] = []
    for yv, zv in out:
        if not dedup or abs(yv - dedup[-1][0]) > 1e-4 or abs(zv - dedup[-1][1]) > 1e-4:
            dedup.append((yv, zv))
    if len(dedup) < 2:
        return [(abs(float(p[1])), float(p[2])) for p in half]
    # Remove final closing chord back to start if it drops > 35% of depth vertically along y ~ 0
    if (
        len(dedup) >= 3
        and dedup[-1][0] < 1e-3
        and dedup[-2][0] < 1e-3
        and (dedup[-2][1] - dedup[-1][1]) > 0.35 * z_span
    ):
        dedup.pop()
    return dedup


def _prepare_grouped_and_principals(
    table: OffsetsTable | None,
    curves: Sequence[CutCurve] | dict[str, list[dict]] | None,
    principals: dict[str, float] | None,
) -> tuple[dict[str, list[dict]], dict[str, float]]:
    if isinstance(curves, dict):
        grouped = curves
    elif curves is not None:
        grouped = curves_for_drawing(list(curves))
    elif table is not None:
        grouped = _default_curves_for_table(table)
    else:
        raise SpecValidationError(
            "lines input", None, "OffsetsTable and/or intersection curves",
            "engineering CAD lines layout needs geometry from a hull table or plane cuts.",
        )

    all_pts = [
        np.asarray(rec["points"], dtype=float)
        for grp in grouped.values()
        for rec in grp
        if rec.get("points") is not None and len(rec["points"]) > 0
    ]
    if table is not None:
        from .hydrostatics import hydrostatics_at

        t_dwl = float(table.waterlines[-1])
        hydro = hydrostatics_at(table, t_dwl)
        p_info = {
            "lpp_m": float(table.lpp),
            "beam_m": float(table.beam),
            "draft_m": t_dwl,
            "cb": float(hydro.cb),
            "displacement_m3": float(hydro.displacement_volume),
        }
    else:
        stacked = np.vstack(all_pts)
        p_info = {
            "lpp_m": float(stacked[:, 0].max() - stacked[:, 0].min()),
            "beam_m": float(2.0 * np.abs(stacked[:, 1]).max()),
            "draft_m": float(stacked[:, 2].max()),
            "cb": 0.0,
            "displacement_m3": 0.0,
        }
    if principals:
        p_info.update({k: float(v) for k, v in principals.items() if v is not None})
    return grouped, p_info


def _pick_scale(
    lpp_m: float,
    beam_m: float,
    draft_m: float,
    sheet_w: float,
    sheet_h: float,
    scale_denom: int | None,
) -> tuple[int, float]:
    # Margins: left 28 mm (T-dimension room), gap 22 mm, right 16 mm, bottom title band 54 mm
    avail_w = sheet_w - 66.0
    avail_h = sheet_h - 92.0
    need_w_m = beam_m + lpp_m
    need_h_m = draft_m + beam_m / 2.0

    if scale_denom is not None:
        require(
            isinstance(scale_denom, int) and scale_denom > 0,
            "scale_denom", scale_denom, "positive integer scale denominator",
            "engineering scale must be positive (e.g. 200 for 1:200).",
        )
        s = 1000.0 / float(scale_denom)
        if need_w_m * s > avail_w or need_h_m * s > avail_h:
            fit_min = math.ceil(max(
                need_w_m * 1000.0 / max(avail_w, 1.0),
                need_h_m * 1000.0 / max(avail_h, 1.0),
            ))
            raise SpecValidationError(
                "scale_denom", scale_denom, f">= {fit_min} for this sheet",
                f"scale 1:{scale_denom} overflows sheet {sheet_w:.0f}x{sheet_h:.0f} mm "
                f"(needs >={fit_min:.0f} to fit all three views at unified scale).",
            )
        return int(scale_denom), s

    for denom in STANDARD_SCALES:
        s = 1000.0 / float(denom)
        if need_w_m * s <= avail_w and need_h_m * s <= avail_h:
            return denom, s
    denom = int(math.ceil(max(need_w_m * 1000.0 / avail_w, need_h_m * 1000.0 / avail_h) / 50.0) * 50)
    return max(denom, 50), 1000.0 / float(max(denom, 50))


def _plan_lines_sheet(
    table: OffsetsTable | None,
    *,
    sheet: str = "A2",
    scale_denom: int | None = None,
    title: str = "OPENHULL LINES PLAN",
    curves: Sequence[CutCurve] | dict[str, list[dict]] | None = None,
    principals: dict[str, float] | None = None,
) -> tuple[dict[str, Any], dict[str, float]]:
    sheet_key = sheet.strip().upper()
    require(
        sheet_key in SHEET_SIZES_MM,
        "sheet", sheet, f"one of {tuple(SHEET_SIZES_MM)}",
        "standard ISO sheet size (A3/A2/A1) required for engineering drafting.",
    )
    W, H = SHEET_SIZES_MM[sheet_key]
    grouped, p_info = _prepare_grouped_and_principals(table, curves, principals)
    lpp = max(p_info["lpp_m"], 1e-6)
    beam = max(p_info["beam_m"], 1e-6)
    half_b = 0.5 * beam
    draft = max(p_info["draft_m"], 1e-6)

    all_z = [
        float(p[2])
        for grp in grouped.values()
        for rec in grp
        for p in rec.get("points", ())
    ]
    z_max = max([draft, *all_z]) if all_z else draft

    denom, scale = _pick_scale(lpp, beam, z_max, W, H, scale_denom)

    # Projection origins in sheet mm coordinates (Y upward in drafting coords)
    body_w = beam * scale
    sheer_w = lpp * scale
    sheer_h = z_max * scale
    half_h = half_b * scale
    view_gap_x = 22.0
    view_gap_y = max(26.0, min(38.0, (H - 110.0 - (sheer_h + half_h)) * 0.28))
    left_margin = 32.0
    work_bot = 56.0
    work_top = H - 20.0
    total_h = half_h + view_gap_y + sheer_h + 16.0
    # Reserve top headroom gracefully for optional Compact Table of Offsets + Legend
    spare_y = max(0.0, work_top - work_bot - total_h)
    top_band_h = 56.0 if spare_y >= 72.0 else 0.0
    extra_y = max(0.0, (spare_y - top_band_h) * 0.50)

    half_y0 = work_bot + extra_y
    sheer_y0 = half_y0 + half_h + view_gap_y
    top_limit = (H - 22.0 - top_band_h + 6.0 - 4.0) if top_band_h > 0.0 else (H - 20.0)
    if sheer_y0 + sheer_h + 14.0 > top_limit:
        shift = (sheer_y0 + sheer_h + 14.0) - top_limit
        sheer_y0 -= shift
        half_y0 = max(50.0, half_y0 - shift)

    extra_x = max(0.0, (W - 14.0 - (left_margin + body_w + view_gap_x + sheer_w)) * 0.45)
    body_cx = left_margin + extra_x * 0.35 + body_w * 0.5
    body_y0 = sheer_y0  # exact horizontal Z-alignment with Sheer Plan!
    sheer_x0 = body_cx + body_w * 0.5 + view_gap_x
    half_x0 = sheer_x0  # exact vertical X-alignment with Half-Breadth!

    primitives: dict[str, Any] = {
        "sheet": sheet_key,
        "width_mm": W,
        "height_mm": H,
        "scale_denom": denom,
        "polylines": [],  # (layer, [(x, y), ...], closed, dashed)
        "lines": [],      # (layer, x0, y0, x1, y1, dashed)
        "swatches": [],   # (style_layer, x0, y0, x1, y1, dashed) -> PRINCIPAL_TABLE layer in CAD
        "texts": [],      # (layer, text, x, y, height_mm, align)
    }

    def add_line(layer: str, x0: float, y0: float, x1: float, y1: float, dashed: bool = False):
        primitives["lines"].append((layer, float(x0), float(y0), float(x1), float(y1), dashed))

    def add_swatch(style_layer: str, x0: float, y0: float, x1: float, y1: float, dashed: bool = False):
        primitives["swatches"].append((style_layer, float(x0), float(y0), float(x1), float(y1), dashed))

    def add_poly(layer: str, pts: list[tuple[float, float]], closed: bool = False, dashed: bool = False):
        if len(pts) >= 2:
            primitives["polylines"].append((layer, pts, closed, dashed))

    def add_text(layer: str, txt: str, x: float, y: float, size: float = 2.6, align: str = "left"):
        ascii_txt = str(txt).encode("ascii", "replace").decode("ascii")
        primitives["texts"].append((layer, ascii_txt, float(x), float(y), float(size), align))

    # 1. Outer & neat sheet border + bottom ISO title block & principal table
    add_poly("FRAME", [(0.0, 0.0), (W, 0.0), (W, H), (0.0, H)], closed=True)
    add_poly("FRAME", [(10.0, 10.0), (W - 10.0, 10.0), (W - 10.0, H - 10.0), (10.0, H - 10.0)], closed=True)

    tb_x0, tb_y0, tb_x1, tb_y1 = W - 180.0, 10.0, W - 10.0, 42.0
    add_poly("TITLE_BLOCK", [(tb_x0, tb_y0), (tb_x1, tb_y0), (tb_x1, tb_y1), (tb_x0, tb_y1)], closed=True)
    add_line("TITLE_BLOCK", tb_x0, 26.0, tb_x1, 26.0)
    add_line("TITLE_BLOCK", tb_x0 + 115.0, tb_y0, tb_x0 + 115.0, tb_y1)
    add_text("LABELS", title[:44], tb_x0 + 4.0, 32.5, size=4.0)
    add_text("LABELS", f"SCALE 1:{denom}  |  SHEET {sheet_key}  |  UNITS: METRES (MOULDED)", tb_x0 + 4.0, 17.5, size=2.3)
    add_text("LABELS", "OPENHULL CAD ENGINE", tb_x0 + 118.0, 32.5, size=2.4)
    add_text("LABELS", "AP=ST.0 / FP=ST.20", tb_x0 + 118.0, 17.5, size=2.2)

    pt_x0, pt_y0, pt_x1, pt_y1 = 10.0, 10.0, tb_x0 - 4.0, 42.0
    add_poly("PRINCIPAL_TABLE", [(pt_x0, pt_y0), (pt_x1, pt_y0), (pt_x1, pt_y1), (pt_x0, pt_y1)], closed=True)
    add_line("PRINCIPAL_TABLE", pt_x0, 31.0, pt_x1, 31.0)
    add_text("LABELS", "PRINCIPAL PARTICULARS", pt_x0 + 4.0, 34.5, size=2.6)
    summary_line = (
        f"Lpp = {p_info['lpp_m']:.2f} m    B = {p_info['beam_m']:.2f} m    "
        f"DWL T = {p_info['draft_m']:.2f} m"
    )
    if p_info["cb"] > 0.0:
        summary_line += f"    Cb = {p_info['cb']:.4f}    Vol = {p_info['displacement_m3']:,.1f} m3"
    add_text("LABELS", summary_line, pt_x0 + 4.0, 20.5, size=2.3)
    add_text("LABELS", "ALL THREE VIEWS SHARE UNIFIED SCALE & ORTHOGRAPHIC DATUMS", pt_x0 + 4.0, 13.5, size=2.0)

    # Coordinate mappers (100% shared scale!)
    def map_body(y_m: float, z_m: float) -> tuple[float, float]:
        return (body_cx + y_m * scale, body_y0 + z_m * scale)

    def map_sheer(x_m: float, z_m: float) -> tuple[float, float]:
        return (sheer_x0 + x_m * scale, sheer_y0 + z_m * scale)

    def map_half(x_m: float, y_m: float) -> tuple[float, float]:
        return (half_x0 + x_m * scale, half_y0 + y_m * scale)

    # 2. Datum lines & aligned projection grid + station & waterline labels
    wl_vals = sorted({round(float(r["value"]), 3) for r in grouped.get("waterlines", ())})
    min_wl_lbl_gap = 4.2 / max(scale, 1e-6)
    mid_wl = None
    below_dwl = [w for w in wl_vals if w > min_wl_lbl_gap and w < draft - min_wl_lbl_gap]
    if below_dwl:
        mid_wl = min(below_dwl, key=lambda w: abs(w - 0.5 * draft))
    top_wl = wl_vals[-1] if wl_vals and (wl_vals[-1] - draft) >= min_wl_lbl_gap else None
    for wz in [0.0, *wl_vals]:
        is_dwl = abs(wz - draft) <= 1e-4
        layer = "DWL" if is_dwl else "GRID"
        add_line(layer, body_cx - half_b * scale - 4.0, body_y0 + wz * scale,
                 sheer_x0 + sheer_w + 4.0, sheer_y0 + wz * scale, dashed=not is_dwl)
        if not is_dwl:
            lbl = None
            if wz < 1e-3:
                lbl = "BL"
            elif mid_wl is not None and abs(wz - mid_wl) <= 1e-6:
                lbl = f"{wz:.1f}m"
            elif top_wl is not None and abs(wz - top_wl) <= 1e-6:
                lbl = f"{wz:.1f}m"
            if lbl is not None:
                add_text("LABELS", lbl, sheer_x0 - 2.0, sheer_y0 + wz * scale - 0.6, size=1.7, align="right")
    add_line("DWL", *map_body(-half_b * 1.08, draft), *map_body(half_b * 1.08, draft))
    add_line("DWL", *map_sheer(0.0, draft), *map_sheer(lpp, draft))
    add_text("LABELS", f"DWL {draft:.2f}m", sheer_x0 - 2.0, sheer_y0 + draft * scale + 0.8, size=1.8, align="right")

    # Station grid verticals aligned between Sheer Plan and Half-Breadth Plan (10 major stations 0..20)
    for st_no in range(0, 21, 2):
        frac = st_no / 20.0
        vx = sheer_x0 + lpp * frac * scale
        is_end_or_mid = st_no in (0, 10, 20)
        add_line("GRID", vx, half_y0 - 2.0, vx, sheer_y0 + sheer_h + 2.5, dashed=not is_end_or_mid)
        st_lbl = "AP/0" if st_no == 0 else ("FP/20" if st_no == 20 else ("10(M)" if st_no == 10 else str(st_no)))
        add_text("LABELS", st_lbl, vx, half_y0 + half_h + 2.0, size=1.7, align="center")

    # Body centerline & Half-breadth centerline
    add_line("GRID", body_cx, body_y0 - 3.0, body_cx, body_y0 + sheer_h + 5.0, dashed=False)
    add_text("LABELS", "CL", body_cx, body_y0 + sheer_h + 5.8, size=1.75, align="center")
    add_line("GRID", half_x0 - 3.0, half_y0, half_x0 + sheer_w + 4.0, half_y0, dashed=False)

    # 3. True Hull Profile (Stem/Keel/Stern/Deck Sheer) + Real intersection curves
    prof_pts, deck_rail = _extract_profile_and_deck(table, grouped, lpp, z_max)
    if len(prof_pts) >= 2:
        add_poly("DECK", [map_sheer(px, pz) for px, pz in prof_pts], closed=False)
    if len(deck_rail) >= 2:
        add_poly("DECK", [map_sheer(px, pz) for px, _py, pz in deck_rail], closed=False)
        add_poly("DECK", [map_half(px, abs(py)) for px, py, _pz in deck_rail], closed=False)

    eps_mid = 0.002 * lpp
    for rec in grouped.get("stations", ()):
        pts3 = np.asarray(rec["points"], dtype=float)
        half_yz = _clean_body_station_half(pts3)
        if len(half_yz) < 2:
            continue
        x_val = float(rec["value"])
        side = 1.0 if x_val >= 0.5 * lpp - eps_mid else -1.0
        b_pts = [map_body(side * yv, zv) for yv, zv in half_yz]
        add_poly("SECTIONS", b_pts)

    for rec in grouped.get("diagonals", ()):
        pts3 = np.asarray(rec["points"], dtype=float)
        if pts3.shape[0] < 2:
            continue
        half_yz = _clean_body_station_half(pts3)
        if len(half_yz) >= 2:
            add_poly("DIAGONALS", [map_body(yv, zv) for yv, zv in half_yz], dashed=True)
        h_pts = [map_half(float(p[0]), abs(float(p[1]))) for p in pts3 if float(p[1]) >= -1e-4]
        if len(h_pts) >= 2:
            add_poly("DIAGONALS", h_pts, dashed=True)

    for rec in grouped.get("buttocks", ()):
        pts3 = np.asarray(rec["points"], dtype=float)
        if pts3.shape[0] < 2:
            continue
        if float(pts3[:, 1].mean()) < -0.05:
            continue
        s_pts = [map_sheer(float(p[0]), float(p[2])) for p in pts3]
        add_poly("BUTTOCKS", s_pts)

    for rec in grouped.get("waterlines", ()):
        pts3 = np.asarray(rec["points"], dtype=float)
        if pts3.shape[0] < 2:
            continue
        stbd = pts3[pts3[:, 1] >= -1e-4]
        if stbd.shape[0] >= 2:
            h_pts = [map_half(float(p[0]), max(0.0, float(p[1]))) for p in stbd]
            dashed = float(rec["value"]) > draft + 1e-4
            add_poly("WATERLINES", h_pts, dashed=dashed)

    # 3b. Upper Engineering Specification Band (Compact Table of Offsets + Legend + Graphic Scale Bar)
    if top_band_h > 0.0:
        band_y1 = H - 22.0
        band_y0 = band_y1 - top_band_h + 6.0
        tbl_x0 = max(130.0, min(W * 0.30, W - 410.0))
        tbl_x1 = W - 16.0

        # Left panel: bordered Lines Legend (upper section) + Graphic Metric Scale Bar (lower section)
        leg_box_x0, leg_box_x1 = 16.0, tbl_x0 - 4.0
        add_poly(
            "PRINCIPAL_TABLE",
            [(leg_box_x0, band_y0), (leg_box_x1, band_y0), (leg_box_x1, band_y1), (leg_box_x0, band_y1)],
            closed=True,
        )
        add_line("PRINCIPAL_TABLE", leg_box_x0, band_y1 - 6.0, leg_box_x1, band_y1 - 6.0)
        add_text("LABELS", "LINES LEGEND", leg_box_x0 + 3.0, band_y1 - 4.2, size=2.0, align="left")
        leg_items = [
            ("DECK", "PROFILE / DECK RAIL", False),
            ("DWL", "DESIGN WATERLINE (DWL)", False),
            ("SECTIONS", "TRANSVERSE STATIONS (0..20)", False),
            ("WATERLINES", "WATERLINES (BELOW DWL SOLID)", False),
            ("BUTTOCKS", "BUTTOCKS (LONGITUDINAL)", False),
        ]
        for li, (lyr, desc, is_d) in enumerate(leg_items):
            ly = band_y1 - 9.8 - li * 3.9
            add_swatch(lyr, leg_box_x0 + 3.0, ly, leg_box_x0 + 15.0, ly, dashed=is_d)
            add_text("LABELS", desc, leg_box_x0 + 18.0, ly - 0.7, size=1.75, align="left")

        sep_y = band_y0 + 18.5
        add_line("PRINCIPAL_TABLE", leg_box_x0, sep_y, leg_box_x1, sep_y)
        sb_x0 = leg_box_x0 + 5.0
        max_bar_mm = max(20.0, leg_box_x1 - sb_x0 - 8.0)
        bar_len_m = 10.0
        for cand_m in (20.0, 10.0, 5.0, 2.0, 1.0):
            if cand_m * scale <= max_bar_mm and cand_m <= max(lpp * 0.45, 5.0):
                bar_len_m = cand_m
                break
        else:
            bar_len_m = max(1.0, round(max_bar_mm / max(scale, 1e-6), 1))
        bar_mm = min(max_bar_mm, bar_len_m * scale)
        sb_y = band_y0 + 5.8
        add_text("LABELS", "GRAPHIC SCALE BAR (METRES)", sb_x0, band_y0 + 13.8, size=1.9, align="left")
        add_line("PRINCIPAL_TABLE", sb_x0, sb_y, sb_x0 + bar_mm, sb_y)
        for tick in (0.0, 0.25, 0.5, 0.75, 1.0):
            tx = sb_x0 + bar_mm * tick
            add_line("PRINCIPAL_TABLE", tx, sb_y - 1.4, tx, sb_y + 1.4)
            add_text("LABELS", f"{bar_len_m * tick:g}m", tx, sb_y + 2.3, size=1.7, align="center")

        # Right panel: Compact half-breadth Table of Offsets (when OffsetsTable is available)
        add_poly("PRINCIPAL_TABLE", [(tbl_x0, band_y0), (tbl_x1, band_y0), (tbl_x1, band_y1), (tbl_x0, band_y1)], closed=True)
        add_line("PRINCIPAL_TABLE", tbl_x0, band_y1 - 6.0, tbl_x1, band_y1 - 6.0)
        add_text("LABELS", "MOULDED HALF-BREADTH SUMMARY (METRES)  |  SELECTED STATIONS x WATERLINES", tbl_x0 + 3.0, band_y1 - 4.2, size=2.0)
        if table is not None:
            st_arr = np.asarray(table.stations, dtype=float)
            wl_arr = np.asarray(table.waterlines, dtype=float)
            hb_arr = np.asarray(table.half_breadths, dtype=float)
            st_picks = [round(i * (len(st_arr) - 1) / 8) for i in range(9)]
            wl_picks = [round(j * (len(wl_arr) - 1) / 4) for j in range(5)]
            col_w = (tbl_x1 - tbl_x0 - 26.0) / len(st_picks)
            hdr_y = band_y1 - 10.2
            add_text("LABELS", "WL \\ ST", tbl_x0 + 3.0, hdr_y, size=1.8)
            for ci, si in enumerate(st_picks):
                st_label = f"S{round(20 * st_arr[si] / max(lpp, 1e-6)):02d}"
                add_text("LABELS", st_label, tbl_x0 + 26.0 + (ci + 0.5) * col_w, hdr_y, size=1.8, align="center")
            add_line("GRID", tbl_x0, hdr_y - 1.5, tbl_x1, hdr_y - 1.5, dashed=True)
            for ri, wj in enumerate(reversed(wl_picks)):
                ry = hdr_y - 5.5 - ri * 6.2
                add_text("LABELS", f"{wl_arr[wj]:.2f}m", tbl_x0 + 3.0, ry, size=1.75)
                for ci, si in enumerate(st_picks):
                    add_text("LABELS", f"{hb_arr[si, wj]:.3f}", tbl_x0 + 26.0 + (ci + 0.5) * col_w, ry, size=1.75, align="center")
        else:
            add_text("LABELS", f"Lpp={lpp:.2f}m   B={beam:.2f}m   DWL T={draft:.2f}m   Cb={p_info.get('cb', 0):.4f}   Vol={p_info.get('displacement_m3', 0):,.1f}m3", tbl_x0 + 4.0, band_y1 - 18.0, size=2.2)
            add_text("LABELS", "SUBDIVISION DIRECT TRIANGLE-MESH TRUE CUTS (HARD CHINES & TRANSOM PRESERVED)", tbl_x0 + 4.0, band_y1 - 28.0, size=1.9)

    # 4. Overall dimension callouts (Lpp, B, T) + View headings + Corner Sheet Header
    add_text("LABELS", f"{title[:48]}  |  NAVAL ARCHITECTURE LINES PLAN", 14.0, H - 15.5, size=3.2, align="left")
    add_text("LABELS", f"SCALE 1:{denom}  ({sheet_key})", W - 14.0, H - 15.5, size=2.8, align="right")

    dim_y = half_y0 - 7.5
    add_line("DIMENSIONS", half_x0, dim_y, half_x0 + sheer_w, dim_y)
    add_line("DIMENSIONS", half_x0, dim_y - 2.0, half_x0, half_y0 - 1.0)
    add_line("DIMENSIONS", half_x0 + sheer_w, dim_y - 2.0, half_x0 + sheer_w, half_y0 - 1.0)
    add_text("LABELS", f"Lpp = {lpp:.2f} m", half_x0 + sheer_w * 0.5, dim_y + 1.2, size=2.3, align="center")

    dim_by = body_y0 - 7.5
    add_line("DIMENSIONS", body_cx - half_b * scale, dim_by, body_cx + half_b * scale, dim_by)
    add_line("DIMENSIONS", body_cx - half_b * scale, dim_by - 1.8, body_cx - half_b * scale, body_y0 - 1.0)
    add_line("DIMENSIONS", body_cx + half_b * scale, dim_by - 1.8, body_cx + half_b * scale, body_y0 - 1.0)
    add_text("LABELS", f"B = {beam:.2f} m", body_cx, dim_by + 1.2, size=2.2, align="center")

    dim_bx = body_cx - half_b * scale - 5.0
    add_line("DIMENSIONS", dim_bx, body_y0, dim_bx, body_y0 + draft * scale)
    add_line("DIMENSIONS", dim_bx - 1.5, body_y0, body_cx - half_b * scale, body_y0)
    add_line("DIMENSIONS", dim_bx - 1.5, body_y0 + draft * scale, body_cx - half_b * scale, body_y0 + draft * scale)
    add_text("LABELS", f"T={draft:.2f}m", dim_bx - 1.2, body_y0 + draft * scale * 0.5, size=2.0, align="right")

    add_text("LABELS", "BODY PLAN (AFT LEFT / FORE RIGHT)", body_cx, body_y0 + sheer_h + 10.5, size=2.7, align="center")
    add_text("LABELS", "SHEER PLAN (BUTTOCKS & WATERLINES)", sheer_x0 + sheer_w * 0.5, sheer_y0 + sheer_h + 10.5, size=2.7, align="center")
    add_text("LABELS", f"HALF-BREADTH PLAN (0..B/2 = {half_b:.2f} m)", half_x0 + sheer_w * 0.5, half_y0 + half_h + 7.2, size=2.7, align="center")

    return primitives, p_info


def save_engineering_lines_dxf(
    table: OffsetsTable | None,
    path: str | Path,
    *,
    sheet: str = "A2",
    scale_denom: int | None = None,
    title: str = "OPENHULL LINES PLAN",
    curves: Sequence[CutCurve] | dict[str, list[dict]] | None = None,
    principals: dict[str, float] | None = None,
    dxf_version: str = "R2018",
) -> LinesSheetSpec:
    """Export unified-scale ISO A3/A2/A1 multi-view engineering DXF lines plan."""
    import ezdxf
    from ezdxf.enums import TextEntityAlignment

    prim, p_info = _plan_lines_sheet(
        table, sheet=sheet, scale_denom=scale_denom,
        title=title, curves=curves, principals=principals,
    )
    doc = ezdxf.new(dxf_version, setup=True)
    doc.header["$LWDISPLAY"] = 1          # show the layer line weights
    msp = doc.modelspace()
    for lname, (aci, _hex, _w) in _CAD_LAYERS.items():
        doc.layers.add(lname, color=aci)
        doc.layers.get(lname).dxf.lineweight = _dxf_lineweight(_w)

    for layer, x0, y0, x1, y1, dashed in prim["lines"]:
        attribs: dict[str, Any] = {"layer": layer}
        if dashed:
            attribs["linetype"] = "DASHED"
        msp.add_line((x0, y0), (x1, y1), dxfattribs=attribs)

    for style_layer, x0, y0, x1, y1, dashed in prim["swatches"]:
        aci, _hex, _w = _CAD_LAYERS[style_layer]
        attribs = {"layer": "PRINCIPAL_TABLE", "color": aci}
        if dashed:
            attribs["linetype"] = "DASHED"
        msp.add_line((x0, y0), (x1, y1), dxfattribs=attribs)

    for layer, pts, closed, dashed in prim["polylines"]:
        attribs = {"layer": layer}
        if dashed:
            attribs["linetype"] = "DASHED"
        msp.add_lwpolyline(pts, close=closed, dxfattribs=attribs)

    align_map = {
        "left": TextEntityAlignment.BOTTOM_LEFT,
        "center": TextEntityAlignment.BOTTOM_CENTER,
        "right": TextEntityAlignment.BOTTOM_RIGHT,
    }
    for layer, txt, x, y, size, align in prim["texts"]:
        msp.add_text(
            txt, dxfattribs={"layer": layer, "height": size},
        ).set_placement((x, y), align=align_map.get(align, TextEntityAlignment.BOTTOM_LEFT))

    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.saveas(str(out_path))
    return LinesSheetSpec(
        path=str(out_path.resolve()),
        format="dxf",
        sheet=prim["sheet"],
        width_mm=prim["width_mm"],
        height_mm=prim["height_mm"],
        scale_denom=prim["scale_denom"],
        scale_label=f"1:{prim['scale_denom']}",
        aligned_views=True,
        title=title,
        principals=p_info,
        layers=tuple(_CAD_LAYERS),
    )


def save_engineering_lines_svg(
    table: OffsetsTable | None,
    path: str | Path,
    *,
    sheet: str = "A2",
    scale_denom: int | None = None,
    title: str = "OPENHULL LINES PLAN",
    curves: Sequence[CutCurve] | dict[str, list[dict]] | None = None,
    principals: dict[str, float] | None = None,
) -> LinesSheetSpec:
    """Export unified-scale ISO A3/A2/A1 multi-view vector SVG lines plan."""
    prim, p_info = _plan_lines_sheet(
        table, sheet=sheet, scale_denom=scale_denom,
        title=title, curves=curves, principals=principals,
    )
    W, H = prim["width_mm"], prim["height_mm"]
    # Flip drafting Y (upward) to SVG Y (downward): sy = H - y
    def sy(y: float) -> float:
        return H - y

    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{W:.1f}mm" '
            f'height="{H:.1f}mm" viewBox="0 0 {W:.2f} {H:.2f}">'
        ),
        f'<rect x="0" y="0" width="{W:.2f}" height="{H:.2f}" fill="#ffffff"/>',
        '<g fill="none" stroke-linecap="round" stroke-linejoin="round">',
    ]
    for layer, x0, y0, x1, y1, dashed in prim["lines"]:
        _, col, sw = _CAD_LAYERS[layer]
        dash = ' stroke-dasharray="2.5,1.8"' if dashed else ""
        parts.append(
            f'<line data-layer="{layer}" x1="{x0:.2f}" y1="{sy(y0):.2f}" '
            f'x2="{x1:.2f}" y2="{sy(y1):.2f}" stroke="{col}" stroke-width="{sw:.2f}"{dash}/>'
        )
    for style_layer, x0, y0, x1, y1, dashed in prim["swatches"]:
        _, col, sw = _CAD_LAYERS[style_layer]
        dash = ' stroke-dasharray="2.5,1.8"' if dashed else ""
        parts.append(
            f'<line data-layer="PRINCIPAL_TABLE" x1="{x0:.2f}" y1="{sy(y0):.2f}" '
            f'x2="{x1:.2f}" y2="{sy(y1):.2f}" stroke="{col}" stroke-width="{sw:.2f}"{dash}/>'
        )
    for layer, pts, closed, dashed in prim["polylines"]:
        _, col, sw = _CAD_LAYERS[layer]
        dash = ' stroke-dasharray="2.5,1.8"' if dashed else ""
        coord_s = " ".join(f"{px:.2f},{sy(py):.2f}" for px, py in pts)
        tag = "polygon" if closed else "polyline"
        parts.append(
            f'<{tag} data-layer="{layer}" points="{coord_s}" stroke="{col}" '
            f'stroke-width="{sw:.2f}"{dash}/>'
        )
    parts.append("</g>")
    parts.append('<g font-family="Consolas, \'Courier New\', monospace" fill="#111111">')
    anchor_map = {"left": "start", "center": "middle", "right": "end"}
    for layer, txt, x, y, size, align in prim["texts"]:
        anc = anchor_map.get(align, "start")
        parts.append(
            f'<text data-layer="{layer}" x="{x:.2f}" y="{sy(y):.2f}" '
            f'font-size="{size * 1.15:.2f}" text-anchor="{anc}">{_html.escape(txt)}</text>'
        )
    parts.append("</g></svg>\n")

    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(parts), encoding="utf-8")
    return LinesSheetSpec(
        path=str(out_path.resolve()),
        format="svg",
        sheet=prim["sheet"],
        width_mm=W,
        height_mm=H,
        scale_denom=prim["scale_denom"],
        scale_label=f"1:{prim['scale_denom']}",
        aligned_views=True,
        title=title,
        principals=p_info,
        layers=tuple(_CAD_LAYERS),
    )


def save_engineering_lines_pdf(
    table: OffsetsTable | None,
    path: str | Path,
    *,
    sheet: str = "A2",
    scale_denom: int | None = None,
    title: str = "OPENHULL LINES PLAN",
    curves: Sequence[CutCurve] | dict[str, list[dict]] | None = None,
    principals: dict[str, float] | None = None,
) -> LinesSheetSpec:
    """Export unified-scale ISO A3/A2/A1 printable vector PDF lines plan.

    Uses Matplotlib's thread-safe object-oriented ``FigureCanvasPdf`` backend
    directly (already a core dependency in ``pyproject.toml``) at exact
    physical sheet dimensions in millimetres.
    """
    from matplotlib.backends.backend_pdf import FigureCanvasPdf
    from matplotlib.figure import Figure
    from matplotlib.lines import Line2D

    prim, p_info = _plan_lines_sheet(
        table, sheet=sheet, scale_denom=scale_denom,
        title=title, curves=curves, principals=principals,
    )
    W, H = prim["width_mm"], prim["height_mm"]

    fig = Figure(figsize=(W / 25.4, H / 25.4), dpi=300)
    FigureCanvasPdf(fig)
    fig.patch.set_facecolor("#ffffff")
    ax = fig.add_axes([0.0, 0.0, 1.0, 1.0])
    ax.set_xlim(0.0, W)
    ax.set_ylim(0.0, H)
    ax.set_facecolor("#ffffff")
    ax.set_axis_off()

    mm_to_pt = 72.0 / 25.4

    for layer, x0, y0, x1, y1, dashed in [*prim["lines"], *prim["swatches"]]:
        _, col, sw = _CAD_LAYERS[layer]
        lw_pt = max(0.32, sw * mm_to_pt * 1.15)
        ax.add_line(Line2D(
            [x0, x1], [y0, y1],
            color=col,
            linewidth=lw_pt,
            linestyle=(0, (5.0, 3.0)) if dashed else "-",
            solid_capstyle="round",
        ))

    for layer, pts, closed, dashed in prim["polylines"]:
        _, col, sw = _CAD_LAYERS[layer]
        lw_pt = max(0.35, sw * mm_to_pt * 1.15)
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        if closed:
            xs.append(pts[0][0])
            ys.append(pts[0][1])
        ax.add_line(Line2D(
            xs, ys,
            color=col,
            linewidth=lw_pt,
            linestyle=(0, (5.0, 3.0)) if dashed else "-",
            solid_capstyle="round",
            solid_joinstyle="round",
        ))

    for _layer, txt, x, y, size, align in prim["texts"]:
        ax.text(
            x, y, txt,
            color="#111111",
            fontsize=max(4.5, size * mm_to_pt * 0.92),
            fontfamily="monospace",
            ha=align if align in ("left", "center", "right") else "left",
            va="baseline",
        )

    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(
        str(out_path),
        format="pdf",
        metadata={
            "Title": title,
            "Creator": "OpenHull CAD Engine",
            "Subject": f"Ship Lines Plan ({prim['sheet']} 1:{prim['scale_denom']})",
        },
    )
    return LinesSheetSpec(
        path=str(out_path.resolve()),
        format="pdf",
        sheet=prim["sheet"],
        width_mm=W,
        height_mm=H,
        scale_denom=prim["scale_denom"],
        scale_label=f"1:{prim['scale_denom']}",
        aligned_views=True,
        title=title,
        principals=p_info,
        layers=tuple(_CAD_LAYERS),
    )


def _find_dwg_converter() -> tuple[str, str] | None:
    """Detect optional external DWG converter: ('oda', exe) or ('acad', exe)."""
    env_bin = os.environ.get("OPENHULL_DWG_CONVERTER", "").strip()
    if env_bin and Path(env_bin).is_file():
        kind = "acad" if "accoreconsole" in Path(env_bin).name.lower() else "oda"
        return (kind, env_bin)

    try:
        from ezdxf.addons import odafc

        if odafc.is_installed():
            exe = getattr(odafc, "win_exec_path", None) or "ODAFileConverter"
            return ("odafc", str(exe))
    except Exception:
        pass

    for candidate_name in ("ODAFileConverter", "ODAFileConverter.exe"):
        found = shutil.which(candidate_name)
        if found:
            return ("oda", found)

    acad_which = shutil.which("accoreconsole") or shutil.which("accoreconsole.exe")
    if acad_which:
        return ("acad", acad_which)

    for root in (Path("C:/Program Files/Autodesk"), Path("C:/Program Files (x86)/Autodesk")):
        if root.is_dir():
            for match in sorted(root.glob("AutoCAD */accoreconsole.exe"), reverse=True):
                if match.is_file():
                    return ("acad", str(match))
    return None


def dwg_converter_status() -> dict[str, Any]:
    """Report whether an external DWG converter is available on this host."""
    hit = _find_dwg_converter()
    if hit is None:
        return {"available": False, "kind": None, "executable": None}
    return {"available": True, "kind": hit[0], "executable": hit[1]}


def convert_dxf_to_dwg(dxf_path: str | Path, dwg_path: str | Path) -> Path:
    """Convert an existing DXF file to binary R2018 DWG via ODA/AutoCAD if installed."""
    src_dxf = Path(dxf_path).resolve()
    require(
        src_dxf.is_file(),
        "dxf_path", str(src_dxf), "an existing DXF file",
        "DWG conversion requires an input DXF drawing on disk.",
    )
    hit = _find_dwg_converter()
    if hit is None:
        raise SpecValidationError(
            "dwg_converter", None,
            "ODA File Converter (ezdxf.addons.odafc) or Autodesk accoreconsole",
            ".dwg is a proprietary binary CAD format; no licensed/external DWG converter "
            "was found on this machine. Install free ODA File Converter (or set "
            "OPENHULL_DWG_CONVERTER), or open the geometrically equivalent R2018 .dxf / "
            "printable vector .pdf directly.",
        )

    out_dwg = Path(dwg_path).resolve()
    out_dwg.parent.mkdir(parents=True, exist_ok=True)
    kind, exe = hit

    with tempfile.TemporaryDirectory(prefix="openhull_dwg_") as tmp:
        tmp_dir = Path(tmp)
        in_dir = tmp_dir / "in"
        out_dir = tmp_dir / "out"
        in_dir.mkdir()
        out_dir.mkdir()
        staged_dxf = in_dir / f"{out_dwg.stem}.dxf"
        shutil.copy2(src_dxf, staged_dxf)

        if kind == "odafc":
            from ezdxf.addons import odafc

            odafc.convert(str(staged_dxf), str(out_dwg), version="R2018")
        elif kind == "oda":
            proc = subprocess.run(
                [exe, str(in_dir), str(out_dir), "ACAD2018", "DWG", "0", "1", staged_dxf.name],
                capture_output=True, text=True, check=False, timeout=120,
            )
            produced = out_dir / f"{out_dwg.stem}.dwg"
            if proc.returncode != 0 or not produced.is_file():
                raise SpecValidationError(
                    "dwg_converter", exe, "exit code 0 and generated .dwg output",
                    f"ODA File Converter failed (rc={proc.returncode}): {proc.stderr[:300]}",
                )
            shutil.copy2(produced, out_dwg)
        else:
            scr = tmp_dir / "convert.scr"
            staged_out = out_dir / f"{out_dwg.stem}.dwg"
            scr.write_text(
                f'_.DXFIN\n"{staged_dxf}"\n_.SAVEAS\n2018\n"{staged_out}"\n_.QUIT\n_Y\n',
                encoding="utf-8",
            )
            proc = subprocess.run(
                [exe, "/s", str(scr)],
                capture_output=True, text=True, check=False, timeout=120,
            )
            if not staged_out.is_file():
                raise SpecValidationError(
                    "dwg_converter", exe, "generated .dwg output from accoreconsole",
                    f"AutoCAD core console failed (rc={proc.returncode}): {proc.stderr[:300]}",
                )
            shutil.copy2(staged_out, out_dwg)

    require(
        out_dwg.is_file() and out_dwg.stat().st_size > 0,
        "dwg_output", str(out_dwg), "non-empty binary .dwg file",
        "DWG converter finished without producing a valid output file.",
    )
    return out_dwg


def save_engineering_lines_dwg(
    table: OffsetsTable | None,
    path: str | Path,
    *,
    sheet: str = "A2",
    scale_denom: int | None = None,
    title: str = "OPENHULL LINES PLAN",
    curves: Sequence[CutCurve] | dict[str, list[dict]] | None = None,
    principals: dict[str, float] | None = None,
) -> LinesSheetSpec:
    """Export unified-scale ISO A3/A2/A1 engineering DWG (requires external converter)."""
    out_dwg = Path(path)
    with tempfile.TemporaryDirectory(prefix="openhull_lines_dwg_") as tmp:
        dxf_tmp = Path(tmp) / f"{out_dwg.stem}.dxf"
        spec = save_engineering_lines_dxf(
            table, dxf_tmp, sheet=sheet, scale_denom=scale_denom,
            title=title, curves=curves, principals=principals, dxf_version="R2018",
        )
        final_dwg = convert_dxf_to_dwg(dxf_tmp, out_dwg)
    return LinesSheetSpec(
        path=str(final_dwg),
        format="dwg",
        sheet=spec.sheet,
        width_mm=spec.width_mm,
        height_mm=spec.height_mm,
        scale_denom=spec.scale_denom,
        scale_label=spec.scale_label,
        aligned_views=True,
        title=spec.title,
        principals=spec.principals,
        layers=spec.layers,
    )
