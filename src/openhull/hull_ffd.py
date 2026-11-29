"""C3 free-form deformation of hull geometry (Stage 2.3b).

Free-Form Deformation embeds the hull in a trivariate B-spline control
lattice (the "control box"): every point X of the hull gets local
coordinates (u, v, w) inside the box, and its deformed position is the
tensor-product lattice surface evaluated there.  Moving control points
deforms everything embedded in the box smoothly — the classical hull-
variation tool when an offsets-table edit cannot express the change
(e.g. a local bow bulge, a swash-bulge tune).

Trivariate tensor extension of the same audited basis already backing
:mod:`openhull.hull_fit` (Piegl & Tiller A2.1/A2.2, clamped uniform
knots); the embedding convention is Sederberg & Parry 1986 (SIGGRAPH
'87 course notes; classical published CAGD, no proprietary source).
Pure computational geometry — no empirical coefficients, no AGENTS.md
section 5 entry (the divergence theorem it is verified with is already
whitelisted through the hydrostatics chain).

Two application levels, both explicit:

- :func:`ffd_transform_mesh` — the EXACT image: every mesh vertex is
  mapped through the lattice.  The deformed mesh is what volume,
  unfolding and visual checks consume in 2.3.
- :func:`ffd_transform_model` — the control-point level: every patch's
  control net is mapped through the lattice and a new surface is built
  from it.  For AFFINE lattice moves this is exact (partition of
  unity); for non-affine moves it is the classical DECLARED
  approximation of the true deformed surface — the measured deviation
  against the mesh-level exact map is a test anchor.  Rational (IGES)
  patches refuse at the model level: moving control points while
  keeping weights is NOT the rational surface's FFD image.

Anchors: identity lattice -> exact identity; affine control moves ->
the exact affine map (volume scales by |det J| through the divergence
theorem on a closed mesh); the pure shear x -> x + s*z is volume-
preserving (det J = 1) and the closed-box volume is unchanged to float
precision — the plan's "volume conservation anchor".
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .hull_mesh import ModelMesh
from .hull_model import HullModel
from .spec import SpecValidationError

__all__ = [
    "FFDLattice",
    "ffd_transform_mesh",
    "ffd_transform_model",
]


@dataclass
class FFDLattice:
    """A trivariate clamped-uniform B-spline control box.

    ``bounds`` = (xyz_min, xyz_max); ``counts`` = control points per
    axis (nu, nv, nw), each >= degree+1; ``moves`` = the control-point
    displacement tensor (nu, nv, nw, 3), all zero at construction.
    """

    bounds: tuple[np.ndarray, np.ndarray]
    counts: tuple[int, int, int]
    degree: int = 1
    moves: np.ndarray | None = None

    def __post_init__(self) -> None:
        lo, hi = self.bounds
        lo = np.asarray(lo, dtype=float)
        hi = np.asarray(hi, dtype=float)
        if lo.shape != (3,) or hi.shape != (3,) or np.any(hi <= lo):
            raise SpecValidationError(
                "lattice bounds", (lo.tolist(), hi.tolist()),
                "corner points with min < max per axis",
                "the control box must enclose the hull: a degenerate or "
                "inverted box has no inside to embed geometry in.")
        nu, nv, nw = self.counts
        for tag, n in (("u", nu), ("v", nv), ("w", nw)):
            if n < self.degree + 1:
                raise SpecValidationError(
                    f"lattice control points {tag}", n,
                    f">= degree + 1 = {self.degree + 1}",
                    "a clamped B-spline lattice needs at least one "
                    "control point per basis function on each axis.")
        if self.moves is None:
            self.moves = np.zeros((nu, nv, nw, 3))
        if self.moves.shape != (nu, nv, nw, 3):
            raise SpecValidationError(
                "lattice moves", self.moves.shape,
                f"{self.counts} + (3,)",
                "one displacement vector per control point of the box; "
                "a mismatched tensor cannot be applied.")
        self._lo, self._hi = lo, hi
        self._knots = [
            np.concatenate([np.zeros(self.degree),
                            np.linspace(0.0, 1.0, n - self.degree + 1),
                            np.ones(self.degree)])
            for n in self.counts]

    def local_coords(self, points: np.ndarray) -> np.ndarray:
        """(N, 3) local (u, v, w) of points, clipped into the box.

        The clip only matters for float-noise on the box faces; real
        enclosure is enforced by the callers' bounds guards (refusing
        beats silently deforming outside geometry).
        """
        return np.clip((points - self._lo) / (self._hi - self._lo),
                       0.0, 1.0)

    def transform_points(self, points: np.ndarray) -> np.ndarray:
        """The deformation map applied to (N, 3) points.

        Every point gets its local (u, v, w) and the trivariate tensor
        sum of control-point displacements weighted by the audited
        A2.1/A2.2 basis (:func:`_axis_values`, batched).  An affine
        move of ALL control points reproduces the affine map exactly
        (partition of unity) — the property the volume anchors ride on.
        """
        P = np.asarray(points, dtype=float)
        t = self.local_coords(P)
        u_span, u_b = _axis_values(self, 0, t[:, 0])
        v_span, v_b = _axis_values(self, 1, t[:, 1])
        w_span, w_b = _axis_values(self, 2, t[:, 2])
        deg = self.degree
        nu, nv, nw = self.counts
        idx_u = u_span[:, None] - deg + np.arange(deg + 1)
        idx_v = v_span[:, None] - deg + np.arange(deg + 1)
        idx_w = w_span[:, None] - deg + np.arange(deg + 1)
        moves_flat = self.moves.reshape(nu * nv * nw, 3)
        idx_u3 = idx_u[:, :, None, None]       # (N, du, 1, 1)
        idx_v3 = idx_v[:, None, :, None]       # (N, 1, dv, 1)
        idx_w3 = idx_w[:, None, None, :]       # (N, 1, 1, dw)
        flat_index = (idx_u3 * nv + idx_v3) * nw + idx_w3   # (N,dv.. ) -> (N, du, dv, dw)
        gathered = moves_flat[flat_index]
        # (N, du, dv, dw, 3): the (deg+1)^3 control-point moves that
        # influence each point, then one tensor contraction
        weights = (u_b[:, :, None, None] * v_b[:, None, :, None]
                   * w_b[:, None, None, :])
        acc = np.einsum("nabc,nabce->ne", weights, gathered)
        wsum = weights.sum(axis=(1, 2, 3))
        if float(np.abs(wsum - 1.0).max()) > 1e-9:
            k = int(np.argmax(np.abs(wsum - 1.0)))
            raise SpecValidationError(
                "lattice basis sum", float(wsum[k]),
                "1.0 (partition of unity)",
                "the trivariate basis must sum to one; a broken knot "
                "vector or an out-of-domain point produced a bogus "
                "deformation weight.")
        return P + acc


def _axis_values(lattice: FFDLattice, axis: int, t_axis: np.ndarray):
    """(span indices, basis rows) along one axis, BATCHED.

    The lattice's knots are clamped UNIFORM, so the scalar A2.1 binary
    search specialises to the closed form ``span = floor(t/step)+deg``
    (clamped), and the A2.2 recursion vectorises across points with the
    REAL knot values gathered per point — the same arithmetic as the
    scalar path (test f8 pins the agreement).  This is the hot path:
    the mesh-level FFD maps every vertex through it (the review round
    measured 0.82 s for a 7442-node mesh in the scalar loop).
    """
    deg = lattice.degree
    knots = lattice._knots[axis]
    n_ctrl = lattice.counts[axis]
    step = 1.0 / (n_ctrl - deg)
    t = np.clip(np.asarray(t_axis, dtype=float), 0.0, 1.0)
    spans = np.clip(np.floor(t / step).astype(np.int64) + deg,
                    deg, n_ctrl - 1)
    basis = np.zeros((t.size, deg + 1))
    basis[:, 0] = 1.0
    left = np.zeros((t.size, deg + 1))
    right = np.zeros((t.size, deg + 1))
    for j in range(1, deg + 1):
        left[:, j] = t - knots[spans + 1 - j]
        right[:, j] = knots[spans + j] - t
        saved = np.zeros(t.size)
        for r in range(j):
            denom = right[:, r + 1] + left[:, j - r]
            temp = basis[:, r] / denom
            basis[:, r] = saved + right[:, r + 1] * temp
            saved = left[:, j - r] * temp
        basis[:, j] = saved
    return spans, basis


def ffd_transform_mesh(mesh: ModelMesh,
                       lattice: FFDLattice) -> ModelMesh:
    """The exact FFD image of an assembled model mesh.

    Every vertex is mapped through the lattice (an affine move of ALL
    control points reproduces the affine map exactly — the partition
    of unity — which is what the volume anchors ride on).  The
    returned mesh keeps topology; only ``vertices`` change.
    """
    lo, hi = mesh.bounds()
    if not ((lo >= lattice._lo - 1e-9).all()
            and (hi <= lattice._hi + 1e-9).all()):
        raise SpecValidationError(
            "lattice bounds vs hull", (lo.tolist(), hi.tolist()),
            "hull inside the control box",
            "FFD deforms geometry INSIDE the box; vertices outside the "
            "box would be clipped or extrapolated - embed the hull in "
            "a box that encloses it first.")
    out = lattice.transform_points(mesh.vertices)
    return ModelMesh(vertices=out, triangles=mesh.triangles,
                     patch_images=mesh.patch_images,
                     patch_spans=mesh.patch_spans,
                     symmetry=mesh.symmetry,
                     grid_shapes=mesh.grid_shapes)


def ffd_transform_model(model: HullModel, lattice: FFDLattice) -> HullModel:
    """Control-point-level FFD: a NEW HullModel with mapped control nets.

    Exact for affine lattice moves; the classical declared
    approximation otherwise (the true FFD image of a B-spline surface
    is not generally the same-degree surface through its mapped control
    net - the deviation is measured in the tests).  Rational (IGES)
    patches refuse: moving control points while keeping weights is not
    the rational surface's FFD image.
    """
    lo, hi = np.full(3, np.inf), -np.full(3, np.inf)
    for patch in model.patches():
        from .hull_mesh import patch_evaluation_data

        ctrl, _w, _ku, _kv, _deg = patch_evaluation_data(patch)
        lo = np.minimum(lo, ctrl.reshape(-1, 3).min(axis=0))
        hi = np.maximum(hi, ctrl.reshape(-1, 3).max(axis=0))
    inside = (lo >= lattice._lo - 1e-9).all() and (hi <= lattice._hi + 1e-9).all()
    if not inside:
        raise SpecValidationError(
            "lattice bounds vs hull", (lo.tolist(), hi.tolist()),
            "all patch control points inside the control box",
            "FFD deforms geometry inside the box; control points "
            "outside would be clipped - embed the hull first.")
    from geomdl import BSpline

    from .hull_mesh import patch_evaluation_data
    from .hull_model import SurfacePatch

    new = HullModel(name=model.name)
    new.set_symmetry(model.symmetry)
    for patch in model.patches():
        ctrl, w, ku, kv, (pu, pv) = patch_evaluation_data(patch)
        if not np.allclose(w, 1.0):
            raise SpecValidationError(
                "patch weights", patch.name, "unit-weight patch",
                "the control-point-level FFD of a RATIONAL surface "
                "keeps its weights while moving points, which is NOT "
                "the rational surface's deformation image; use the "
                "mesh-level transform for IGES geometry.")
        flat = ctrl.reshape(-1, 3)
        moved = lattice.transform_points(flat)
        surf = BSpline.Surface()
        surf.degree_u, surf.degree_v = pu, pv
        nu_p, nv_p = ctrl.shape[:2]
        surf.set_ctrlpts(moved.reshape(nu_p * nv_p, 3).tolist(), nu_p, nv_p)
        surf.knotvector_u = ku.tolist()
        surf.knotvector_v = kv.tolist()
        new._register(SurfacePatch(
            name=patch.name, kind=patch.kind, surface=surf,
            feature_tags=patch.feature_tags))
    for curve in model.features():
        new.add_feature(curve)
    return new
