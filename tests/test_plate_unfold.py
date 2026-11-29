"""Developable-panel diagnostics and 2D unfolding (Stage 2.3c).

Anchors u1-u7: a cylinder patch unfolds with zero diagonal residual
and a float-noise area difference; the prismatic hard-chine boat's
V-bottom and flared side panels (generalised cylinders) unfold
exactly against their closed-form areas - the Stage 2 milestone chain
"C0 chine feature + unfold" closes here (the chine curve reaches the
model through the C1 CSV importer); a sphere patch is refused by the
drift diagnostic with the four elements.
"""

import numpy as np
import pytest

from openhull import (
    HullModel,
    SpecValidationError,
    SurfacePatch,
    SymmetrySpec,
    load_feature_curve_csv,
    panel_curvature,
    unfold_panel,
)
from geomdl import BSpline


def _cylinder_patch():
    n, m = 41, 9
    th = np.linspace(0.0, np.pi / 2, n)
    z = np.linspace(0.0, 2.0, m)
    TH, Z = np.meshgrid(th, z, indexing="ij")
    return np.stack([np.cos(TH), np.sin(TH), Z], axis=-1)


def _sphere_patch():
    ph = np.linspace(0.3, 1.0, 21)
    th = np.linspace(0.0, 1.0, 21)
    PH, TH = np.meshgrid(ph, th, indexing="ij")
    return np.stack([np.sin(PH) * np.cos(TH), np.sin(PH) * np.sin(TH),
                     np.cos(PH)], axis=-1)


@pytest.fixture(scope="module")
def chine_boat_parts(tmp_path_factory):
    """The Stage 2 milestone hull: a prismatic hard-chine boat whose
    V-bottom and flared side panels are generalised cylinders, with
    the chine imported through the C1 CSV loader as a C0 feature."""
    L = 10.0
    yc, zc = 1.8, 0.5                 # chine point of the section
    ys, zs = 2.4, 1.6                 # sheer point of the section
    s_bottom = float((yc**2 + zc**2) ** 0.5)
    s_side = float(((ys - yc) ** 2 + (zs - zc) ** 2) ** 0.5)
    x = np.linspace(0.0, L, 21)
    t = np.linspace(0.0, 1.0, 11)
    T1, X1 = np.meshgrid(t, x, indexing="ij")
    bottom = np.stack([X1, T1 * yc, T1 * zc], axis=-1)
    T2, X2 = np.meshgrid(t, x, indexing="ij")
    side = np.stack([X2, yc + (ys - yc) * T2, zc + (zs - zc) * T2],
                    axis=-1)
    # the C1 chain: chine polyline as CSV -> FeatureCurve C0
    csv_dir = tmp_path_factory.mktemp("chine")
    lines = ["x_m,y_m,z_m"]
    for xv in x:
        lines.append(f"{xv:.3f},{yc:.3f},{zc:.3f}")
    csv = csv_dir / "chine.csv"
    csv.write_text("\n".join(lines) + "\n", encoding="utf-8")
    chine = load_feature_curve_csv(str(csv), role="chine", name="main_chine")
    model = HullModel.from_patches(
        [SurfacePatch("bottom", "shell", _plate(bottom)),
         SurfacePatch("side", "shell", _plate(side))],
        name="chine_boat", symmetry=SymmetrySpec(mode="port_starboard"))
    model.add_feature(chine)
    return model, bottom, side, L, s_bottom, s_side


def _plate(grid):
    """Wrap a bilinear grid as a degree-1 geomdl surface."""
    s = BSpline.Surface()
    s.degree_u, s.degree_v = 1, 1
    nu, nv = grid.shape[0], grid.shape[1]
    s.set_ctrlpts(grid.reshape(-1, 3).tolist(), nu, nv)
    s.knotvector_u = [0.0, 0.0] + list(np.linspace(0, 1, nu)[1:-1]) + [1.0, 1.0]
    s.knotvector_v = [0.0, 0.0] + list(np.linspace(0, 1, nv)[1:-1]) + [1.0, 1.0]
    return s


def test_u1_cylinder_unfolds_exactly():
    cyl = _cylinder_patch()
    report = panel_curvature(cyl, ruling="v")
    assert report["max_drift_rad"] <= 1e-6
    u = unfold_panel(cyl, ruling="v")
    assert u.area_rel_diff <= 1e-12
    assert u.max_diag_residual_m <= 1e-9
    # the flattened layout is an isometry: every grid edge keeps its
    # 3-D length to float noise
    g = u.unfolded
    e2 = float(np.linalg.norm(np.diff(g[:, 0, :], axis=0), axis=-1).max()
               - np.linalg.norm(np.diff(cyl[:, 0, :], axis=0),
                                axis=-1).max())
    assert abs(e2) <= 1e-9


def test_u2_chine_boat_milestone_chain(chine_boat_parts):
    """The Stage 2 milestone chain: C1 chine CSV -> C0 FeatureCurve on
    the assembled model; both panels pass the developability
    diagnostic and unfold to their closed-form areas."""
    model, bottom, side, L, s_bottom, s_side = chine_boat_parts
    feats = model.features()
    assert len(feats) == 1
    assert feats[0].role == "chine" and feats[0].continuity == "C0"
    assert len(feats[0].points) == 21
    rb = panel_curvature(bottom, ruling="u")
    rs = panel_curvature(side, ruling="u")
    assert rb["max_drift_rad"] <= 1e-6
    assert rs["max_drift_rad"] <= 1e-6
    ub = unfold_panel(bottom, ruling="u")
    us = unfold_panel(side, ruling="u")
    assert ub.area_3d_m2 == pytest.approx(L * s_bottom, rel=1e-12)
    assert us.area_3d_m2 == pytest.approx(L * s_side, rel=1e-12)
    assert ub.area_rel_diff <= 1e-12
    assert us.area_rel_diff <= 1e-12
    assert ub.max_diag_residual_m <= 1e-9
    assert us.max_diag_residual_m <= 1e-9


def test_u3_sphere_is_refused_inside_unfold():
    """The review round's P1-1: the developability gate runs INSIDE
    unfold_panel - a doubly-curved panel is refused before any
    flattening (it used to flatten with a perfect 0.00e+00 area
    report when the check was left to the caller)."""
    sph = _sphere_patch()
    with pytest.raises(SpecValidationError) as ei:
        unfold_panel(sph)
    assert ei.value.field == "normal drift along rulings"


def test_u3b_sphere_is_refused_both_axes():
    sph = _sphere_patch()
    for axis in ("u", "v"):
        with pytest.raises(SpecValidationError) as ei:
            panel_curvature(sph, ruling=axis)
        assert ei.value.field == "normal drift along rulings"


def test_u4_bad_grid_refuses():
    with pytest.raises(SpecValidationError) as ei:
        panel_curvature(np.zeros((3, 2)), ruling="u")
    assert ei.value.field == "panel grid"
    with pytest.raises(SpecValidationError) as ei:
        unfold_panel(np.zeros((2, 2)))
    assert ei.value.field == "panel grid"


def test_u5_bad_ruling_axis_refuses():
    cyl = _cylinder_patch()
    with pytest.raises(SpecValidationError) as ei:
        panel_curvature(cyl, ruling="diagonal")
    assert ei.value.field == "ruling axis"


def test_u6_degenerate_quad_refuses():
    grid = np.zeros((3, 3, 3))
    grid[:, :, 0] = np.linspace(0, 1, 3)[:, None]      # all collinear
    with pytest.raises(SpecValidationError) as ei:
        panel_curvature(grid, ruling="u")
    assert ei.value.field == "panel mesh"


def test_u7_unfold_preserves_grid_edge_lengths(chine_boat_parts):
    """Isometry spot check: every grid edge keeps its 3-D length in
    the flattened layout to float noise (developable = isometric)."""
    _model, bottom, _side, *_rest = chine_boat_parts
    u = unfold_panel(bottom)
    g = u.unfolded
    d3 = np.linalg.norm(np.diff(bottom, axis=0), axis=-1)
    d2 = np.linalg.norm(np.diff(g, axis=0), axis=-1)
    assert float(np.abs(d3 - d2).max()) <= 1e-9
    d3v = np.linalg.norm(np.diff(bottom, axis=1), axis=-1)
    d2v = np.linalg.norm(np.diff(g, axis=1), axis=-1)
    assert float(np.abs(d3v - d2v).max()) <= 1e-9
