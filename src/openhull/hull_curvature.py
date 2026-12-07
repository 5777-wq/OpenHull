"""Curvature-comb diagnostics for hull sections (design-loop feedback).

A fair hull line has a smooth curvature distribution; a kink shows up as
a curvature spike at one station.  This module computes the classical
plane-curve curvature

    kappa = (x' y'' - y' x'') / (x'^2 + y'^2)^(3/2)

on a dense section curve (table column or cage limit-surface cut) and
emits the **comb**: one normal segment per sample whose length is
``|kappa| * scale``.  The local workbench and the ``hull-curvature``
command use the same data; the CLI can write an SVG sheet for review.

The comb is a diagnostic, not an acceptance gate: ``fairness.py``
(first-difference sign changes / second-difference MAD) remains the
pass/fail criterion, exactly as `surface.curvature_report` declares.

Provenance: classical differential geometry (curvature of a plane
curve), no empirical constants.  Degenerate inputs refuse via section 6.
"""

from __future__ import annotations

import numpy as np

from .drawing import pchip_curve
from .geometry import OffsetsTable
from .spec import SpecValidationError, require
from .subdiv_hull import SubdivControlNet

__all__ = [
    "curvature_comb",
    "curve_curvature",
    "section_curvature",
]

_MIN_POINTS = 5


def curve_curvature(points: np.ndarray, *,
                    smooth: bool = True) -> tuple[np.ndarray, np.ndarray]:
    """Signed curvature and unit normals of a dense plane curve.

    Args:
        points: (N, 2) polyline in metres, ordered along the curve.
        smooth: average the curvature at interior samples (3-point box);
            the cut polylines are dense, but a box removes the worst
            finite-difference noise without moving the curve.

    Returns:
        ``(kappa, normal)``: curvature in 1/m (positive when the curve
        bends toward the left of the tangent) and the unit normal
        ``(-y', x') / |...|`` at every sample.
    """
    p = np.asarray(points, dtype=float)
    require(
        p.ndim == 2 and p.shape[1] == 2 and p.shape[0] >= _MIN_POINTS,
        "curvature points", tuple(p.shape),
        f"(N >= {_MIN_POINTS}, 2) metres",
        "a curvature comb needs a dense 2-D section polyline.")
    require(
        bool(np.isfinite(p).all()),
        "curvature points", "non-finite", "finite coordinates",
        "the section polyline carries non-finite coordinates.")
    seg = np.linalg.norm(np.diff(p, axis=0), axis=1)
    s = np.concatenate(([0.0], np.cumsum(seg)))
    require(
        float(s[-1]) > 1e-9,
        "curvature arc length", float(s[-1]), "> 0 m",
        "the section polyline has zero length; no curve to fair.")
    x, y = p[:, 0], p[:, 1]
    dx = np.gradient(x, s, edge_order=2)
    dy = np.gradient(y, s, edge_order=2)
    ddx = np.gradient(dx, s, edge_order=2)
    ddy = np.gradient(dy, s, edge_order=2)
    speed2 = dx * dx + dy * dy
    denom = np.power(np.maximum(speed2, 1e-30), 1.5)
    kappa = (dx * ddy - dy * ddx) / denom
    if smooth and kappa.size >= 5:
        smoothed = kappa.copy()
        smoothed[1:-1] = (kappa[:-2] + kappa[1:-1] + kappa[2:]) / 3.0
        kappa = smoothed
    speed = np.sqrt(np.maximum(speed2, 1e-30))
    normal = np.column_stack([-dy / speed, dx / speed])
    return kappa, normal


def curvature_comb(points: np.ndarray, *, scale_m: float | None = None,
                   max_comb_m: float | None = None,
                   smooth: bool = True) -> dict:
    """Curvature comb of a dense section curve.

    Args:
        points: (N, 2) polyline in metres.
        scale_m: comb length per unit curvature, m^2.  Omit to
            auto-scale so the longest comb is ~10 % of the curve span.
        max_comb_m: optional cap on any single comb segment, m.
        smooth: pass through to :func:`curve_curvature`.

    Returns:
        JSON-serialisable dict with the curve points, signed curvature,
        unit normals, comb segments and the scale actually used.
    """
    p = np.asarray(points, dtype=float)
    kappa, normal = curve_curvature(p, smooth=smooth)
    if scale_m is None:
        peak = float(np.max(np.abs(kappa)))
        span = float(np.linalg.norm(p.max(axis=0) - p.min(axis=0)))
        scale = (0.10 * span / peak) if peak > 1e-12 and span > 0.0 else 0.0
    else:
        require(
            np.isfinite(scale_m) and scale_m >= 0.0,
            "curvature scale_m", scale_m, "finite >= 0 m^2",
            "the comb scale converts curvature (1/m) into a length.")
        scale = float(scale_m)
    lengths = np.abs(kappa) * scale
    if max_comb_m is not None:
        require(
            np.isfinite(max_comb_m) and max_comb_m >= 0.0,
            "curvature max_comb_m", max_comb_m, "finite >= 0 m",
            "the comb cap is a length in metres.")
        lengths = np.minimum(lengths, float(max_comb_m))
    direction = normal * np.sign(kappa)[:, None]
    tips = p + direction * lengths[:, None]
    segments = np.stack([p, tips], axis=1)          # (N, 2, 2)
    return {
        "points": p.tolist(),
        "curvature_per_m": kappa.tolist(),
        "normals": normal.tolist(),
        "comb": segments.tolist(),
        "scale_m2": float(scale),
        "max_abs_kappa_per_m": float(np.max(np.abs(kappa))),
        "max_comb_m": float(np.max(lengths)) if lengths.size else 0.0,
    }


def _table_section(table: OffsetsTable, station_m: float) -> np.ndarray:
    x = float(station_m)
    require(
        float(table.stations[0]) - 1e-9 <= x <= float(table.stations[-1]) + 1e-9,
        "station", x,
        f"inside [{float(table.stations[0]):.3f}, "
        f"{float(table.stations[-1]):.3f}] m",
        "the requested station lies outside the tabulated hull.")
    y = np.array([np.interp(x, table.stations, table.half_breadths[:, j])
                  for j in range(table.waterlines.size)])
    z = np.asarray(table.waterlines, dtype=float)
    positive = np.nonzero(y > 1e-12)[0]
    require(
        positive.size >= 2,
        "section breadth", int(positive.size), "at least two wet rows",
        "the station collapses to the centreline; no section to fair.")
    i0, i1 = int(positive[0]), int(positive[-1])
    dense = pchip_curve(np.column_stack([y[i0:i1 + 1], z[i0:i1 + 1]]),
                        factor=8)
    if i0 > 0:
        dense = np.vstack(([0.0, float(z[i0 - 1])], dense))
    return dense


def _starboard_section(points: np.ndarray) -> np.ndarray:
    """Longest positive-y run of a station cut, ordered bottom -> top."""
    mask = points[:, 1] > 0.0
    best: tuple[int, int] | None = None
    start = None
    for k, flag in enumerate(mask):
        if flag and start is None:
            start = k
        if not flag and start is not None:
            if best is None or (k - start) > (best[1] - best[0]):
                best = (start, k)
            start = None
    if start is not None:
        if best is None or (mask.size - start) > (best[1] - best[0]):
            best = (start, mask.size)
    require(
        best is not None and best[1] - best[0] >= _MIN_POINTS,
        "cage section", best, f">= {_MIN_POINTS} positive-y points",
        "the station cut has no usable starboard section.")
    run = points[best[0]:best[1], 1:3]      # (half breadth y, height z)
    # Trim the artificial flat bottom/lid panels: at the extreme z the
    # cut also crosses the cage's cap faces (y from 0 to the shell),
    # which are not part of the section being faired.
    z_min, z_max = float(run[:, 1].min()), float(run[:, 1].max())
    keep = np.ones(run.shape[0], dtype=bool)
    for z_edge in (z_min, z_max):
        edge = np.isclose(run[:, 1], z_edge)
        if edge.any():
            keep &= ~(edge & (run[:, 0] < 0.95 * float(run[edge, 0].max())))
    run = run[keep]
    require(
        run.shape[0] >= _MIN_POINTS,
        "cage section after cap trim", int(run.shape[0]),
        f">= {_MIN_POINTS} shell points",
        "the station cut is dominated by the flat bottom/lid panels.")
    order = np.argsort(run[:, 1], kind="stable")
    return run[order]


def _cage_section(cage: SubdivControlNet, station_m: float,
                  levels: int) -> np.ndarray:
    from .hull_stitch import cut_triangle_mesh
    from .intersections import CutPlane
    from .subdiv_hull import subdiv_to_model_mesh

    mesh = subdiv_to_model_mesh(cage, levels=levels)
    x = float(station_m)
    lo = float(mesh.vertices[:, 0].min())
    hi = float(mesh.vertices[:, 0].max())
    require(
        lo - 1e-9 <= x <= hi + 1e-9,
        "station", x, f"inside [{lo:.3f}, {hi:.3f}] m",
        "the requested station lies outside the cage.")
    plane = CutPlane(kind="station", value=x, a=1.0, b=0.0, c=0.0,
                     d=-x, label="curvature")
    curves = cut_triangle_mesh(mesh.vertices, mesh.triangles, plane)
    require(
        bool(curves),
        "cage station cut", x, "at least one intersection curve",
        "the station plane does not intersect the cage.")
    points = np.vstack([c.points for c in curves])
    return _starboard_section(points)


def section_curvature(
    hull: OffsetsTable | SubdivControlNet,
    station_m: float,
    *,
    levels: int = 3,
    scale_m: float | None = None,
    max_comb_m: float | None = None,
    smooth: bool = True,
) -> dict:
    """Curvature comb of one hull section (table or subdivision cage).

    Args:
        hull: the offsets table or the editable control cage.
        station_m: station position from AP, m.
        levels: Catmull-Clark levels for a cage (ignored for a table).
        scale_m / max_comb_m / smooth: see :func:`curvature_comb`.

    Returns:
        The comb dict plus ``station_m`` and ``source``
        (``"table"`` / ``"cage"``).
    """
    if isinstance(hull, SubdivControlNet):
        points = _cage_section(hull, station_m, levels)
        source = "cage"
    elif isinstance(hull, OffsetsTable):
        points = _table_section(hull, station_m)
        source = "table"
    else:
        raise SpecValidationError(
            "hull", type(hull).__name__,
            "an OffsetsTable or a SubdivControlNet",
            "the curvature comb needs a tabulated or cage-backed hull.")
    comb = curvature_comb(points, scale_m=scale_m,
                          max_comb_m=max_comb_m, smooth=smooth)
    comb["station_m"] = float(station_m)
    comb["source"] = source
    return comb
