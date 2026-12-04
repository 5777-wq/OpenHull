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
from pathlib import Path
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
    "save_engineering_lines_dxf",
    "save_engineering_lines_svg",
]

SHEET_SIZES_MM: dict[str, tuple[float, float]] = {
    "A3": (420.0, 297.0),
    "A2": (594.0, 420.0),
    "A1": (841.0, 594.0),
}

STANDARD_SCALES: tuple[int, ...] = (
    50, 100, 150, 200, 250, 300, 400, 500, 600, 750, 1000, 1250, 1500, 2000,
)

_CAD_LAYERS: dict[str, tuple[int, str, float]] = {
    # name -> (ACI color, SVG stroke hex, SVG width px/mm)
    "FRAME": (7, "#111111", 0.35),
    "TITLE_BLOCK": (7, "#111111", 0.30),
    "PRINCIPAL_TABLE": (7, "#111111", 0.25),
    "GRID": (253, "#cbd5e1", 0.16),
    "DIMENSIONS": (3, "#334155", 0.22),
    "DWL": (5, "#0369a1", 0.45),
    "DECK": (7, "#0f172a", 0.32),
    "SECTIONS": (7, "#111827", 0.30),
    "WATERLINES": (7, "#0f766e", 0.26),
    "BUTTOCKS": (7, "#b45309", 0.26),
    "DIAGONALS": (6, "#7e22ce", 0.22),
    "LABELS": (7, "#111827", 0.20),
}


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
    bt_fracs = (0.20, 0.45, 0.70, 0.90)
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
    # Margins: outer 10 mm, view gaps, bottom title-block band 44 mm
    avail_w = sheet_w - 46.0
    avail_h = sheet_h - 86.0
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
    view_gap_x = 18.0
    view_gap_y = 20.0
    left_margin = 18.0
    bottom_band = 54.0

    half_y0 = bottom_band
    sheer_y0 = half_y0 + half_h + view_gap_y
    if sheer_y0 + sheer_h > H - 22.0:
        shift = (sheer_y0 + sheer_h) - (H - 22.0)
        sheer_y0 -= shift
        half_y0 = max(46.0, half_y0 - shift)

    body_cx = left_margin + body_w * 0.5
    body_y0 = sheer_y0  # exact horizontal Z-alignment with Sheer Plan!
    sheer_x0 = left_margin + body_w + view_gap_x
    half_x0 = sheer_x0  # exact vertical X-alignment with Half-Breadth!

    primitives: dict[str, Any] = {
        "sheet": sheet_key,
        "width_mm": W,
        "height_mm": H,
        "scale_denom": denom,
        "polylines": [],  # (layer, [(x, y), ...], closed, dashed)
        "lines": [],      # (layer, x0, y0, x1, y1, dashed)
        "texts": [],      # (layer, text, x, y, height_mm, align)
    }

    def add_line(layer: str, x0: float, y0: float, x1: float, y1: float, dashed: bool = False):
        primitives["lines"].append((layer, float(x0), float(y0), float(x1), float(y1), dashed))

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

    # 2. Datum lines & aligned projection grid
    # Waterline grid extending across Body Plan AND Sheer Plan at exact matching Y
    wl_vals = sorted({round(float(r["value"]), 3) for r in grouped.get("waterlines", ())})
    for wz in [0.0, *wl_vals]:
        is_dwl = abs(wz - draft) <= 1e-4
        layer = "DWL" if is_dwl else "GRID"
        add_line(layer, body_cx - half_b * scale - 4.0, body_y0 + wz * scale,
                 sheer_x0 + sheer_w + 4.0, sheer_y0 + wz * scale, dashed=not is_dwl)
    add_line("DWL", *map_body(-half_b * 1.08, draft), *map_body(half_b * 1.08, draft))
    add_line("DWL", *map_sheer(0.0, draft), *map_sheer(lpp, draft))

    # Station grid verticals aligned between Sheer Plan and Half-Breadth Plan
    st_vals = sorted({round(float(r["value"]), 3) for r in grouped.get("stations", ())})
    for sx_m in [0.0, 0.5 * lpp, lpp, *st_vals]:
        vx = sheer_x0 + sx_m * scale
        add_line("GRID", vx, half_y0 - 2.0, vx, sheer_y0 + sheer_h + 2.0, dashed=True)

    # Body centerline & Half-breadth centerline
    add_line("GRID", body_cx, body_y0 - 3.0, body_cx, body_y0 + sheer_h + 4.0, dashed=True)
    add_line("GRID", half_x0 - 3.0, half_y0, half_x0 + sheer_w + 4.0, half_y0, dashed=True)

    # 3. Real intersection curves projected cleanly into all 3 orthographic views
    eps_mid = 0.002 * lpp
    for rec in grouped.get("stations", ()):
        pts3 = np.asarray(rec["points"], dtype=float)
        if pts3.shape[0] < 2:
            continue
        x_val = float(rec["value"])
        side = 1.0 if x_val >= 0.5 * lpp - eps_mid else -1.0
        b_pts = [map_body(side * abs(float(p[1])), float(p[2])) for p in pts3]
        add_poly("SECTIONS", b_pts)

    for rec in grouped.get("diagonals", ()):
        pts3 = np.asarray(rec["points"], dtype=float)
        if pts3.shape[0] < 2:
            continue
        b_pts = [map_body(abs(float(p[1])), float(p[2])) for p in pts3]
        add_poly("DIAGONALS", b_pts, dashed=True)
        h_pts = [map_half(float(p[0]), abs(float(p[1]))) for p in pts3]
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

    # 4. Overall dimension callouts (Lpp, B, T) + View headings
    dim_y = half_y0 - 7.5
    add_line("DIMENSIONS", half_x0, dim_y, half_x0 + sheer_w, dim_y)
    add_line("DIMENSIONS", half_x0, dim_y - 2.0, half_x0, half_y0 - 1.0)
    add_line("DIMENSIONS", half_x0 + sheer_w, dim_y - 2.0, half_x0 + sheer_w, half_y0 - 1.0)
    add_text("LABELS", f"Lpp = {lpp:.2f} m", half_x0 + sheer_w * 0.5, dim_y + 1.2, size=2.3, align="center")

    dim_bx = body_cx - half_b * scale - 6.0
    add_line("DIMENSIONS", dim_bx, body_y0, dim_bx, body_y0 + draft * scale)
    add_line("DIMENSIONS", dim_bx - 1.8, body_y0, body_cx - half_b * scale, body_y0)
    add_line("DIMENSIONS", dim_bx - 1.8, body_y0 + draft * scale, body_cx - half_b * scale, body_y0 + draft * scale)
    add_text("LABELS", f"T={draft:.2f}m", dim_bx - 1.0, body_y0 + draft * scale * 0.5, size=2.1, align="right")

    add_text("LABELS", "BODY PLAN (AFT LEFT / FORE RIGHT)", body_cx, body_y0 + sheer_h + 6.0, size=2.7, align="center")
    add_text("LABELS", "SHEER PLAN (BUTTOCKS & WATERLINES)", sheer_x0 + sheer_w * 0.5, sheer_y0 + sheer_h + 6.0, size=2.7, align="center")
    add_text("LABELS", f"HALF-BREADTH PLAN (0..B/2 = {half_b:.2f} m)", half_x0 + sheer_w * 0.5, half_y0 + half_h + 4.5, size=2.7, align="center")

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
    msp = doc.modelspace()
    for lname, (aci, _hex, _w) in _CAD_LAYERS.items():
        doc.layers.add(lname, color=aci)

    for layer, x0, y0, x1, y1, dashed in prim["lines"]:
        attribs: dict[str, Any] = {"layer": layer}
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
