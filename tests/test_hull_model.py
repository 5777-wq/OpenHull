"""Multi-patch hull model (Stage 2 increment 2.1) - anchor tests.

Anchors h1-h4 of the Stage 2 plan (owner-approved 2026-11-28; the
blueprint's Stage 2 first checklist item; contracts in
ARCHITECTURE.md section 3.1).  The 2.1 scope is the BRIDGE: the model
wraps the whitelisted single-patch skin and every existing number must
survive the wrapping to the last float (h1) - real multi-patch
construction lands with the 2.2 importers.  Geometry data structures
only, so no AGENTS.md section 5 entry.
"""

import json

import numpy as np
import pytest

from openhull import (
    FeatureCurve,
    HullModel,
    SpecValidationError,
    SymmetrySpec,
    jbc_parent_offsets,
    load_parent_offsets,
)
from openhull.intersections import skin_mesh
from openhull.surface import fit_offsets_surface


@pytest.fixture(scope="module")
def s60_table():
    return load_parent_offsets()


@pytest.fixture(scope="module")
def s60_model(s60_table):
    return HullModel.from_offsets_table(s60_table, name="s60")


# ---------------------------------------------------------------------------
# h1 - the bridge cannot drift: mesh identity to the last float
# ---------------------------------------------------------------------------

def test_h1_bridge_mesh_identity(s60_table, s60_model):
    """model.to_skin_mesh() must be the direct pipeline's mesh exactly:
    same whitelisted skin, same subdivision, same vertices (the bridge
    is wiring, not a recompute)."""
    model_mesh = s60_model.to_skin_mesh(nu=100, nv=40)
    direct_mesh = skin_mesh(fit_offsets_surface(s60_table), nu=100, nv=40)
    assert np.array_equal(model_mesh.points, direct_mesh.points)
    assert np.array_equal(model_mesh.params, direct_mesh.params)
    assert model_mesh.nu == direct_mesh.nu
    assert model_mesh.nv == direct_mesh.nv
    # and a cut through the model mesh matches a cut through the direct
    # mesh (the whole Stage 0 anchor suite hangs on this path)
    from openhull.intersections import plane_set, cut_plane
    wl = plane_set("waterline", positions=[8.0])[0]
    curves_model = cut_plane(model_mesh, wl)
    curves_direct = cut_plane(direct_mesh, wl)
    assert len(curves_model) == len(curves_direct)
    for a, b in zip(curves_model, curves_direct):
        assert np.array_equal(a.points, b.points)


def test_h1_single_starboard_patch_with_legacy_skin(s60_model):
    patches = s60_model.patches()
    assert len(patches) == 1
    assert patches[0].kind == "starboard"
    assert patches[0].name == "s60_starboard"
    assert s60_model.legacy_skin() is not None
    assert s60_model.summary()["mesh_bridge"] == "legacy-skin"


# ---------------------------------------------------------------------------
# h2 - tier-3 anchor: JBC parent through the bridge + determinism
# ---------------------------------------------------------------------------

@pytest.mark.timeout(600)
@pytest.mark.slow
def test_h2_jbc_parent_bridge_summary_deterministic():
    jbc = jbc_parent_offsets()
    a = HullModel.from_offsets_table(jbc, name="jbc")
    b = HullModel.from_offsets_table(jbc, name="jbc")
    blob_a = json.dumps(a.summary(), sort_keys=True)
    blob_b = json.dumps(b.summary(), sort_keys=True)
    assert blob_a == blob_b
    doc = json.loads(blob_a)
    assert doc["name"] == "jbc"
    assert doc["symmetry"]["mode"] == "port_starboard"
    assert doc["patches"][0]["kind"] == "starboard"
    # the skin itself reproduces the JBC anchors through the pipeline
    # (Cb 0.859748 vs fitted target, the w2 anchor) - the bridge adds
    # nothing that could bend it
    assert a.legacy_skin() is not None


# ---------------------------------------------------------------------------
# h3 - explicit feature curves
# ---------------------------------------------------------------------------

def test_h3_feature_curves_round_trip(s60_model):
    chine = FeatureCurve(
        role="chine", continuity="C0",
        points=((0.0, 5.0, 3.0), (50.0, 6.0, 3.2), (100.0, 5.5, 3.1)),
        name="test_chine")
    sheer = FeatureCurve(
        role="sheer", continuity="C2",
        points=((0.0, 0.0, 16.5), (140.0, 10.0, 15.8), (280.0, 0.0, 16.5)))
    s60_model.add_feature(chine)
    s60_model.add_feature(sheer)
    assert s60_model.features() == (chine, sheer)
    doc = json.loads(s60_model.to_json())
    roles = [f["role"] for f in doc["features"]]
    assert roles == ["chine", "sheer"]
    assert doc["features"][0]["continuity"] == "C0"


def test_h3_unknown_feature_role_refuses():
    with pytest.raises(SpecValidationError) as ei:
        FeatureCurve(role="bilge_keel_thing", continuity="C0",
                     points=((0.0, 0.0, 0.0), (1.0, 0.0, 0.0)))
    assert ei.value.field == "feature role"


def test_h3_bad_continuity_refuses():
    with pytest.raises(SpecValidationError) as ei:
        FeatureCurve(role="chine", continuity="G1",
                     points=((0.0, 0.0, 0.0), (1.0, 0.0, 0.0)))
    assert ei.value.field == "feature continuity"


def test_h3_single_point_feature_refuses():
    with pytest.raises(SpecValidationError) as ei:
        FeatureCurve(role="stem", continuity="C2",
                     points=((50.0, 0.0, 10.0),))
    assert ei.value.field == "feature points"


def test_h3_non_feature_object_refuses(s60_model):
    with pytest.raises(SpecValidationError) as ei:
        s60_model.add_feature("chine-ish")
    assert ei.value.field == "feature curve"


# ---------------------------------------------------------------------------
# h4 - symmetry modes + patch-name hygiene
# ---------------------------------------------------------------------------

def test_h4_symmetry_modes():
    for mode in ("port_starboard", "none"):
        SymmetrySpec(mode=mode)                    # both defaults legal
    # multihull needs its lateral offset (0 would self-collide)
    SymmetrySpec(mode="multihull", y_offset_m=8.5)
    with pytest.raises(SpecValidationError) as ei:
        SymmetrySpec(mode="bilateral")
    assert ei.value.field == "symmetry mode"
    spec = SymmetrySpec(mode="multihull", y_offset_m=8.5)
    assert spec.to_dict() == {"mode": "multihull", "y_offset_m": 8.5}


def test_h4_set_symmetry_replaces_and_refuses_foreign_objects(s60_model):
    s60_model.set_symmetry(SymmetrySpec(mode="none"))
    assert s60_model.symmetry.mode == "none"          # attribute access
    with pytest.raises(SpecValidationError) as ei:
        s60_model.set_symmetry({"mode": "none"})
    assert ei.value.field == "symmetry"


def test_h4_blank_model_name_refuses():
    with pytest.raises(SpecValidationError) as ei:
        HullModel(name="  ")
    assert ei.value.field == "model name"


def test_h4_non_table_bridge_refuses():
    with pytest.raises(SpecValidationError) as ei:
        HullModel.from_offsets_table({"lpp": 280.0}, name="bad")
    assert ei.value.field == "hull source"


def test_h4_multi_patch_model_meshes_refuse_until_2_2(s60_model):
    """A model without a legacy skin (the true multi-patch case) must
    refuse the LEGACY fast path and point at the general mesh."""
    from openhull import SurfacePatch
    model = HullModel(name="future_multi")
    model._register(SurfacePatch(
        name="patch_a", kind="starboard",
        surface=load_parent_offsets()))     # NOT a geomdl surface on
                                            # purpose: no legacy skin
    with pytest.raises(SpecValidationError) as ei:
        model.to_skin_mesh()
    assert ei.value.field == "hull model"
    assert "to_model_mesh" in str(ei.value)


# ------------------------------------------------- h5 - assembly + bodies
# (Stage 2.3/2.5: module assembly, multihull construction)

def _plate(a, b, c, d):
    from geomdl import BSpline

    s = BSpline.Surface()
    s.degree_u = s.degree_v = 1
    s.set_ctrlpts([list(map(float, a)), list(map(float, d)),
                   list(map(float, b)), list(map(float, c))], 2, 2)
    s.knotvector_u = [0, 0, 1, 1]
    s.knotvector_v = [0, 0, 1, 1]
    return s


def test_h5_add_patch_and_duplicate_name_refuse():
    from openhull import SurfacePatch
    model = HullModel(name="assembled")
    model.add_patch(SurfacePatch(
        "bow", "shell", _plate((0, 0, 0), (5, 0, 0),
                               (5, 2, 2), (0, 2, 2))))
    with pytest.raises(SpecValidationError) as ei:
        model.add_patch(SurfacePatch(
            "bow", "shell", _plate((0, 0, 0), (1, 0, 0),
                                   (1, 1, 1), (0, 1, 1))))
    assert ei.value.field == "patch name"
    with pytest.raises(SpecValidationError) as ei:
        model.add_patch({"name": "not_a_patch"})
    assert ei.value.field == "patch"


def test_h5_multihull_nonpositive_offset_refuses():
    with pytest.raises(SpecValidationError) as ei:
        SymmetrySpec(mode="multihull", y_offset_m=0.0)
    assert ei.value.field == "y_offset_m"
    with pytest.raises(SpecValidationError) as ei:
        SymmetrySpec(mode="multihull", y_offset_m=-2.0)
    assert ei.value.field == "y_offset_m"


def test_h5_module_assembly_cuts_across_seam(s60_table):
    """Bow + stern modules assembled side by side share the midship
    column exactly; the seam station cut chains the two modules'
    boundary curves into ONE section arc per side, whose maximum
    half-breadth equals the shared column (Stage 2.5 module assembly,
    meshed through the Stage 2.3 general mesh; the arcs are open -
    keel to deck edge, no transom patch to close them)."""
    from openhull import cut_model_plane, patch_from_offsets_skin
    from openhull.intersections import _make_plane
    from openhull.surface import fit_offsets_surface

    table = s60_table
    k = table.stations.size // 2
    x_seam = float(table.stations[k])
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
    model = HullModel.from_patches(
        [patch_from_offsets_skin("aft_module", fit_offsets_surface(aft)),
         patch_from_offsets_skin("bow_module", fit_offsets_surface(fore),
                                 dx=x_seam)],
        name="two_module_hull")
    mesh = model.to_model_mesh(nu=24, nv=24)
    cs = cut_model_plane(mesh, _make_plane("station", x_seam, 0.0))
    assert 1 <= len(cs) <= 2
    for c in cs:
        assert c.points[:, 2].min() <= 1e-9
        assert c.points[:, 2].max() >= float(table.waterlines[-1]) - 1e-9
    all_y = np.concatenate([c.points[:, 1] for c in cs])
    expected = float(table.half_breadths[k, 1:].max())
    assert float(all_y.max()) == pytest.approx(expected, abs=5e-3)
