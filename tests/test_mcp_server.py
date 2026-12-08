"""Tests for the MCP server surface (v1.7.0).

The wrapper's contract is "the CLI, verbatim, in a child process": so
the tests pin the exact spawn command cross-process, exercise the tools
end-to-end on the JBC task book, and check the refusal/hint payloads.
The FastMCP wiring tests skip cleanly when the optional
``openhull[mcp]`` extra is not installed (per-call importorskip, never
at module level, mirroring the seakeeping marker discipline).
"""

import json
import math
import os
import subprocess
import sys
from importlib.metadata import version as package_version
from pathlib import Path

import pytest

import openhull.mcp_server as mcp_server
from openhull.tonnage import gross_tonnage, net_tonnage
from openhull.mcp_server import (
    build_server,
    taskbook_template_text,
    tool_check,
    tool_floodable_length,
    tool_hull_cage,
    tool_hull_curvature,
    tool_hull_damage,
    tool_hull_kn,
    tool_hull_loading,
    tool_hull_strength,
    tool_inclining,
    tool_tonnage,
    tool_optimize,
    tool_rao,
    tool_run,
    tool_version,
)

TASKBOOK = "examples/taskbook_bulk_carrier.yaml"
SCAN_TASKBOOK = "examples/taskbook_bulk_carrier_scan16kn.yaml"

MCP_TOOLS = {
    "openhull_version", "openhull_check", "openhull_run",
    "openhull_calcbook",
    "openhull_optimize", "openhull_rao",
    # Stage 1 handle-based hull tools (blueprint 2026-11-27)
    "openhull_hull_register", "openhull_hull_lines",
    "openhull_hull_attitude", "openhull_hull_iges",
    # Stage 2 wiring round
    "openhull_hull_template", "openhull_hull_model",
    # Stage 2 A-round capability wiring (FFD bulge / plate unfold)
    "openhull_hull_ffd", "openhull_hull_unfold",
    # Stage 3 engineering deeper water (KN / loading / damage / strength)
    "openhull_hull_kn", "openhull_hull_loading",
    "openhull_hull_damage", "openhull_hull_strength",
    # Stage 2/3 closure tools (CFD STL + Mercier-Savitsky + Nomoto K/T + Catmull-Clark subdiv)
    "openhull_hull_stl", "openhull_mercier_savitsky", "openhull_manoeuvring",
    "openhull_hull_subdiv",
    # energy efficiency (EEDI/EEXI/CII, 2026-12-05)
    "openhull_energy_efficiency",
    # design loop (2026-12-08): offsets -> editable cage, comb, .fbm probe
    "openhull_hull_cage", "openhull_hull_curvature", "openhull_fbm_probe",
    # statutory inputs (2026-12-09)
    "openhull_tonnage", "openhull_inclining", "openhull_floodable_length",
}


def _jbc_yaml() -> str:
    with open(TASKBOOK, encoding="utf-8") as fh:
        return fh.read()


# --------------------------------------------------------------- cross-
# process contract: the wrapper spawns exactly this, so pin exactly this


def test_cli_reachable_via_the_wrapper_spawn_command():
    proc = subprocess.run(
        [sys.executable, "-X", "utf8", "-m", "openhull.cli", "--version"],
        capture_output=True, text=True, encoding="utf-8", timeout=60,
    )
    assert proc.returncode == 0
    assert proc.stdout.strip().startswith("openhull ")


def test_module_import_does_not_pull_the_mcp_sdk():
    # the lazy-import guarantee: importing the module must work (and
    # must not drag the SDK in) even without openhull[mcp] installed
    code = (
        "import sys, openhull.mcp_server; "
        "assert not any(k == 'mcp' or k.startswith('mcp.') "
        "for k in sys.modules); print('clean')")
    proc = subprocess.run(
        [sys.executable, "-X", "utf8", "-c", code],
        capture_output=True, text=True, encoding="utf-8", timeout=120,
    )
    assert proc.returncode == 0, proc.stderr
    assert "clean" in proc.stdout


# ---------------------------------------------------------------- tools


def test_tool_version_reports_versions_and_extras():
    doc = json.loads(tool_version())
    assert doc["ok"] is True
    assert doc["openhull"] == package_version("openhull")
    assert doc["extras"]["seakeeping"] in (True, False)
    assert doc["cli"].startswith("openhull ")


def test_tool_check_jbc_preflight_produces_gates():
    doc = json.loads(tool_check(_jbc_yaml()))
    # exit 1 (a band-edge predicted refusal) is a meaningful preflight
    # outcome, so ok stays true as long as the gate list parsed
    assert doc["ok"] is True
    assert doc["result"]["taskbook_id"] == "TB-001"
    gates = {g["gate"]: g["pass"] for g in doc["result"]["gates"]}
    assert "Ayre speed band V/sqrt(L)" in gates
    assert doc["refusal_predicted"] is True


def test_tool_check_refuses_a_grossly_out_of_band_speed():
    # 40 kn on a full-form hull: the CLI's input validation refuses
    # outright (exit 2) instead of extrapolating the merchant-ship
    # statistics — the payload must carry that reason, not a traceback
    yaml_text = _jbc_yaml().replace("service_speed_kn: 14.5",
                                    "service_speed_kn: 40.0")
    doc = json.loads(tool_check(yaml_text))
    assert doc["ok"] is False
    assert doc["exit_code"] == 2
    assert doc["result"] is None
    assert "refusing" in doc["stderr_tail"]


@pytest.fixture(scope="module")
def run_doc(tmp_path_factory):
    outdir = tmp_path_factory.mktemp("mcp_run")
    return outdir, json.loads(tool_run(_jbc_yaml(), output_dir=str(outdir)))


def test_tool_run_full_chain_ok_with_live_artifacts(run_doc):
    outdir, doc = run_doc
    assert doc["ok"] is True, doc["stderr_tail"]
    assert doc["result"]["taskbook_id"] == "TB-001"
    assert doc["result"]["displacement_t"] > 0
    expected = {"taskbook", "result.json", "design_report.md",
                "ga_schematic.dxf", "ga_schematic.png",
                "hydrostatic_curves.png",
                "lines_plan_engineering.pdf", "lines_plan_engineering.dxf"}
    assert expected <= set(doc["artifacts"])
    for name in expected:
        path = doc["artifacts"][name]
        assert os.path.isfile(path), name
        assert str(Path(path)).startswith(str(outdir)), name


def test_tool_run_without_optional_outputs(tmp_path):
    doc = json.loads(tool_run(_jbc_yaml(), output_dir=str(tmp_path),
                              report=False, arrangement_dxf=False,
                              arrangement_chart=False,
                              hydro_curve_chart=False))
    assert doc["ok"] is True, doc["stderr_tail"]
    assert set(doc["artifacts"]) == {"taskbook", "result.json"}


def test_tool_optimize_small_grid(tmp_path):
    with open(SCAN_TASKBOOK, encoding="utf-8") as fh:
        yaml_text = fh.read()
    doc = json.loads(tool_optimize(
        yaml_text,
        grid_lob="5.2:5.6:2", grid_bt="2.5:2.9:2", grid_cb="0.81:0.83:2",
        output_dir=str(tmp_path)))
    assert doc["ok"] is True, doc["stderr_tail"]
    assert "taskbook" in doc["artifacts"]
    assert any(n.endswith((".csv", ".json", ".png"))
               for n in doc["artifacts"])


def test_tool_rao_reports_install_hint_when_seakeeping_missing(monkeypatch):
    fake = {"ok": False, "exit_code": 2, "stdout": "",
            "stderr": "capytaine is required", "command": ["rao"],
            "error": None}
    monkeypatch.setattr(mcp_server, "_run_cli", lambda *a, **k: fake)
    doc = json.loads(tool_rao(_jbc_yaml(), periods="6,8"))
    assert doc["ok"] is False
    assert "openhull[seakeeping]" in doc["note"]


def test_payload_flags_a_broken_json_contract(monkeypatch):
    fake = {"ok": True, "exit_code": 0, "stdout": "Traceback-ish prose",
            "stderr": "", "command": ["run"], "error": None}
    monkeypatch.setattr(mcp_server, "_run_cli", lambda *a, **k: fake)
    doc = json.loads(tool_check(_jbc_yaml()))
    assert doc["ok"] is False
    assert "contract violation" in doc["error"]


# ---------------------------------------------------------------- template


def test_taskbook_template_is_the_jbc_example_verbatim():
    # anti-drift pin: the packaged resource must be byte-identical to
    # the canonical example; edit the example, re-copy, or the pin
    # fails loudly
    assert taskbook_template_text() == _jbc_yaml()
    assert "schema_version: 1" in taskbook_template_text()


# ---------------------------------------------------------------- FastMCP
# wiring (needs the optional extra; skip cleanly without it)


def _server_inspection():
    pytest.importorskip("mcp")
    import anyio

    server = build_server()
    tools = anyio.run(server.list_tools)
    resources = anyio.run(server.list_resources)
    return tools, {str(r.uri) for r in resources}


def test_build_server_lists_openhull_prefixed_tools():
    try:
        tools, resources = _server_inspection()
    except ImportError:
        pytest.skip("openhull[mcp] extra not installed")
    assert MCP_TOOLS <= {t.name for t in tools}
    assert "openhull://taskbook-template" in resources
    for tool in tools:
        assert tool.description, tool.name


def test_fastmcp_tool_call_roundtrip():
    pytest.importorskip("mcp")
    import anyio

    async def call():
        server = build_server()
        return await server.call_tool("openhull_version", {})

    result = anyio.run(call)
    blocks = result[0] if isinstance(result, tuple) else result
    blocks = blocks if isinstance(blocks, list) else blocks.content
    doc = json.loads(blocks[0].text)
    assert doc["ok"] is True
    assert doc["extras"]["mcp"] is True


def test_stdio_session_end_to_end(tmp_path):
    # the harness-shaped gate: a real MCP stdio client drives the real
    # server process.  This is the test that pins the stdin=DEVNULL
    # fix — without it the tool's grandchild CLI spawn inherits the
    # transport pipe and deadlocks on Windows.
    pytest.importorskip("mcp")
    import anyio
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def call():
        params = StdioServerParameters(
            command=sys.executable,
            args=["-X", "utf8", "-m", "openhull.mcp_server"])
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = await session.list_tools()
                res = await session.call_tool("openhull_version", {})
                return (sorted(t.name for t in tools.tools),
                        res.content[0].text)

    names, text = anyio.run(call)
    assert MCP_TOOLS <= set(names)
    doc = json.loads(text)
    assert doc["ok"] is True
    assert doc["cli"].startswith("openhull ")


# ------------------------------------------------- Stage 3.7 tools
# The four Stage 3 tools take a CONDITION as YAML TEXT (an agent has
# no filesystem of its own), so the wrapper writes it to the call's
# temp dir and the CLI reads the path.  Each test drives the real CLI
# child process on a barge fixture registered in a temp ledger.

_BARGE_CONDITION = (
    "condition:\n"
    "  name: trial\n"
    "  lightship:\n"
    "    weight_t: 1640\n"
    "    lcg_m: 50\n"
    "    vcg_m: 2.5\n"
)


def _barge_ledger(tmp_path):
    """Register a 100 x 8 x 10 barge in a temp ledger; return (path, W)."""
    import numpy as np

    from openhull import OffsetsTable, Workspace

    stations = np.linspace(0.0, 100.0, 21)
    waterlines = np.linspace(0.0, 10.0, 11)
    y = np.full((21, 11), 4.0)
    table = OffsetsTable(lpp=100.0, beam=8.0, stations=stations,
                         waterlines=waterlines, half_breadths=y)
    ws = tmp_path / "ws.json"
    ledger = Workspace()
    ledger.register_hull(table, "barge")
    ledger.save(ws)
    return str(ws), 1.025 * 9.8 * 100.0 * 8.0 * 2.0


def test_tool_hull_kn_returns_the_cross_curve_grid(tmp_path):
    ws, _w = _barge_ledger(tmp_path)
    doc = json.loads(tool_hull_kn("barge", "1600,3200", 10.0,
                                 angles="2,4,6", workspace=ws))
    assert doc["ok"] is True, doc.get("stderr_tail")
    res = doc["result"]
    # the KN grid is displacement x angle, KG-independent shape arms
    assert len(res["displacements_t"]) == 2
    assert res["angles_deg"] == [2.0, 4.0, 6.0]
    kn = res["kn_m"]
    assert len(kn) == 2 and len(kn[0]) == 3
    # every arm is positive and grows with heel on a barge
    for row in kn:
        assert all(v > 0.0 for v in row)
        assert row == sorted(row)


def test_tool_hull_cage_registers_and_reports(tmp_path):
    ws, _w = _barge_ledger(tmp_path)
    doc = json.loads(tool_hull_cage(
        "barge", ctrl_u=17, ctrl_v=11, levels=3, report=True,
        workspace=ws, output_dir=str(tmp_path / "cage")))
    assert doc["ok"] is True, doc.get("stderr_tail")
    res = doc["result"]
    assert res["registered"] is True
    assert res["symmetry"] == "port_starboard"
    assert res["control_vertices"] > 60
    assert res["hydrostatics"]["draft_m"] == pytest.approx(10.0)
    # 17x11 is the count calibrated to hold the section-4 gates
    assert abs(res["hydrostatics"]["delta"]["displacement_rel"]) < 0.01
    assert "barge_cage.json" in doc["artifacts"]


def test_tool_hull_curvature_reads_the_table_then_the_cage(tmp_path):
    ws, _w = _barge_ledger(tmp_path)
    out = str(tmp_path / "comb")
    before = json.loads(tool_hull_curvature(
        "barge", 50.0, workspace=ws, output_dir=out))
    assert before["ok"] is True, before.get("stderr_tail")
    assert before["result"]["source"] == "table"
    assert "barge_curvature.json" in before["artifacts"]
    assert "barge_curvature.svg" in before["artifacts"]

    cage = json.loads(tool_hull_cage(
        "barge", report=False, workspace=ws,
        output_dir=str(tmp_path / "cage2")))
    assert cage["ok"] is True, cage.get("stderr_tail")

    after = json.loads(tool_hull_curvature(
        "barge", 50.0, workspace=ws, output_dir=out))
    assert after["ok"] is True, after.get("stderr_tail")
    assert after["result"]["source"] == "cage"
    assert after["result"]["n_points"] >= 5


def test_tool_tonnage_and_inclining_statutory_inputs(tmp_path):
    doc = json.loads(tool_tonnage(10000.0))
    assert doc["ok"] is True, doc.get("stderr_tail")
    assert doc["result"]["gt"] == pytest.approx(2800.0, abs=1e-9)
    assert doc["result"]["nt"] is None

    doc = json.loads(tool_tonnage(
        10000.0, cargo_volume_m3=5000.0, draft_m=10.0, depth_m=15.0))
    assert doc["ok"] is True, doc.get("stderr_tail")
    expect = net_tonnage(
        gross_tonnage_value=gross_tonnage(10000.0)["gt"],
        cargo_volume_m3=5000.0, draft_m=10.0, depth_m=15.0)
    assert doc["result"]["nt"] == pytest.approx(expect["nt"], abs=1e-9)

    heel = math.degrees(math.atan(0.1))
    doc = json.loads(tool_inclining(
        10000.0, f"100,10,{heel:.9f};100,-10,-{heel:.9f}", km_m=8.0))
    assert doc["ok"] is True, doc.get("stderr_tail")
    assert doc["result"]["gm_m"] == pytest.approx(1.0, abs=1e-6)
    assert doc["result"]["zg_m"] == pytest.approx(7.0, abs=1e-6)


def test_tool_floodable_length_on_the_barge(tmp_path):
    ws, _w = _barge_ledger(tmp_path)
    doc = json.loads(tool_floodable_length(
        "barge", 6.0, 12.0, workspace=ws))
    assert doc["ok"] is True, doc.get("stderr_tail")
    res = doc["result"]
    assert res["n_records"] == 1
    margin = 12.0 - 0.076
    expected = (100.0 * 8.0 * (margin - 6.0)) / (8.0 * margin)
    assert res["floodable_length_m"] == pytest.approx(expected, rel=1e-9)


def test_tool_hull_loading_streams_the_assembly_and_stability(tmp_path):
    ws, _w = _barge_ledger(tmp_path)
    doc = json.loads(tool_hull_loading("barge", _BARGE_CONDITION,
                                       workspace=ws))
    assert doc["ok"] is True, doc.get("stderr_tail")
    res = doc["result"]
    assert res["assembly"]["displacement_t"] == pytest.approx(
        1640.0, rel=1e-6)
    assert res["attitude"]["draft_mid_m"] > 0.0
    assert "gm" in res["stability"]
    assert res["readback_rel_diff"] < 1e-3


def test_tool_hull_damage_reports_equilibrium_and_verdicts(tmp_path):
    ws, _w = _barge_ledger(tmp_path)
    doc = json.loads(tool_hull_damage(
        "barge", _BARGE_CONDITION, "Cargo Hold 1=0.6", workspace=ws))
    assert doc["ok"] is True, doc.get("stderr_tail")
    res = doc["result"]
    assert res["damaged"]["converged"] is True
    assert res["damaged"]["draft_mid_m"] > 0.0
    # the deterministic criterion set rides in the payload
    for key in ("heel", "gm", "residual_gz", "residual_range",
                "residual_area"):
        assert key in res["checks"]
    assert all(v.get("verdict") in ("PASS", "FAIL")
               for v in res["checks"].values())


def test_tool_hull_damage_receives_the_condition_as_text(tmp_path):
    """The condition arrives as TEXT, not a path: an empty text must be
    the CLI's own refusal, never a silent default condition."""
    ws, _w = _barge_ledger(tmp_path)
    doc = json.loads(tool_hull_damage("barge", "", "Cargo Hold 1",
                                      workspace=ws))
    # the CLI exits non-zero on a malformed/empty condition file
    assert doc["ok"] is False
    assert doc["exit_code"] not in (None, 0)


def test_tool_hull_strength_returns_the_girder_and_verdicts(tmp_path):
    ws, w_kn = _barge_ledger(tmp_path)
    doc = json.loads(tool_hull_strength(
        "barge", w_kn, 0.85, 3.0, 3.0, draft_m=2.0, workspace=ws))
    assert doc["ok"] is True, doc.get("stderr_tail")
    res = doc["result"]
    assert res["still_water"]["weight_residual_rel"] < 1e-6
    assert res["rule_wave"]["route"] == "rule_iacs_ccs"
    assert len(res["still_water"]["stations_x_m"]) == 21
    assert len(res["still_water"]["shear_kn"]) == 21
    assert len(res["strength"]["checks"]) == 4
    items = {c["item"] for c in res["strength"]["checks"]}
    assert items == {
        "deck_hogging_stress", "deck_sagging_stress",
        "keel_hogging_stress", "keel_sagging_stress"}, items
    assert res["strength"]["overall"] in ("PASS", "FAIL")


def test_stage37_tool_descriptions_ride_the_server_surface():
    """The four new tools are registered with non-empty descriptions
    (the harness reads them), and the instructions text names them."""
    try:
        tools, _res = _server_inspection()
    except ImportError:
        pytest.skip("openhull[mcp] extra not installed")
    by_name = {t.name: t for t in tools}
    for name in (
        "openhull_hull_kn", "openhull_hull_loading",
        "openhull_hull_damage", "openhull_hull_strength",
        "openhull_hull_stl", "openhull_mercier_savitsky",
        "openhull_manoeuvring", "openhull_hull_subdiv",
        "openhull_energy_efficiency",
    ):
        assert name in by_name, name
        assert by_name[name].description
