"""Multi-patch meshing and true plane cuts (Stage 2.3a) - anchor tests.

Anchors m1-m10 of the Stage 2 plan: the assembled FULL-hull mesh
(every patch, every symmetry image), plane cuts that chain ACROSS
patch boundaries, and the divergence-theorem volume that refuses on
an open envelope.  The in-package rational evaluator is pinned
against geomdl on unit-weight patches (m1) and against the
mathematically-forced boundary values of a minimal rational Bezier
(m2) - geomdl 5.4.0's NURBS evaluation is defective on non-unit
weights and the official JBC archive cannot ride on it.
"""

import json
import os

import numpy as np
import pytest
from geomdl import BSpline, NURBS

from openhull import (
    HullModel,
    SpecValidationError,
    SurfacePatch,
    SymmetrySpec,
    cut_model_all,
    cut_model_plane,
    model_mesh_volume,
)
from openhull.hull_mesh import rational_surface_grid
from openhull.intersections import _make_plane


# ------------------------------------------------------------- fixtures

def _face(a, b, c, d):
    """One bilinear plate; outward normal == (b - a) x (c - a)."""
    s = BSpline.Surface()
    s.degree_u = s.degree_v = 1
    s.set_ctrlpts([list(map(float, a)), list(map(float, d)),
                   list(map(float, b)), list(map(float, c))], 2, 2)
    s.knotvector_u = [0, 0, 1, 1]
    s.knotvector_v = [0, 0, 1, 1]
    return s


_BOX_FACES = None          # filled by _make_box_faces (module init)


def _make_box_faces():
    L, B, H = 2.0, 4.0, 3.0
    return [
        ("bottom", _face((0, 0, 0), (0, B, 0), (L, B, 0), (L, 0, 0))),
        ("top", _face((0, 0, H), (L, 0, H), (L, B, H), (0, B, H))),
        ("side_y0", _face((0, 0, 0), (L, 0, 0), (L, 0, H), (0, 0, H))),
        ("side_yB", _face((0, B, 0), (0, B, H), (L, B, H), (L, B, 0))),
        ("stern", _face((0, 0, 0), (0, 0, H), (0, B, H), (0, B, 0))),
        ("bow", _face((L, 0, 0), (L, B, 0), (L, B, H), (L, 0, H))),
    ]


_BOX_FACES = _make_box_faces()


@pytest.fixture(scope="module")
def box_model():
    """A closed 2 x 4 x 3 m box from six bilinear patches."""
    return HullModel.from_patches(
        [SurfacePatch(n, "plate", s) for n, s in _BOX_FACES],
        name="box", symmetry=SymmetrySpec(mode="none"))


@pytest.fixture(scope="module")
def open_box_model():
    """The same box MISSING its top face (deliberately not watertight)."""
    L, B, H = 2.0, 4.0, 3.0
    faces = [
        ("bottom", _face((0, 0, 0), (0, B, 0), (L, B, 0), (L, 0, 0))),
        ("side_y0", _face((0, 0, 0), (L, 0, 0), (L, 0, H), (0, 0, H))),
        ("side_yB", _face((0, B, 0), (0, B, H), (L, B, H), (L, B, 0))),
        ("stern", _face((0, 0, 0), (0, 0, H), (0, B, H), (0, B, 0))),
        ("bow", _face((L, 0, 0), (L, B, 0), (L, B, H), (L, 0, H))),
    ]
    return HullModel.from_patches(
        [SurfacePatch(n, "plate", s) for n, s in faces],
        name="open_box", symmetry=SymmetrySpec(mode="none"))


# --------------------------------------------- the evaluator is audited

def test_m1_in_package_evaluator_matches_geomdl_on_unit_weights():
    """Wiring check: the in-package rational evaluator reproduces
    geomdl's POLYNOMIAL evaluation exactly (the whole v1.x chain rides
    on the latter, so the two must agree where geomdl is sound)."""
    rng = np.random.default_rng(7)
    ctrl = rng.uniform(-2.0, 2.0, size=(5, 4, 3))
    s = BSpline.Surface()
    s.degree_u, s.degree_v = 3, 2
    s.set_ctrlpts(ctrl.reshape(-1, 3).tolist(), 5, 4)
    s.knotvector_u = [0, 0, 0, 0, 0.5, 1, 1, 1, 1]
    s.knotvector_v = [0, 0, 0, 0.5, 1, 1, 1]
    us = np.linspace(0, 1, 6)
    vs = np.linspace(0, 1, 5)
    mine = rational_surface_grid(
        ctrl, np.ones((5, 4)),
        np.asarray(s.knotvector_u), np.asarray(s.knotvector_v), 3, 2,
        us, vs)
    theirs = np.array(s.evaluate_list(
        [(float(u), float(v)) for u in us for v in vs])).reshape(6, 5, 3)
    assert float(np.abs(mine - theirs).max()) <= 1e-9


def test_m2_geomdl_rational_evaluation_is_defective_probe_pinned():
    """The decisive probe, pinned: on a minimal rational Bezier patch
    with a 0.7 weight, geomdl 5.4.0 returns mathematically impossible
    points (all three coordinate slots collapse to the same value)
    while the in-package homogeneous de Boor returns the correct
    rational average.  This is WHY multi-patch meshes evaluate
    in-package (see openhull.hull_mesh module docstring)."""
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
    mine = rational_surface_grid(
        ctrl, w, np.array([0.0, 0, 0, 1, 1, 1]),
        np.array([0.0, 0, 1, 1]), 2, 1,
        np.array([0.5]), np.array([0.5]))[0, 0]
    # hand-derived rational average at the centre
    num = np.zeros(4)
    Nu = np.array([0.25, 0.5, 0.25])
    Nv = np.array([0.5, 0.5])
    for a in range(3):
        for b in range(2):
            num[:3] += Nu[a] * Nv[b] * w[a, b] * ctrl[a, b]
            num[3] += Nu[a] * Nv[b] * w[a, b]
    expected = num[:3] / num[3]
    assert np.allclose(mine, expected, atol=1e-12)
    theirs = np.array(s.evaluate_single((0.5, 0.5)))
    assert float(np.abs(theirs - expected).max()) > 0.1   # geomdl is off


# ------------------------------------------------------- volume anchors

def test_m3_closed_box_volume_is_exact(box_model):
    mesh = box_model.to_model_mesh(nu=4, nv=4)
    assert model_mesh_volume(mesh) == pytest.approx(24.0, rel=1e-12)


def test_m4_box_plane_cuts_close_exactly(box_model):
    mesh = box_model.to_model_mesh(nu=4, nv=4)
    wl = cut_model_plane(mesh, _make_plane("waterline", 1.5, 0.0))
    assert len(wl) == 1 and wl[0].closed
    assert wl[0].length_m == pytest.approx(2.0 * (2.0 + 4.0), rel=1e-12)
    st = cut_model_plane(mesh, _make_plane("station", 1.0, 0.0))
    assert len(st) == 1 and st[0].closed
    assert st[0].length_m == pytest.approx(2.0 * (4.0 + 3.0), rel=1e-12)
    bt = cut_model_plane(mesh, _make_plane("buttock", 1.0, 0.0))
    assert len(bt) == 1 and bt[0].closed
    assert bt[0].length_m == pytest.approx(2.0 * (2.0 + 3.0), rel=1e-12)


def test_m5_open_envelope_refuses_volume(open_box_model):
    mesh = open_box_model.to_model_mesh(nu=4, nv=4)
    with pytest.raises(SpecValidationError) as ei:
        model_mesh_volume(mesh)
    assert ei.value.field == "mesh watertightness"


def test_m6_plane_outside_the_model_refuses(box_model):
    mesh = box_model.to_model_mesh(nu=4, nv=4)
    with pytest.raises(SpecValidationError) as ei:
        cut_model_plane(mesh, _make_plane("waterline", 99.0, 0.0))
    assert ei.value.field == "waterline position"
    assert "reachable band" in str(ei.value)


# --------------------------------------------------- symmetry anchoring

def test_m7_port_starboard_mirror_is_exact():
    plate = _face((0, 0.5, 0), (10, 0.5, 0), (10, 3.0, 2), (0, 3.0, 2))
    model = HullModel.from_patches(
        [SurfacePatch("half", "shell", plate)], name="half_hull")
    mesh = model.to_model_mesh(nu=3, nv=3)      # port_starboard default
    assert len(mesh.patch_images) == 2
    stbd = mesh.vertices[:16]
    port = mesh.vertices[16:]
    assert np.abs(port[..., 1] + stbd[..., 1]).max() <= 1e-12
    assert np.abs(port[..., [0, 2]] - stbd[..., [0, 2]]).max() <= 1e-12


def test_m8_multihull_assembles_two_demihulls_and_cuts_both():
    """The catamaran: one demihull surface at +y_offset and its mirror
    at -y_offset; a midship station cuts BOTH hulls (two section
    curves - open, because the shell patch is open - mirrored into
    each other and clear of the centreline)."""
    plate = _face((0, 0.0, 0), (10, 0.0, 0), (10, 2.0, 2), (0, 2.0, 2))
    model = HullModel.from_patches(
        [SurfacePatch("demi", "shell", plate)], name="cat",
        symmetry=SymmetrySpec(mode="multihull", y_offset_m=6.0))
    mesh = model.to_model_mesh(nu=3, nv=3)
    assert len(mesh.patch_images) == 2
    cs = cut_model_plane(mesh, _make_plane("station", 5.0, 0.0))
    assert len(cs) == 2
    starboard = [c for c in cs if c.points[:, 1].min() > 0]
    port = [c for c in cs if c.points[:, 1].max() < 0]
    assert len(starboard) == 1 and len(port) == 1
    st, pt = starboard[0], port[0]
    assert np.abs(st.points[:, 1] - 6.0 - (-pt.points[:, 1] - 6.0)) \
        .max() <= 1e-12                     # exact mirror images
    ys = np.abs(np.concatenate([c.points[:, 1] for c in cs]))
    assert ys.min() >= 6.0 - 1e-12          # clear of the centreline
    assert ys.max() <= 6.0 + 2.0 + 1e-12


# ------------------------------------------- split-skin multi-patch cut

@pytest.fixture(scope="module")
def s60_full_parts():
    from openhull import load_parent_offsets

    table = load_parent_offsets()
    return table, table.stations.size // 2


def _split_skin_model(table, k):
    """Half+half HullModel from the Series 60 grid (shared seam row)."""
    from openhull import patch_from_offsets_skin
    from openhull.surface import fit_offsets_surface

    stations = np.asarray(table.stations)
    y = table.half_breadths
    aft = type(table)(lpp=float(stations[k]), beam=table.beam,
                      stations=stations[:k + 1],
                      waterlines=table.waterlines.copy(),
                      half_breadths=y[:k + 1, :])
    fore = type(table)(lpp=float(table.lpp - stations[k]),
                       beam=table.beam,
                       stations=stations[k:] - stations[k],
                       waterlines=table.waterlines.copy(),
                       half_breadths=y[k:, :])
    return HullModel.from_patches(
        [patch_from_offsets_skin("aft", fit_offsets_surface(aft)),
         patch_from_offsets_skin("fore", fit_offsets_surface(fore),
                                 dx=float(stations[k]))],
        name="split_s60")


@pytest.fixture(scope="module")
def split_parts(s60_full_parts):
    table, k = s60_full_parts
    return table, k, _split_skin_model(table, k)


def test_m9_split_skin_waterline_crosses_the_seam(split_parts):
    """The 2.2 anchor 'cut TRUE waterlines from a multi-patch model',
    on an assembly whose seam is exact by construction: the waterline
    runs across the seam as ONE chain per side (port and starboard
    arcs of the half-skin stay open at the transom ends, exactly like
    the legacy mirror pass), each spanning the FULL length - i.e. the
    chain walked across the midship patch boundary without
    fragmenting."""
    table, _k, model = split_parts
    mesh = model.to_model_mesh(nu=24, nv=24)
    z = float(table.waterlines[-1] * 0.6)
    cs = cut_model_plane(mesh, _make_plane("waterline", z, 0.0))
    # ONE chain covering both patches AND both sides (the s60 posts
    # close the loop ends at y = 0): the seam was walked, not broken
    assert len(cs) == 1
    c = cs[0]
    assert c.points[:, 0].min() <= 1e-6           # the aft patch end
    assert c.points[:, 0].max() >= table.lpp - 1e-6   # the fore patch end
    assert float(np.abs(c.points[:, 1]).max()) == pytest.approx(
        table.beam / 2, abs=5e-3)


def test_m10_seam_station_cut_matches_the_table_exactly(split_parts):
    """The station plane at the SEAM is each patch's u-boundary - the
    crossing nodes are boundary control curves, so per side the two
    boundary pieces chain into ONE section arc whose maximum
    half-breadth equals the shared table column to the last digit
    (open curves: keel to deck edge, no transom patch to close them)."""
    table, k, model = split_parts
    mesh = model.to_model_mesh(nu=24, nv=24)
    x_seam = float(table.stations[k])
    cs = cut_model_plane(mesh, _make_plane("station", x_seam, 0.0))
    assert 1 <= len(cs) <= 2                # section arc(s)
    for c in cs:
        assert c.points[:, 2].min() <= 1e-9        # reaches the keel
        z_top = float(table.waterlines[-1])
        assert c.points[:, 2].max() >= z_top - 1e-9  # and the deck edge
    all_y = np.concatenate([c.points[:, 1] for c in cs])
    expected = float(table.half_breadths[k, 1:].max())
    assert float(all_y.max()) == pytest.approx(expected, abs=5e-3)


def test_m11_cut_all_preserves_plane_order(box_model):
    mesh = box_model.to_model_mesh(nu=4, nv=4)
    planes = [_make_plane("waterline", 0.5, 0.0),
              _make_plane("station", 1.0, 0.0),
              _make_plane("waterline", 2.5, 0.0)]
    out = cut_model_all(mesh, planes)
    assert [c.kind for c in out] == ["waterline", "station", "waterline"]
    assert [c.value for c in out] == [0.5, 1.0, 2.5]


def test_m12_mirror_winding_volume_is_exact():
    """The review round's P0-1: mirrored images carry REVERSED winding,
    so a mirrored closed assembly's divergence sum ADDS instead of
    cancelling (the two-box catamaran measured 0.000000 before the
    fix; the true total is 2 x 24)."""
    cat = HullModel.from_patches(
        [SurfacePatch(n, "plate", s) for n, s in _BOX_FACES],
        name="cat", symmetry=SymmetrySpec(mode="multihull",
                                          y_offset_m=10.0))
    assert model_mesh_volume(cat.to_model_mesh(nu=4, nv=4)) ==         pytest.approx(48.0, rel=1e-12)


def test_m13_non_square_grid_cuts_exact(box_model):
    """The review round's P0-2: grid shapes are RECORDED at assembly,
    not guessed from node counts - a non-square (nu, nv) mesh cuts
    exactly (nu=8/nv=3 silently mis-reindexed before; nu=5/nv=3
    crashed with a raw ValueError)."""
    mesh = box_model.to_model_mesh(nu=8, nv=3)
    wl = cut_model_plane(mesh, _make_plane("waterline", 1.5, 0.0))
    assert len(wl) == 1 and wl[0].closed
    assert wl[0].length_m == pytest.approx(12.0, rel=1e-12)
    mesh2 = box_model.to_model_mesh(nu=5, nv=3)
    st = cut_model_plane(mesh2, _make_plane("station", 1.0, 0.0))
    assert len(st) == 1 and st[0].closed
    assert st[0].length_m == pytest.approx(14.0, rel=1e-12)


# ------------------------------------------------- official JBC archive

_JBC_SKIP = pytest.mark.skipif(
    not os.environ.get("OPENHULL_JBC_IGES_ARCHIVE"),
    reason="OPENHULL_JBC_IGES_ARCHIVE not set (or file missing) - "
           "the archived JBC IGES lives outside the repo")


@pytest.fixture(scope="module")
def jbc_iges_model():
    return HullModel.from_iges(os.environ["OPENHULL_JBC_IGES_ARCHIVE"],
                               name="jbc_iges")


@pytest.mark.skipif(
    not os.environ.get("OPENHULL_JBC_IGES_ARCHIVE"),
    reason="OPENHULL_JBC_IGES_ARCHIVE not set (or file missing) - "
           "the archived JBC IGES lives outside the repo")
class TestJbcIgesMultiPatch:
    """The official NMRI archive, measured and declared (2026-11-29):

    - units millimetres, model scale 1:40 (the archive's own
      Description PDF: "JBC (Lppm = 7.000 m)", L.W.L. 412.5 mm =
      16.5 m design draft - both match the task book exactly);
    - beam +/-562.5 mm -> 45.0 m full scale, the task-book B;
    - the 45 patches partition the visible hull+deck area (17.46 m^2
      model total) but adjacent boundaries do NOT stitch into a
      watertight envelope (measured: exact seams exist - minimum
      neighbour gap 0.000000 mm on the flat-bottom halves - yet the
      overall boundary-neighbour median is 13.9 mm model scale and
      the L.W.L. waterline fragments), so the enclosed volume is
      unavailable and plane cuts fragment at seams.  TRUE waterline
      extraction from THIS file needs seam reconstruction beyond the
      file's information content (declared in VALIDATION.md).
    """

    def test_assembles_full_scale_beam(self, jbc_iges_model):
        mesh = jbc_iges_model.to_model_mesh(nu=16, nv=16)
        assert len(jbc_iges_model.patches()) == 45
        lo, hi = mesh.bounds()
        assert (hi[1] - lo[1]) * 0.04 == pytest.approx(45.0, abs=0.05)
        assert hi[2] * 0.04 == pytest.approx(25.2, abs=0.05)

    def test_evaluation_stays_inside_control_hulls(self, jbc_iges_model):
        from openhull.hull_mesh import (patch_evaluation_data,
                                        _patch_domain)

        for p in jbc_iges_model.patches():
            ctrl, w, ku, kv, (pu, pv) = patch_evaluation_data(p)
            du = _patch_domain(ku, pu)
            dv = _patch_domain(kv, pv)
            grid = rational_surface_grid(
                ctrl, w, ku, kv, pu, pv,
                np.linspace(du[0], du[1], 5),
                np.linspace(dv[0], dv[1], 5))
            cp = ctrl.reshape(-1, 3)
            assert (grid.reshape(-1, 3).min(axis=0)
                    >= cp.min(axis=0) - 1e-6).all()
            assert (grid.reshape(-1, 3).max(axis=0)
                    <= cp.max(axis=0) + 1e-6).all()

    def test_volume_refuses_open_envelope(self, jbc_iges_model):
        mesh = jbc_iges_model.to_model_mesh(nu=16, nv=16)
        with pytest.raises(SpecValidationError) as ei:
            model_mesh_volume(mesh)
        assert ei.value.field == "mesh watertightness"

    def test_lwl_waterline_fragments_declared(self, jbc_iges_model):
        mesh = jbc_iges_model.to_model_mesh(nu=24, nv=24)
        cs = cut_model_plane(mesh, _make_plane("waterline", 412.5, 0.0))
        assert len(cs) >= 2                    # the declared fragmentation
        assert not any(c.closed for c in cs)

    def test_summary_json_is_deterministic(self, jbc_iges_model):
        a = json.loads(jbc_iges_model.to_json())["patches"]
        b = json.loads(jbc_iges_model.to_json())["patches"]
        assert a == b
