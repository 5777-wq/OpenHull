"""End-to-end tests for Stage 2/3 closure: CFD STL, unified CAD layout, and Stage 3 CLI/MCP.

Three-tier verification:
  Tier 1 — Binary & ASCII STL invariants (84 + 50*N byte exactness, zero open edges,
           scaling V * s^3), CAD datum alignment (Body/Sheer Z=0 & DWL Y match,
           Sheer/Half-Breadth AP/FP X match, unified mm/m scale), Nomoto analytical K/T.
  Tier 2 — Parametric Lackenby CFD batch STL + IGES export + manifest verification,
           DXF vs SVG layer/title-block parity, overflow CAD scale §6 refusal.
  Tier 3 — Real Series 60 & NPL pre-planing craft CLI + MCP tool roundtrips and §6
           refusal when invoking manoeuvring with principal dimensions alone.
"""

from __future__ import annotations

import json
from pathlib import Path
import struct

import ezdxf
import pytest

from openhull.cad_layout import (
    SHEET_SIZES_MM,
    save_engineering_lines_dxf,
    save_engineering_lines_svg,
)
from openhull.cfd_export import export_cfd_batch, export_hull_stl
from openhull.cli import main as cli_main
from openhull.drawing import save_lines_plan_dxf
from openhull.geometry import build_parent_hull
from openhull.hydrostatics import hydrostatics_at
from openhull.mcp_server import (
    tool_hull_lines,
    tool_hull_register,
    tool_hull_stl,
    tool_manoeuvring,
    tool_mercier_savitsky,
)
from openhull.spec import SpecValidationError
from openhull.surface import raw_offsets_for_drawing


# ------------------------------------------------------------ CFD Watertight STL


def test_export_hull_stl_binary_ascii_and_uniform_scale(tmp_path: Path):
    s60, _ = build_parent_hull("series60_digitised", lpp=100.0, beam=15.0, draft=6.0)
    bin_path = tmp_path / "s60_bin.stl"
    asc_path = tmp_path / "s60_asc.stl"
    mod_path = tmp_path / "s60_model.stl"

    rep_bin = export_hull_stl(s60, bin_path, binary=True, nu=48, nv=20, solid_name="s60_full")
    rep_asc = export_hull_stl(s60, asc_path, binary=False, nu=48, nv=20, solid_name="s60_full")
    rep_mod = export_hull_stl(s60, mod_path, binary=True, nu=48, nv=20, scale_factor=0.025)

    assert rep_bin.watertight is True
    assert rep_bin.open_edges == 0
    assert rep_bin.nonmanifold_edges == 0
    # 84-byte binary STL header + 50 bytes per triangle facet
    raw = bin_path.read_bytes()
    assert len(raw) == 84 + 50 * rep_bin.facet_count
    (hdr_count,) = struct.unpack_from("<I", raw, 80)
    assert hdr_count == rep_bin.facet_count

    hydro = hydrostatics_at(s60, float(s60.waterlines[-1]))
    # Full hull shell (up to max waterline) encloses at least DWL displacement
    assert rep_bin.volume_m3 > hydro.displacement_volume * 0.99

    asc_txt = asc_path.read_text(encoding="utf-8")
    assert asc_txt.startswith("solid s60_full")
    assert asc_txt.strip().endswith("endsolid s60_full")
    assert asc_txt.count("facet normal") == rep_asc.facet_count
    assert rep_asc.volume_m3 == pytest.approx(rep_bin.volume_m3, rel=1e-9)

    # 1:40 towing-tank scale factor (0.025) scales volume by 0.025^3 and length by 0.025
    assert rep_mod.volume_m3 == pytest.approx(rep_bin.volume_m3 * 0.025**3, rel=1e-9)
    dx_full = rep_bin.bounds_m["max"][0] - rep_bin.bounds_m["min"][0]
    dx_mod = rep_mod.bounds_m["max"][0] - rep_mod.bounds_m["min"][0]
    assert dx_mod == pytest.approx(dx_full * 0.025, rel=1e-9)


def test_export_cfd_batch_and_hull_stl_cli_mcp(tmp_path: Path, capsys):
    s60, _ = build_parent_hull("series60_digitised", lpp=100.0, beam=15.0, draft=6.0)
    bdir = tmp_path / "cfd_variants"
    manifest = export_cfd_batch(
        s60, bdir,
        variants=[
            {"tag": "lean", "cb": 0.76, "lcb_pct": 2.0},
            {"tag": "full_bulb", "cb": 0.81, "lcb_pct": 3.0, "bulge": (0.85, 0.05, 0.15)},
        ],
        nu=36, nv=16, with_iges=True, base_name="s60_opt",
    )
    assert manifest["schema"] == "openhull-cfd-batch-v1"
    assert manifest["count"] == 2
    assert manifest["all_watertight"] is True
    assert manifest["variants"][0]["cb"] < manifest["variants"][1]["cb"]
    for v in manifest["variants"]:
        assert Path(v["stl"]["path"]).is_file()
        assert Path(v["iges"]).is_file()
    assert Path(manifest["manifest_path"]).is_file()

    # CLI & MCP roundtrip using shared workspace ledger
    ws = str(tmp_path / "ws.json")
    reg_doc = json.loads(tool_hull_register(
        "", parent="series60_digitised", hull_id="s60_cfd", workspace=ws,
    ))
    assert reg_doc["ok"] is True

    rc = cli_main([
        "hull-stl", "s60_cfd",
        "--batch-dir", str(tmp_path / "cli_batch"),
        "--batch-cb", "0.77,0.81", "--nu", "36", "--nv", "16",
        "--workspace", ws,
    ])
    assert rc == 0
    cli_doc = json.loads(capsys.readouterr().out)
    assert cli_doc["ok"] is True
    assert cli_doc["all_watertight"] is True
    assert cli_doc["count"] == 2

    mcp_stl = json.loads(tool_hull_stl(
        "s60_cfd", workspace=ws, scale_factor=0.05, nu=36, nv=16,
        output_dir=str(tmp_path / "mcp_stl"),
    ))
    assert mcp_stl["ok"] is True
    assert mcp_stl["result"]["stl"]["watertight"] is True
    assert "s60_cfd.stl" in mcp_stl["artifacts"]


# -------------------------------------------------- Unified-Scale ISO CAD Lines


def test_cad_layout_dxf_and_svg_unified_scale_datum_alignment(tmp_path: Path):
    s60, _ = build_parent_hull("series60_digitised", lpp=100.0, beam=15.0, draft=6.0)
    dxf_path = tmp_path / "s60_a2.dxf"
    svg_path = tmp_path / "s60_a2.svg"

    spec_dxf = save_engineering_lines_dxf(s60, dxf_path, sheet="A2", title="SERIES 60 A2 TEST")
    spec_svg = save_engineering_lines_svg(s60, svg_path, sheet="A2", title="SERIES 60 A2 TEST")

    assert spec_dxf.format == "dxf"
    assert spec_svg.format == "svg"
    assert spec_dxf.scale_denom == spec_svg.scale_denom
    assert spec_dxf.aligned_views is True
    assert spec_dxf.width_mm == SHEET_SIZES_MM["A2"][0]
    assert spec_dxf.height_mm == SHEET_SIZES_MM["A2"][1]

    doc = ezdxf.readfile(str(dxf_path))
    expected_layers = {
        "FRAME", "TITLE_BLOCK", "PRINCIPAL_TABLE", "GRID", "DIMENSIONS",
        "DWL", "DECK", "SECTIONS", "WATERLINES", "BUTTOCKS", "DIAGONALS", "LABELS",
    }
    assert expected_layers <= {layer.dxf.name for layer in doc.layers}

    # 2026-12-07: the engineering DXF carries the same ISO line-weight
    # hierarchy as the PNG sheet (heavy DWL, medium stations, light grid)
    lw = {layer.dxf.name: layer.dxf.lineweight for layer in doc.layers}
    assert lw["DWL"] == 50
    assert lw["SECTIONS"] == 30
    assert lw["WATERLINES"] == lw["BUTTOCKS"] == 25
    assert lw["GRID"] == 15
    assert doc.header["$LWDISPLAY"] == 1

    msp = doc.modelspace()
    scale = 1000.0 / float(spec_dxf.scale_denom)

    # All DWL horizontal lines across Body Plan and Sheer Plan share exact Y coordinate
    dwl_lines = [e for e in msp.query("LINE") if e.dxf.layer == "DWL"]
    assert len(dwl_lines) >= 2
    dwl_y_coords = {round(float(e.dxf.start.y), 4) for e in dwl_lines}
    assert len(dwl_y_coords) == 1  # Zero vertical misalignment between Body & Sheer

    # Verify vertical T dimension bar matches exact unified scale: T_mm == draft * scale
    dim_lines = [e for e in msp.query("LINE") if e.dxf.layer == "DIMENSIONS"]
    horiz_dims = [e for e in dim_lines if abs(e.dxf.start.y - e.dxf.end.y) < 1e-6]
    vert_dims = [e for e in dim_lines if abs(e.dxf.start.x - e.dxf.end.x) < 1e-6]
    lpp_bars = [abs(e.dxf.end.x - e.dxf.start.x) for e in horiz_dims]
    t_bars = [abs(e.dxf.end.y - e.dxf.start.y) for e in vert_dims]
    assert max(lpp_bars) == pytest.approx(s60.lpp * scale, abs=0.05)
    assert max(t_bars) == pytest.approx(float(s60.waterlines[-1]) * scale, abs=0.05)

    # SVG preserves matching physical sheet dimensions & layer metadata
    svg_txt = svg_path.read_text(encoding="utf-8")
    assert 'width="594.0mm"' in svg_txt
    assert 'height="420.0mm"' in svg_txt
    assert 'data-layer="DWL"' in svg_txt
    assert 'data-layer="SECTIONS"' in svg_txt
    assert "SERIES 60 A2 TEST" in svg_txt

    # Explicit scale that overflows A3 refuses cleanly (§6)
    with pytest.raises(SpecValidationError):
        save_engineering_lines_dxf(s60, tmp_path / "overflow.dxf", sheet="A3", scale_denom=100)

    # Legacy drawing.save_lines_plan_dxf remains completely intact alongside CAD layout
    raw_dxf = save_lines_plan_dxf(raw_offsets_for_drawing(s60, 6.0), str(tmp_path / "legacy.dxf"))
    assert Path(raw_dxf).is_file()


def test_hull_lines_cli_and_mcp_cad_outputs(tmp_path: Path):
    ws = str(tmp_path / "ws.json")
    reg = json.loads(tool_hull_register(
        "", parent="series60_digitised", hull_id="s60_cad", workspace=ws,
    ))
    assert reg["ok"] is True, reg.get("stderr_tail")
    res = json.loads(tool_hull_lines(
        "s60_cad", "station@50,waterline@3,buttock@3.75",
        workspace=ws, cad_dxf=True, svg=True, sheet="A1",
        output_dir=str(tmp_path / "out"),
    ))
    assert res["ok"] is True
    assert res["result"]["cad_dxf"]["sheet"] == "A1"
    assert res["result"]["svg"]["scale_denom"] == res["result"]["cad_dxf"]["scale_denom"]
    assert "lines_plan_engineering.dxf" in res["artifacts"]
    assert "lines_plan_engineering.svg" in res["artifacts"]
    assert Path(res["artifacts"]["lines_plan_engineering.dxf"]).is_file()
    assert Path(res["artifacts"]["lines_plan_engineering.svg"]).is_file()


# -------------------------------------------- Stage 3 CLI + MCP Wiring Closure


def test_mercier_savitsky_cli_and_mcp_and_refusal(tmp_path: Path, capsys):
    rc = cli_main([
        "mercier-savitsky",
        "--lpp", "40.0", "--beam", "6.4", "--draft", "1.6",
        "--displacement-m3", "175.0", "--speed", "10.5",
        "--half-entry", "14.0", "--transom-area", "2.8",
        "--midship-area", "7.2",
        "--out", str(tmp_path / "ms.json"),
    ])
    assert rc == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["ok"] is True
    assert 1.0 <= doc["froude_volumetric"] <= 2.0
    assert doc["resistance_kn"] > 0.0
    assert Path(doc["output_file"]).is_file()

    mcp_doc = json.loads(tool_mercier_savitsky(
        lpp_m=40.0, beam_m=6.4, draft_m=1.6, displacement_m3=175.0,
        speed_ms=10.5, half_entry_angle_deg=14.0, transom_area_m2=2.8,
        midship_section_area_m2=7.2,
    ))
    assert mcp_doc["ok"] is True
    assert mcp_doc["result"]["resistance_kn"] == pytest.approx(doc["resistance_kn"], rel=1e-9)

    # True planing speed beyond Fr_nabla > 2 must refuse cleanly
    bad = json.loads(tool_mercier_savitsky(
        lpp_m=40.0, beam_m=6.4, draft_m=1.6, displacement_m3=175.0,
        speed_ms=25.0, half_entry_angle_deg=14.0, transom_area_m2=2.8,
        midship_section_area_m2=7.2,
    ))
    assert bad["ok"] is False
    assert bad["exit_code"] != 0


def test_manoeuvring_cli_mcp_analytical_measured_and_bare_dimension_refusal(
    tmp_path: Path, capsys,
):
    # 1. Analytical 10-derivative forward check (identical to unit-derivative Tier 1 anchor)
    deriv_yaml = """
m_kg: 1.0
izz_kg_m2: 1.0
u1_ms: 1.0
yv: -1.0
yv_dot: -1.0
yr: 0.0
yr_dot: 0.0
nv: 0.0
nv_dot: 0.0
nr: -1.0
nr_dot: -1.0
y_delta: -1.0
n_delta: 1.0
lpp_m: 1.0
"""
    dpath = tmp_path / "unit_deriv.yaml"
    dpath.write_text(deriv_yaml, encoding="utf-8")
    rc = cli_main([
        "manoeuvring", "--lpp", "1.0", "--derivatives", str(dpath),
    ])
    assert rc == 0
    fwd = json.loads(capsys.readouterr().out)
    assert fwd["ok"] is True
    assert fwd["k_per_s_per_rad"] == pytest.approx(1.0, abs=1e-12)
    assert fwd["t_s"] == pytest.approx(2.0, abs=1e-12)
    assert fwd["t3"] == pytest.approx(2.0, abs=1e-12)

    # 2. Measured sea-trial K/T -> K'/T', strict JSON (NaNs mapped to null), turning diameter
    mcp_meas = json.loads(tool_manoeuvring(
        lpp_m=140.0, k_per_s_per_rad=0.08, t_s=18.0, v0_ms=8.5,
        ship_type="full_load_cargo", rudder_deg=15.0,
    ))
    assert mcp_meas["ok"] is True
    res = mcp_meas["result"]
    assert res["t1_plus_t2_s"] is None
    assert res["t3"] is None
    assert res["turning_diameter_m"] > 0.0
    assert "plausibility" in res

    # 3. Bare principal dimensions (no measured K/T, no 10 derivatives) MUST refuse (§6)
    rc_bad = cli_main(["manoeuvring", "--lpp", "140.0", "--beam", "22.0", "--draft", "8.0"])
    assert rc_bad == 2
    assert "hydrodynamic_derivatives" in capsys.readouterr().err

    mcp_refusal = json.loads(tool_manoeuvring(lpp_m=140.0, beam_m=22.0, draft_m=8.0))
    assert mcp_refusal["ok"] is False
    assert mcp_refusal["exit_code"] != 0
