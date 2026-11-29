"""C2 least-squares B-spline hull fitting (Stage 2 increment 2.2).

The interpolating skin (:meth:`openhull.surface.fit_offsets_surface`,
AGENTS.md section 5 entry 2026-10-05) passes through EVERY tabulated
offset — which also means it carries one control point per grid node
and inherits any noise the table holds.  The least-squares fitter
answers a different question: given FEWER control points than nodes,
what is the best B-spline approximation of the same table, and how far
is it allowed to sit from the data?  The answer is DECLARED, never
silent: :func:`fit_surface_least_squares` returns the usual
``OffsetSurface`` handle with ``knot_max_abs_err`` carrying the
measured maximum deviation at the tabulated nodes — the caller decides
whether that tolerance is acceptable for the job.

Why in-package: geomdl 5.4's ``fitting.approximate_surface`` was probed
(2026-11-29) and found defective — on data EXACTLY representable in the
spline space (a bilinear field) it deviates by O(10), and on hull
tables the error grows with MORE control points (a monotonicity
violation).  The implementation below follows the classical published
algorithm instead — Piegl & Tiller, "The NURBS Book" (2nd ed.),
Algorithm A9.7 with Eqs. 9.63-9.69: endpoint interpolation + interior
least squares over a computed knot vector, solved per direction.  All
basis evaluation and span finding are in-package (A2.1/A2.2), the
linear algebra is numpy — every step auditable per AGENTS.md section 8.

Constitution provenance: least-squares B-spline approximation is
classical CAGD on the same whitelisted geomdl kernel family (2026-10-05
entry) — geometry, no empirical coefficients, no new §5 entry.  The
result is a DIFFERENT surface from the interpolating skin: the
deviation report travels with the handle, and consumers must not mix
the two skins' numbers without saying so.
"""

from __future__ import annotations

import numpy as np

from .geometry import OffsetsTable
from .spec import SpecValidationError
from .surface import OffsetSurface, SURFACE_DEGREE, _invert_monotone

__all__ = [
    "fit_surface_least_squares",
]


# ---------------------------------------------------------------------------
# B-spline fundamentals (Piegl & Tiller A2.1 / A2.2)
# ---------------------------------------------------------------------------

def _find_span(degree: int, knots: np.ndarray, u: float) -> int:
    """The knot span index holding ``u`` (A2.1)."""
    n = knots.size - degree - 1          # control points - 1
    if u >= float(knots[n]):
        return n - 1
    lo, hi = degree, n
    mid = (lo + hi) // 2
    while u < float(knots[mid]) or u >= float(knots[mid + 1]):
        if u < float(knots[mid]):
            hi = mid
        else:
            lo = mid
        mid = (lo + hi) // 2
    return mid


def _basis_funs(degree: int, knots: np.ndarray, span: int,
                u: float) -> np.ndarray:
    """The ``degree + 1`` nonzero B-spline basis values at ``u`` (A2.2),
    for control points ``span - degree .. span``."""
    left = np.zeros(degree + 1)
    right = np.zeros(degree + 1)
    values = np.zeros(degree + 1)
    values[0] = 1.0
    for j in range(1, degree + 1):
        left[j] = u - knots[span + 1 - j]
        right[j] = knots[span + j] - u
        saved = 0.0
        for r in range(j):
            denom = right[r + 1] + left[j - r]
            temp = values[r] / denom
            values[r] = saved + right[r + 1] * temp
            saved = left[j - r] * temp
        values[j] = saved
    return values


def _lsq_knot_vector(n_data: int, degree: int, n_ctrl: int,
                     params: np.ndarray) -> np.ndarray:
    """Interior knots from the data/control counts (Eqs. 9.68-9.69):
    ``d = n_data / (n_ctrl - degree)`` with the interior knots picked
    at parameter positions ``j * d``."""
    d = n_data / (n_ctrl - degree)
    knots = [0.0] * (degree + 1)
    for j in range(1, n_ctrl - degree):
        i = int(j * d)
        alpha = j * d - i
        value = params[i - 1] + alpha * (params[i] - params[i - 1])
        knots.append(float(value))
    knots += [1.0] * (degree + 1)
    return np.asarray(knots, dtype=float)


def _chord_params(points: np.ndarray) -> np.ndarray:
    """Chord-length parameters of one polyline, scaled to [0, 1] (the
    A9.7 convention; hull grids are near-uniform so the averaging
    across rows is stable)."""
    deltas = np.linalg.norm(np.diff(points, axis=0), axis=1)
    total = float(deltas.sum())
    if total <= 0.0:
        return np.linspace(0.0, 1.0, points.shape[0])
    return np.concatenate(
        [[0.0], np.cumsum(deltas) / total])


def _lsq_curve(data: np.ndarray, params: np.ndarray, degree: int,
               knots: np.ndarray, n_ctrl: int) -> np.ndarray:
    """One-direction LSQ curve fit (A9.7): endpoints interpolate, the
    interior control points solve Eqs. 9.63-9.68 in the least-squares
    sense (numpy lstsq - SVD-backed, robust to knot/config edges)."""
    n = data.shape[0]
    # full basis rows for the interior data points
    rows = np.zeros((n - 2, n_ctrl))
    rhs = np.zeros((n - 2, data.shape[1]))
    for k in range(1, n - 1):
        span = _find_span(degree, knots, params[k])
        basis = _basis_funs(degree, knots, span, params[k])
        first = span - degree
        for j in range(degree + 1):
            i = first + j
            if 0 <= i < n_ctrl:
                rows[k - 1, i] = basis[j]
        # Eq. 9.63: peel the (interpolated) endpoint contributions off
        rhs[k - 1] = (data[k]
                      - rows[k - 1, 0] * data[0]
                      - rows[k - 1, n_ctrl - 1] * data[n - 1])
    interior = np.linalg.lstsq(rows[ :, 1:-1], rhs, rcond=None)[0]
    ctrl = np.vstack([data[0][None, :], interior, data[-1][None, :]])
    return ctrl


def _fit_direction(grid: np.ndarray, params: np.ndarray, degree: int,
                   n_ctrl: int, axis: int) -> tuple[np.ndarray, np.ndarray]:
    """LSQ-reduce ``grid`` along ``axis`` (pass 1 or pass 2 of A9.7).

    Each row of ``flat`` is one grid point along ``axis`` carrying the
    full transverse coordinate vector - the least squares is
    component-wise, so batching whole coordinate vectors as points is
    exact."""
    knots = _lsq_knot_vector(grid.shape[axis], degree, n_ctrl, params)
    move = np.moveaxis(grid, axis, 0)
    flat = move.reshape(move.shape[0], -1)
    ctrl = _lsq_curve(flat, params, degree, knots, n_ctrl)
    shape = list(move.shape)
    shape[0] = n_ctrl
    ctrl = ctrl.reshape(shape)
    return np.moveaxis(ctrl, 0, axis), knots


# ---------------------------------------------------------------------------
# the public fitter
# ---------------------------------------------------------------------------

def fit_surface_least_squares(table: OffsetsTable, *, n_ctrl_u: int = 15,
                              n_ctrl_v: int = 15) -> OffsetSurface:
    """Approximate the tabulated hull with a reduced-control B-spline.

    Same coordinate embedding and node ordering as the interpolating
    skin (x along ``u``, height along ``v``, half-breadth as the
    surface's third coordinate).  ``n_ctrl_u`` / ``n_ctrl_v`` control
    points must keep at least TWO data points per control point
    (``n_ctrl <= n_nodes // 2``): measured on hull tables (2026-11-29),
    the near-interpolating regime (d = n_data/n_ctrl below ~1.5) makes
    the control net oscillate and the composed surface overshoot the
    table by ship-scale amounts (the 19x25 probe on the Series 60 grid
    deviated by 1064 m) — the guard refuses that regime with the four
    elements instead of handing over an oscillating hull.  The
    deviation at every tabulated node is measured and returned as
    ``knot_max_abs_err`` (a REPORT here — the interpolating fitter
    refuses above its gate, the approximating fitter declares).

    Returns an :class:`OffsetSurface`: it plugs into the whole
    downstream pipeline (meshing, curves, GUI) exactly like the
    interpolating skin.
    """
    from geomdl import BSpline

    stations = np.asarray(table.stations, dtype=float)
    waterlines = np.asarray(table.waterlines, dtype=float)
    y = np.asarray(table.half_breadths, dtype=float)
    ns, nw = stations.size, waterlines.size
    if ns <= SURFACE_DEGREE or nw <= SURFACE_DEGREE:
        raise SpecValidationError(
            "offsets grid", (ns, nw),
            f"more than {SURFACE_DEGREE} stations and waterlines",
            f"a degree-{SURFACE_DEGREE} surface needs at least "
            f"{SURFACE_DEGREE + 1} rows in each direction.")
    for tag, n_ctrl, nodes in (("u (stations)", n_ctrl_u, ns),
                               ("v (waterlines)", n_ctrl_v, nw)):
        if not (SURFACE_DEGREE + 1 <= n_ctrl <= nodes // 2):
            raise SpecValidationError(
                f"control points {tag}", n_ctrl,
                f"{SURFACE_DEGREE + 1} <= n_ctrl <= {nodes // 2} "
                f"(at least 2 data points per control point)",
                "the near-interpolating regime (fewer than 2 data "
                "points per control point) makes the control net "
                "oscillate and the fitted surface overshoot the table "
                "by ship-scale amounts (measured: the 19x25 probe on "
                "the Series 60 grid deviated by 1064 m); reduce the "
                "control count or use the interpolating skin.")
    # chord-length parameters averaged across the transverse rows
    # (pass 1) and the longitudinal columns (pass 2) respectively
    params_u = np.mean(
        [_chord_params(np.column_stack(
            [stations, y[:, j]])) for j in range(nw)], axis=0)
    params_v = np.mean(
        [_chord_params(np.column_stack(
            [waterlines, y[i, :]])) for i in range(ns)], axis=0)
    params_u = params_u / params_u[-1]
    params_v = params_v / params_v[-1]

    # embedding: (x, height, half-breadth) per surface.py
    grid = np.empty((ns, nw, 3))
    grid[..., 0] = stations[:, None]
    grid[..., 1] = waterlines[None, :]
    grid[..., 2] = y

    ctrl, knots_u = _fit_direction(grid, params_u, SURFACE_DEGREE,
                                   n_ctrl_u, axis=0)
    ctrl, knots_v = _fit_direction(ctrl, params_v, SURFACE_DEGREE,
                                   n_ctrl_v, axis=1)

    surface = BSpline.Surface()
    surface.degree_u = SURFACE_DEGREE
    surface.degree_v = SURFACE_DEGREE
    flat = [list(map(float, ctrl[i, j])) for i in range(n_ctrl_u)
            for j in range(n_ctrl_v)]
    surface.set_ctrlpts(flat, n_ctrl_u, n_ctrl_v)
    surface.knotvector_u = knots_u.tolist()
    surface.knotvector_v = knots_v.tolist()

    u_nodes = _invert_monotone(surface, stations, axis="u")
    v_nodes = _invert_monotone(surface, waterlines, axis="v")
    ev = surface.evaluate_list(
        [(float(u), float(v)) for u in u_nodes for v in v_nodes])
    fitted = np.array(ev)[:, 2].reshape(ns, nw)
    err = float(np.max(np.abs(fitted - y)))
    return OffsetSurface(surface=surface, table=table,
                         u_nodes=u_nodes, v_nodes=v_nodes,
                         knot_max_abs_err=err)
