"""Tests for vector PDF/DWG CAD export, Catmull-Clark subdiv hulls, scattered CSV, and interactive GUI."""

from __future__ import annotations

import json
import struct
import threading
import urllib.error
import urllib.request
from pathlib import Path

import ezdxf
import pymupdf
import pytest

from openhull import Workspace, load_parent_offsets
from openhull.cad_layout import (
    SHEET_SIZES_MM,
    dwg_converter_status,
    save_engineering_lines_dwg,
    save_engineering_lines_pdf,
)
from openhull.cli import main as cli_main
from openhull.geometry import build_parent_hull
from openhull.gui_server import GuiServer
from openhull.hull_import import load_scattered_offsets
from openhull.hull_mesh import model_mesh_volume
from openhull.hull_stitch import diagnose_mesh_seams
from openhull.hydrostatics import hydrostatics_at
from openhull.iges import save_skin_iges
from openhull.mcp_server import (
    tool_hull_lines,
    tool_hull_register,
    tool_hull_subdiv,
)
from openhull.spec import SpecValidationError
from openhull.subdiv_hull import (
    SUBDIV_PRESETS,
    SubdivControlNet,
    preset_subdiv_hull,
    subdiv_fairness_metrics,
    subdiv_to_model_mesh,
    subdiv_to_offsets_table,
)
from openhull.surface import fit_offsets_surface


# ------------------------------------------------------------ Vector PDF + DWG


def test_cad_layout_vector_pdf_across_iso_sheets_and_dwg_gate(tmp_path: Path, monkeypatch):
    s60, _ = build_parent_hull("series60_digitised", lpp=100.0, beam=15.0, draft=6.0)
    for sheet in ("A3", "A2", "A1"):
        pdf_path = tmp_path / f"s60_{sheet}.pdf"
        spec = save_engineering_lines_pdf(s60, pdf_path, sheet=sheet, title=f"SERIES 60 {sheet}")
        assert spec.format == "pdf"
        assert pdf_path.read_bytes().startswith(b"%PDF-")

        with pymupdf.open(str(pdf_path)) as doc:
            assert len(doc) == 1
            page = doc[0]
            w_mm_exp, h_mm_exp = SHEET_SIZES_MM[sheet]
            assert page.rect.width == pytest.approx(w_mm_exp * 72.0 / 25.4, abs=0.2)
            assert page.rect.height == pytest.approx(h_mm_exp * 72.0 / 25.4, abs=0.2)
            assert len(page.get_drawings()) > 30
            txt = page.get_text()
            assert f"SERIES 60 {sheet}" in txt
            assert "Lpp = 100.00 m" in txt
            assert f"SCALE 1:{spec.scale_denom}" in txt

    # Overflowing explicit scale refuses cleanly (§6)
    with pytest.raises(SpecValidationError):
        save_engineering_lines_pdf(s60, tmp_path / "bad.pdf", sheet="A3", scale_denom=100)

    # Without external ODA/AutoCAD converter, DWG export must explicitly refuse (§6)
    monkeypatch.setattr("openhull.cad_layout._find_dwg_converter", lambda: None)
    assert dwg_converter_status()["available"] is False
    with pytest.raises(SpecValidationError) as exc_info:
        save_engineering_lines_dwg(s60, tmp_path / "missing_conv.dwg", sheet="A2")
    assert exc_info.value.field == "dwg_converter"

    # Simulated ODA external converter roundtrip produces real staged DWG output
    monkeypatch.setattr("openhull.cad_layout._find_dwg_converter", lambda: ("oda", "fake_oda"))

    def _fake_oda(cmd, **kwargs):
        in_dir, out_dir = Path(cmd[1]), Path(cmd[2])
        dxf_files = list(in_dir.glob("*.dxf"))
        assert len(dxf_files) == 1
        (out_dir / f"{dxf_files[0].stem}.dwg").write_bytes(b"AC1032_MOCK_DWG_HEADER")

        class _R:
            returncode = 0
            stderr = ""
        return _R()

    monkeypatch.setattr("openhull.cad_layout.subprocess.run", _fake_oda)
    dwg_out = tmp_path / "mock_out.dwg"
    dwg_spec = save_engineering_lines_dwg(s60, dwg_out, sheet="A2")
    assert dwg_spec.format == "dwg"
    assert dwg_out.read_bytes().startswith(b"AC1032_MOCK_DWG_HEADER")


def test_hull_lines_cli_and_mcp_pdf_delivery(tmp_path: Path):
    ws = str(tmp_path / "ws.json")
    reg = json.loads(tool_hull_register("", parent="series60_digitised", hull_id="s60_pdf", workspace=ws))
    assert reg["ok"] is True

    res = json.loads(tool_hull_lines(
        "s60_pdf", "station@50,waterline@5,buttock@4",
        workspace=ws, pdf=True, cad_dxf=True, sheet="A2",
        output_dir=str(tmp_path / "out"),
    ))
    assert res["ok"] is True
    assert "lines_plan_engineering.pdf" in res["artifacts"]
    assert "lines_plan_engineering.dxf" in res["artifacts"]
    pdf_file = Path(res["artifacts"]["lines_plan_engineering.pdf"])
    assert pdf_file.is_file()
    with pymupdf.open(str(pdf_file)) as doc:
        assert len(doc) == 1
        assert "Lpp =" in doc[0].get_text()


# ---------------------------------------------- Crease Catmull-Clark Subdiv


def test_catmull_clark_exact_crease_box_symmetry_and_smooth_convergence():
    """Sharp-creased half-box [0,2] x [0,1.5] x [0,4] mirrored across y=0 -> 24.0 m^3 exact."""
    verts = (
        (0.0, 0.0, 0.0), (2.0, 0.0, 0.0), (2.0, 1.5, 0.0), (0.0, 1.5, 0.0),
        (0.0, 0.0, 4.0), (2.0, 0.0, 4.0), (2.0, 1.5, 4.0), (0.0, 1.5, 4.0),
    )
    # 5 half-box faces meeting open only along y=0 mirror edge -> closed full box once mirrored
    faces = (
        (0, 3, 2, 1),  # bottom
        (4, 5, 6, 7),  # top
        (3, 7, 6, 2),  # starboard side
        (0, 4, 7, 3),  # aft end
        (1, 2, 6, 5),  # fore end
    )
    all_edges = {
        (min(f[k], f[(k + 1) % 4]), max(f[k], f[(k + 1) % 4]))
        for f in faces for k in range(4)
    }
    sharp_box = SubdivControlNet(
        name="sharp_box", vertices=verts, faces=faces,
        crease_edges=frozenset(all_edges), symmetry="port_starboard", levels=2,
    )
    mm_sharp = subdiv_to_model_mesh(sharp_box)
    diag = diagnose_mesh_seams(mm_sharp)
    assert diag.watertight is True
    assert diag.n_open_edges == 0
    assert diag.n_nonmanifold_edges == 0
    assert model_mesh_volume(mm_sharp) == pytest.approx(24.0, rel=1e-12)

    # Smooth box (zero sharp creases) rounds off corners strictly shrinking volume < 24 m^3
    smooth_box = SubdivControlNet(
        name="smooth_box", vertices=verts, faces=faces,
        crease_edges=frozenset(), symmetry="port_starboard", levels=3,
    )
    mm_smooth = subdiv_to_model_mesh(smooth_box)
    assert diagnose_mesh_seams(mm_smooth).watertight is True
    assert 8.0 < model_mesh_volume(mm_smooth) < 22.0
    fair_l1 = subdiv_fairness_metrics(subdiv_to_model_mesh(smooth_box, levels=1))
    fair_l3 = subdiv_fairness_metrics(mm_smooth)
    assert fair_l3["max_abs_angle_deficit_rad"] < fair_l1["max_abs_angle_deficit_rad"]

    # Refusal guards (§6)
    with pytest.raises(SpecValidationError):
        SubdivControlNet(name="bad_y", vertices=((0, -1.0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)), faces=((0, 1, 2, 3),))
    with pytest.raises(SpecValidationError):
        SubdivControlNet(name="bad_lv", vertices=verts, faces=faces, levels=9)


def test_subdiv_presets_offsets_cli_and_mcp_delivery(tmp_path: Path, capsys):
    cbs = {}
    for preset in SUBDIV_PRESETS:
        net = preset_subdiv_hull(preset, lpp_m=50.0, beam_m=10.0, depth_m=5.0, draft_m=3.0)
        mm = subdiv_to_model_mesh(net)
        diag = diagnose_mesh_seams(mm)
        assert diag.watertight is True
        assert diag.n_nonmanifold_edges == 0
        tbl = subdiv_to_offsets_table(net, draft_m=3.0)
        cbs[preset] = hydrostatics_at(tbl, 3.0).cb
    # Hard-chine workboat finer than cargo bulbous, which is finer than barge
    assert 0.35 < cbs["subdiv_chine"] < cbs["subdiv_bulbous"] < cbs["subdiv_barge"] < 0.92

    ws = str(tmp_path / "ws.json")
    rc = cli_main([
        "hull-subdiv", "--preset", "subdiv_chine",
        "--lpp", "48.0", "--beam", "9.6", "--depth", "4.8", "--draft", "3.0",
        "--as-hull-id", "patrol48", "--workspace", ws,
        "--pdf", str(tmp_path / "patrol48.pdf"),
        "--cad-dxf", str(tmp_path / "patrol48.dxf"),
        "--stl", str(tmp_path / "patrol48.stl"),
    ])
    assert rc == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["ok"] is True
    assert doc["mesh"]["watertight"] is True
    assert Path(doc["pdf"]["path"]).is_file()
    assert Path(doc["cad_dxf"]["path"]).is_file()
    assert Path(doc["stl"]["path"]).is_file()

    # MCP direct control-net text -> PDF + DXF + STL in a single AI call
    mcp_res = json.loads(tool_hull_subdiv(
        preset="subdiv_bulbous", lpp_m=80.0, beam_m=14.0, depth_m=7.0, draft_m=4.8,
        hull_id="bulb80", workspace=ws, pdf=True, cad_dxf=True, stl=True,
        output_dir=str(tmp_path / "mcp_subdiv"),
    ))
    assert mcp_res["ok"] is True
    assert "bulb80_lines.pdf" in mcp_res["artifacts"]
    assert "bulb80_lines.dxf" in mcp_res["artifacts"]
    assert "bulb80.stl" in mcp_res["artifacts"]


# ---------------------------------------------- Scattered XYZ Offsets Importer


def test_scattered_offsets_importer_and_cli_mcp(tmp_path: Path):
    # Shuffled scattered rectangular barge x=0..20, y=0..2.5 (beam=5), z=0..4 -> exact vol 400 m^3
    rows = ["# unordered scattered barge points", "x_m y_m z_m"]
    for x in (20.0, 0.0, 10.0):
        for z in (4.0, 0.0, 2.0):
            rows.append(f"{x} 2.5 {z}")
    txt = "\n".join(rows)
    table, audit = load_scattered_offsets(txt, is_text=True)
    assert audit["format"] == "scattered_xyz"
    assert audit["stations_input"] == 3
    assert table.lpp == pytest.approx(20.0)
    assert table.beam == pytest.approx(5.0)
    assert hydrostatics_at(table, 4.0).displacement_volume == pytest.approx(400.0, rel=1e-9)

    ws = str(tmp_path / "ws.json")
    mcp_doc = json.loads(tool_hull_register(
        table_csv=txt, hull_id="barge_xyz", scattered=True, workspace=ws,
    ))
    assert mcp_doc["ok"] is True
    assert mcp_doc["result"]["snapshot"]["volume_m3"] == pytest.approx(400.0, rel=1e-9)

    with pytest.raises(SpecValidationError):
        load_scattered_offsets("0 1 0\n0 1 1\n1 1 0\n1 1 1", is_text=True)  # only 2 stations


# ------------------------------------ Live Workbench Upload / Sculpt / Export


def _post_json(url: str, payload: dict) -> tuple[int, dict]:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=data, method="POST",
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=15.0) as res:
            return res.status, json.loads(res.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read().decode("utf-8"))


def _get_raw(url: str) -> tuple[int, bytes, dict]:
    try:
        with urllib.request.urlopen(url, timeout=15.0) as res:
            return res.status, res.read(), dict(res.headers)
    except urllib.error.HTTPError as err:
        return err.code, err.read(), dict(err.headers)


def test_gui_workbench_import_subdiv_sculpt_and_download_loop(tmp_path: Path):
    ws_path = tmp_path / "gui_ws.json"
    ws = Workspace()
    ws.register_hull(load_parent_offsets(), "s60")
    ws.save(ws_path)
    srv = GuiServer(workspace=str(ws_path))
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        base = srv.url()

        # 1. Create DELFTship-style subdiv_chine ship via POST /api/template
        st, doc_t = _post_json(base + "api/template", {
            "parent": "subdiv_chine", "hull_id": "chine_ui",
            "lpp_m": 48.0, "beam_m": 9.6, "depth_m": 4.8, "draft_m": 3.0,
        })
        assert st == 200 and doc_t["ok"] is True
        v_before = doc_t["snapshot"]["volume_m3"]

        # 2. Fetch /api/hull/chine_ui -> carries subdiv cage + fairness array
        code, body, _hdrs = _get_raw(base + "api/hull/chine_ui")
        assert code == 200
        hdoc = json.loads(body.decode("utf-8"))
        assert "subdiv" in hdoc and len(hdoc["mesh"]["fairness"]) == len(hdoc["mesh"]["vertices"])

        # 3. Sculpt vertex outward (+0.5 m half-breadth on midship chine vertex v=9) -> vol rises
        net = hdoc["subdiv"]
        mid_idx = 9
        vx, vy, vz = net["vertices"][mid_idx]
        st_e, doc_e = _post_json(base + "api/subdiv/edit", {
            "hull_id": "chine_ui", "vertex_id": mid_idx, "xyz": [vx, vy + 0.5, vz],
        })
        assert st_e == 200 and doc_e["ok"] is True
        assert doc_e["snapshot"]["volume_m3"] > v_before

        # 4. Direct downloads for PDF, DXF, SVG, STL + strict §6 HTTP 400 on unavailable DWG
        code_p, pdf_b, _ = _get_raw(base + "api/hull/chine_ui/export/pdf")
        assert code_p == 200 and pdf_b.startswith(b"%PDF-")
        code_d, dxf_b, _ = _get_raw(base + "api/hull/chine_ui/export/dxf")
        assert code_d == 200 and len(dxf_b) > 500
        dxf_tmp = tmp_path / "dl.dxf"
        dxf_tmp.write_bytes(dxf_b)
        assert "DWL" in {layer.dxf.name for layer in ezdxf.readfile(str(dxf_tmp)).layers}

        code_s, svg_b, _ = _get_raw(base + "api/hull/chine_ui/export/svg")
        assert code_s == 200 and b"<svg" in svg_b

        code_stl, stl_b, _ = _get_raw(base + "api/hull/chine_ui/export/stl")
        assert code_stl == 200
        (n_tri,) = struct.unpack_from("<I", stl_b, 80)
        assert len(stl_b) == 84 + 50 * n_tri

        # 5. Import scattered TXT + IGES file directly via POST /api/import
        st_imp, doc_imp = _post_json(base + "api/import", {
            "filename": "scatter_test.txt",
            "text": "0 2 0\n0 2 3\n10 2 0\n10 2 3\n20 2 0\n20 2 3",
        })
        assert st_imp == 200 and doc_imp["ok"] is True
        assert doc_imp["snapshot"]["volume_m3"] == pytest.approx(240.0, rel=1e-9)

        s60, _ = build_parent_hull("series60_digitised", lpp=100.0, beam=15.0, draft=6.0)
        igs_path = tmp_path / "skin.igs"
        save_skin_iges(fit_offsets_surface(s60), str(igs_path))
        st_ig, doc_ig = _post_json(base + "api/import", {
            "filename": "uploaded_s60.igs",
            "text": igs_path.read_text(encoding="utf-8"),
        })
        assert st_ig == 200 and doc_ig["kind"] == "iges_model" and doc_ig["patch_count"] == 1
    finally:
        srv.shutdown()
