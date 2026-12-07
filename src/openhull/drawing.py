"""Drawing and report outputs.

Renders engineering deliverables from computed results.  Task 2.4 adds
the lines-plan three-view drawing (body plan / sheer / half-breadth
plan) with the three views in the house black-on-white engineering
style, plus offsets-table CSV export.

The drawing consumes the RAW tabulated grid (25 stations incl. half
stations, ALL eight data columns from the baseline tangent up to the
1.50 T waterline) — every scrap of shape information the source table
carries.  Curves are connected with a hand-written Fritsch-Carlson
monotone cubic (PCHIP): exact at the offsets, fair between them, no
scipy dependency (AGENTS.md §8).

Station sections are drawn as chord-length-parameterised 2-D curves,
not as height-over-half-breadth single-valued curves (2026-12-07): a
parallel midbody has the same half-breadth over many metres of height
and a flared or bulbous section can cross one half-breadth twice, so
the single-valued form used to drop most of its points and turn the
bilge into a kink.  Buttock heights are read off the same fair section
curve instead of straight lines between tabulated waterlines.

See AGENTS.md §8 (third-party packages limited to numpy, matplotlib,
ezdxf, pyyaml, pytest).
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Sequence

import numpy as np

from .geometry import OffsetsTable

if TYPE_CHECKING:  # lazy: intersections pulls the surface stack
    from .intersections import CutCurve

#: tabulated waterline fractions of the source table
_DRAUGHT_FRACTIONS = (0.075, 0.25, 0.50, 0.75, 1.00, 1.25, 1.50)

#: labels for those fractions on the half-breadth plan
_WL_LABELS = {0.075: "0.075T", 0.25: "0.25T", 0.5: "0.50T", 0.75: "0.75T",
              1.0: "DWL", 1.25: "1.25T", 1.5: "1.50T"}


def save_offsets_csv(table: OffsetsTable, path: str) -> str:
    """Export an offsets table as absolute half-breadths in metres.

    First column: station x from AP (m); one column per waterline
    (header = height above keel, m).
    """
    header = ",".join(["station_m"] + [f"wl_{z:.3f}m"
                                       for z in table.waterlines])
    lines = [header]
    for i, x in enumerate(table.stations):
        row = ",".join([f"{x:.3f}"] + [f"{y:.4f}"
                                       for y in table.half_breadths[i]])
        lines.append(row)
    text = "\n".join(lines) + "\n"
    Path(path).write_text(text, encoding="utf-8", newline="")
    return text


def _pchip_slopes(x: np.ndarray, y: np.ndarray) -> tuple:
    """Fritsch–Carlson knot abscissae, ordinates and slopes.

    The shared core of :func:`pchip` and the parametric curve densifier:
    duplicated abscissae are dropped, and the shape-preserving tangent
    rule (``m_k = 0`` at local extrema, weighted harmonic mean
    elsewhere) keeps the interpolant inside the data range — a hull
    line never bulges outside its own offsets.

    Returns ``(x, y, m)`` with strictly increasing ``x``.
    """
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    keep = np.concatenate(([True], np.diff(x) > 0.0))
    x, y = x[keep], y[keep]          # drop duplicated abscissae
    if y.size < 3:
        return x, y, np.zeros_like(y)
    h = np.diff(x)
    delta = np.diff(y) / h

    m = np.empty_like(y)
    for k in range(1, y.size - 1):
        if delta[k - 1] * delta[k] <= 0.0:
            m[k] = 0.0
        else:
            w1 = 2.0 * h[k - 1] + h[k]
            w2 = h[k - 1] + 2.0 * h[k]
            m[k] = (w1 + w2) / (w1 / delta[k - 1] + w2 / delta[k])
    m[0] = ((2.0 * h[0] + h[1]) * delta[0] - h[1] * delta[1]) \
        / (h[0] + h[1])
    if m[0] * delta[0] <= 0.0:
        m[0] = 0.0
    elif delta[0] * delta[1] <= 0.0 and abs(m[0]) > abs(3.0 * delta[0]):
        m[0] = 3.0 * delta[0]
    m[-1] = ((2.0 * h[-1] + h[-2]) * delta[-1] - h[-2] * delta[-2]) \
        / (h[-1] + h[-2])
    if m[-1] * delta[-1] <= 0.0:
        m[-1] = 0.0
    elif delta[-1] * delta[-2] <= 0.0 and \
            abs(m[-1]) > abs(3.0 * delta[-1]):
        m[-1] = 3.0 * delta[-1]
    return x, y, m


def pchip(x: np.ndarray, y: np.ndarray, factor: int = 8) -> tuple:
    """Fritsch–Carlson monotone cubic interpolation, dense output.

    Passes exactly through every data point and connects the points
    with C1 arcs that do not overshoot between them — the drawing-board
    definition of a fair line: exact at the offsets, fair between them.

    Returns (xq, yq) with `factor` sub-intervals per original segment.
    """
    x, y, m = _pchip_slopes(x, y)
    if y.size < 3:                   # too few points: fall back to linear
        xq = np.linspace(x[0], x[-1], (max(y.size - 1, 1)) * factor + 1)
        return xq, np.interp(xq, x, y)
    h = np.diff(x)

    xq = np.empty(y.size + (y.size - 1) * (factor - 1))
    yq = np.empty_like(xq)
    xq[0], yq[0] = x[0], y[0]
    pos = 1
    for k in range(y.size - 1):
        t = np.linspace(0.0, 1.0, factor + 1)[1:]
        t2, t3 = t * t, t * t * t
        h00 = 2.0 * t3 - 3.0 * t2 + 1.0
        h10 = t3 - 2.0 * t2 + t
        h01 = -2.0 * t3 + 3.0 * t2
        h11 = t3 - t2
        xq[pos:pos + factor] = x[k] + t * h[k]
        yq[pos:pos + factor] = (h00 * y[k] + h10 * m[k] * h[k]
                                + h01 * y[k + 1] + h11 * m[k + 1] * h[k])
        pos += factor
    return xq, yq


def pchip_curve(points: np.ndarray, *, factor: int = 8,
                max_step: float | None = None) -> np.ndarray:
    """Dense fair curve through 2-D/3-D points, chord-length based.

    A station section is a curve in the (half-breadth, height) plane:
    it may run vertically along a parallel midbody (constant
    half-breadth) and a bulbous or flared section can visit the same
    half-breadth twice.  Parameterising by half-breadth — as the
    pre-2026-12-07 code did — silently dropped every non-increasing
    point and turned the bilge into a straight kink.  Chord length is
    monotone along the polyline by construction, so every tabulated
    point survives and the interpolant is shape-preserving in each
    coordinate (no overshoot outside the offsets).

    Args:
        points: (N, D) polyline through the offsets, in metres.
        factor: sub-intervals per original segment when ``max_step`` is
            not given.
        max_step: optional target arc length per output segment, in
            metres; overrides ``factor`` (used for DXF export, where
            the curve must read smooth at any zoom).

    Returns:
        (M, D) dense points, starting and ending at the input ends.
    """
    p = np.asarray(points, dtype=float)
    if p.ndim != 2 or p.shape[0] == 0:
        return p
    # drop consecutive duplicates (a repeated station-level pair would
    # give the parameterisation a zero-length segment)
    keep = np.ones(p.shape[0], dtype=bool)
    if p.shape[0] > 1:
        keep[1:] = np.linalg.norm(np.diff(p, axis=0), axis=1) > 1e-12
    p = p[keep]
    if p.shape[0] < 3:
        return p
    seg = np.linalg.norm(np.diff(p, axis=0), axis=1)
    t = np.concatenate(([0.0], np.cumsum(seg)))
    t /= t[-1]

    slopes = [_pchip_slopes(t, p[:, d])[2] for d in range(p.shape[1])]
    out = [p[0]]
    for k in range(p.shape[0] - 1):
        h = t[k + 1] - t[k]
        n = (max(2, int(np.ceil(seg[k] / max_step)))
             if max_step else factor)
        for tt in np.linspace(0.0, 1.0, n + 1)[1:]:
            h00 = 2.0 * tt**3 - 3.0 * tt**2 + 1.0
            h10 = tt**3 - 2.0 * tt**2 + tt
            h01 = -2.0 * tt**3 + 3.0 * tt**2
            h11 = tt**3 - tt**2
            out.append(np.array([
                h00 * p[k, d] + h10 * h * slopes[d][k]
                + h01 * p[k + 1, d] + h11 * h * slopes[d][k + 1]
                for d in range(p.shape[1])
            ]))
    return np.asarray(out)


def _dense_section(z: np.ndarray, y: np.ndarray, factor: int = 5,
                   max_step: float | None = None):
    """Dense (half-breadth, height) pairs of one station section.

    The section is faired as a 2-D curve parameterised by chord length
    (see :func:`pchip_curve`), so a vertical parallel midbody and a
    multi-valued (bulbous / flared) section both survive intact.
    """
    z = np.asarray(z, dtype=float)
    y = np.asarray(y, dtype=float)
    nz = np.nonzero(y > 1e-12)[0]
    if nz.size < 2:
        return y, z
    i0, i1 = nz[0], nz[-1]
    dense = pchip_curve(np.column_stack([y[i0:i1 + 1], z[i0:i1 + 1]]),
                        factor=factor, max_step=max_step)
    if i0 > 0:
        dense = np.vstack(([0.0, z[i0 - 1]], dense))
    return dense[:, 0], dense[:, 1]


def _buttock_height(y_col: np.ndarray, heights: np.ndarray,
                    target: float) -> float:
    """Height where one station's section is ``target`` wide, m.

    Convention: the TOPMOST crossing wins.  A bulbous section is wider
    at the bulb than at the neck above it, so half-breadths are NOT
    monotone in height and a section can cross the target more than
    once; the sheer-view buttock is the visible upper limit of the
    offset line, i.e. the highest intersection.  Returns 0.0 when the
    section is at least ``target`` wide at its lowest tabulated level
    (the offset line runs on the shell, effectively along the flat
    bottom), and NaN when the section never reaches ``target`` or has
    no usable (finite) entries.

    Crossings are read off the fair parametric section curve rather
    than straight lines between tabulated waterlines (2026-12-07), so
    the derived buttock height varies smoothly from station to
    station.
    """
    m = ~np.isnan(y_col)
    if m.sum() < 1:
        return float("nan")
    z, y = heights[m], y_col[m]
    if target <= y.min() + 1e-12:
        return 0.0          # whole section wider: line runs on the bottom
    if target > y.max():
        return float("nan")
    if y.size < 2:
        return float("nan")
    yq, zq = _dense_section(z, y)
    d = yq - target
    best: float | None = None
    for k in range(d.size):
        if abs(d[k]) <= 1e-12:
            zc = float(zq[k])
        elif k + 1 < d.size and d[k] * d[k + 1] < 0.0:
            zc = float(zq[k] + (target - yq[k]) * (zq[k + 1] - zq[k])
                       / (yq[k + 1] - yq[k]))
        else:
            continue
        best = zc if best is None else max(best, zc)
    if best is None:
        # numerical fallback: linear bracket search between levels
        for k in range(y.size - 1, 0, -1):
            if y[k - 1] < target <= y[k] or y[k] < target <= y[k - 1]:
                z0, z1, y0, y1 = z[k - 1], z[k], y[k - 1], y[k]
                return float(z0 + (target - y0) * (z1 - z0) / (y1 - y0))
        return float("nan")
    return best


def _buttock_runs(x: np.ndarray, z_at: np.ndarray, factor: int = 6,
                  max_step: float | None = None) -> list:
    """Fair (x, z) runs of one buttock line, split at NaN gaps.

    A buttock leaves the shell where the station becomes narrower than
    its target width (bow/stern): those spans are NaN.  Splitting into
    contiguous runs lets the visible pieces be drawn instead of the
    whole line collapsing when one gap poisons the spline.
    """
    x = np.asarray(x, dtype=float)
    z_at = np.asarray(z_at, dtype=float)
    valid = np.isfinite(z_at)
    runs: list = []
    i = 0
    n = x.size
    while i < n:
        if not valid[i]:
            i += 1
            continue
        j = i
        while j + 1 < n and valid[j + 1]:
            j += 1
        pts = np.column_stack([x[i:j + 1], z_at[i:j + 1]])
        if pts.shape[0] >= 3:
            runs.append(pchip_curve(pts, factor=factor, max_step=max_step))
        elif pts.shape[0] == 2:
            runs.append(pts)
        i = j + 1
    return runs


def draw_lines_plan(raw: dict, path: str, *,
                    title: str = "Lines plan",
                    dpi: int = 300,
                    wl_polylines: list | None = None,
                    sec_polylines: list | None = None,
                    curves: Sequence[CutCurve] | None = None) -> str:
    """Draw the classic three-view lines plan as a monochrome PNG.

    ``raw`` is the drawing-grade grid from
    ``openhull.geometry.load_raw_offsets`` (25 tabulated stations
    including half stations, all seven waterline columns plus the
    baseline tangent) — optionally shifted by a Lackenby transform by
    interpolating each column at ``stations - dx`` beforehand.

    ``curves`` (lines-plan curves upgrade) optionally replaces the table-derived
    polylines with TRUE plane-surface intersection curves from
    :mod:`openhull.intersections`: stations on the body plan (plus
    diagonals, drawn as slanted body-plan lines), waterlines on the
    half-breadth plan, buttocks on the sheer view.  When ``None`` the
    table itself is faired (parametric station sections, buttock runs
    split at gaps, ISO line weights) — deterministic, but no longer
    the pre-2026-12-07 geometry, which truncated parallel-midbody
    sections.

    Body plan upper left (fore body right / aft body left of the
    centreline), sheer view with 25/50/75 % buttock lines upper right,
    half-breadth plan at the bottom (waterlines above the DWL dashed).
    Station numbering: 0 = AP, 20 = FP.  Returns the written path.
    """
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    grouped = None
    if curves is not None:
        from .intersections import curves_for_drawing
        grouped = curves_for_drawing(list(curves))

    x = np.asarray(raw["stations"], dtype=float)
    heights = np.asarray(raw["heights"], dtype=float)
    yw = np.asarray(raw["half_breadths"], dtype=float)
    lpp = float(x[-1])
    # locate the design waterline by its fraction, never by column
    # position (dense grids have different layer counts)
    fr = raw.get("fractions")
    if fr is not None:
        i_dwl = int(np.argmin(np.abs(np.asarray(fr, dtype=float) - 1.0)))
    else:
        i_dwl = 5
    z_top = float(heights[i_dwl])        # 1.00 T = design waterline
    z_max = float(heights[-1])           # top drawn waterline
    half = float(np.nanmax(yw[:, i_dwl]))  # max half breadth on the DWL
    # reference-line thinning for dense skins: 53 body-plan rules read
    # as hatching, not as a grid
    wl_stride = max(1, -(-(heights.size - 1) // 12))
    xi = x / lpp

    fig = plt.figure(figsize=(15.0, 8.0), dpi=dpi, facecolor="white")
    gs = fig.add_gridspec(
        2, 2,
        width_ratios=[1.0, 1.9],
        height_ratios=[1.15, 1.0],
        left=0.06, right=0.985, top=0.92, bottom=0.07,
        wspace=0.16, hspace=0.24,
    )
    ax_body = fig.add_subplot(gs[0, 0])
    ax_sheer = fig.add_subplot(gs[0, 1])
    ax_plan = fig.add_subplot(gs[1, 1])
    ax_note = fig.add_subplot(gs[1, 0])   # notes under the body plan

    for ax in (ax_body, ax_sheer, ax_plan):
        ax.set_facecolor("white")
        ax.grid(True, color="0.90", linewidth=0.25, linestyle="--")
        for spine in ax.spines.values():
            spine.set_color("black")
            spine.set_linewidth(0.7)
        ax.tick_params(colors="black", labelsize=7, length=2.5)

    # ---- body plan (upper left): every station, spline-faired ----
    if grouped is not None and grouped["stations"]:
        for rec in grouped["stations"]:
            p3 = np.asarray(rec["points"], dtype=float)
            side = 1.0 if float(rec["value"]) >= lpp / 2 else -1.0
            ax_body.plot(side * np.abs(p3[:, 1]), p3[:, 2],
                         color="black", linewidth=0.7)
        for rec in grouped["diagonals"]:
            p3 = np.asarray(rec["points"], dtype=float)
            ax_body.plot(np.abs(p3[:, 1]), p3[:, 2], color="black",
                         linewidth=0.7, linestyle=(0, (6, 2, 1, 2)))
            ax_body.annotate(rec["label"].replace("DG", "DG "),
                             (float(np.abs(p3[-1, 1])), float(p3[-1, 2])),
                             xytext=(3, 0), textcoords="offset points",
                             fontsize=6.5, color="black")
    else:
        for i in range(1, x.size - 1):
            if sec_polylines is not None:
                z_sec, y_sec = sec_polylines[i]
                if z_sec.size == 0:
                    continue
                side = 1.0 if x[i] >= lpp / 2 else -1.0
                ax_body.plot(side * y_sec, z_sec, color="black",
                             linewidth=0.7)
                continue
            y_sec, z_sec = _dense_section(heights, yw[i])
            side = 1.0 if xi[i] >= 0.5 else -1.0
            ax_body.plot(side * y_sec, z_sec, color="black", linewidth=0.7)
    ax_body.axhline(z_top, color="black", linewidth=1.4)
    ax_body.axvline(0.0, color="black", linewidth=0.7)
    for h in heights[1:-1:wl_stride]:   # waterline reference lines
        ax_body.axhline(h, color="0.85", linewidth=0.30,
                        linestyle=(0, (1, 2)))
    ax_body.annotate("DWL", (-half * 1.02, z_top), xytext=(2, 2),
                     textcoords="offset points", fontsize=6.5,
                     color="black", ha="left")
    ax_body.set_aspect("equal")
    ax_body.set_xlim(-half * 1.10, half * 1.10)
    ax_body.set_ylim(-z_top * 0.05, z_max * 1.06)
    ax_body.set_title("Body plan  (fore right / aft left)",
                      fontsize=9.5, color="black", pad=4)
    ax_body.set_xlabel("half breadth (m)", fontsize=8)
    ax_body.set_ylabel("height above keel (m)", fontsize=8)

    # ---- sheer view (upper right): DWL, perpendiculars, buttocks ----
    ax_sheer.plot([0.0, lpp], [z_top, z_top], color="black",
                  linewidth=1.4)
    ax_sheer.annotate("DWL", (0.35 * lpp, z_top), xytext=(0, 3),
                      textcoords="offset points", fontsize=6.5,
                      color="black", ha="center")
    ax_sheer.plot([0.0, 0.0], [0.0, float(yw[0, -1])],
                  color="black", linewidth=1.0)
    ax_sheer.plot([lpp, lpp], [0.0, float(yw[-1, -1])],
                  color="black", linewidth=1.0)
    if grouped is not None and grouped["buttocks"]:
        for k, rec in enumerate(grouped["buttocks"]):
            p3 = np.asarray(rec["points"], dtype=float)
            ls = ((0, (5, 2)), (0, (2, 1.5)), (0, (7, 2, 1, 2)))[k % 3]
            ax_sheer.plot(p3[:, 0], p3[:, 2], color="black",
                          linewidth=0.5, linestyle=ls)
            ax_sheer.annotate(rec["label"], (float(p3[-1, 0]),
                                             float(p3[-1, 2])),
                              xytext=(4, 0), textcoords="offset points",
                              fontsize=6.5, color="black")
    else:
        for frac, ls in ((0.25, (0, (5, 2))), (0.50, (0, (2, 1.5))),
                         (0.75, (0, (7, 2, 1, 2)))):
            target = frac * half
            z_at = np.array([_buttock_height(yw[i], heights, target)
                             for i in range(x.size)])
            for run in _buttock_runs(x, z_at):
                ax_sheer.plot(run[:, 0], run[:, 1], color="black",
                              linewidth=0.5, linestyle=ls)
            if not np.isnan(z_at[-1]):
                ax_sheer.annotate(f"{int(frac * 100)}%", (lpp, z_at[-1]),
                                  xytext=(4, 0), textcoords="offset points",
                                  fontsize=6.5, color="black")
    ax_sheer.set_xlim(-lpp * 0.02, lpp * 1.06)
    ax_sheer.set_ylim(-z_top * 0.08, z_max * 1.10)
    ax_sheer.set_title("Sheer view  (buttocks 25/50/75 % B/2)",
                       fontsize=9.5, color="black", pad=4)
    ax_sheer.set_xlabel("x from AP (m)", fontsize=8)
    ax_sheer.set_ylabel("height above keel (m)", fontsize=8)

    # ---- half-breadth plan (bottom right): all tabulated waterlines ----
    x_lab = 0.90 * lpp
    if grouped is not None and grouped["waterlines"]:
        for rec in grouped["waterlines"]:
            p3 = np.asarray(rec["points"], dtype=float)
            h = float(rec["value"])
            dashed = h > z_top + 1e-9
            xq, yq = p3[:, 0], p3[:, 1]
            on_dwl = abs(h - z_top) <= 1e-9
            ax_plan.plot(xq, yq, color="black",
                         linewidth=1.4 if on_dwl else (
                             0.5 if not dashed else 0.4),
                         linestyle="-" if not dashed else (0, (3, 2)))
            frac = round(h / z_top, 3)
            if abs(frac - 1.0) <= 1e-9 or frac in _WL_LABELS:
                live = yq > 0.0
                if live.any():
                    x_lab_j = min(x_lab, float(xq[live][-1]) - 2.0)
                    y_lab = float(np.interp(x_lab_j, xq, yq))
                    if not np.isnan(y_lab) and y_lab > 0.0:
                        label = _WL_LABELS.get(frac, f"{frac:.2f}T")
                        ax_plan.annotate(label, (x_lab_j, y_lab),
                                         xytext=(0, 3),
                                         textcoords="offset points",
                                         fontsize=6.5, color="black",
                                         ha="center")
    elif wl_polylines is not None:
        for j, (u, v) in enumerate(wl_polylines):
            if u.size == 0:
                continue
            h = heights[j]
            dashed = h > z_top + 1e-9
            on_dwl = abs(h - z_top) <= 1e-9
            ax_plan.plot(u, v, color="black",
                         linewidth=1.4 if on_dwl else (
                             0.5 if not dashed else 0.4),
                         linestyle="-" if not dashed else (0, (3, 2)))
        for frac in (0.075, 0.25, 0.5, 0.75, 1.0, 1.25, 1.5):
            j = int(np.argmin(np.abs(heights - frac * z_top)))
            u_l, v_l = wl_polylines[j]
            if u_l.size == 0:
                continue
            x_lab_j = min(x_lab, float(u_l[-1]) - 2.0)
            y_lab = float(np.interp(x_lab_j, u_l, v_l))
            if np.isnan(y_lab) or y_lab <= 0.0:
                continue
            ax_plan.annotate(_WL_LABELS[frac], (x_lab_j, y_lab),
                             xytext=(0, 3), textcoords="offset points",
                             fontsize=6.5, color="black", ha="center")
    else:
        # waterline thinning (v1.10.0 dense skins): a 53-column dense
        # grid drawn in full merges into a black band at the deck edge.
        # Keep at most ~13 lines, always including the design waterline
        # and the top tabulated layer; labels thin a little harder.
        stride = max(1, -(-(heights.size - 1) // 12))
        label_stride = max(1, -(-(heights.size - 1) // 9))
        for j in range(1, heights.size):
            h = heights[j]
            frac = round(h / z_top, 3)
            on_dwl = abs(frac - 1.0) <= 1e-9
            if j % stride and not on_dwl and j != heights.size - 1:
                continue
            xq, yq = pchip(x, yw[:, j], factor=8)
            dashed = h > z_top + 1e-9        # above-waterline layers
            ax_plan.plot(xq, yq, color="black",
                         linewidth=1.4 if on_dwl else (
                             0.5 if not dashed else 0.4),
                         linestyle="-" if not dashed else (0, (3, 2)))
            if j % label_stride and not on_dwl:
                continue
            # label at the waterline's bow end (the polyline branch's
            # scheme): the fan of ends separates the labels vertically
            # instead of stacking them all at the deck edge
            live = yq > 0.0
            x_lab_j = (min(x_lab, float(xq[live][-1]) - 2.0)
                       if live.any() else x_lab)
            y_lab = float(np.interp(x_lab_j, xq, yq))
            if np.isnan(y_lab) or y_lab <= 0.0:
                continue
            label = _WL_LABELS.get(frac, f"{frac:.2f}T")
            ax_plan.annotate(label, (x_lab_j, y_lab), xytext=(0, 3),
                             textcoords="offset points", fontsize=6.5,
                             color="black", ha="center")
    ax_plan.axhline(half, color="black", linewidth=0.35)
    ax_plan.set_xlim(-lpp * 0.02, lpp * 1.08)
    ax_plan.set_ylim(-half * 0.14, half * 1.12)
    ax_plan.set_title("Half-breadth plan  (waterlines, station 0 = AP)",
                      fontsize=9.5, color="black", pad=4)
    ax_plan.set_xlabel("x from AP (m)", fontsize=8)
    ax_plan.set_ylabel("half breadth (m)", fontsize=8)

    # ---- notes (bottom left, under the body plan) ----
    ax_note.axis("off")
    ax_note.set_xlim(0.0, 1.0)
    ax_note.set_ylim(0.0, 1.0)
    for k, line in enumerate(("Station numbering: 0 = AP, 20 = FP.",
                              "All dimensions in metres, moulded surface;",
                              "waterlines above DWL dashed.",
                              "Axes scales differ between views.")):
        ax_note.annotate(line, (0.03, 0.90 - 0.13 * k), fontsize=7.5,
                         color="black", ha="left", va="top")

    fig.suptitle(title, fontsize=11, color="black", y=0.975)
    fig.savefig(path, dpi=dpi, facecolor="white")
    plt.close(fig)
    return path


# ---------------------------------------------------------------------------
# DXF lines-plan export (plan task 2.7)
# ---------------------------------------------------------------------------

#: DXF layer plan: name -> (aci colour, description).  DIAGONALS is
#: created only when intersection curves are supplied (lines-plan
#: curves upgrade); the table-only export keeps the task-2.7 layer
#: set but now carries fair parametric curves and layer line weights.
DXF_LAYERS = {
    "FRAME": (7, "sheet frame and title block"),
    "SECTIONS": (7, "body-plan station sections"),
    "WATERLINES": (7, "half-breadth-plan waterlines"),
    "BUTTOCKS": (7, "sheer-view buttock lines"),
    "DIAGONALS": (7, "body-plan diagonal lines"),
    "DECK": (7, "deck edge and centreline curves"),
    "DWL": (5, "design waterline (heavy)"),
    "GRID": (253, "reference grid lines (light)"),
    "LABELS": (7, "view titles, notes, station labels"),
}

#: layer line weights, 1/100 mm (ISO 128 hierarchy).  The DWL carries
#: the same 0.50 mm as the heavy entity line used on the sheet.
_LAYER_LINEWEIGHTS = {
    "FRAME": 25, "SECTIONS": 25, "WATERLINES": 18, "BUTTOCKS": 18,
    "DIAGONALS": 18, "DECK": 35, "DWL": 50, "GRID": 9, "LABELS": 18,
}


def save_lines_plan_dxf(
    raw: dict,
    path: str,
    *,
    title: str = "Lines plan",
    dxf_version: str = "R2018",
    curves: Sequence[CutCurve] | None = None,
) -> str:
    """Export the three-view lines plan as a layered DXF drawing.

    Sheet layout: an A3 landscape frame (420 x 297 mm) with a title
    strip; body plan left, sheer view top right, half-breadth plan
    bottom right — the same views as :func:`draw_lines_plan`.  Each
    view keeps its own equal aspect ratio (scales differ between
    views, as in the PNG sheet and as noted on the drawing).

    ``curves`` (lines-plan curves upgrade): pass
    :func:`openhull.intersections.cut_all` output to draw TRUE
    plane-surface intersection curves - station curves on the body
    plan, slanted DIAGONALS there too, real buttocks on the sheer
    view, real waterlines on the half-breadth plan.  With ``None``
    (default) the drawing is the table-fitted one (fair parametric
    sections, chord-densified polylines, ISO layer weights) and the
    DIAGONALS layer is not created.

    All TEXT entities are pure ASCII on purpose: AutoCAD opens the
    file with no font-substitution surprises regardless of locale
    (plan task 2.7 acceptance "no mojibake").

    Args:
        raw: the drawing-grade grid (see ``load_raw_offsets``).
        path: output ``.dxf`` path.
        title: drawing title (ASCII characters only).
        dxf_version: ezdxf DXF version id (default R2018).
        curves: optional intersection curves (lines-plan curves upgrade).

    Returns:
        The written path.
    """
    import ezdxf
    from ezdxf.enums import TextEntityAlignment

    grouped = None
    if curves is not None:
        from .intersections import curves_for_drawing
        grouped = curves_for_drawing(list(curves))

    doc = ezdxf.new(dxf_version, setup=True)
    doc.header["$LWDISPLAY"] = 1          # show the layer line weights
    msp = doc.modelspace()
    layers = dict(DXF_LAYERS)
    if grouped is None:
        layers.pop("DIAGONALS", None)
    for name, (aci, _descr) in layers.items():
        doc.layers.add(name, color=aci)
        # 1/100 mm layer line weights (ISO 128 hierarchy: heavy DWL
        # 0.50, deck 0.35, sections 0.25, offsets 0.18, grid 0.09)
        doc.layers.get(name).dxf.lineweight = _LAYER_LINEWEIGHTS.get(
            name, 25)

    x = np.asarray(raw["stations"], dtype=float)
    heights = np.asarray(raw["heights"], dtype=float)
    yw = np.asarray(raw["half_breadths"], dtype=float)
    lpp = float(x[-1])
    fr = raw.get("fractions")
    if fr is not None:
        i_dwl = int(np.argmin(np.abs(np.asarray(fr, dtype=float) - 1.0)))
    else:
        i_dwl = 5
    z_top = float(heights[i_dwl])
    z_max = float(heights[-1])
    half = float(np.nanmax(yw[:, i_dwl]))
    wl_stride = max(1, -(-(heights.size - 1) // 12))

    # ---- sheet frame and title strip ---------------------------------
    W, H = 420.0, 297.0
    msp.add_lwpolyline(
        [(0, 0), (W, 0), (W, H), (0, H)], close=True, dxfattribs={"layer": "FRAME"}
    )
    msp.add_lwpolyline(
        [(8, 8), (W - 8, 8), (W - 8, H - 8), (8, H - 8)],
        close=True,
        dxfattribs={"layer": "FRAME"},
    )
    msp.add_line((8, 26), (W - 8, 26), dxfattribs={"layer": "FRAME"})
    ascii_title = title.encode("ascii", "replace").decode("ascii")
    msp.add_text(
        ascii_title,
        dxfattribs={"layer": "LABELS", "height": 5.0},
    ).set_placement((12, 29), align=TextEntityAlignment.BOTTOM_LEFT)
    msp.add_text(
        "OpenHull - all dimensions in metres, moulded surface; "
        "station 0 = AP, station 20 = FP; scales differ between views",
        dxfattribs={"layer": "LABELS", "height": 2.2},
    ).set_placement((12, 12), align=TextEntityAlignment.BOTTOM_LEFT)

    def _frame(x0, y0, x1, y1):
        msp.add_lwpolyline(
            [(x0, y0), (x1, y0), (x1, y1), (x0, y1)],
            close=True,
            dxfattribs={"layer": "FRAME"},
        )

    def _view_mapper(x0, y0, x1, y1, span_x, span_y, margin=6.0):
        """Linear mapper from data space into a view box, equal aspect."""
        w, h = x1 - x0 - 2 * margin, y1 - y0 - 2 * margin
        s = min(w / span_x, h / span_y)
        ox = x0 + margin + (w - span_x * s) / 2.0
        oy = y0 + margin + (h - span_y * s) / 2.0
        return lambda px, py: (ox + px * s, oy + py * s)

    def _polyline(points, layer, linetype=None):
        pts = [(float(px), float(py)) for px, py in points]
        if len(pts) < 2:
            return
        attribs = {"layer": layer}
        if linetype:
            attribs["linetype"] = linetype
        msp.add_lwpolyline(pts, dxfattribs=attribs)

    def _label(text, px, py, height=2.6, align="BOTTOM_LEFT"):
        ascii_text = text.encode("ascii", "replace").decode("ascii")
        msp.add_text(
            ascii_text, dxfattribs={"layer": "LABELS", "height": height}
        ).set_placement((float(px), float(py)), align=getattr(
            TextEntityAlignment, align
        ))

    # ---- body plan (left): fore right / aft left of the centreline ---
    bx0, by0, bx1, by1 = 12.0, 32.0, 150.0, H - 12.0
    _frame(bx0, by0, bx1, by1)
    map_b = _view_mapper(bx0, by0, bx1, by1, 2.0 * half * 1.1, z_max * 1.08)
    cx = (bx0 + bx1) / 2.0
    if grouped is not None and grouped["stations"]:
        for rec in grouped["stations"]:
            p3 = np.asarray(rec["points"], dtype=float)
            side = 1.0 if float(rec["value"]) >= lpp / 2.0 else -1.0
            pts = [map_b(side * abs(float(yv)), float(zv))
                   for yv, zv in zip(p3[:, 1], p3[:, 2])]
            _polyline(pts, "SECTIONS")
        for rec in grouped["diagonals"]:
            p3 = np.asarray(rec["points"], dtype=float)
            pts = [map_b(abs(float(yv)), float(zv))
                   for yv, zv in zip(p3[:, 1], p3[:, 2])]
            _polyline(pts, "DIAGONALS", linetype="DASHDOT")
            _label(rec["label"], pts[-1][0] + 1.0, pts[-1][1] - 1.0,
                   height=2.0)
    else:
        for i in range(1, x.size - 1):
            y_sec, z_sec = _dense_section(heights, yw[i], max_step=0.5)
            side = 1.0 if x[i] >= lpp / 2.0 else -1.0
            pts = [map_b(side * float(yv), float(zv))
                   for yv, zv in zip(y_sec, z_sec)]
            _polyline(pts, "SECTIONS")
    dwl_y = [(map_b(-half * 1.05, z_top)[0], map_b(-half * 1.05, z_top)[1]),
             (map_b(half * 1.05, z_top)[0], map_b(half * 1.05, z_top)[1])]
    msp.add_line(*dwl_y, dxfattribs={"layer": "DWL", "lineweight": 50})
    for h in heights[1:-1:wl_stride]:
        p0, p1 = map_b(-half, float(h)), map_b(half, float(h))
        msp.add_line(p0, p1, dxfattribs={"layer": "GRID", "linetype": "DOTTED"})
    p = map_b(-half * 1.02, z_top)
    _label(f"DWL {z_top:.2f} m", p[0] + 1.0, p[1] + 1.0)
    _label("BODY PLAN (fore right / aft left)", cx, by1 - 4.0, align="BOTTOM_CENTER")

    # ---- sheer view (top right): buttocks ----------------------------
    sx0, sy0, sx1, sy1 = 156.0, 170.0, W - 12.0, H - 12.0
    _frame(sx0, sy0, sx1, sy1)
    map_s = _view_mapper(sx0, sy0, sx1, sy1, lpp * 1.06, z_max * 1.12)
    msp.add_line(map_s(0.0, z_top), map_s(lpp, z_top),
                 dxfattribs={"layer": "DWL", "lineweight": 50})
    if grouped is not None and grouped["buttocks"]:
        lts = ("DASHED", "DASHED", "DASHDOT")
        for k, rec in enumerate(grouped["buttocks"]):
            p3 = np.asarray(rec["points"], dtype=float)
            pts = [map_s(float(xv), float(zv))
                   for xv, zv in zip(p3[:, 0], p3[:, 2])]
            _polyline(pts, "BUTTOCKS", linetype=lts[k % 3])
            _label(rec["label"], pts[-1][0] + 1.0, pts[-1][1] - 1.0,
                   height=2.0)
    else:
        for frac, lt in ((0.25, "DASHED"), (0.50, "DASHED"),
                         (0.75, "DASHDOT")):
            target = frac * half
            z_at = np.array([_buttock_height(yw[i], heights, target)
                             for i in range(x.size)])
            for run in _buttock_runs(x, z_at, max_step=0.5):
                _polyline([map_s(float(a), float(b))
                           for a, b in run], "BUTTOCKS", linetype=lt)
            if not np.isnan(z_at[-1]):
                p = map_s(lpp, float(z_at[-1]))
                _label(f"{int(frac * 100)}%", p[0] + 1.0, p[1] - 1.0,
                       height=2.0)
    p = map_s(0.35 * lpp, z_top)
    _label("DWL", p[0], p[1] + 1.0, align="BOTTOM_CENTER")
    _label("SHEER VIEW (buttocks 25/50/75 % B/2)",
           (sx0 + sx1) / 2.0, sy1 - 4.0, align="BOTTOM_CENTER")

    # ---- half-breadth plan (bottom right): waterlines -----------------
    px0, py0, px1, py1 = 156.0, 32.0, W - 12.0, 164.0
    _frame(px0, py0, px1, py1)
    map_p = _view_mapper(px0, py0, px1, py1, lpp * 1.08, half * 1.24)
    if grouped is not None and grouped["waterlines"]:
        for rec in grouped["waterlines"]:
            p3 = np.asarray(rec["points"], dtype=float)
            h = float(rec["value"])
            dashed = h > z_top + 1e-9
            _polyline([map_p(float(xv), float(yv))
                       for xv, yv in zip(p3[:, 0], p3[:, 1])],
                      "WATERLINES",
                      linetype="DASHED" if dashed else None)
    else:
        stride = max(1, -(-(heights.size - 1) // 12))
        for j in range(1, heights.size):
            h = float(heights[j])
            on_dwl = abs(h - z_top) <= 1e-9
            if j % stride and not on_dwl and j != heights.size - 1:
                continue
            dense = pchip_curve(np.column_stack([x, yw[:, j]]),
                                max_step=0.5)
            xq, yq = dense[:, 0], dense[:, 1]
            dashed = h > z_top + 1e-9
            _polyline([map_p(float(a), float(b)) for a, b in zip(xq, yq)],
                      "WATERLINES", linetype="DASHED" if dashed else None)
    msp.add_line(map_p(0.0, half), map_p(lpp, half),
                 dxfattribs={"layer": "DECK"})
    p = map_p(0.9 * lpp, half)
    _label("max half breadth", p[0] - 12.0, p[1] + 1.0, height=2.0)
    _label("HALF-BREADTH PLAN (waterlines, station 0 = AP)",
           (px0 + px1) / 2.0, py1 - 4.0, align="BOTTOM_CENTER")
    for st, tag in ((0, "ST 0 = AP"), (x.size - 1, "ST 20 = FP")):
        p = map_p(float(x[st]), -half * 0.06)
        _label(tag, p[0], p[1], height=2.0, align="BOTTOM_CENTER")

    doc.saveas(path)
    return path


def save_plate_dxf(report, path: str, *, title: str = "",
                   meta: dict | None = None) -> str:
    """Write an unfolded shell panel as a 1:1 DXF parts drawing (A轮,
    2026-11-29).

    The flattened grid (:func:`openhull.plate_unfold.unfold_panel`'s
    report) lands at true scale in metres with its lower-left corner at
    the origin: the plate OUTLINE on ``PLATE_OUTLINE``, the interior
    ruling/butt grid on ``PLATE_GRID`` and an ASCII title strip (3-D vs
    flattened area, diagonal-closure residual, the snapped window) on
    ``PLATE_TEXT``.  Text stays ASCII for the same no-mojibake reason
    as the lines plan (task 2.7 acceptance).
    """
    import ezdxf
    from ezdxf.enums import TextEntityAlignment

    flat = np.asarray(report.unfolded, dtype=float)   # (N, M, 2)
    flat = flat - flat.reshape(-1, 2).min(axis=0)     # nest at the origin
    n_rows, n_cols = flat.shape[:2]

    doc = ezdxf.new("R2018", setup=True)
    msp = doc.modelspace()
    for name, aci in (("PLATE_OUTLINE", 7), ("PLATE_GRID", 8),
                      ("PLATE_TEXT", 3)):
        doc.layers.add(name, color=aci)

    def poly(points, layer):
        pts = [(float(px), float(py)) for px, py in points]
        if len(pts) >= 2:
            msp.add_lwpolyline(pts, dxfattribs={"layer": layer})

    # perimeter walk: bottom row L->R, right column up, top row R->L,
    # left column down
    outline = [flat[0, j] for j in range(n_cols)]
    outline += [flat[i, n_cols - 1] for i in range(1, n_rows)]
    outline += [flat[n_rows - 1, j] for j in range(n_cols - 2, -1, -1)]
    outline += [flat[i, 0] for i in range(n_rows - 2, 0, -1)]
    poly(outline, "PLATE_OUTLINE")

    # interior grid: rulings (constant i, along j) and butts (constant
    # j, along i) - the shop folds/rolls along these
    for i in range(1, n_rows - 1):
        poly([flat[i, j] for j in range(n_cols)], "PLATE_GRID")
    for j in range(1, n_cols - 1):
        poly([flat[i, j] for i in range(n_rows)], "PLATE_GRID")

    text_lines = [
        title.encode("ascii", "replace").decode("ascii") or "shell panel",
        f"OPENHULL plate unfold 1:1 (metres) - rows {n_rows} x cols {n_cols}",
        f"area 3D {report.area_3d_m2:.3f} m2 | flat {report.area_2d_m2:.3f} "
        f"m2 | diff {report.area_rel_diff * 100:.4f} %",
        f"max diagonal residual {report.max_diag_residual_m:.2e} m",
    ]
    if meta:
        text_lines.append(
            "window x {:.2f}..{:.2f} m, z {:.2f}..{:.2f} m (snapped)".format(
                meta["x_used_m"][0], meta["x_used_m"][1],
                meta["z_used_m"][0], meta["z_used_m"][1]))
    x0 = float(flat.reshape(-1, 2)[:, 0].min())
    y0 = float(flat.reshape(-1, 2)[:, 1].min())
    for k, line in enumerate(text_lines):
        msp.add_text(
            line, dxfattribs={"layer": "PLATE_TEXT", "height": 0.35},
        ).set_placement((x0, y0 - 1.2 - 0.6 * k),
                        align=TextEntityAlignment.TOP_LEFT)

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    doc.saveas(str(target))
    return str(target)
