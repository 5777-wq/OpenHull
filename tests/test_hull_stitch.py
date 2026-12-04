"""Tests for multi-patch seam diagnosis, stitching, capping, and slicing.

Three-tier verification (AGENTS.md §6/§8):
  Tier 1 — Exact analytical volumes & perimeters on non-conforming rectangular
           boxes, narrow-gap split shells, and planar-capped open hulls.
  Tier 2 — Cut-plane loop consistency across stitched unstructured meshes vs
           known analytical waterlines & sections, plus non-flat cap refusal.
  Tier 3 — Split non-conforming Series 60 halves, IGES CLI ``hull-model`` seam
           telemetry / strict unclosed STL refusal, and optional env-gated JBC IGES
           multi-patch stitch benchmark.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import numpy as np
import pytest

from openhull.cfd_export import export_hull_stl
from openhull.cli import main as cli_main
from openhull.geometry import build_parent_hull
from openhull.hull_mesh import ModelMesh, assemble_model_mesh, cut_model_plane, model_mesh_volume
from openhull.hull_model import HullModel, SurfacePatch, SymmetrySpec
from openhull.hull_stitch import (
    diagnose_mesh_seams,
    stitch_model_mesh,
)
from openhull.iges import save_skin_iges
from openhull.intersections import CutPlane
from openhull.mcp_server import tool_hull_model
from openhull.spec import SpecValidationError
from openhull.surface import fit_offsets_surface


def _bilinear_patch(
    name: str,
    p00: tuple[float, float, float],
    p10: tuple[float, float, float],
    p01: tuple[float, float, float],
    p11: tuple[float, float, float],
    *,
    nu: int = 4,
    nv: int = 4,
) -> SurfacePatch:
    """Create a ship-frame planar bilinear NURBS patch evaluated on ``(nu, nv)``."""
    u = np.linspace(0.0, 1.0, nu)[:, None, None]
    v = np.linspace(0.0, 1.0, nv)[None, :, None]
    a00 = np.asarray(p00, dtype=float)
    a10 = np.asarray(p10, dtype=float)
    a01 = np.asarray(p01, dtype=float)
    a11 = np.asarray(p11, dtype=float)
    pts = (
        (1.0 - u) * (1.0 - v) * a00
        + u * (1.0 - v) * a10
        + (1.0 - u) * v * a01
        + u * v * a11
    )
    # Exact uniform linear B-spline with degree=1 -> len(knots) == n + 2
    ku = np.concatenate(([0.0], np.linspace(0.0, 1.0, nu), [1.0]))
    kv = np.concatenate(([0.0], np.linspace(0.0, 1.0, nv), [1.0]))
    return SurfacePatch(
        name=name,
        kind="shell",
        surface=None,
        evaluation_data=(pts, np.ones((nu, nv)), ku, kv, (1, 1)),
    )


def _box_model(
    *,
    lx: float = 2.0,
    ly: float = 3.0,
    lz: float = 4.0,
    x0: float = 0.0,
    drop_top: bool = False,
    top_res: tuple[int, int] = (4, 4),
    base_res: tuple[int, int] = (4, 4),
) -> HullModel:
    """Build a 6-patch (or 5-patch open-top) box model in ship frame."""
    nu, nv = base_res
    x1 = x0 + lx
    faces = [
        _bilinear_patch("bottom", (x0, 0, 0), (x1, 0, 0), (x0, ly, 0), (x1, ly, 0), nu=nu, nv=nv),
        _bilinear_patch("aft", (x0, 0, 0), (x0, ly, 0), (x0, 0, lz), (x0, ly, lz), nu=nu, nv=nv),
        _bilinear_patch("fore", (x1, 0, 0), (x1, 0, lz), (x1, ly, 0), (x1, ly, lz), nu=nu, nv=nv),
        _bilinear_patch("port", (x0, 0, 0), (x1, 0, 0), (x0, 0, lz), (x1, 0, lz), nu=nu, nv=nv),
        _bilinear_patch("stbd", (x0, ly, 0), (x0, ly, lz), (x1, ly, 0), (x1, ly, lz), nu=nu, nv=nv),
    ]
    if not drop_top:
        tnu, tnv = top_res
        faces.append(
            _bilinear_patch(
                "top", (x0, 0, lz), (x0, ly, lz), (x1, 0, lz), (x1, ly, lz),
                nu=tnu, nv=tnv,
            )
        )
    return HullModel.from_patches(
        faces, name="box", symmetry=SymmetrySpec(mode="none"),
    )


# --------------------------------------------------------------------- Tier 1


def test_nonconforming_t_junction_box_stitches_to_exact_analytical_volume():
    """Top patch sampled at (13, 13) vs side patches sampled at (4, 4) ->
    genuine T-junction seams are split cleanly so volume == 24.0 m^3 and plane cuts close."""
    sides_faces = [
        _bilinear_patch("bottom", (0, 0, 0), (2, 0, 0), (0, 3, 0), (2, 3, 0)),
        _bilinear_patch("aft", (0, 0, 0), (0, 3, 0), (0, 0, 4), (0, 3, 4)),
        _bilinear_patch("fore", (2, 0, 0), (2, 0, 4), (2, 3, 0), (2, 3, 4)),
        _bilinear_patch("port", (0, 0, 0), (2, 0, 0), (0, 0, 4), (2, 0, 4)),
        _bilinear_patch("stbd", (0, 3, 0), (0, 3, 4), (2, 3, 0), (2, 3, 4)),
    ]
    top_face = [_bilinear_patch("top", (0, 0, 4), (0, 3, 4), (2, 0, 4), (2, 3, 4))]
    m_sides = assemble_model_mesh(
        HullModel.from_patches(sides_faces, name="sides", symmetry=SymmetrySpec(mode="none")),
        nu=4, nv=4,
    )
    m_top = assemble_model_mesh(
        HullModel.from_patches(top_face, name="top", symmetry=SymmetrySpec(mode="none")),
        nu=13, nv=13,
    )
    v_comb = np.vstack([m_sides.vertices, m_top.vertices])
    t_comb = np.vstack([m_sides.triangles, m_top.triangles + m_sides.vertices.shape[0]])
    raw_mesh = ModelMesh(
        vertices=v_comb,
        triangles=t_comb,
        patch_images=("sides", "top"),
        patch_spans=((0, int(m_sides.vertices.shape[0])), (int(m_sides.vertices.shape[0]), int(v_comb.shape[0]))),
        symmetry={"mode": "none", "y_offset_m": 0.0},
        grid_shapes=(),
    )

    diag = diagnose_mesh_seams(raw_mesh)
    assert not diag.watertight
    assert diag.n_open_edges > 0
    assert diag.n_nonmanifold_edges == 0
    with pytest.raises(SpecValidationError):
        model_mesh_volume(raw_mesh)

    res = stitch_model_mesh(raw_mesh, weld_tol=1e-5, tjunc_tol=1e-5)
    assert res.after.watertight is True
    assert res.after.n_open_edges == 0
    assert res.after.n_nonmanifold_edges == 0
    assert res.tjunc_splits > 0
    assert model_mesh_volume(res.mesh) == pytest.approx(24.0, rel=1e-12)

    wl_plane = CutPlane(kind="waterline", value=2.0, a=0.0, b=0.0, c=1.0, d=-2.0, label="WL2.0")
    wl_curves = cut_model_plane(res.mesh, wl_plane)
    assert len(wl_curves) == 1
    assert wl_curves[0].closed is True
    # Rectangle 2 m x 3 m -> exact perimeter 10.0 m
    assert wl_curves[0].length_m == pytest.approx(10.0, rel=1e-9)


def test_narrow_slit_seam_zipping_closes_002m_gap_to_exact_volume():
    """Two half-boxes separated by a 0.02 m longitudinal gap zip across the slit."""
    half_a = [
        _bilinear_patch("a_bot", (0, 0, 0), (1.0, 0, 0), (0, 3, 0), (1.0, 3, 0)),
        _bilinear_patch("a_top", (0, 0, 4), (0, 3, 4), (1.0, 0, 4), (1.0, 3, 4)),
        _bilinear_patch("a_aft", (0, 0, 0), (0, 3, 0), (0, 0, 4), (0, 3, 4)),
        _bilinear_patch("a_port", (0, 0, 0), (1.0, 0, 0), (0, 0, 4), (1.0, 0, 4)),
        _bilinear_patch("a_stbd", (0, 3, 0), (0, 3, 4), (1.0, 3, 0), (1.0, 3, 4)),
    ]
    half_b = [
        _bilinear_patch("b_bot", (1.02, 0, 0), (2.02, 0, 0), (1.02, 3, 0), (2.02, 3, 0)),
        _bilinear_patch("b_top", (1.02, 0, 4), (1.02, 3, 4), (2.02, 0, 4), (2.02, 3, 4)),
        _bilinear_patch("b_fore", (2.02, 0, 0), (2.02, 0, 4), (2.02, 3, 0), (2.02, 3, 4)),
        _bilinear_patch("b_port", (1.02, 0, 0), (2.02, 0, 0), (1.02, 0, 4), (2.02, 0, 4)),
        _bilinear_patch("b_stbd", (1.02, 3, 0), (1.02, 3, 4), (2.02, 3, 0), (2.02, 3, 4)),
    ]
    model = HullModel.from_patches(
        half_a + half_b, name="slit_box", symmetry=SymmetrySpec(mode="none"),
    )
    mesh = assemble_model_mesh(model, nu=12, nv=12)

    diag = diagnose_mesh_seams(mesh, weld_tol=1e-5, gap_probe_tol=0.1)
    assert not diag.watertight
    assert diag.median_seam_gap == pytest.approx(0.02, abs=1e-4)

    unclosed = stitch_model_mesh(mesh, weld_tol=1e-5, gap_tol=0.0)
    assert not unclosed.after.watertight

    zipped = stitch_model_mesh(mesh, weld_tol=1e-5, gap_tol=0.05)
    assert zipped.zip_triangles > 0
    assert zipped.after.watertight is True
    assert zipped.after.n_nonmanifold_edges == 0
    assert model_mesh_volume(zipped.mesh) == pytest.approx(2.02 * 3.0 * 4.0, rel=1e-11)


def test_planar_hole_capping_and_stl_gate():
    """Open 5-face box refuses watertight volume/STL until cap_planar=True."""
    open_box = _box_model(drop_top=True, base_res=(5, 5))
    mesh = assemble_model_mesh(open_box, nu=10, nv=10)

    diag = diagnose_mesh_seams(mesh)
    assert diag.n_open_loops == 1
    assert not diag.watertight

    no_cap = stitch_model_mesh(mesh, weld_tol=1e-5, cap_planar=False)
    assert not no_cap.after.watertight

    capped = stitch_model_mesh(mesh, weld_tol=1e-5, cap_planar=True)
    assert capped.cap_triangles > 0
    assert capped.after.watertight is True
    assert capped.after.n_nonmanifold_edges == 0
    assert model_mesh_volume(capped.mesh) == pytest.approx(24.0, rel=1e-12)


# --------------------------------------------------------------------- Tier 2


def test_nonplanar_hole_is_not_falsely_capped():
    """Warped open boundary exceeds planarity_tol -> refuses capping rather than inventing faces."""
    verts = np.array([
        [0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [1.0, 1.0, 0.0], [0.0, 1.0, 0.0],
        [0.0, 0.0, 1.0], [1.0, 0.0, 1.2], [1.0, 1.0, 1.0], [0.0, 1.0, 1.2],
    ])
    tris = np.array([
        [0, 1, 2], [0, 2, 3],
        [0, 1, 5], [0, 5, 4],
        [1, 2, 6], [1, 6, 5],
        [2, 3, 7], [2, 7, 6],
        [3, 0, 4], [3, 4, 7],
    ], dtype=np.int64)
    from openhull.hull_mesh import ModelMesh
    warped = ModelMesh(
        vertices=verts, triangles=tris,
        patch_images=("warped",), patch_spans=((0, len(verts)),),
        symmetry={"mode": "none", "y_offset_m": 0.0}, grid_shapes=(),
    )
    res = stitch_model_mesh(warped, weld_tol=1e-5, cap_planar=True, planarity_tol=1e-3)
    assert res.cap_triangles == 0
    assert not res.after.watertight


# --------------------------------------------------------------------- Tier 3


def test_hull_model_cli_and_mcp_diagnose_stitch_and_strict_stl_refusal(tmp_path: Path, capsys):
    """Open half-hull Series-60 IGES reports seams via CLI/MCP and refuses leaky STL."""
    s60, _ = build_parent_hull("series60_digitised", lpp=100.0, beam=15.0, draft=6.0)
    skin = fit_offsets_surface(s60)
    iges_path = tmp_path / "s60_skin.igs"
    save_skin_iges(skin, str(iges_path))

    rc_diag = cli_main([
        "hull-model", str(iges_path),
        "--nu", "20", "--nv", "10", "--diagnose-seams", "--weld-tol", "1e-4",
    ])
    assert rc_diag == 0
    diag_doc = json.loads(capsys.readouterr().out)
    assert diag_doc["ok"] is True
    assert "seams" in diag_doc
    assert diag_doc["seams"]["watertight"] is False

    rc = cli_main([
        "hull-model", str(iges_path),
        "--nu", "20", "--nv", "10",
        "--stitch", "--weld-tol", "1e-4",
    ])
    assert rc == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["ok"] is True
    assert "stitch" in doc
    assert "before" in doc["stitch"]
    assert "after" in doc["stitch"]
    assert doc["stitch"]["after"]["n_nonmanifold_edges"] == 0

    # Exporting leaky open hull skin as STL without a closed deck must refuse (exit 2, §6)
    rc_bad = cli_main([
        "hull-model", str(iges_path),
        "--nu", "16", "--nv", "8",
        "--stitch", "--stl", str(tmp_path / "leaky.stl"),
    ])
    assert rc_bad == 2
    assert "mesh watertightness" in capsys.readouterr().err

    # MCP wrapper exposes seam diagnosis and stitch counts
    mcp_doc = json.loads(tool_hull_model(
        str(iges_path), nu=16, nv=8, diagnose_seams=True, stitch=True,
    ))
    assert mcp_doc["ok"] is True
    assert "stitch" in mcp_doc["result"]
    assert "before" in mcp_doc["result"]["stitch"]


def test_stitched_hull_model_export_hull_stl_roundtrip(tmp_path: Path):
    """Non-conforming HullModel stitches directly inside export_hull_stl(..., stitch=True)."""
    model = _box_model(top_res=(10, 10), base_res=(4, 4))
    with pytest.raises(SpecValidationError):
        export_hull_stl(model, tmp_path / "unstitched.stl", stitch=False)

    out_stl = tmp_path / "stitched_box.stl"
    rep = export_hull_stl(model, out_stl, stitch=True, weld_tol=1e-5, scale_factor=0.5)
    assert rep.watertight is True
    assert rep.open_edges == 0
    assert rep.nonmanifold_edges == 0
    assert rep.volume_m3 == pytest.approx(24.0 * 0.5**3, rel=1e-11)
    assert out_stl.stat().st_size == 84 + 50 * rep.facet_count


def test_jbc_iges_archive_seam_diagnosis_and_clean_manifold_stitch():
    """Optional Tier-3 check on real 45-patch JBC IGES archive if available."""
    arch = os.environ.get("OPENHULL_JBC_IGES_ARCHIVE", "")
    if not arch or not os.path.isfile(arch):
        pytest.skip("OPENHULL_JBC_IGES_ARCHIVE not present on host")
    model = HullModel.from_iges(arch)
    mm = assemble_model_mesh(model, nu=20, nv=12)
    res = stitch_model_mesh(mm, weld_tol=1e-3, tjunc_tol=1.0, gap_tol=1.5)
    assert res.after.n_nonmanifold_edges == 0
    assert res.max_weld_shift <= 1e-3 + 1e-12
    assert res.after.n_open_edges < res.before.n_open_edges
    # JBC archive still carries real open hull boundaries -> refuses closed volume (§6)
    with pytest.raises(SpecValidationError):
        model_mesh_volume(res.mesh)
