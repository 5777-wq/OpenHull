"""Plane-surface intersection curves: true station/waterline/buttock/
diagonal lines cut from the geomdl skin (lines-plan curves upgrade,
approved 2026-11-27).

Every curve on the lines plan becomes the REAL intersection of the
hull skin with a user-positioned plane, not a row/column of the
offsets table: stations and waterlines keep their exact isoparametric
fast path (a plane x = x0 is u = u0 on a tensor surface whose x
depends only on u), while buttocks, diagonals and ANY inclined plane
go through the general path: subdivide the skin once into a fixed
triangle mesh, mark mesh-edge sign changes of the plane's signed
distance, interpolate the crossings linearly, stitch the per-triangle
segments by SHARED MESH EDGE (exact keying - no distance tolerance),
then project every on-surface output point back onto surface AND
plane by up to 4 Newton steps on the (u, v) parameters (|f| <= 1e-9 m,
anchor a2).

Constitution provenance (AGENTS.md section 5, entry 2026-11-27): the
engine operates on the ALREADY-WHITELISTED geomdl skin (2026-10-05
entry) and produces CURVE DATA only - it feeds no hydrostatic chain
and replaces no naval formula.  The edge rule p = p0 + t*(p1 - p0),
t = f0/(f0 - f1) is elementary linear interpolation (lineage cited
for transparency: Lorensen & Cline 1987 marching-cubes edge rules).
The diagonal plane CONVENTION - normal (0, cos a, sin a), angle from
the centreline plane clamped 1-179 deg, default 45 deg, "distance" =
height of the plane's centreline crossing, i.e. b = cos a, c = sin a,
d = -c*distance - is a standard naval-architecture lines-plan drafting
definition (declared textbook gap: AGENTS.md section 5 - it stays
flagged there until a textbook section citation is secured).

Flat-bottom runs (declared): the offsets table's baseline row carries
the baseline TANGENT half-breadth (the flat-bottom width), so the
skin's v = 0 boundary is the tangent line, not the centreline.  Where
a buttock/diagonal plane passes inboard of the tangent width, the true
buttock convention runs along the bottom (z = 0) between the two
points where the plane crosses that boundary; the engine synthesises
that straight run, splices it between the two flank pieces and flags
the merged curve ``on_bottom=True`` - matching the legacy
``_buttock_height`` "section wider than target -> line runs along the
bottom" convention (task 2.4).  Bottom-run points are exact plane
points BY CONSTRUCTION (y = -d/b, z = 0) and are not surface points;
they are excluded from the Newton projection and included in the
plane-residual check, which they satisfy to zero.  On parents whose
baseline row reads zero (e.g. the JBC analytic parent, circular
bilge) no keel-row crossing exists and the flag stays False.

Declared approximation: before projection the mesh intersection is an
approximation of the skin; after refinement every on-surface point
satisfies both containment checks to the tolerances above, and the
polyline chord error is bounded by the mesh resolution (anchor a1
pins the convergence).  Curves are NOT clipped to [0, B/2]: they are
true surface curves, and the interpolant's cubic overshoot beyond the
extreme half-breadths (a few millimetres; measured in VALIDATION.md)
is kept - clipping would falsify the geometry by more than the mesh
chord error.  Degenerate triangles lying fully in the plane produce
no segment (their boundary edges are covered by neighbours);
junctions where more than two segments meet one key are chained
greedily (first branch wins) - both are declared, neither occurs on
the benchmark parents.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Sequence

import numpy as np

from .geometry import OffsetsTable
from .spec import SpecValidationError
from .surface import OffsetSurface

__all__ = [
    "CutCurve",
    "CutPlane",
    "INTERSECTION_ALGORITHMS",
    "SkinMesh",
    "curves_for_drawing",
    "cut_all",
    "cut_plane",
    "plane_set",
    "skin_mesh",
]

#: registered intersection algorithms (constitution section 8 pattern)
INTERSECTION_ALGORITHMS = {
    "marching": {
        "citation": (
            "edge sign-change linear interpolation t = f0/(f0 - f1); "
            "lineage: Lorensen & Cline 1987 marching-cubes edge rules "
            "(AGENTS.md section 5, entry 2026-11-27)"
        ),
        "applicability": (
            "any plane against the whitelisted geomdl skin; after "
            "projection refinement every point lies on surface and "
            "plane to 1e-9 m"
        ),
    },
}

#: a mesh node this close to the plane (signed distance, m) counts as
#: lying IN the plane (declared lines-plan slicing tolerance)
_EPS_ON_PLANE = 1e-5

#: strict crossing needs BOTH ends beyond this (declared tolerance)
_EPS_CROSS = 1e-5

#: segments shorter than this are dropped as degenerate (declared
#: tolerance)
_EPS_DROP = 1e-7

#: anchor a2: every output point's plane residual after refinement
_EPS_PLANE_RESIDUAL = 1e-9

#: mirror-pass loop merging tolerance (m)
_EPS_MIRROR_MERGE = 1e-4

_PLANE_KINDS = ("station", "buttock", "waterline", "diagonal")


def _swap_yz(arr: np.ndarray) -> np.ndarray:
    """geomdl embedding -> ship (x, y, z) metres.

    The whitelisted skin embeds points as (station x, waterline height,
    half-breadth) - surface.py reads the half-breadth in slot 2 - so
    the last two slots swap; this module speaks honest (x, y, z).
    """
    return arr[..., [0, 2, 1]]


class _ParamInverter:
    """Cached monotone parameter lookup along one surface axis.

    ``_invert_monotone`` re-evaluates a 3001-point lookup table on
    every call (~0.3 s); cutting a full lines plan needs hundreds of
    inversions, so the lookup table is built once and each target is
    refined by local bisection from the interpolated bracket (the same
    two-stage scheme, amortised).  The tensor separability and monotone
    coordinate are the surface.py probe's (2026-10-05, 3.6e-15 spread).
    """

    def __init__(self, surface, axis: str, sample: int = 4001):
        ts = np.linspace(0.0, 1.0, sample)
        if axis == "u":
            coords = np.array([p[0] for p in
                               surface.evaluate_list([(t, 0.0) for t in ts])])

            def coord(t):
                return float(surface.evaluate_list(
                    [(float(t), 0.0)])[0][0])
        else:
            coords = np.array([p[1] for p in
                               surface.evaluate_list([(0.0, t) for t in ts])])

            def coord(t):
                return float(surface.evaluate_list(
                    [(0.0, float(t))])[0][1])
        self._ts, self._coords, self._coord = ts, coords, coord

    def invert(self, value: float, refine_rounds: int = 50) -> float:
        t0 = float(np.interp(value, self._coords, self._ts))
        span = 1.0 / (self._ts.size - 1)
        lo, hi = max(0.0, t0 - span), min(1.0, t0 + span)
        c_lo, c_hi = self._coord(lo), self._coord(hi)
        if not (min(c_lo, c_hi) <= value <= max(c_lo, c_hi)):
            return t0  # bracket lost: keep the coarse answer
        if value == c_lo:
            return lo
        if value == c_hi:
            return hi
        for _ in range(refine_rounds):
            mid = 0.5 * (lo + hi)
            c = self._coord(mid)
            if (c < value) == (c_lo < value):
                lo, c_lo = mid, c
            else:
                hi, c_hi = mid, c
        return 0.5 * (lo + hi)


# ---------------------------------------------------------------------------
# data containers
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class CutPlane:
    """A cutting plane ``a*x + b*y + c*z + d = 0`` in ship coordinates.

    ``kind`` selects the convention: "station" (x = value), "buttock"
    (y = value), "waterline" (z = value), "diagonal" (normal
    (0, cos a, sin a); ``value`` = height of the centreline crossing).
    ``label`` is the drawing tag, e.g. "ST 10.0" / "WL 12.500" /
    "BT 5.625" / "DG45 8.000".
    """

    kind: str
    value: float
    a: float
    b: float
    c: float
    d: float
    label: str

    def to_dict(self) -> dict:
        return {
            "kind": self.kind,
            "value": float(self.value),
            "a": float(self.a),
            "b": float(self.b),
            "c": float(self.c),
            "d": float(self.d),
            "label": self.label,
        }


@dataclass(frozen=True)
class CutCurve:
    """One intersection polyline: ordered (N, 3) points in metres.

    Ordered stern->bow (ascending x; ties broken by ascending z, then
    y), so station curves read bottom->top and buttock/diagonal curves
    read aft->fore.  ``on_bottom`` marks curves carrying a synthesised
    flat-bottom run along z = 0 (see module docstring).
    """

    kind: str
    value: float
    points: np.ndarray
    closed: bool
    on_bottom: bool
    length_m: float
    label: str

    def to_dict(self) -> dict:
        return {
            "kind": self.kind,
            "value": float(self.value),
            "label": self.label,
            "closed": bool(self.closed),
            "on_bottom": bool(self.on_bottom),
            "length_m": float(self.length_m),
            "points": np.asarray(self.points, dtype=float).tolist(),
        }


@dataclass(frozen=True)
class SkinMesh:
    """One-shot triangle mesh over the skin (JSON-free handle).

    Uniform in the surface parameters (``u = i/nu``, ``v = j/nv``);
    every grid cell splits along its fixed diagonal (n00-n11) into two
    triangles, so interior mesh edges are shared by exactly two
    triangles and stitching keys are exact.  ``points`` is
    (nu+1, nv+1, 3) SHIP-ORDER metres (x, y, z) - the geomdl
    embedding's (x, height, half-breadth) slots are reordered at build
    time (see :func:`_swap_yz`) - and ``params`` holds the matching
    (u, v).  ``inv_u`` / ``inv_v`` are the cached parameter inverters
    the fast path shares across all cuts of this mesh.
    """

    skin: OffsetSurface
    nu: int
    nv: int
    points: np.ndarray
    params: np.ndarray
    inv_u: "_ParamInverter"
    inv_v: "_ParamInverter"


# ---------------------------------------------------------------------------
# plane_set: batch plane construction with span guards
# ---------------------------------------------------------------------------

def plane_set(
    kind: str,
    *,
    positions: Sequence[float] | None = None,
    first: float | None = None,
    last: float | None = None,
    step: float | None = None,
    count: int | None = None,
    diagonal_angle_deg: float = 45.0,
    table: OffsetsTable | None = None,
) -> list[CutPlane]:
    """Build a batch of cutting planes of one ``kind``.

    Either explicit ``positions`` or the uniform family
    ``first/last/step`` or ``first/last/count``.  With a ``table``
    given, every value is guarded against the tabulated span (the skin
    refuses to extrapolate, AGENTS.md section 6).  Diagonal angle is
    clamped to 1-179 deg (standard lines-plan convention); its
    ``value`` is the height of the plane's centreline crossing.
    """
    if kind not in _PLANE_KINDS:
        raise SpecValidationError(
            "plane kind", kind, f"one of {_PLANE_KINDS}",
            "the lines-plan engine cuts stations, buttocks, waterlines "
            "and diagonals; anything else is not a lines-plan curve.")

    values = _resolve_values(positions, first, last, step, count)
    if table is not None:
        _guard_span(kind, values, table)

    return [_make_plane(kind, float(v), diagonal_angle_deg) for v in values]


def _resolve_values(positions, first, last, step, count) -> np.ndarray:
    if positions is not None:
        values = np.asarray(positions, dtype=float)
        if values.size == 0:
            raise SpecValidationError(
                "positions", positions, "at least one value",
                "an empty plane set cuts nothing; drop the call "
                "instead of asking for zero planes.")
        return values
    if first is None or last is None:
        raise SpecValidationError(
            "plane_set arguments", (first, last),
            "either positions= or first=/last=",
            "a plane family needs an explicit position list or a "
            "first/last span (with step or count).")
    if step is not None:
        if not step > 0.0:
            raise SpecValidationError(
                "step", step, "> 0",
                "a non-positive step cannot space a plane family.")
        values = np.arange(first, last + 0.5 * step, step)
    elif count is not None:
        if count < 2:
            raise SpecValidationError(
                "count", count, ">= 2",
                "a first/last family needs at least its two endpoints.")
        values = np.linspace(first, last, count)
    else:
        raise SpecValidationError(
            "plane_set arguments", step,
            "step= or count= together with first=/last=",
            "a first/last span needs either a step or a count.")
    if values.size == 0:
        raise SpecValidationError(
            "plane family", (first, last, step), "at least one plane",
            "the requested span/step produced no plane.")
    return values


def _guard_span(kind: str, values: np.ndarray, table: OffsetsTable) -> None:
    z_lo = float(np.min(table.waterlines))
    z_hi = float(np.max(table.waterlines))
    if kind == "station":
        lo, hi = 0.0, float(table.lpp)
    elif kind == "buttock":
        lo, hi = 0.0, float(table.beam) / 2.0
    elif kind == "waterline":
        lo, hi = z_lo, z_hi
    else:
        lo, hi = z_lo, z_hi  # diagonal reach checked again at cut time
    bad = values[(values < lo - 1e-12) | (values > hi + 1e-12)]
    if bad.size:
        raise SpecValidationError(
            f"{kind} position", float(bad[0]), f"[{lo:.3f}, {hi:.3f}] m",
            "the skin interpolates the tabulated span only; a plane "
            "outside it would cut nothing (or extrapolate, which the "
            "constitution refuses).")


def _make_plane(kind: str, value: float, angle_deg: float) -> CutPlane:
    if kind == "station":
        return CutPlane(kind=kind, value=value, a=1.0, b=0.0, c=0.0,
                        d=-value, label=f"ST {value:.1f}")
    if kind == "buttock":
        return CutPlane(kind=kind, value=value, a=0.0, b=1.0, c=0.0,
                        d=-value, label=f"BT {value:.3f}")
    if kind == "waterline":
        return CutPlane(kind=kind, value=value, a=0.0, b=0.0, c=1.0,
                        d=-value, label=f"WL {value:.3f}")
    # diagonal: normal (0, cos a, sin a); value = centreline crossing
    # height; d = -c*value so that z = value at y = 0.  Convention with
    # dual evidence, AGENTS.md section 5 entry 2026-11-27.
    a_rad = np.deg2rad(float(np.clip(angle_deg, 1.0, 179.0)))
    b, c = float(np.cos(a_rad)), float(np.sin(a_rad))
    return CutPlane(kind=kind, value=value, a=0.0, b=b, c=c,
                    d=-c * value,
                    label=f"DG{int(round(float(angle_deg)))} {value:.3f}")


# ---------------------------------------------------------------------------
# skin_mesh
# ---------------------------------------------------------------------------

def skin_mesh(skin: OffsetSurface, *, nu: int = 400, nv: int = 160) -> SkinMesh:
    """Subdivide the skin once on a uniform parameter grid (reusable).

    Defaults follow the approved lines-plan plan (400 x 160, about
    64k nodes); anchor a8
    times the full cut on the dev machine - if the pure-Python geomdl
    evaluation outgrows the budget, lower the counts and record the
    calibre in VALIDATION.md.
    """
    if nu < 2 or nv < 2:
        raise SpecValidationError(
            "mesh resolution", (nu, nv), ">= 2 cells in each direction",
            "a triangle mesh needs at least a 2x2 node grid; finer "
            "grids reduce the chord error quadratically (anchor a1).")
    us = np.linspace(0.0, 1.0, nu + 1)
    vs = np.linspace(0.0, 1.0, nv + 1)
    uu, vv = np.meshgrid(us, vs, indexing="ij")
    ev = skin.surface.evaluate_list(
        [(float(u), float(v)) for u, v in zip(uu.ravel(), vv.ravel())])
    pts = _swap_yz(np.array(ev, dtype=float)).reshape(nu + 1, nv + 1, 3)
    params = np.stack([uu, vv], axis=-1)
    inv_u = _ParamInverter(skin.surface, "u", sample=2001)
    inv_v = _ParamInverter(skin.surface, "v", sample=2001)
    return SkinMesh(skin=skin, nu=nu, nv=nv, points=pts, params=params,
                    inv_u=inv_u, inv_v=inv_v)


# ---------------------------------------------------------------------------
# cut_plane / cut_all
# ---------------------------------------------------------------------------

def cut_plane(
    mesh: SkinMesh,
    plane: CutPlane,
    *,
    algorithm: str = "marching",
    project: bool = True,
    mirror: bool = False,
) -> list[CutCurve]:
    """Cut one plane against the meshed skin; returns 0+ curves.

    Stations/waterlines take the exact isoparametric fast path whenever
    the plane coefficients match the canonical form; everything else
    (buttocks, diagonals, inclined planes) goes through the marching
    path.  ``mirror=True`` also cuts the y->-y side (the lines-plan
    mirror pass) and merges touching half curves into closed loops -
    the entry point the trimmed-waterplane module reuses.
    """
    if algorithm not in INTERSECTION_ALGORITHMS:
        raise SpecValidationError(
            "algorithm", algorithm,
            f"one of {sorted(INTERSECTION_ALGORITHMS)}",
            "only registered intersection algorithms may run; the "
            "registry carries the citation and applicability of each.")

    curves = _cut_one(mesh, plane, project=project)
    if mirror:
        # Mirror convention: mirror the MODEL (y -> -y); the port curve in
        # ship coordinates satisfies the plane with b negated (d keeps
        # the plane's other offsets - flipping d would move z-offsets
        # of waterline-like planes too).  For b = 0 planes the
        # anti-plane IS the plane - the flipped mesh still makes this
        # the port half, not a duplicate.
        anti = replace(plane, b=-plane.b)
        curves = curves + _cut_one(mesh, anti, project=project,
                                   y_sign=-1.0)
        curves = _merge_mirror_loops(curves)
    return curves


def cut_all(mesh: SkinMesh, planes: Sequence[CutPlane],
            **kwargs: object) -> list[CutCurve]:
    """Cut every plane; flat list of curves in the planes' order."""
    out: list[CutCurve] = []
    for plane in planes:
        out.extend(cut_plane(mesh, plane, **kwargs))  # type: ignore[arg-type]
    return out


def _cut_one(mesh: SkinMesh, plane: CutPlane, *, project: bool,
             y_sign: float = 1.0) -> list[CutCurve]:
    if plane.kind in ("station", "waterline") and _is_canonical(plane):
        return _cut_fast(mesh, plane, mesh.inv_u, mesh.inv_v,
                         y_sign=y_sign)
    return _cut_general(mesh, plane, project=project, y_sign=y_sign)


def _is_canonical(plane: CutPlane) -> bool:
    if plane.kind == "station":
        return (abs(plane.a - 1.0) < 1e-12 and abs(plane.b) < 1e-12
                and abs(plane.c) < 1e-12
                and abs(plane.d + plane.value) < 1e-9)
    if plane.kind == "waterline":
        return (abs(plane.c - 1.0) < 1e-12 and abs(plane.a) < 1e-12
                and abs(plane.b) < 1e-12
                and abs(plane.d + plane.value) < 1e-9)
    return False


# ---------------------------------------------------------------------------
# fast path: exact isoparametric stations / waterlines
# ---------------------------------------------------------------------------

def _cut_fast(mesh: SkinMesh, plane: CutPlane, inv_u: "_ParamInverter",
              inv_v: "_ParamInverter", n_samples: int = 401,
              y_sign: float = 1.0) -> list[CutCurve]:
    """Exact station/waterline curve: u0 (v0) inverted, then sampled.

    Sampling runs on a uniform parameter grid seeded with the skin's
    own node parameters (``u_nodes`` / ``v_nodes``), so the polyline
    passes through every tabulated station / waterline exactly (anchor
    a3) while staying dense between them.  ``y_sign=-1`` mirrors the
    curve to the port side (the trimmed-waterline module's mirror
    pass).
    """
    skin = mesh.skin
    surface = skin.surface
    if plane.kind == "station":
        u0 = inv_u.invert(plane.value)
        vq = np.union1d(np.linspace(0.0, 1.0, n_samples),
                        np.asarray(skin.v_nodes, dtype=float))
        # the inverted node parameters carry ~1e-12 noise: drop samples
        # nearer than 1e-9 to their neighbour (a doubled keel point
        # would fold the polyline back on itself)
        vq = vq[np.concatenate([[True], np.diff(vq) > 1e-9])]
        ev = surface.evaluate_list([(float(u0), float(v)) for v in vq])
        pts = _swap_yz(np.array(ev, dtype=float))
        # x depends only on u: pin the plane coordinate to the surface's
        # own value at the refined u0 (plane residual -> machine zero)
        pts[:, 0] = pts[0, 0]
    else:
        v0 = inv_v.invert(plane.value)
        uq = np.union1d(np.linspace(0.0, 1.0, n_samples),
                        np.asarray(skin.u_nodes, dtype=float))
        uq = uq[np.concatenate([[True], np.diff(uq) > 1e-9])]
        ev = surface.evaluate_list([(float(u), float(v0)) for u in uq])
        pts = _swap_yz(np.array(ev, dtype=float))
        pts[:, 2] = pts[0, 2]  # z depends only on v: pin to v0's z
    if y_sign < 0:
        pts[:, 1] = -pts[:, 1]
    # NO y-clip on curves: the curve is the true surface curve and the
    # interpolant's overshoot beyond B/2 / undershoot below 0 (a few mm
    # at most, measured in VALIDATION.md) is kept - clipping would
    # falsify the geometry by more than the mesh chord error (a1)
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    return [CutCurve(kind=plane.kind, value=plane.value, points=pts,
                     closed=False, on_bottom=False,
                     length_m=float(seg.sum()), label=plane.label)]


# ---------------------------------------------------------------------------
# general path: marching on the fixed-diagonal triangle mesh
# ---------------------------------------------------------------------------

def _edge_registry(nu: int, nv: int):
    """Unique mesh edges: H/V grid edges + the fixed cell diagonals.

    Returns flat endpoint-node arrays (H ids first, then V, then D)
    and a list mapping each edge id to its incident (i, j, tri)
    triangles.  tri 1 = (n00, n10, n11), tri 2 = (n00, n11, n01).
    """
    h_i = np.repeat(np.arange(nu), nv + 1)
    h_j = np.tile(np.arange(nv + 1), nu)
    v_i = np.repeat(np.arange(nu + 1), nv)
    v_j = np.tile(np.arange(nv), nu + 1)
    d_i = np.repeat(np.arange(nu), nv)
    d_j = np.tile(np.arange(nv), nu)

    def nid(ii, jj):
        return ii * (nv + 1) + jj

    e0 = np.concatenate([nid(h_i, h_j), nid(v_i, v_j), nid(d_i, d_j)])
    e1 = np.concatenate([nid(h_i + 1, h_j), nid(v_i, v_j + 1),
                         nid(d_i + 1, d_j + 1)])

    incident: list[tuple] = []
    for k in range(e0.size):
        if k < nu * (nv + 1):                # H(i, j)
            i, j = k // (nv + 1), k % (nv + 1)
            inc = []
            if j < nv:          # bottom edge of cell (i, j) -> tri 1
                inc.append((i, j, 1))
            if j > 0:           # top edge of cell (i, j-1) -> tri 2
                inc.append((i, j - 1, 2))
        elif k < nu * (nv + 1) + (nu + 1) * nv:   # V(i, j)
            kk = k - nu * (nv + 1)
            i, j = kk // nv, kk % nv
            inc = []
            if i < nu:          # left edge of cell (i, j) -> tri 2
                inc.append((i, j, 2))
            if i > 0:           # right edge of cell (i-1, j) -> tri 1
                inc.append((i - 1, j, 1))
        else:                                 # D(i, j)
            kk = k - nu * (nv + 1) - (nu + 1) * nv
            i, j = kk // nv, kk % nv
            inc = [(i, j, 1), (i, j, 2)]
        incident.append(tuple(inc))
    return e0, e1, incident


def _edge_id(tag: str, i: int, j: int, nu: int, nv: int) -> int:
    if tag == "H":
        return i * (nv + 1) + j
    if tag == "V":
        return nu * (nv + 1) + i * nv + j
    return nu * (nv + 1) + (nu + 1) * nv + i * nv + j


def _cut_general(mesh: SkinMesh, plane: CutPlane, *, project: bool,
                 y_sign: float = 1.0) -> list[CutCurve]:
    nu, nv = mesh.nu, mesh.nv
    pts = mesh.points.copy()
    if y_sign < 0:  # mirror pass: the port side is the y-negated model
        pts[..., 1] = -pts[..., 1]
    par_flat = mesh.params.reshape(-1, 2)
    flat = pts.reshape(-1, 3)
    f_nodes = (plane.a * pts[..., 0] + plane.b * pts[..., 1]
               + plane.c * pts[..., 2] + plane.d)
    F = f_nodes.ravel()
    on = np.abs(F) <= _EPS_ON_PLANE

    # -- reachability guard: a plane entirely on one side of the mesh
    #    cuts nothing; refuse with the reachable numbers instead of
    #    silently returning an empty list (constitution section 6).
    if F.min() > _EPS_ON_PLANE or F.max() < -_EPS_ON_PLANE:
        lo, hi = _reachable_range(plane, flat)
        raise SpecValidationError(
            f"{plane.kind} position", plane.value,
            f"reachable band [{lo:.3f}, {hi:.3f}] m",
            "the plane lies wholly outside the meshed hull - no "
            "intersection exists; the engine refuses rather than "
            "return an empty curve that reads like a valid cut.")

    e0, e1, incident = _edge_registry(nu, nv)
    f_e0, f_e1 = F[e0], F[e1]
    on0, on1 = on[e0], on[e1]
    cross = ((~on0) & (~on1)
             & (((f_e0 < -_EPS_CROSS) & (f_e1 > _EPS_CROSS))
                | ((f_e0 > _EPS_CROSS) & (f_e1 < -_EPS_CROSS))))

    key_pos: dict = {}

    def vertex_key(idx: int):
        key = ("v", int(idx))
        if key not in key_pos:
            key_pos[key] = (flat[idx], par_flat[idx])
        return key

    edge_keys: dict = {}
    for k in np.nonzero(on0 | on1)[0]:
        if on0[k] and on1[k]:
            edge_keys[int(k)] = [vertex_key(e0[k]), vertex_key(e1[k])]
        elif on0[k]:
            edge_keys[int(k)] = [vertex_key(e0[k])]
        else:
            edge_keys[int(k)] = [vertex_key(e1[k])]
    for k in np.nonzero(cross)[0]:
        t = f_e0[k] / (f_e0[k] - f_e1[k])
        pos = flat[e0[k]] + t * (flat[e1[k]] - flat[e0[k]])
        prm = par_flat[e0[k]] + t * (par_flat[e1[k]] - par_flat[e0[k]])
        key = ("e", int(k))
        key_pos[key] = (pos, prm)
        edge_keys[int(k)] = [key]

    # -- per-triangle segments: gather the triangle's crossing keys
    #    (its 3 edges' crossings + its on-plane corners); exactly two
    #    distinct keys make one segment.
    tri_corners = {1: ((0, 0), (1, 0), (1, 1)), 2: ((0, 0), (1, 1), (0, 1))}
    tri_edges = {1: (("H", 0, 0), ("V", 1, 0), ("D", 0, 0)),
                 2: (("D", 0, 0), ("H", 0, 1), ("V", 0, 0))}
    candidates: set = set()
    for k, keys in edge_keys.items():
        if keys:
            candidates.update(incident[k])
    segments: list = []
    seen: set = set()
    for (ci, cj, tri) in sorted(candidates):
        keys: list = []
        for tag, di, dj in tri_edges[tri]:
            eid = _edge_id(tag, ci + di, cj + dj, nu, nv)
            keys.extend(edge_keys.get(eid, ()))
        for di, dj in tri_corners[tri]:
            n = (ci + di) * (nv + 1) + (cj + dj)
            if on[n]:
                keys.append(vertex_key(n))
        uniq = list(dict.fromkeys(keys))
        if len(uniq) != 2:
            continue  # 0/1/>2 keys: empty or fully-in-plane triangle
        ka, kb = uniq
        if ka == kb:
            continue
        seg_id = tuple(sorted((ka, kb)))
        if seg_id in seen:
            continue
        seen.add(seg_id)
        pa, pb = key_pos[ka][0], key_pos[kb][0]
        if float(np.linalg.norm(pb - pa)) < _EPS_DROP:
            continue
        segments.append((ka, kb))

    chains = _chain_segments(segments, key_pos)
    chains = _orient_chains(chains)
    chains = _splice_bottom_runs(mesh, plane, chains)
    if project:
        chains = _project_points(mesh, plane, chains, y_sign=y_sign)
    return [_finalize(plane, c) for c in chains]


def _reachable_range(plane: CutPlane, flat: np.ndarray) -> tuple:
    """The plane's value band over the mesh nodes (for refusal texts)."""
    if plane.kind == "station":
        return float(flat[:, 0].min()), float(flat[:, 0].max())
    if plane.kind == "buttock":
        return float(flat[:, 1].min()), float(flat[:, 1].max())
    if plane.kind == "waterline":
        return float(flat[:, 2].min()), float(flat[:, 2].max())
    if abs(plane.c) < 1e-12:  # value convention needs a centreline crossing
        return -float("inf"), float("inf")
    q = (plane.b * flat[:, 1] + plane.c * flat[:, 2]) / plane.c
    return float(q.min()), float(q.max())


# ---------------------------------------------------------------------------
# chaining, bottom runs, projection, ordering
# ---------------------------------------------------------------------------

def _chain_segments(segments, key_pos) -> list[dict]:
    """Walk segments into ordered point/parameter chains by shared keys.

    Each chain dict carries ``points`` (N, 3), ``params`` (N, 2),
    ``closed`` and the two end ``keys`` (params let the Newton
    projection start inside its basin; keys let the bottom-run splice
    reconnect chains).
    """
    adj: dict = {}
    for si, (ka, kb) in enumerate(segments):
        adj.setdefault(ka, []).append(si)
        adj.setdefault(kb, []).append(si)
    used: set = set()
    out: list[dict] = []

    def walk(start_key, start_seg) -> None:
        used.add(start_seg)
        chain = [start_key]
        ka, kb = segments[start_seg]
        cur = kb if ka == start_key else ka
        chain.append(cur)
        closed = False
        while cur != chain[0]:
            nxt = [s for s in adj.get(cur, ()) if s not in used]
            if not nxt:
                break
            s = nxt[0]
            used.add(s)
            ka, kb = segments[s]
            cur = kb if ka == cur else ka
            chain.append(cur)
        else:
            closed = True
        if closed:
            chain = chain[:-1]  # the wrap-around repeat of the start key
        pts = np.array([key_pos[k][0] for k in chain], dtype=float)
        prs = np.array([key_pos[k][1] for k in chain], dtype=float)
        out.append({"points": pts, "params": prs, "closed": closed,
                    "on_bottom": False,
                    "keys": (chain[0], chain[-1] if not closed else None)})

    for k, sl in adj.items():
        if len(sl) == 1 and sl[0] not in used:
            walk(k, sl[0])
    for si in range(len(segments)):
        if si not in used:
            walk(segments[si][0], si)
    return out


def _orient_chains(chains: list[dict]) -> list[dict]:
    """Order every chain stern->bow (ascending (x, z, y)); closed loops
    rotate to their lexicographic minimum, heading the ascending way."""
    out = []
    for c in chains:
        pts, prs = c["points"], c["params"]

        def key(p):
            return (p[0], p[2], p[1])

        n = pts.shape[0]
        if c["closed"] and n > 2:
            i0 = min(range(n), key=lambda k: key(pts[k]))
            nxt = (i0 + 1) % n
            prv = (i0 - 1) % n
            if key(pts[prv]) < key(pts[nxt]):
                idx = [i0] + list(range(i0 - 1, -1, -1)) + \
                    list(range(n - 1, i0, -1))
            else:
                idx = list(range(i0, n)) + list(range(0, i0))
            pts, prs = pts[idx], prs[idx]
        elif not c["closed"] and n > 1:
            if key(pts[-1]) < key(pts[0]):
                pts, prs = pts[::-1].copy(), prs[::-1].copy()
        out.append(dict(c, points=pts, params=prs))
    return out


def _splice_bottom_runs(mesh: SkinMesh, plane: CutPlane,
                        chains: list[dict]) -> list[dict]:
    """Synthesise the flat-bottom run between keel-row chain ends.

    The skin's v = 0 boundary carries the baseline tangent half-breadth
    (the flat-bottom width).  Where a buttock/diagonal plane passes
    inboard of it, the conventional buttock line runs along z = 0
    between the two points where the plane crosses that boundary; the
    run is spliced between the two flank pieces and the merged chain is
    flagged ``on_bottom``.  A plane with |b| ~ 0 (horizontal) has no
    bottom concept; parents whose baseline row reads zero never
    produce keel-row ends.
    """
    if abs(plane.b) < 1e-12 or len(chains) < 2:
        return chains
    nv = mesh.nv
    v_thr = 0.5 / nv
    y_bottom = -plane.d / plane.b  # ship frame (the caller's plane is)
    keel_y = abs(mesh.points[:, 0, 1])  # v = 0 row: |tangent half-breadth|
    keel_x = mesh.points[:, 0, 0]

    ends: list = []  # (x, chain_idx, end_idx)
    for ci, c in enumerate(chains):
        if c["closed"] or c["keys"][1] is None:
            continue
        for eidx in (0, c["points"].shape[0] - 1):
            if float(c["params"][eidx, 1]) <= v_thr:
                ends.append((float(c["points"][eidx, 0]), ci, eidx))
    if len(ends) < 2:
        return chains
    ends.sort()

    consumed: set = set()
    merged_chains: list = []
    for (x1, c1, e1), (x2, c2, e2) in zip(ends[:-1], ends[1:]):
        if c1 == c2 or c1 in consumed or c2 in consumed:
            continue
        span = (keel_x >= x1 - 1e-9) & (keel_x <= x2 + 1e-9)
        if span.any() and float(keel_y[span].min()) < y_bottom - 1e-6:
            continue  # the bottom band does not cover the run
        A, B = chains[c1], chains[c2]
        pa, pb = A["points"][e1], B["points"][e2]
        # both flank pieces are stern->bow ordered, so the keel entry
        # sits last on the aft piece and first on the fore piece
        n_run = max(2, int((x2 - x1) / 4.0) + 2)
        xs = np.linspace(pa[0], pb[0], n_run)
        run_pts = np.stack([xs, np.full(n_run, y_bottom),
                            np.zeros(n_run)], axis=1)
        run_par = np.full((n_run, 2), np.nan)
        pts = np.vstack([A["points"], run_pts[1:-1], B["points"]])
        prs = np.vstack([A["params"], run_par[1:-1], B["params"]])
        surf = np.concatenate([
            np.ones(A["points"].shape[0], dtype=bool),
            np.zeros(max(n_run - 2, 0), dtype=bool),
            np.ones(B["points"].shape[0], dtype=bool)])
        merged_chains.append({
            "points": pts, "params": prs, "closed": False,
            "on_bottom": True, "keys": (A["keys"][0], B["keys"][1]),
            "on_surface": surf, "sources": (c1, c2),
        })
        consumed.update((c1, c2))
    if not merged_chains:
        return chains
    # sanity: a merged curve must be x-monotone stern->bow; if the
    # pairing misfired, keep the flank pieces unmerged instead
    safe: list = [c for i, c in enumerate(chains) if i not in consumed]
    for c in merged_chains:
        if np.all(np.diff(c["points"][:, 0]) >= -1e-9):
            safe.append(c)
        else:
            safe.extend(chains[i] for i in c["sources"])
    return safe


def _project_points(mesh: SkinMesh, plane: CutPlane,
                    chains: list[dict], y_sign: float = 1.0
                    ) -> list[dict]:
    """Newton-project every on-surface output point onto surface AND
    plane.

    f(u, v) = a*x + b*y_sign*y(u,v) + c*z(u,v) + d (the mirror pass
    evaluates the starboard surface and flips the y slot); a batched
    gradient step (du, dv) = -f * grad f / |grad f|^2 solves f = 0
    exactly for a linear point map; up to 4 rounds with a parameter
    step clamp handle glancing-angle spots (anchor a2: residual
    <= 1e-9 m).  Bottom-run points (non-finite params) are exact
    plane points by construction and skip the projection.
    """
    surface = mesh.skin.surface
    P = np.vstack([c["points"] for c in chains])
    UV = np.vstack([c["params"] for c in chains])
    on_surf = np.concatenate([
        c.get("on_surface", np.ones(c["points"].shape[0], dtype=bool))
        for c in chains])
    g3 = np.array([plane.a, plane.b, plane.c], dtype=float)
    # the gradient comes from RAW starboard evaluations (f inherits the
    # y flip), the residual acts on the ship-frame (already flipped) P
    g_raw = np.array([plane.a, plane.b * y_sign, plane.c], dtype=float)
    h = 1.0 / max(mesh.nu, mesh.nv) * 1e-3
    step_max = 0.25 / max(mesh.nu, mesh.nv)
    for _ in range(4):
        f = P @ g3 + plane.d
        active = on_surf & (np.abs(f) > _EPS_PLANE_RESIDUAL)
        if not active.any():
            break
        idx = np.nonzero(active)[0]
        uv = UV[idx]
        su_p = _swap_yz(np.array(surface.evaluate_list(
            [(float(u) + h, float(v)) for u, v in uv])))
        su_m = _swap_yz(np.array(surface.evaluate_list(
            [(float(u) - h, float(v)) for u, v in uv])))
        sv_p = _swap_yz(np.array(surface.evaluate_list(
            [(float(u), float(v) + h) for u, v in uv])))
        sv_m = _swap_yz(np.array(surface.evaluate_list(
            [(float(u), float(v) - h) for u, v in uv])))
        gu = ((su_p - su_m) / (2.0 * h)) @ g_raw
        gv = ((sv_p - sv_m) / (2.0 * h)) @ g_raw
        denom = np.maximum(gu * gu + gv * gv, 1e-18)
        du = -f[idx] * gu / denom
        dv = -f[idx] * gv / denom
        norm = np.hypot(du, dv)
        scale = np.minimum(1.0, step_max / np.maximum(norm, 1e-30))
        uv = UV[idx].copy()
        uv[:, 0] = np.clip(uv[:, 0] + du * scale, 0.0, 1.0)
        uv[:, 1] = np.clip(uv[:, 1] + dv * scale, 0.0, 1.0)
        UV[idx] = uv
        P[idx] = _swap_yz(np.array(surface.evaluate_list(
            [(float(u), float(v)) for u, v in uv])))
        if y_sign < 0:
            P[idx, 1] = -P[idx, 1]
    resid = np.abs(P @ g3 + plane.d)
    if float(resid.max()) > _EPS_PLANE_RESIDUAL:
        raise SpecValidationError(
            "plane residual after projection", float(resid.max()),
            f"<= {_EPS_PLANE_RESIDUAL:.1e} m",
            "the Newton projection did not converge on every point - "
            "the plane runs glancing along the surface there; the "
            "engine refuses rather than emit off-plane points.")
    out = []
    pos = 0
    for c in chains:
        m = c["points"].shape[0]
        c2 = dict(c)
        c2["points"] = P[pos:pos + m].copy()
        out.append(c2)
        pos += m
    return out


def _finalize(plane: CutPlane, c: dict) -> CutCurve:
    pts = np.asarray(c["points"], dtype=float)
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    if bool(c["closed"]) and pts.shape[0] > 2:
        # a closed curve's length is its PERIMETER: count the segment
        # that closes the loop back to the start point (the multi-patch
        # meshing round exposed the omission - open curves unchanged)
        seg = np.append(seg, float(np.linalg.norm(pts[0] - pts[-1])))
    return CutCurve(kind=plane.kind, value=plane.value, points=pts,
                    closed=bool(c["closed"]),
                    on_bottom=bool(c["on_bottom"]),
                    length_m=float(seg.sum()), label=plane.label)


# ---------------------------------------------------------------------------
# mirror pass (lines-plan convention; entry point for the
# trimmed-waterplane loops)
# ---------------------------------------------------------------------------

def _merge_mirror_loops(curves: list[CutCurve]) -> list[CutCurve]:
    """Join mirrored half curves whose endpoints touch (<= 1e-4 m)."""
    if len(curves) < 2:
        return curves
    used: set = set()
    out: list[CutCurve] = []
    for i, c in enumerate(curves):
        if i in used:
            continue        # consumed by an earlier merge
        if c.closed:
            out.append(c)
            continue
        match = None
        touch = None
        for j in range(i + 1, len(curves)):
            if j in used or curves[j].closed:
                continue
            for ea in (0, len(c.points) - 1):
                for eb in (0, len(curves[j].points) - 1):
                    dd = float(np.linalg.norm(c.points[ea]
                                              - curves[j].points[eb]))
                    if dd <= _EPS_MIRROR_MERGE and (touch is None
                                                    or dd < touch[0]):
                        match, touch = j, (dd, ea, eb)
        if match is None:
            out.append(c)
            continue
        other = curves[match]
        used.add(match)
        _, ea, eb = touch
        # c_part runs toward the touching end; o_part runs away from it
        c_part = c.points if ea == len(c.points) - 1 else c.points[::-1]
        o_part = (other.points if eb == 0
                  else other.points[::-1])
        # o_part starts AT the touching endpoint (== c_part's end):
        # skip its first point so the junction is never repeated
        pts = np.vstack([c_part, o_part[1:]])
        closed = False
        if float(np.linalg.norm(pts[0] - pts[-1])) <= _EPS_MIRROR_MERGE:
            pts = pts[:-1]
            closed = True
        pts, _ = _orient_points(pts, closed)
        seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
        out.append(replace(c, points=pts, closed=closed,
                           length_m=float(seg.sum())))
    return out


def _orient_points(points: np.ndarray, closed: bool) -> tuple:
    """The CutCurve-level ordering (see :func:`_orient_chains`)."""

    def key(p):
        return (p[0], p[2], p[1])

    pts = np.asarray(points, dtype=float)
    n = pts.shape[0]
    if closed and n > 2:
        i0 = min(range(n), key=lambda k: key(pts[k]))
        nxt, prv = (i0 + 1) % n, (i0 - 1) % n
        if key(pts[prv]) < key(pts[nxt]):
            idx = [i0] + list(range(i0 - 1, -1, -1)) + \
                list(range(n - 1, i0, -1))
        else:
            idx = list(range(i0, n)) + list(range(0, i0))
        pts = pts[idx]
    elif not closed and n > 1:
        if key(pts[-1]) < key(pts[0]):
            pts = pts[::-1].copy()
    return pts, closed


# ---------------------------------------------------------------------------
# drawing bridge
# ---------------------------------------------------------------------------

def curves_for_drawing(curves: Sequence[CutCurve]) -> dict:
    """Group cut curves for the drawing/DXF consumers.

    Returns ``{"stations": [...], "waterlines": [...], "buttocks":
    [...], "diagonals": [...]}`` of :meth:`CutCurve.to_dict` records;
    the 3D points let each view project its own plane (sheer (x, z),
    body plan (+-y, z), half-breadth (x, y)).
    """
    out: dict = {"stations": [], "waterlines": [], "buttocks": [],
                 "diagonals": []}
    for c in curves:
        out.setdefault(f"{c.kind}s", []).append(c.to_dict())
    return out


def parse_plane_spec(spec: str, table: OffsetsTable) -> list[CutPlane]:
    """Parse 'station@140,waterline@8,diagonal@2@45' into CutPlanes.

    One value per token; every value is span-guarded against the hull's
    own table (the ``plane_set`` guard, section 6 discipline).  Shared
    by the CLI ``hull-lines`` command and the local GUI lines route
    (Stage 1) so both surfaces speak the same plane language."""
    planes: list[CutPlane] = []
    for token in spec.split(","):
        token = token.strip()
        if not token:
            continue
        parts = token.split("@")
        kind = parts[0].strip().lower()
        if kind == "diagonal" and len(parts) in (2, 3):
            planes.extend(plane_set(
                "diagonal", positions=[float(parts[1])],
                diagonal_angle_deg=(float(parts[2]) if len(parts) == 3
                                    else 45.0),
                table=table))
        elif kind != "diagonal" and len(parts) == 2:
            planes.extend(plane_set(kind, positions=[float(parts[1])],
                                    table=table))
        else:
            raise RuntimeError(
                f"plane token '{token}' must be kind@value (diagonal "
                f"takes diagonal@height@angle_deg) with kind in "
                f"station/waterline/buttock/diagonal")
    if not planes:
        raise RuntimeError(
            "plane spec parsed to nothing; give at least one kind@value "
            "token")
    return planes
