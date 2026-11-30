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

from .geometry import OffsetsTable
from .hull_mesh import ModelMesh
from .hull_model import HullModel
from .spec import SpecValidationError

__all__ = [
    "BULGE_AMP_BAND",
    "FFDLattice",
    "bulge_table",
    "ffd_transform_mesh",
    "ffd_transform_model",
]

#: declared amplitude band of the RELATIVE bulge (share of the station's
#: own half-breadth added inside the window): pinch past -0.95 % would
#: risk inverting the shell where the window peaks, beyond +3.0 the
#: "bulge" stops being a form variation and becomes a different ship
#: class - refusing beats guessing (A轮, 2026-11-29).
BULGE_AMP_BAND = (-0.95, 3.0)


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


def bulge_table(table: OffsetsTable, *, x_frac: float, amp: float,
                length_frac: float) -> tuple[OffsetsTable, dict]:
    """A local breadth bulge (or pinch) of an offsets table, as REAL FFD.

    The A轮 wiring primitive (2026-11-29, semantics CORRECTED in the
    review round): grow (``amp`` > 0) or slim (``amp`` < 0) every
    section inside a longitudinal window PROPORTIONALLY to its own
    breadth — y' = y * (1 + amp * window(x)) — the classical "local
    bow bulge / midbody swell" variation an offsets-table edit cannot
    express smoothly.  Ship language of the three parameters:

    - ``x_frac`` — window centre as a share of Lpp (0 = AP, 1 = FP);
    - ``amp`` — growth share inside the window (amp 0.10 = every
      windowed section 10 % fuller, peaking at a tenth of the widest
      half-breadth in metres at the window centre; band
      :data:`BULGE_AMP_BAND`);
    - ``length_frac`` — window length as a share of Lpp; the amplitude
      tapers to zero at the window ends with a raised-cosine window
      (C1-smooth, no step at the shoulders).

    WHY the growth is exact despite FFD being an ADDITIVE displacement
    field: the bump rides the lattice's v (breadth) axis as a
    TWO-LAYER control grid with the CENTRELINE LAYER PINNED AT ZERO
    and the outer layer (y = widest half-breadth) moved by
    ``amp * y_max * window``.  The linear v-interpolation then scales
    every breadth by its own share t = y / y_max — displacement
    t * amp * y_max * w = amp * y * w, exactly the proportional form.
    The first implementation moved BOTH layers and stretched a
    zero-breadth keel into a phantom flat (measured 0.43 m of
    invented centreline flat on the digitised 116.6 m ship at +8 %)
    while any pinch refused the moment a y = 0 point was pushed
    negative; the pinned centreline layer fixes both — the keel and
    the stem/stern posts can never leave the centreline, and any
    in-band amp (> -1) keeps y' >= 0 by construction.

    Implementation is the honest trivariate lattice of this module, not
    a shortcut: the table's grid points (x, y, z) are embedded in a
    dense lattice whose control moves follow ``amp * window(x)`` along
    y ONLY (constant across the v/w axes — the partition of unity makes
    the interpolated window exact in those directions; degree 1 along a
    dense u grid keeps the sampling error of the cosine at second
    order).  x and z coordinates never move, so the deformed points are
    STILL a valid station x waterline half-breadth grid — the result
    registers in the ledger as a first-class hull (lines, attitude,
    IGES, GUI all work on it).

    Returns ``(new_table, report)``.  The report declares the window in
    ship terms, the REQUESTED amplitude and the amplitude the lattice
    ACTUALLY realized (mean of (new/old - 1)/window over measured
    points — the dense-grid interpolation error, visible as a number
    instead of hidden), and the beam before/after (the deformed ship's
    moulded beam is recomputed as twice its maximum half-breadth, so a
    bulge past the old B/2 honestly grows the principal used by Cb/Cm).
    """
    from .geometry import OffsetsTable

    if not 0.0 <= x_frac <= 1.0:
        raise SpecValidationError(
            "x_frac", x_frac, "0 <= x_frac <= 1 (share of Lpp)",
            "the window centre is a longitudinal position: 0 sits on "
            "the AP, 1 on the FP; outside the ship there is no hull to "
            "bulge.")
    if not 0.0 < length_frac <= 2.0:
        raise SpecValidationError(
            "length_frac", length_frac,
            "0 < length_frac <= 2 (share of Lpp)",
            "the window is a span of the ship's length; a zero or "
            "negative window has no width, and past 2 the cosine "
            "shoulders would both stick out beyond the hull.")
    lo_amp, hi_amp = BULGE_AMP_BAND
    if not lo_amp <= amp <= hi_amp:
        raise SpecValidationError(
            "amp", amp, f"{lo_amp} <= amp <= {hi_amp} (relative)",
            "the amplitude is a proportional growth share; past "
            f"{lo_amp} a slimming pass would fold the shell flat "
            "against the centreline, past "
            f"{hi_amp} this is no longer a form variation.")

    lpp = float(table.lpp)
    xs = np.asarray(table.stations, dtype=float)
    zs = np.asarray(table.waterlines, dtype=float)
    ys = np.asarray(table.half_breadths, dtype=float)
    ns, nw = ys.shape
    centre_x = x_frac * lpp
    half_len = 0.5 * length_frac * lpp

    # the lattice: dense along x (the window direction), one cell across
    # v/w - the moves are constant there, and the partition of unity
    # reproduces that constant EXACTLY (the property the volume anchors
    # of the test suite ride on)
    nu_ctrl = max(17, 4 * ns + 1)
    lattice = FFDLattice(
        bounds=(np.array([0.0, 0.0, 0.0]),
                np.array([lpp, float(ys.max()), float(zs.max())])),
        counts=(nu_ctrl, 2, 2), degree=1)
    ctrl_x = np.linspace(0.0, lpp, nu_ctrl)
    dist = np.abs(ctrl_x - centre_x)
    window = np.where(dist <= half_len,
                      0.5 * (1.0 + np.cos(np.pi * dist / half_len)), 0.0)
    ref_half = float(ys.max())          # the hull's widest half-breadth
    # v (breadth) axis, two layers: centreline PINNED at zero (default),
    # outer layer carries the whole bump -> the linear v-interpolation
    # scales every breadth proportionally to itself (see docstring)
    lattice.moves[:, 1, :, 1] = amp * ref_half * window[:, None]

    points = np.stack([np.repeat(xs, nw), ys.ravel(), np.tile(zs, ns)],
                      axis=1)
    moved = lattice.transform_points(points)
    new_y = moved[:, 1].reshape(ns, nw)
    if not (new_y >= 0.0).all():
        raise SpecValidationError(
            "deformed half-breadths", float(new_y.min()),
            ">= 0 (moulded shell stays one side of the centreline)",
            "the requested pinch drove a section through the "
            "centreline; reduce |amp| - the OffsetsTable contract "
            "refuses negative half-breadths.")

    # the realized growth, measured where the window is meaningful:
    # (new/old - 1) / window isolates the lattice's realization of the
    # requested proportional growth (exact at control abscissas,
    # second-order between them)
    point_window = np.repeat(window_at(xs, centre_x, half_len), nw)
    old_pos = ys.ravel() > 0.0
    probe = old_pos & (point_window >= 0.05)
    if probe.any():
        realized = float(np.mean(
            (new_y.ravel()[probe] / ys.ravel()[probe] - 1.0)
            / point_window[probe]))
    else:
        realized = 0.0            # window touches no breadth: declared

    new_beam = max(2.0 * float(new_y.max()), 1e-9)
    new_table = OffsetsTable(
        lpp=lpp, beam=new_beam, stations=xs, waterlines=zs, half_breadths=new_y)
    report = {
        "primitive": "bulge",
        "window_centre_x_m": round(centre_x, 4),
        "window_centre_x_frac": float(x_frac),
        "window_half_length_m": round(half_len, 4),
        "window_length_frac": float(length_frac),
        "amplitude_requested": float(amp),
        "amplitude_realized": round(realized, 5),
        "reference_half_breadth_m": ref_half,
        "bump_peak_m": round(amp * ref_half, 4),
        "keel_pinned": True,
        "beam_before_m": float(table.beam),
        "beam_after_m": new_beam,
        "note": ("proportional growth: every section inside the "
                 "raised-cosine window scales its own breadth by "
                 "1 + amp*window (centreline layer pinned - the keel "
                 "and the stem/stern posts stay on y = 0); the "
                 "deformed grid is a first-class offsets table "
                 "(x/z stations untouched)"),
    }
    return new_table, report


def window_at(xs: np.ndarray, centre: float, half_len: float) -> np.ndarray:
    """The raised-cosine window evaluated at arbitrary x (report side)."""
    dist = np.abs(np.asarray(xs, dtype=float) - centre)
    return np.where(dist <= half_len,
                    0.5 * (1.0 + np.cos(np.pi * dist / half_len)), 0.0)
