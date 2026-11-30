"""Developable-panel diagnostics and 2D plate unfolding (Stage 2.3c).

A steel/aluminium shell plate can only be rolled FLAT without
stretching when its surface is DEVELOPABLE (zero Gaussian curvature):
the tangent plane is constant along every ruling line.  This module
answers the two practical questions for the initial version:

1. MAY this panel be unfolded?  :func:`panel_curvature` measures the
   normal drift of adjacent mesh quads ALONG the ruling direction —
   for a developable surface the tangent plane does not turn along a
   ruling, so the drift is float-noise; a doubly-curved panel drifts
   by whole degrees per quad and is refused with the measured value.
2. WHERE does it flatten to?  :func:`unfold_panel` places every mesh
   quad into the plane by classical two-circle triangle unfolding,
   reports the diagonal-closure residual (zero for planar quads — the
   mesh-level planarity check), the flattened area and the area
   difference against the 3-D panel.  For a developable panel the
   area difference is float noise; for anything else the diagnostic
   in (1) refuses first.

Anchors: a cylinder patch unfolds with zero residual and zero area
difference; a sphere patch is refused; a prismatic hard-chine boat's
V-bottom and flared side panels (generalised cylinders between chine
and sheer) unfold exactly — the Stage 2 milestone chain (C0 chine
feature + unfold) closes here.

Constitution provenance: computational geometry on the already-meshed
model (the divergence-theorem mesh machinery of :mod:`openhull.hull_mesh`);
the two-circle placement is elementary Euclidean construction.  No
empirical coefficients, no AGENTS.md section 5 entry.  The initial
version unfolds ONE gridded patch at a time; multi-panel compound
unfolding (with joins) is future work.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .spec import SpecValidationError

__all__ = [
    "UnfoldReport",
    "panel_curvature",
    "table_panel_grid",
    "unfold_panel",
]

#: normal drift (radians between adjacent quad normals along the
#: ruling) below which a panel counts as developable (declared;
#: float noise is ~1e-12, a 3 m radius sphere drifts ~0.1 rad/quad)
DEFAULT_DRIFT_TOL_RAD = 1e-3


def _quad_normals(points: np.ndarray) -> np.ndarray:
    """Unit normal of every grid quad (i, j) -> corners (i,j), (i+1,j),
    (i+1,j+1), (i,j+1); (N-1, M-1, 3)."""
    a = points[:-1, :-1]
    b = points[1:, :-1]
    c = points[1:, 1:]
    n = np.cross(b - a, c - a)
    norm = np.linalg.norm(n, axis=-1, keepdims=True)
    if float(norm.min()) <= 0.0:
        raise SpecValidationError(
            "panel mesh", float(norm.min()), "non-degenerate quads",
            "a quad with zero area cannot carry a normal - the panel "
            "grid has collapsed cells and cannot be unfolded.")
    return n / norm


def panel_curvature(points: np.ndarray, *, ruling: str = "u",
                    tol_rad: float = DEFAULT_DRIFT_TOL_RAD) -> dict:
    """Developability diagnostic: normal drift along the ruling axis.

    ``ruling="u"`` means the panel's rulings run along the FIRST grid
    axis (the generalised-cylinder convention of the chine-boat
    panels); ``"v"`` swaps it.  Returns the maximum angle between
    adjacent quad normals along the ruling (radians), plus the mean;
    a drift above ``tol_rad`` REFUSES with the four elements - a
    doubly-curved plate cannot be flattened without stretching.
    """
    P = np.asarray(points, dtype=float)
    if P.ndim != 3 or P.shape[2] != 3 or P.shape[0] < 2 or P.shape[1] < 2:
        raise SpecValidationError(
            "panel grid", P.shape, "(N, M, 3) with N, M >= 2",
            "a panel is one gridded patch (at least a 2x2 node grid).")
    normals = _quad_normals(P)
    if ruling == "u":
        drift = np.arccos(np.clip((normals[1:] * normals[:-1]).sum(-1),
                                  -1.0, 1.0))
        axis = "u (length)"
    elif ruling == "v":
        drift = np.arccos(np.clip((normals[:, 1:] * normals[:, :-1]).sum(-1),
                                  -1.0, 1.0))
        axis = "v (girth)"
    else:
        raise SpecValidationError(
            "ruling axis", ruling, 'one of "u", "v"',
            "the developability check measures the normal drift along "
            "the ruling direction; name the axis the rulings run on.")
    max_drift = float(drift.max())
    if max_drift > tol_rad:
        raise SpecValidationError(
            "normal drift along rulings", max_drift,
            f"<= {tol_rad:.1e} rad (developable)",
            "the tangent plane turns along the ruling direction - this "
            f"panel is DOUBLY CURVED (measured drift {max_drift:.2e} rad "
            f"along {axis}) and cannot be flattened without stretching; "
            "a developable surface keeps its tangent plane constant "
            "along every ruling.")
    return {"max_drift_rad": max_drift,
            "mean_drift_rad": float(drift.mean()),
            "tol_rad": float(tol_rad),
            "ruling": axis}


@dataclass
class UnfoldReport:
    """What the flattening produced (JSON-free handle)."""

    unfolded: np.ndarray          # (N, M, 2) flattened grid coordinates
    area_3d_m2: float             # 3-D triangle-sum area of the panel
    area_2d_m2: float             # shoelace area of the flattened quads
    area_rel_diff: float          # |2d - 3d| / 3d
    max_diag_residual_m: float    # diagonal-closure residual (planarity)


def _two_circle(pa: np.ndarray, pb: np.ndarray, da: float,
                db: float, side: float) -> np.ndarray:
    """The point at distances (da, db) from pa/pb, chosen by ``side``."""
    d = pb - pa
    L = float(np.linalg.norm(d))
    tol = 1e-9 * max(abs(da), abs(db), L)
    if L <= 0.0 or abs(da - db) > L + tol or da + db < L - tol:
        raise SpecValidationError(
            "panel edge lengths", (da, db, L),
            "a constructible triangle",
            "the two-circle placement collapsed - the panel grid "
            "carries inconsistent edge lengths.")
    a = (da * da - db * db + L * L) / (2.0 * L)
    h2 = da * da - a * a
    h = float(np.sqrt(max(h2, 0.0)))
    e = d / L
    perp = np.array([-e[1], e[0]])
    return pa + a * e + side * h * perp


def unfold_panel(points: np.ndarray, *, ruling: str = "u"
                 ) -> UnfoldReport:
    """Flatten one developable panel grid into 2-D (initial version).

    The developability check (:func:`panel_curvature`) runs INSIDE —
    a doubly-curved panel is refused before any flattening happens
    (the review round measured a sphere unfolding with a perfect
    0.00e+00 area-difference report when the check was left to the
    caller).  ``ruling`` names the axis the rulings run on ("u" = the
    first grid axis, the generalised-cylinder convention).

    Every placement uses distances that live INSIDE one mesh quad (two
    real edges of a real triangle), so the layout is congruent triangle
    by triangle:

    - the seed quad (0, 0) is placed from its anti-diagonal split
      triangle (the free mirror choice fixes the layout orientation),
      its far corner by diagonal closure;
    - along the first row and column each next boundary point is
      placed from its two in-quad references, picking the circle
      solution with the SMALLER polyline turn: the true continuation
      of a hull section or ruling turns by the step's exterior angle
      (small on a fair grid), while the folded alternative turns by
      nearly pi (declared: per-step exterior angles must stay under
      pi/2 - fine grids always do);
    - every interior corner is the 4th corner of its quad, placed by
      the two-circle intersection with the diagonal-closure residual
      as the tie-break - the winning residual IS the planarity
      statement (zero for planar quads).
    """
    P = np.asarray(points, dtype=float)
    if P.ndim != 3 or P.shape[2] != 3 or P.shape[0] < 2 or P.shape[1] < 2:
        raise SpecValidationError(
            "panel grid", P.shape, "(N, M, 3) with N, M >= 2",
            "a panel is one gridded patch (at least a 2x2 node grid).")
    panel_curvature(P, ruling=ruling)    # the gate, not an optional step
    N, M = P.shape[:2]

    def d3(a, b) -> float:
        return float(np.linalg.norm(P[a] - P[b]))

    def turn(prev2, pa2, cand) -> float:
        """The signed 2-D turn of the polyline at ``pa2``."""
        e1 = pa2 - prev2
        e2 = cand - pa2
        return float(e1[0] * e2[1] - e1[1] * e2[0])

    def two(pa2, pb2, da, db, side):
        return _two_circle(np.asarray(pa2, dtype=float),
                           np.asarray(pb2, dtype=float), da, db, side)

    def boundary_place(pa2, pb2, prev2, da, db):
        """Two-circle with the smaller-turn tie-break (see docstring).

        ``prev2`` is the previous point of the same boundary polyline:
        the true continuation turns by the step's exterior angle while
        the folded alternative turns by nearly pi.
        """
        cands = [two(pa2, pb2, da, db, +1.0), two(pa2, pb2, da, db, -1.0)]
        best, best_abs = None, None
        for cand in cands:
            t = abs(turn(prev2, pa2, cand))
            if best_abs is None or t < best_abs:
                best, best_abs = cand, t
        return best

    flat = np.zeros((N, M, 2))
    placed = np.zeros((N, M), dtype=bool)
    max_res = 0.0

    flat[0, 0] = (0.0, 0.0)
    placed[0, 0] = True
    flat[1, 0] = (0.0, d3((1, 0), (0, 0)))
    placed[1, 0] = True
    flat[0, 1] = two(flat[0, 0], flat[1, 0],
                     d3((0, 1), (0, 0)), d3((0, 1), (1, 0)), +1.0)
    placed[0, 1] = True                      # free mirror choice
    # the seed quad's far corner: diagonal-closure tie-break
    best, best_res = None, None
    for side in (+1.0, -1.0):
        cand = two(flat[1, 0], flat[0, 1],
                   d3((1, 1), (1, 0)), d3((1, 1), (0, 1)), side)
        res = abs(float(np.linalg.norm(cand - flat[0, 0]))
                  - d3((1, 1), (0, 0)))
        if best_res is None or res < best_res:
            best, best_res = cand, res
    flat[1, 1] = best
    placed[1, 1] = True
    max_res = max(max_res, best_res)

    for s in range(1, N + M - 3):
        # 1) column extension: the next point of the first-column
        #    polyline (s+1, 0), from its two in-quad references
        if s + 1 <= N - 1:
            flat[s + 1, 0] = boundary_place(
                flat[s, 0], flat[s, 1], flat[s - 1, 0],
                d3((s + 1, 0), (s, 0)), d3((s + 1, 0), (s, 1)))
            placed[s + 1, 0] = True
        # 2) row extension: the next point of the first-row polyline
        #    (0, s+1), from its two in-quad references
        if s + 1 <= M - 1:
            flat[0, s + 1] = boundary_place(
                flat[0, s], flat[1, s], flat[0, s - 1],
                d3((0, s + 1), (0, s)), d3((0, s + 1), (1, s)))
            placed[0, s + 1] = True
        # 3) interior quads of this anti-diagonal
        for i in range(max(0, s - (M - 2)), min(N - 2, s) + 1):
            j = s - i
            cands = [two(flat[i + 1, j], flat[i, j + 1],
                         d3((i + 1, j + 1), (i + 1, j)),
                         d3((i + 1, j + 1), (i, j + 1)), side)
                     for side in (+1.0, -1.0)]
            true_diag = d3((i + 1, j + 1), (i, j))
            best, best_res = None, None
            for cand in cands:
                res = abs(float(np.linalg.norm(cand - flat[i, j]))
                          - true_diag)
                if best_res is None or res < best_res:
                    best, best_res = cand, res
            flat[i + 1, j + 1] = best
            placed[i + 1, j + 1] = True
            max_res = max(max_res, best_res)
    if not placed.all():
        raise SpecValidationError(
            "panel placement", int((~placed).sum()), "0 unplaced nodes",
            "the anti-diagonal placement left grid nodes without a "
            "position - the panel grid is inconsistent.")
    # areas: 3-D triangle sum vs 2-D quad shoelace sum
    a3 = P[:-1, :-1]
    b3 = P[1:, :-1]
    c3 = P[1:, 1:]
    d3v = P[:-1, 1:]
    area_3d = float(
        0.5 * np.linalg.norm(np.cross(b3 - a3, d3v - a3), axis=-1).sum()
        + 0.5 * np.linalg.norm(np.cross(b3 - c3, d3v - c3), axis=-1).sum())
    a2 = flat[:-1, :-1]
    b2 = flat[1:, :-1]
    c2 = flat[1:, 1:]
    d2v = flat[:-1, 1:]
    # quad area = the SAME b-d diagonal split the 3-D sum uses (the
    # review round caught the 2-D shoelace on the other diagonal - the
    # two splits disagree on non-planar quads); per-triangle absolute
    # values so a self-intersecting layout cannot cancel itself
    t1 = ((b2 - a2)[..., 0] * (d2v - a2)[..., 1]
          - (b2 - a2)[..., 1] * (d2v - a2)[..., 0])
    t2 = ((b2 - c2)[..., 0] * (d2v - c2)[..., 1]
          - (b2 - c2)[..., 1] * (d2v - c2)[..., 0])
    area_2d = float(0.5 * (np.abs(t1).sum() + np.abs(t2).sum()))
    if area_3d <= 0.0:
        raise SpecValidationError(
            "panel area", area_3d, "a positive panel area",
            "the grid encloses no surface; there is no plate to "
            "unfold.")
    return UnfoldReport(unfolded=flat, area_3d_m2=area_3d,
                        area_2d_m2=area_2d,
                        area_rel_diff=abs(area_2d - area_3d) / area_3d,
                        max_diag_residual_m=max_res)


def table_panel_grid(table, x_range: tuple[float, float],
                     z_range: tuple[float, float]
                     ) -> tuple[np.ndarray, dict]:
    """One shell panel as a node grid, cut from a registered offsets
    table (A轮 wiring, 2026-11-29).

    The panel is the rectangular sub-block of the tabulated moulded
    shell between ``x_range`` (station positions, m from AP) and
    ``z_range`` (waterline heights, m above keel) on the STARBOARD
    side — the plate a shipyard actually rolls; the port plate is its
    mirror and is stated, not drawn.  Range bounds SNAP to the nearest
    tabulated stations/waterlines inside them and the snapped values
    travel in the returned meta (declared sourcing, never silent).

    Returns ``(points, meta)``: ``points`` is the (N, M, 3) grid the
    unfolding machinery consumes — ``points[i, j] = (x_i, y_ij, z_j)`` —
    and ``meta`` carries requested vs used bounds, the station and
    waterline lists, and the starboard-side declaration.
    """
    xs = np.asarray(table.stations, dtype=float)
    zs = np.asarray(table.waterlines, dtype=float)
    ys = np.asarray(table.half_breadths, dtype=float)
    tol = 1e-9
    x_lo, x_hi = sorted((float(x_range[0]), float(x_range[1])))
    z_lo, z_hi = sorted((float(z_range[0]), float(z_range[1])))
    if not (x_hi - x_lo > tol and z_hi - z_lo > tol):
        raise SpecValidationError(
            "panel range", (x_range, z_range),
            "a non-degenerate x and z span (lo < hi)",
            "a plate needs an area: both the longitudinal and the "
            "vertical span must be positive.")
    cols = np.where((xs >= x_lo - tol) & (xs <= x_hi + tol))[0]
    rows = np.where((zs >= z_lo - tol) & (zs <= z_hi + tol))[0]
    if cols.size < 2 or rows.size < 2:
        raise SpecValidationError(
            "panel grid", (int(cols.size), int(rows.size)),
            "at least 2 tabulated stations AND 2 waterlines inside the "
            "range",
            "the requested window covers less than one table cell of "
            f"the hull (station pitch {float(xs[1] - xs[0]):.3g} m, "
            f"waterline pitch {float(zs[1] - zs[0]):.3g} m); widen the "
            "x/z span or the panel has no surface to unfold.")
    pts = np.stack([np.repeat(xs[cols], rows.size),
                    ys[np.ix_(cols, rows)].ravel(),
                    np.tile(zs[rows], cols.size)], axis=1)
    pts = pts.reshape(cols.size, rows.size, 3)
    meta = {
        "x_requested_m": [x_lo, x_hi],
        "z_requested_m": [z_lo, z_hi],
        "x_used_m": [float(xs[cols[0]]), float(xs[cols[-1]])],
        "z_used_m": [float(zs[rows[0]]), float(zs[rows[-1]])],
        "stations_used_m": [float(v) for v in xs[cols]],
        "waterlines_used_m": [float(v) for v in zs[rows]],
        "grid_shape": [int(cols.size), int(rows.size)],
        "side": ("starboard half shell (moulded); the port plate is "
                 "this panel mirrored about the centreline"),
    }
    return pts, meta
