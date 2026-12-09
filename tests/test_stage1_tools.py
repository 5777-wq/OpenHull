"""Stage 1 hull tools (ledger persistence, CLI subcommands, MCP) - tests.

Increment 1.2 of the Stage 1 plan (owner-approved 2026-11-28; the
blueprint's second Stage 1 checklist item).  The CLI dispatch runs
in-process here for contract shape, refusal messages and numeric
anchors; the CROSS-PROCESS contract is exercised by the MCP tests in
test_mcp_server.py, whose tools spawn exactly this CLI (the 2026-09-24
stdout-contract lesson).  Infrastructure only - every computation
reuses whitelisted modules, so AGENTS.md section 5 gains nothing.
"""

import json
import os

import numpy as np
import pytest

from openhull import SpecValidationError, Workspace, cli
from openhull.geometry import load_offsets_csv, load_parent_offsets
from openhull.hydrostatics import hydrostatics_at
from openhull.iges import read_bspline_surfaces

CSV = "examples/data/parent_hull_offsets.csv"


def _grid_csv(tmp_path) -> str:
    """A small self-describing grid CSV (irregular stations, box)."""
    path = tmp_path / "grid.csv"
    path.write_text(
        "station_m,wl_0.0,wl_3.7,wl_8.0,wl_12.5\n"
        "0.0,10.0,10.0,10.0,10.0\n"
        "1.3,10.0,10.0,10.0,10.0\n"
        "17.0,10.0,10.0,10.0,10.0\n"
        "44.5,10.0,10.0,10.0,10.0\n"
        "100.0,10.0,10.0,10.0,10.0\n",
        encoding="utf-8")
    return str(path)
S60_CB = 0.7984705606
S60_GRAD = 166002.0296


def _run_cli(capsys, *argv):
    """Run cli.main in-process; return (exit_code, parsed stdout, stderr)."""
    code = cli.main(list(argv))
    captured = capsys.readouterr()
    doc = None
    if captured.out.strip():
        doc = json.loads(captured.out)
    return code, doc, captured.err


@pytest.fixture(scope="module")
def s60_workspace(tmp_path_factory):
    """A ledger with the packaged Series 60 registered as 's60'."""
    ws = tmp_path_factory.mktemp("stage1") / "ws.json"
    code = cli.main(["hull-register", CSV, "--hull-id", "s60",
                     "--lpp", "280", "--beam", "45", "--draft", "16.5",
                     "--workspace", str(ws)])
    assert code == 0
    return ws


# ------------------------------------------------------- hull-register

def test_register_snapshot_matches_the_chain(tmp_path, capsys):
    ws = tmp_path / "ws.json"
    code, doc, _ = _run_cli(
        capsys, "hull-register", CSV, "--hull-id", "s60",
        "--lpp", "280", "--beam", "45", "--draft", "16.5",
        "--workspace", str(ws))
    assert code == 0 and doc["ok"] is True
    snap = doc["snapshot"]
    assert snap["volume_m3"] == pytest.approx(S60_GRAD, abs=0.5)
    assert snap["cb"] == pytest.approx(S60_CB, abs=1e-6)
    assert (snap["lpp_m"], snap["beam_m"], snap["draft_m"]) == \
        (280.0, 45.0, 16.5)
    ledger = json.loads(ws.read_text(encoding="utf-8"))
    assert ledger["schema"] == "openhull-workspace-v1"
    assert "s60" in ledger["tables"]        # geometry stored for re-use


@pytest.mark.timeout(600)
@pytest.mark.slow
def test_register_parent_jbc_hits_fitted_cb(tmp_path, capsys):
    code, doc, _ = _run_cli(
        capsys, "hull-register", "--hull-id", "jbc",
        "--parent", "jbc_analytic", "--workspace",
        str(tmp_path / "ws.json"))
    assert code == 0
    assert doc["snapshot"]["cb"] == pytest.approx(0.8580, rel=5e-3)


def test_register_duplicate_refuses_and_preserves_history(
        s60_workspace, capsys):
    code, _, err = _run_cli(
        capsys, "hull-register", CSV, "--hull-id", "s60",
        "--lpp", "280", "--beam", "45", "--draft", "16.5",
        "--workspace", str(s60_workspace))
    assert code == 2
    assert "s60" in err and "_rev2" in err
    ws = Workspace.load(s60_workspace)
    assert ws.hull("s60").cb == pytest.approx(S60_CB, abs=1e-6)


def test_register_needs_scales_or_parent(tmp_path, capsys):
    code, _, err = _run_cli(capsys, "hull-register", CSV,
                            "--hull-id", "x",
                            "--workspace", str(tmp_path / "ws.json"))
    assert code == 3 and "--lpp" in err
    code, _, err = _run_cli(
        capsys, "hull-register", "--hull-id", "x", "--parent", "jbc_analytic",
        CSV, "--lpp", "280", "--beam", "45", "--draft", "16.5",
        "--workspace", str(tmp_path / "ws.json"))
    assert code == 3 and "mutually exclusive" in err


# --------------------------------------------------------- hull-attitude

def test_attitude_even_keel_matches_the_chain(s60_workspace, capsys):
    """trim=0 must reproduce the whitelisted even-keel chain (the b1
    calibration: smooth surface vs table-level linear interpolation)."""
    table = load_offsets_csv(CSV, lpp=280.0, beam=45.0, draft=16.5)
    hs = hydrostatics_at(table, 8.0)
    code, doc, _ = _run_cli(capsys, "hull-attitude", "s60", "--draft", "8",
                            "--trim", "0", "--workspace",
                            str(s60_workspace))
    assert code == 0
    buoy = doc["buoyancy"]
    assert buoy["volume_m3"] == pytest.approx(
        hs.displacement_volume, rel=2e-3)
    assert buoy["volume_rel_diff"] <= 1e-3
    assert doc["waterplane"]["area_m2"] > 0.0
    assert doc["mesh"] == {"nu": 200, "nv": 80}   # declared calibre
    assert "teaching" not in doc                  # engineering contract


def test_attitude_teaching_mode_carries_notes(s60_workspace, capsys):
    code, doc, _ = _run_cli(capsys, "hull-attitude", "s60", "--draft", "8",
                            "--trim", "1.5", "--workspace",
                            str(s60_workspace), "--mode", "teaching")
    assert code == 0
    teaching = doc["teaching"]
    assert teaching["notes"] and teaching["sources"]
    assert any("trim" in note for note in teaching["notes"])
    # engineering payload shape is untouched by the teaching block
    assert doc["mode"] == "teaching"


def test_attitude_refuses_out_of_band_trim(s60_workspace, capsys):
    code, _, err = _run_cli(capsys, "hull-attitude", "s60", "--draft", "8",
                            "--trim", "5", "--workspace",
                            str(s60_workspace))
    assert code == 2
    assert "5.0" in err and "3.0" in err


def test_attitude_unknown_handle_refuses(s60_workspace, capsys):
    code, _, err = _run_cli(capsys, "hull-attitude", "ghost_ship",
                            "--draft", "8", "--workspace",
                            str(s60_workspace))
    assert code == 2
    assert "ghost_ship" in err


# ------------------------------------------------------------ hull-lines

def test_lines_contract_with_mirror_and_curve_file(
        s60_workspace, tmp_path, capsys):
    curves_file = tmp_path / "curves.json"
    code, doc, _ = _run_cli(
        capsys, "hull-lines", "s60", "--planes",
        "waterline@8,station@140", "--mirror", "--out", str(curves_file),
        "--workspace", str(s60_workspace))
    assert code == 0
    assert doc["counts"] == {"waterline": 1, "station": 2}
    closed = {c["kind"]: c["closed"] for c in doc["curves"]}
    assert closed["waterline"] is True     # halves merged into one loop
    assert "teaching" not in doc
    assert doc["curve_file"] == str(curves_file)
    payload = json.loads(curves_file.read_text(encoding="utf-8"))
    assert payload["schema"] == "openhull-curves-v1"
    assert payload["groups"]["waterlines"][0]["points"]


def test_lines_teaching_mode(s60_workspace, capsys):
    code, doc, _ = _run_cli(capsys, "hull-lines", "s60",
                            "--planes", "waterline@8",
                            "--workspace", str(s60_workspace),
                            "--mode", "teaching")
    assert code == 0
    assert doc["teaching"]["sources"]


def test_lines_bad_plane_token_refuses(s60_workspace, capsys):
    code, _, err = _run_cli(capsys, "hull-lines", "s60",
                            "--planes", "nonsense@8",
                            "--workspace", str(s60_workspace))
    assert code == 2
    assert "plane kind" in err              # the four-element field name


# ------------------------------------------------------------- hull-iges

def test_iges_round_trip(s60_workspace, tmp_path, capsys):
    out = tmp_path / "skin.igs"
    code, doc, _ = _run_cli(capsys, "hull-iges", "s60", "--out", str(out),
                            "--workspace", str(s60_workspace))
    assert code == 0 and doc["bytes"] > 0 and doc["surfaces"] == 1
    entities = read_bspline_surfaces(str(out))
    assert len(entities) == 1
    entities[0].to_geomdl()               # raises on any bad knot net


# ------------------------------------------------- ledger persistence

def test_workspace_save_load_round_trip_carries_tables(tmp_path):
    table = load_parent_offsets()
    ws = Workspace()
    ws.register_hull(table, "s60")
    target = ws.save(tmp_path / "ws.json")
    restored = Workspace.load(target)
    assert restored.to_dict() == ws.to_dict()
    back = restored.table("s60")
    assert np.allclose(back.stations, table.stations)
    assert np.allclose(back.waterlines, table.waterlines)
    assert np.allclose(back.half_breadths, table.half_breadths)
    assert back.lpp == table.lpp and back.beam == table.beam


def test_workspace_load_refuses_garbage(tmp_path):
    bogus = tmp_path / "ws.json"
    bogus.write_text("this is not json", encoding="utf-8")
    with pytest.raises(SpecValidationError) as ei:
        Workspace.load(bogus)
    assert ei.value.field == "workspace file"
    missing = tmp_path / "absent.json"
    with pytest.raises(SpecValidationError) as ei:
        Workspace.load(missing)
    assert ei.value.field == "workspace file"


# --------------------------------------------------- MCP handle flow e2e

def test_mcp_handle_flow_two_calls_share_the_ledger(tmp_path):
    """The ARCHITECTURE 3.2 flow across REAL subprocess calls: register
    once, then work the handle - the ledger path is the persistence."""
    pytest.importorskip("mcp")
    from openhull.mcp_server import (
        tool_hull_attitude,
        tool_hull_lines,
        tool_hull_register,
    )
    ws = str(tmp_path / "ws.json")
    reg = json.loads(tool_hull_register(parent="series60_digitised",
                                        hull_id="s60", workspace=ws))
    assert reg["ok"] is True and reg["result"]["snapshot"]["cb"] == \
        pytest.approx(S60_CB, abs=1e-6)
    att = json.loads(tool_hull_attitude("s60", draft_mid_m=8.0,
                                        trim_deg=1.0, workspace=ws))
    assert att["ok"] is True
    assert att["result"]["buoyancy"]["volume_rel_diff"] <= 1e-3
    lines = json.loads(tool_hull_lines("s60", planes="waterline@8",
                                       workspace=ws, mirror=True))
    assert lines["ok"] is True
    assert lines["result"]["counts"]["waterline"] == 1


def test_mcp_ephemeral_ledger_is_declared():
    """Without a workspace path the ledger is per-call ephemeral - the
    payload must SAY so, or an agent would expect handles to persist."""
    pytest.importorskip("mcp")
    from openhull.mcp_server import tool_hull_register
    reg = json.loads(tool_hull_register(parent="jbc_analytic",
                                        hull_id="one_shot"))
    assert reg["ok"] is True
    assert reg["workspace_ephemeral"] is True


# ------------------------------------------------- wiring round (Stage 2)
# (owner order 2026-11-29: wire the Stage 2 modules into CLI/MCP)

def test_register_grid_csv_is_self_describing(tmp_path, capsys):
    """J1: the grid format derives its own scales - no --lpp/--beam
    needed, and the box comes out Cb 1.0 / volume exact."""
    ws = tmp_path / "ws.json"
    code, doc, _ = _run_cli(
        capsys, "hull-register", _grid_csv(tmp_path),
        "--hull-id", "box", "--workspace", str(ws))
    assert code == 0 and doc["ok"] is True
    snap = doc["snapshot"]
    assert (snap["lpp_m"], snap["beam_m"]) == (100.0, 20.0)
    assert snap["cb"] == pytest.approx(1.0, abs=1e-9)
    assert snap["volume_m3"] == pytest.approx(100.0 * 20.0 * 12.5,
                                               rel=1e-9)
    # a wrong declared scale still refuses (validated, not trusted)
    code, _doc, err = _run_cli(
        capsys, "hull-register", _grid_csv(tmp_path),
        "--hull-id", "box2", "--lpp", "120",
        "--workspace", str(tmp_path / "ws2.json"))
    assert code == 2 and "'lpp'" in err


def test_hull_template_registers_and_declares(tmp_path, capsys):
    """J2: the template generator lands the built table in the ledger;
    the declaration carries the parent provenance, the Lackenby
    achieved-vs-requested report and the ship-type fit."""
    ws = tmp_path / "ws.json"
    code, doc, _ = _run_cli(
        capsys, "hull-template", "--parent", "series60",
        "--lpp", "180", "--beam", "30", "--draft", "9", "--cb", "0.78",
        "--ship-type", "bulk_carrier_double_hull",
        "--hull-id", "tpl", "--workspace", str(ws))
    assert code == 0 and doc["ok"] is True
    snap = doc["snapshot"]
    assert (snap["lpp_m"], snap["beam_m"], snap["draft_m"]) == \
        (180.0, 30.0, 9.0)
    decl = doc["declaration"]["template"]
    assert decl["transform"]["achieved"]["cb"] == pytest.approx(
        0.78, abs=1e-4)
    fit = decl["type_fit"]
    assert fit["ship_type"] == "bulk_carrier_double_hull"
    assert fit["lb"]["in_band"] is True          # 6.0 in [5.6, 6.87]
    assert fit["bd"]["in_band"] is False         # 3.33 > 3.2, advisory
    # the handle draws (the ledger path feeds hull-lines unchanged)
    code, doc, _ = _run_cli(
        capsys, "hull-lines", "tpl", "--planes", "station@90",
        "--workspace", str(ws))
    assert code == 0
    assert doc["curves"]


def test_hull_template_unknown_parent_refuses(tmp_path, capsys):
    code, _doc, err = _run_cli(
        capsys, "hull-template", "--parent", "bulk_carrier",
        "--lpp", "100", "--beam", "20", "--draft", "6",
        "--hull-id", "x", "--workspace", str(tmp_path / "ws.json"))
    assert code == 2
    assert "ship_type" in err


def test_register_grid_explicit_draft_within_tabulated_range(
        tmp_path, capsys):
    """The review round's third finding: a grid that tabulates ABOVE
    the design draft (deck-region waterlines) registers with the
    EXPLICIT draft - the snapshot's displacement is evaluated there,
    not at the deepest waterline; a draft outside the grid refuses."""
    ws = tmp_path / "ws.json"
    code, doc, _ = _run_cli(
        capsys, "hull-register", _grid_csv(tmp_path),
        "--hull-id", "box7", "--draft", "10.0", "--workspace", str(ws))
    assert code == 0 and doc["ok"] is True
    snap = doc["snapshot"]
    assert snap["draft_m"] == pytest.approx(10.0)
    assert snap["volume_m3"] == pytest.approx(100.0 * 20.0 * 10.0,
                                               rel=1e-9)
    code, _doc, err = _run_cli(
        capsys, "hull-register", _grid_csv(tmp_path),
        "--hull-id", "box9", "--draft", "13.0",
        "--workspace", str(tmp_path / "ws3.json"))
    assert code == 3 and "tabulated range" in err


def test_mcp_hull_template_lcb_zero_is_a_value():
    """The review round's MCP finding: lcb_pct=0.0 (LCB to midship)
    is a REQUEST, not an omission - the wrapper must pass it through
    (it used to be swallowed by the truthiness check, leaving
    transform=None).  Two sides pin the semantics: a zero request
    reaches the transform (which honestly refuses the s60's 2.5 %-to-
    0 move as out-of-band), and a small in-band request succeeds."""
    pytest.importorskip("mcp")
    from openhull.mcp_server import tool_hull_template
    doc = json.loads(tool_hull_template(
        parent="series60", lpp=180.0, beam=30.0, draft=9.0,
        hull_id="mid_lcb", lcb_pct=0.0))
    assert doc["ok"] is False
    assert "delta x_b" in json.dumps(doc)      # the 0.0 REACHED the CLI
    doc = json.loads(tool_hull_template(
        parent="series60", lpp=180.0, beam=30.0, draft=9.0,
        hull_id="near_lcb", lcb_pct=1.5))
    assert doc["ok"] is True
    report = doc["result"]["declaration"]["template"]["transform"]
    assert report["achieved"]["lcb_pct_lpp"] == pytest.approx(1.5,
                                                              abs=5e-3)


def test_mcp_hull_register_grid_csv_without_scales():
    """The review round's MCP finding: the self-describing grid CSV
    registers WITHOUT lpp/beam/draft (the wrapper used to force
    --lpp 0.0 --beam 0.0 --draft 0.0 onto the CLI, refusing)."""
    pytest.importorskip("mcp")
    from openhull.mcp_server import tool_hull_register
    grid = ("station_m,wl_0.0,wl_3.7,wl_8.0,wl_12.5\n"
            "0.0,10.0,10.0,10.0,10.0\n"
            "1.3,10.0,10.0,10.0,10.0\n"
            "17.0,10.0,10.0,10.0,10.0\n"
            "44.5,10.0,10.0,10.0,10.0\n"
            "100.0,10.0,10.0,10.0,10.0\n")
    doc = json.loads(tool_hull_register(table_csv=grid, hull_id="gridx"))
    assert doc["ok"] is True
    assert doc["result"]["snapshot"]["cb"] == pytest.approx(1.0, abs=1e-9)


@pytest.mark.skipif(
    not os.environ.get("OPENHULL_JBC_IGES_ARCHIVE"),
    reason="OPENHULL_JBC_IGES_ARCHIVE not set - the archived JBC IGES "
           "lives outside the repo")
def test_hull_model_inspects_the_jbc_archive(capsys):
    """J3: the inspector reports the 45-patch archive in its OWN units
    (declared, no conversion) and does not touch the ledger."""
    code, doc, _ = _run_cli(
        capsys, "hull-model", os.environ["OPENHULL_JBC_IGES_ARCHIVE"],
        "--nu", "8", "--nv", "8")
    assert code == 0 and doc["ok"] is True
    assert doc["patch_count"] == 45
    assert doc["registered"] is False
    b = doc["bounds_model_units"]
    assert b["max"][1] == pytest.approx(562.5, abs=0.5)   # mm, half beam


def test_hull_model_missing_file_refuses(tmp_path, capsys):
    code, _doc, err = _run_cli(
        capsys, "hull-model", str(tmp_path / "absent.igs"))
    assert code == 2 and "iges file" in err
