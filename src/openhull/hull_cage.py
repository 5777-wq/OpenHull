"""Sparse Catmull-Clark control cage reconstructed from an offsets table.

Turns a tabulated hull (stations x waterlines half-breadths) into the
editable half-hull control cage used by the local workbench and the
subdivision kernel: after ``hull-cage`` the same hull can be dragged,
refaired and re-solved instead of only being re-drawn.

Method (public computational geometry, no empirical constants):

- the section rows of the table are sampled at cosine-clustered
  parameter values - denser at bow/stern and at the keel/top edges,
  where the shape changes fastest;
- ``x(u)`` and ``z(v)`` are inverted one-dimensionally (a uniform cubic
  B-spline reproduces a tabulated coordinate exactly);
- the half-breadth ``y(u,v)`` is solved per column with the uniform
  cubic B-spline inverse: the ``(C[i-1] + 4 C[i] + C[i+1]) / 6``
  tridiagonal system with the first and last control pinned, so the
  limit surface passes through every interior sampled row (the end
  controls are pinned to the end samples; the end caps close the small
  remainder);
- two centreline rows (keel ``z=0`` and top ``z=z_max`` at ``y=0``)
  close the half-cage against the port/starboard symmetry plane, and
  creases along the bottom and top rows keep the flat bottom/lid;
- end caps are added by the subdivision loft helper.

The cage is a design starting point, not a replacement for the
validated analysis source: on the 280 m Series 60 parent a 13 x 9 cage
reproduces the tabulated offsets with RMS ~0.28 m (0.6 % of B/2) and
displacement within ~1 %; :func:`cage_deviation` reports the measured
gap for the hull at hand.  Production hydrostatics must keep using the
offsets table (or the interpolating skin), not the cage.

Constitution provenance: pure computational geometry (Piegl & Tiller
A9.7 inverse, Catmull-Clark); no AGENTS.md section-5 empirical entry is
needed.  Invalid tables / control counts refuse via section 6.
"""

from __future__ import annotations

import numpy as np

from .geometry import OffsetsTable
from .hull_fit import _basis_funs, _find_span
from .spec import SpecValidationError, require
from .subdiv_hull import (
    SubdivControlNet,
    _loft_closed_cage_from_sections,
    subdiv_to_model_mesh,
)

__all__ = [
    "DEFAULT_CTRL_U",
    "DEFAULT_CTRL_V",
    "cage_control_points",
    "cage_deviation",
    "cage_from_offsets",
    "cage_hydrostatic_report",
]

DEGREE = 3
#: sparse default: 13 station controls x 9 waterline controls (the
#: resulting cage has 15 rows including the two centreline rows)
DEFAULT_CTRL_U = 13
DEFAULT_CTRL_V = 9

#: shell rows must stay off the symmetry plane by more than the
#: SubdivControlNet 1e-7 mirror tolerance, otherwise the mirror would
#: duplicate the face and break the manifold check
_SYMMETRY_FLOOR_M = 1e-6


def _cosine_params(n: int) -> np.ndarray:
    """Cosine-clustered parameters in [0, 1] (dense at both ends)."""
    return 0.5 * (1.0 - np.cos(np.pi * np.linspace(0.0, 1.0, n)))


def _basis_matrix(params: np.ndarray, n_ctrl: int) -> np.ndarray:
    """Uniform cubic B-spline basis rows at ``params`` (Piegl A2.2).

    The knot vector is ``0..n_ctrl+3``; the curve domain is
    ``[DEGREE, n_ctrl]``, mapped from ``params`` in [0, 1].
    """
    knots = np.arange(n_ctrl + DEGREE + 1, dtype=float)
    n = knots.size - DEGREE - 1
    lo, hi = float(knots[DEGREE]), float(knots[n])
    u = lo + np.asarray(params, dtype=float) * (hi - lo)
    basis = np.zeros((u.size, n_ctrl))
    for k, uk in enumerate(u):
        span = _find_span(DEGREE, knots, float(uk))
        values = _basis_funs(DEGREE, knots, span, float(uk))
        first = span - DEGREE
        for j in range(DEGREE + 1):
            col = first + j
            if 0 <= col < n_ctrl:
                basis[k, col] = values[j]
    return basis


def _invert_uniform_cubic(data: np.ndarray) -> np.ndarray:
    """Uniform cubic B-spline control points through knot data.

    ``data`` is (N, D) sampled at the N knots of the curve.  The first
    and last controls are pinned to the first and last samples; the
    interior controls solve ``(C[i-1] + 4 C[i] + C[i+1]) / 6 = P[i]``.
    The resulting curve passes through every INTERIOR sample; the two
    end points are the 1/6-4/6-1/6 weighted averages of the pinned end
    controls and the adjacent interior controls (the design cage's end
    caps close that small remainder).  Pinning the ends keeps the
    control polygon inside the sampled span (no overhang beyond the
    table's bow/stern).
    """
    data = np.asarray(data, dtype=float)
    n = data.shape[0]
    ctrl = np.empty_like(data)
    ctrl[0] = data[0]
    ctrl[-1] = data[-1]
    if n <= 2:
        return ctrl
    if n == 3:
        ctrl[1] = (6.0 * data[1] - data[0] - data[2]) / 4.0
        return ctrl
    rows = np.zeros((n - 2, n - 2))
    rhs = np.empty((n - 2, data.shape[1]))
    for i in range(1, n - 1):
        r = i - 1
        if i == 1:
            rows[r, 0] = 4.0
            rows[r, 1] = 1.0
            rhs[r] = 6.0 * data[i] - data[0]
        elif i == n - 2:
            rows[r, r - 1] = 1.0
            rows[r, r] = 4.0
            rhs[r] = 6.0 * data[i] - data[-1]
        else:
            rows[r, r - 1] = 1.0
            rows[r, r] = 4.0
            rows[r, r + 1] = 1.0
            rhs[r] = 6.0 * data[i]
    ctrl[1:-1] = np.linalg.solve(rows, rhs)
    return ctrl


def _validate_counts(table: OffsetsTable, n_ctrl_u: int,
                     n_ctrl_v: int) -> None:
    for tag, n_ctrl, nodes in (
            ("u (stations)", n_ctrl_u, table.stations.size),
            ("v (waterlines)", n_ctrl_v, table.waterlines.size)):
        require(
            isinstance(n_ctrl, int) and DEGREE + 1 <= n_ctrl <= nodes,
            f"cage control points {tag}", n_ctrl,
            f"{DEGREE + 1} <= n_ctrl <= {nodes}",
            "a cubic cage needs at least four controls per direction and "
            "cannot carry more controls than tabulated nodes.")
    first_z = float(table.waterlines[0])
    require(
        abs(first_z) <= 1e-9,
        "table first waterline", first_z, "0 m (keel line)",
        "the cage closes the bottom at z = 0; a table that does not start "
        "at the keel line cannot be lofted into a closed control cage.")


def _sample_shell(table: OffsetsTable, n_ctrl_u: int,
                  n_ctrl_v: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Cosine-sampled x, z and half-breadth grid of the table shell."""
    ns = table.stations.size
    nw = table.waterlines.size
    pu = np.linspace(0.0, 1.0, ns)
    pv = np.linspace(0.0, 1.0, nw)
    tu = _cosine_params(n_ctrl_u)
    tv = _cosine_params(n_ctrl_v)
    xs = np.interp(tu, pu, table.stations)
    zs = np.interp(tv, pv, table.waterlines)
    y = np.empty((n_ctrl_u, n_ctrl_v))
    for i, ui in enumerate(tu):
        column = np.array([
            np.interp(ui, pu, table.half_breadths[:, j]) for j in range(nw)
        ])
        y[i] = np.interp(tv, pv, column)
    return np.asarray(xs), np.asarray(zs), y


def cage_control_points(
    table: OffsetsTable, *,
    n_ctrl_u: int = DEFAULT_CTRL_U,
    n_ctrl_v: int = DEFAULT_CTRL_V,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Control-net coordinates of the sparse cage.

    Args:
        table: tabulated hull (stations from AP, waterlines from the keel).
        n_ctrl_u: station-direction control count (>=4, <= stations).
        n_ctrl_v: waterline-direction control count (>=4, <= waterlines);
            the final cage gains two centreline rows.

    Returns:
        ``(x, z, y)``: control station abscissae (n_ctrl_u,), control
        heights (n_ctrl_v,) and half-breadths (n_ctrl_u, n_ctrl_v),
        all in metres.  ``y`` is strictly positive for shell rows and
        clipped to the moulded beam.
    """
    _validate_counts(table, n_ctrl_u, n_ctrl_v)
    xs, zs, y_samples = _sample_shell(table, n_ctrl_u, n_ctrl_v)
    x_ctrl = _invert_uniform_cubic(xs[:, None])[:, 0]
    z_ctrl = _invert_uniform_cubic(zs[:, None])[:, 0]
    y_ctrl = np.empty_like(y_samples)
    for j in range(n_ctrl_v):
        y_ctrl[:, j] = _invert_uniform_cubic(
            y_samples[:, j][:, None])[:, 0]
    half_beam = float(table.beam) / 2.0
    y_ctrl = np.clip(y_ctrl, _SYMMETRY_FLOOR_M, half_beam)
    return x_ctrl, z_ctrl, y_ctrl


def cage_from_offsets(
    table: OffsetsTable, *,
    n_ctrl_u: int = DEFAULT_CTRL_U,
    n_ctrl_v: int = DEFAULT_CTRL_V,
    name: str = "offsets_cage",
    levels: int = 3,
    draft_m: float | None = None,
    crease_flat_caps: bool = True,
) -> SubdivControlNet:
    """Build an editable, symmetric Catmull-Clark half-hull cage.

    The cage is stored as the starboard half plus the two centreline
    rows; ``SubdivControlNet`` mirrors it to a closed hull.  Creases
    along the bottom and top rows keep the flat bottom/lid from being
    rounded away by subdivision.

    Args:
        table: tabulated hull to reproduce.
        n_ctrl_u: station-direction controls (sparse design cage).
        n_ctrl_v: waterline-direction controls; two centreline rows are
            added on top of these.
        name: cage name (stored in the ``openhull-subdiv-v1`` JSON).
        levels: Catmull-Clark levels (0..5).
        draft_m: optional design draft stored in the net.
        crease_flat_caps: crease the bottom/top row so the flat bottom
            and the lid stay flat.

    Returns:
        The half-hull control net, ready for the GUI editor, the
        subdivision mesh, surface cuts and the offsets-table export.
    """
    require(
        isinstance(name, str) and bool(name.strip()),
        "cage name", name, "non-empty string",
        "a control cage needs a name for the workspace sidecar.")
    x_ctrl, z_ctrl, y_ctrl = cage_control_points(
        table, n_ctrl_u=n_ctrl_u, n_ctrl_v=n_ctrl_v)
    top_z = float(table.waterlines[-1])
    sections: list[list[tuple[float, float, float]]] = []
    for i in range(n_ctrl_u):
        section = [(float(x_ctrl[i]), 0.0, 0.0)]
        section += [(float(x_ctrl[i]), float(y_ctrl[i, j]),
                     float(z_ctrl[j])) for j in range(n_ctrl_v)]
        section.append((float(x_ctrl[i]), 0.0, top_z))
        sections.append(section)
    crease_rows = (1, n_ctrl_v) if crease_flat_caps else ()
    return _loft_closed_cage_from_sections(
        sections,
        name=name,
        crease_rows=crease_rows,
        levels=levels,
        symmetry="port_starboard",
        draft_m=draft_m,
    )


def cage_deviation(
    table: OffsetsTable,
    cage: SubdivControlNet,
    *,
    levels: int = 3,
) -> dict:
    """Measured gap between the cage limit surface and the offsets table.

    Each tabulated station is cut from the subdivided cage; at every
    tabulated waterline the starboard half-breadth is compared with the
    table (a pointwise sampled comparison, not a continuous Hausdorff
    distance).

    Returns:
        ``{"n_samples", "max_abs_m", "rms_abs_m", "max_rel_half_beam",
        "max_station_m"}``; raises when no station cut produced points.
    """
    from .hull_stitch import cut_triangle_mesh
    from .intersections import CutPlane

    mesh = subdiv_to_model_mesh(cage, levels=levels)
    zs = np.asarray(table.waterlines, dtype=float)
    span = float(zs[-1] - zs[0])
    window = max(0.05, 0.01 * span)
    errors: list[float] = []
    worst_station = 0.0
    for i, xv in enumerate(table.stations):
        plane = CutPlane(kind="station", value=float(xv), a=1.0,
                         b=0.0, c=0.0, d=-float(xv), label=f"ST{i}")
        try:
            curves = cut_triangle_mesh(mesh.vertices, mesh.triangles, plane)
        except SpecValidationError:
            continue
        if not curves:
            continue
        points = np.vstack([c.points for c in curves])
        starboard = points[points[:, 1] > 0.0]
        if starboard.shape[0] < 3:
            continue
        station_worst = 0.0
        for j, z in enumerate(zs):
            near = np.abs(starboard[:, 2] - z) <= window
            if not near.any():
                continue
            error = abs(float(starboard[near, 1].max())
                        - float(table.half_breadths[i, j]))
            errors.append(error)
            station_worst = max(station_worst, error)
        worst_station = max(worst_station, station_worst)
    require(
        bool(errors),
        "cage deviation samples", 0, ">= 1 station/waterline comparison",
        "no station cut produced starboard points; the cage does not "
        "cover the tabulated hull.")
    arr = np.asarray(errors, dtype=float)
    return {
        "n_samples": int(arr.size),
        "max_abs_m": float(arr.max()),
        "rms_abs_m": float(np.sqrt((arr * arr).mean())),
        "max_rel_half_beam": float(arr.max() / (float(table.beam) / 2.0)),
        "max_station_m": float(worst_station),
    }


def cage_hydrostatic_report(
    table: OffsetsTable,
    cage: SubdivControlNet,
    *,
    draft_m: float,
    levels: int = 3,
) -> dict:
    """Compare cage-derived hydrostatics with the source table.

    The cage is re-sliced to an :class:`OffsetsTable` at the table's own
    station/waterline counts (trimmed to odd, Simpson-compatible) and
    both tables are evaluated at ``draft_m``.  This is an indicative
    check of the design cage; the source table remains the validated
    analysis basis.
    """
    from .hydrostatics import hydrostatics_at
    from .subdiv_hull import subdiv_to_offsets_table

    n_st = int(table.stations.size)
    n_wl = int(table.waterlines.size)
    if n_st % 2 == 0:
        n_st -= 1
    if n_wl % 2 == 0:
        n_wl -= 1
    require(
        n_st >= 7 and n_wl >= 5,
        "cage table export", (n_st, n_wl), "odd counts >= 7 / >= 5",
        "Simpson-compatible offsets export needs odd grid counts.")
    cage_table = subdiv_to_offsets_table(
        cage, n_stations=n_st, n_waterlines=n_wl,
        draft_m=draft_m, levels=levels)
    source = hydrostatics_at(table, draft_m)
    rebuilt = hydrostatics_at(cage_table, draft_m)
    vol0 = float(source.displacement_volume)
    cb0 = float(source.cb)
    km0 = float(source.km)
    return {
        "draft_m": float(draft_m),
        "source": {"displacement_volume_m3": vol0, "cb": cb0, "km_m": km0},
        "cage": {
            "displacement_volume_m3": float(rebuilt.displacement_volume),
            "cb": float(rebuilt.cb),
            "km_m": float(rebuilt.km),
        },
        "delta": {
            "displacement_rel": float(
                (rebuilt.displacement_volume - vol0) / vol0),
            "cb": float(rebuilt.cb - cb0),
            "km_rel": float((rebuilt.km - km0) / km0),
        },
    }
