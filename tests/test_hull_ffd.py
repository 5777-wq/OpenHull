"""C3 free-form deformation (Stage 2.3b) - anchor tests.

Anchors f1-f7: identity is exact, affine control moves reproduce the
affine map with the volume scaling by |det J| through the divergence
theorem on a closed mesh, the pure shear x -> x + s*z is volume-
conserving (the plan's volume-conservation anchor), a non-affine
bulge measurably changes the volume, and the control-point-level
model transform is exact for affine moves with a DECLARED deviation
otherwise.
"""

import numpy as np
import pytest
from geomdl import BSpline

from openhull import (
    FFDLattice,
    HullModel,
    SpecValidationError,
    SurfacePatch,
    SymmetrySpec,
    ffd_transform_mesh,
    ffd_transform_model,
    model_mesh_volume,
)
from openhull.hull_fit import _basis_funs, _find_span
from openhull.hull_ffd import _axis_values


def _face(a, b, c, d):
    s = BSpline.Surface()
    s.degree_u = s.degree_v = 1
    s.set_ctrlpts([list(map(float, a)), list(map(float, d)),
                   list(map(float, b)), list(map(float, c))], 2, 2)
    s.knotvector_u = [0, 0, 1, 1]
    s.knotvector_v = [0, 0, 1, 1]
    return s


@pytest.fixture(scope="module")
def box_parts():
    L, B, H = 2.0, 4.0, 3.0
    faces = [
        ("bottom", _face((0, 0, 0), (0, B, 0), (L, B, 0), (L, 0, 0))),
        ("top", _face((0, 0, H), (L, 0, H), (L, B, H), (0, B, H))),
        ("side_y0", _face((0, 0, 0), (L, 0, 0), (L, 0, H), (0, 0, H))),
        ("side_yB", _face((0, B, 0), (0, B, H), (L, B, H), (L, B, 0))),
        ("stern", _face((0, 0, 0), (0, 0, H), (0, B, H), (0, B, 0))),
        ("bow", _face((L, 0, 0), (L, B, 0), (L, B, H), (L, 0, H))),
    ]
    model = HullModel.from_patches(
        [SurfacePatch(n, "plate", s) for n, s in faces],
        name="box", symmetry=SymmetrySpec(mode="none"))
    return model, model.to_model_mesh(nu=6, nv=6)


@pytest.fixture(scope="module")
def lattice():
    return FFDLattice(
        bounds=(np.array([-0.5, -0.5, -0.5]), np.array([2.5, 4.5, 3.5])),
        counts=(3, 3, 3), degree=1)


def test_f1_identity_lattice_is_exact(box_parts, lattice):
    _model, mesh = box_parts
    moved = ffd_transform_mesh(mesh, lattice)
    assert float(np.abs(moved.vertices - mesh.vertices).max()) == 0.0


def test_f2_affine_moves_reproduce_the_affine_map(box_parts, lattice):
    _model, mesh = box_parts
    scale, dy = 1.1, 0.3
    for i in range(3):
        for j in range(3):
            for k in range(3):
                x0 = -0.5 + i * 1.5
                y0 = -0.5 + j * 2.5
                z0 = -0.5 + k * 2.0
                lattice.moves[i, j, k] = [scale * x0 - x0,
                                          y0 + dy - y0, z0 - z0]
    moved = ffd_transform_mesh(mesh, lattice)
    affine = np.stack([scale * mesh.vertices[:, 0],
                       mesh.vertices[:, 1] + dy,
                       mesh.vertices[:, 2]], axis=1)
    assert float(np.abs(moved.vertices - affine).max()) <= 1e-12
    # divergence theorem on the closed mesh: V' = |det J| * V
    assert model_mesh_volume(moved) == pytest.approx(24.0 * scale,
                                                     rel=1e-9)


def test_f3_shear_conserves_volume(box_parts, lattice):
    """The plan's volume-conservation anchor: x -> x + 0.3 z has
    det J = 1 everywhere, and the closed-box divergence sum does not
    move (measured 2e-14)."""
    _model, mesh = box_parts
    lattice.moves[:] = 0.0
    for i in range(3):
        for j in range(3):
            for k in range(3):
                x0 = -0.5 + i * 1.5
                z0 = -0.5 + k * 2.0
                lattice.moves[i, j, k] = [x0 + 0.3 * z0 - x0, 0.0, 0.0]
    moved = ffd_transform_mesh(mesh, lattice)
    assert model_mesh_volume(moved) == pytest.approx(24.0, abs=1e-9)


def test_f4_asymmetric_bulge_changes_volume(box_parts, lattice):
    """Volume conservation is NOT automatic: compressing one side of
    the box measurably shrinks it (measured -0.96 m^3)."""
    _model, mesh = box_parts
    lattice.moves[:] = 0.0
    lattice.moves[1, 2, :] = [0.0, -0.3, 0.0]
    moved = ffd_transform_mesh(mesh, lattice)
    dv = model_mesh_volume(moved) - 24.0
    assert dv < -0.5


def test_f5_model_level_affine_is_exact_non_affine_declared(box_parts,
                                                            lattice):
    model, mesh = box_parts
    lattice.moves[:] = 0.0
    for i in range(3):
        for j in range(3):
            for k in range(3):
                x0 = -0.5 + i * 1.5
                z0 = -0.5 + k * 2.0
                lattice.moves[i, j, k] = [x0 + 0.3 * z0 - x0, 0.0, 0.0]
    moved_model = ffd_transform_model(model, lattice)
    moved_mesh = moved_model.to_model_mesh(nu=6, nv=6)
    exact = ffd_transform_mesh(mesh, lattice)
    # affine lattice moves: the control-point-level transform IS the
    # exact deformation (partition of unity)
    assert float(np.abs(moved_mesh.vertices
                        - exact.vertices).max()) <= 1e-12
    # non-affine bulge: the classical control-point approximation
    # deviates from the exact vertex map - measured and declared
    lattice.moves[:] = 0.0
    lattice.moves[1, 1, :] = [0.0, 0.4, 0.0]
    moved_model = ffd_transform_model(model, lattice)
    moved_mesh = moved_model.to_model_mesh(nu=6, nv=6)
    exact = ffd_transform_mesh(mesh, lattice)
    deviation = float(np.abs(moved_mesh.vertices
                             - exact.vertices).max())
    assert 1e-4 < deviation < 0.5          # measured, DECLARED in VALIDATION


def test_f6_rational_patch_refuses_at_model_level(box_parts, lattice):
    from geomdl import NURBS

    model, _mesh = box_parts
    ctrl = np.array([[[0, 0, 0], [0, 10, 0]],
                     [[5, 0, 10], [5, 10, 10]],
                     [[10, 0, 0], [10, 10, 0]]], dtype=float)
    w = np.array([[1.0, 1.0], [0.7, 1.0], [1.0, 1.0]])
    s = NURBS.Surface()
    s.degree_u, s.degree_v = 2, 1
    s.set_ctrlpts([list(ctrl[i, j]) + [w[i, j]]
                   for i in range(3) for j in range(2)], 3, 2)
    s.knotvector_u = [0, 0, 0, 1, 1, 1]
    s.knotvector_v = [0, 0, 1, 1]
    model.add_patch(SurfacePatch("rational", "iges_like", s))
    wide = FFDLattice(
        bounds=(np.array([-1.0, -1.0, -1.0]), np.array([12.0, 12.0, 12.0])),
        counts=(3, 3, 3), degree=1)
    with pytest.raises(SpecValidationError) as ei:
        ffd_transform_model(model, wide)
    assert ei.value.field == "patch weights"


def test_f7_hull_outside_the_box_refuses(box_parts):
    _model, mesh = box_parts
    tiny = FFDLattice(bounds=(np.array([0.0, 0.0, 0.0]),
                              np.array([0.5, 0.5, 0.5])),
                      counts=(2, 2, 2), degree=1)
    with pytest.raises(SpecValidationError) as ei:
        ffd_transform_mesh(mesh, tiny)
    assert ei.value.field == "lattice bounds vs hull"


def test_f8_lattice_basis_matches_a2_2(lattice):
    """Tier-2 cross-check: the lattice's span+basis path agrees with
    the audited scalar A2.1/A2.2 of hull_fit at sampled parameters."""
    rng = np.random.default_rng(11)
    knots = lattice._knots[0]
    for tv in rng.uniform(0.0, 1.0, size=25):
        span = _find_span(1, knots, float(tv))
        ref = _basis_funs(1, knots, span, float(tv))
        spans, basis = _axis_values(lattice, 0, np.array([tv]))
        assert spans[0] == span
        assert np.allclose(basis[0], ref, atol=1e-12)
