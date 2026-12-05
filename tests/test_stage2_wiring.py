"""Route A capability wiring (2026-11-29): FFD bulge, plate unfolding,
multi-patch IGES direct view.

The Route A plan (internal design note) closes the wiring
round's declared deferral ("FFD/展开 CLI 挂下轮") and the reviewer's
Route A recommendation - every Stage 2 capability becomes reachable
from all three surfaces:

* A1  ``hull_ffd.bulge_table`` - a real trivariate-lattice breadth
  bulge of an OFFSETS TABLE (x/z untouched, so the result is a
  first-class ledger citizen); anchors: identity exact, the window
  centre grows by the declared bump, the realized amplitude is
  declared, band refusals;
* A2  ``plate_unfold.table_panel_grid`` + ``drawing.save_plate_dxf`` -
  one shell panel from the tabulated moulded shell, developability
  gated INSIDE the unfold, 1:1 metres DXF parts drawing;
* A3  ``model_registry`` - named handles for raw multi-patch models
  beside the ledger (the workbench renders registered models ONLY -
  no arbitrary-path file reads); CLI ``hull-model --register``;
* A4  CLI ``hull-ffd`` / ``hull-unfold`` (subprocess contracts);
* A5  GUI /api/models, /api/model/<id>, /api/hull/<id>/unfold;
* A6  MCP tools (real subprocess calls) - including the A轮 fix that
  hull_lines/hull_iges/unfold artifacts land in a PERSISTENT
  directory instead of the call's deleted temp dir.
"""

import ipaddress
import json
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import ezdxf
import numpy as np
import pytest

from openhull import Workspace, load_offsets_grid_csv  # noqa: F401
from openhull.drawing import save_plate_dxf
from openhull.geometry import OffsetsTable
from openhull.gui_server import GuiServer
from openhull.hull_ffd import BULGE_AMP_BAND, bulge_table
from openhull.model_registry import (load_registry, register_model,
                                     registry_path_for)
from openhull.plate_unfold import table_panel_grid, unfold_panel
from openhull.surface import fit_offsets_surface

HERE = Path(__file__).resolve().parent.parent
CLI = [sys.executable, "-X", "utf8", "-m", "openhull.cli"]


# ---------------------------------------------------------------------------
# fixtures: a prismatic box hull (developable panels) + a doubly curved one
# ---------------------------------------------------------------------------


def _box_table() -> OffsetsTable:
    stations = np.linspace(0.0, 100.0, 21)
    waterlines = np.linspace(0.0, 10.0, 11)
    y = np.zeros((21, 11))
    y[:, 1:] = 4.0
    return OffsetsTable(lpp=100.0, beam=8.0, stations=stations,
                        waterlines=waterlines, half_breadths=y)


def _curved_table() -> OffsetsTable:
    """Doubly curved, still a VALID hull: the breadth varies with both
    x and z (mixed curvature -> non-zero normal drift along either
    axis), fullest at midship so Cp stays <= 1 (the hydrostatics chain
    refuses an unphysical Cp > 1 - the fixture learned that first
    hand)."""
    stations = np.linspace(0.0, 100.0, 21)
    waterlines = np.linspace(0.0, 10.0, 11)
    xg, zg = np.meshgrid(stations, waterlines, indexing="ij")
    y = (3.0 - 0.02 * (xg - 50.0) ** 2 / 100.0) * (0.6 + 0.4 * zg / 10.0)
    return OffsetsTable(lpp=100.0, beam=6.0, stations=stations,
                        waterlines=waterlines, half_breadths=y)


@pytest.fixture(scope="module")
def rig(tmp_path_factory):
    """Ledger with box + curved hulls and a registered box model, plus
    a live loopback workbench server over that ledger."""
    root = tmp_path_factory.mktemp("a_round")
    ws_path = root / "ws.json"
    ws = Workspace()
    ws.register_hull(_box_table(), "box")
    ws.register_hull(_curved_table(), "curved")
    # a FAIR hull for the skin-based chain (hull-lines/hull-iges): the
    # box table's knuckled shell refuses the fitted-surface tolerance
    # gate (4e-6 m) - the packaged Series 60 parent passes it
    from openhull import load_parent_offsets

    ws.register_hull(load_parent_offsets(), "s60")
    ws.save(ws_path)

    from openhull.iges import save_skin_iges

    iges_path = root / "s60_skin.igs"
    save_skin_iges(fit_offsets_surface(load_parent_offsets()),
                   str(iges_path))
    register_model(registry_path_for(ws_path), "boxmodel", {
        "file": str(iges_path.resolve()),
        "name": "boxmodel",
        "patch_count": 1,
        "symmetry": {"mode": "none", "y_offset_m": 0.0},
        "bounds_model_units": {"min": [0.0, 0.0, 0.0],
                               "max": [280.0, 22.5, 16.5]},
    })

    server = GuiServer(workspace=str(ws_path))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    time.sleep(0.3)
    bundle = SimpleNamespace(root=root, ws_path=ws_path, url=server.url(),
                             server=server)
    yield bundle
    server.shutdown()


def _cli(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(
        CLI + args, capture_output=True, text=True, encoding="utf-8",
        errors="replace", cwd=str(HERE), timeout=120)


# ---------------------------------------------------------------------------
# A1: the FFD bulge
# ---------------------------------------------------------------------------


def test_a1_zero_amplitude_is_the_exact_identity():
    """amp = 0 must return the SAME table, bit for bit - the FFD map
    with zero control moves is the identity (the partition-of-unity
    anchor the whole module rides on)."""
    table = _box_table()
    new_table, report = bulge_table(table, x_frac=0.5, amp=0.0,
                                    length_frac=1.0)
    assert np.array_equal(new_table.half_breadths, table.half_breadths)
    assert np.array_equal(new_table.stations, table.stations)
    assert report["amplitude_realized"] == 0.0


def test_a2_window_centre_grows_proportionally_and_keel_stays_pinned():
    """The declared semantics, measured (review-corrected): the
    centreline layer of the lattice is PINNED, so the growth is
    PROPORTIONAL - the centre station scales by (1 + amp) while the
    keel row (y = 0) and every stem/stern post stay exactly on the
    centreline.  The first implementation moved both v layers and
    stretched a zero-breadth keel into a phantom flat (0.43 m measured
    on the 116.6 m ship) while any pinch refused; this anchor pins the
    corrected behaviour."""
    table = _box_table()          # widest half-breadth 4.0 m
    new_table, report = bulge_table(table, x_frac=0.5, amp=0.25,
                                    length_frac=2.0)
    centre = 10                   # station 50 m of 100 m
    assert new_table.half_breadths[centre, 5] == pytest.approx(5.0)
    # the keel row NEVER leaves the centreline (was 1.0 m before the
    # review correction - the phantom flat bottom)
    assert new_table.half_breadths[centre, 0] == 0.0
    assert report["keel_pinned"] is True
    assert report["bump_peak_m"] == pytest.approx(1.0, abs=1e-9)
    assert report["amplitude_realized"] == pytest.approx(0.25, abs=2e-3)
    assert report["beam_after_m"] == pytest.approx(10.0)
    assert report["beam_before_m"] == pytest.approx(8.0)
    # stations and waterlines are untouched - the deformed grid is a
    # first-class offsets table
    assert np.array_equal(new_table.stations, table.stations)
    assert np.array_equal(new_table.waterlines, table.waterlines)


def test_a3_bulge_parameters_refuse():
    """The three parameters each refuse out-of-band with the four
    elements (x_frac outside the ship, an empty window, an amplitude
    past the declared band)."""
    table = _box_table()
    for kwargs, field in ((dict(x_frac=1.5, amp=0.1, length_frac=1.0),
                           "x_frac"),
                          (dict(x_frac=0.5, amp=0.1, length_frac=0.0),
                           "length_frac"),
                          (dict(x_frac=0.5, amp=5.0, length_frac=1.0),
                           "amp")):
        with pytest.raises(Exception) as excinfo:
            bulge_table(table, **kwargs)
        assert field in str(excinfo.value)
    lo, hi = BULGE_AMP_BAND
    assert lo < 0.0 < hi


def test_a4_bulge_chain_through_the_ledger(tmp_path):
    """CLI: register -> ffd -> ffd again; every result is a first-class
    handle and the volume grows monotonically with each swell."""
    ws = tmp_path / "ws.json"
    ws0 = Workspace()
    ws0.register_hull(_box_table(), "box")
    ws0.save(ws)
    for source, target in (("box", "box_swell1"),
                           ("box_swell1", "box_swell2")):
        proc = _cli(["hull-ffd", source,
                     "--bulge", "0.5", "0.10", "0.5",
                     "--as-hull-id", target, "--workspace", str(ws)])
        assert proc.returncode == 0, proc.stderr
        doc = json.loads(proc.stdout)
        assert doc["ok"] and target in doc["hull_ids"]
        assert doc["ffd"]["volume_rel_change"] > 0.0
    ledger = Workspace.load(ws)
    assert ledger.hull_ids() == ("box", "box_swell1", "box_swell2")
    v0 = ledger.hull("box").volume_m3
    v1 = ledger.hull("box_swell1").volume_m3
    v2 = ledger.hull("box_swell2").volume_m3
    assert v0 < v1 < v2


# ---------------------------------------------------------------------------
# A2: panel extraction, unfolding, DXF
# ---------------------------------------------------------------------------


def test_a5_panel_window_snaps_and_declares():
    pts, meta = table_panel_grid(_box_table(), (25.0, 55.0), (2.0, 8.0))
    assert pts.shape == (7, 7, 3)          # stations 25..55, wl 2..8
    assert meta["x_used_m"] == [25.0, 55.0]
    assert meta["z_used_m"] == [2.0, 8.0]
    assert "starboard" in meta["side"]


def test_a6_degenerate_panel_window_refuses():
    with pytest.raises(Exception) as excinfo:
        table_panel_grid(_box_table(), (51.0, 53.0), (2.0, 8.0))
    assert "at least 2 tabulated stations" in str(excinfo.value)


def test_a7_flat_panel_unfolds_exact_and_the_dxf_carries_the_grid(tmp_path):
    """The box shell between stations is a generalized cylinder:
    zero drift along u, exact flattening (area difference and diagonal
    residual at float noise), and the DXF nests the plate 1:1 with its
    ruling grid."""
    pts, meta = table_panel_grid(_box_table(), (25.0, 75.0), (2.0, 8.0))
    report = unfold_panel(pts, ruling="u")
    assert report.area_3d_m2 == pytest.approx(50.0 * 6.0)
    assert report.area_rel_diff < 1e-9
    assert report.max_diag_residual_m < 1e-9
    dxf = save_plate_dxf(report, tmp_path / "plate.dxf",
                         title="A-round anchor", meta=meta)
    doc = ezdxf.readfile(dxf)
    layers = {layer.dxf.name for layer in doc.layers}
    assert {"PLATE_OUTLINE", "PLATE_GRID", "PLATE_TEXT"} <= layers
    assert len(list(doc.modelspace())) > 10


def test_a8_doubly_curved_panel_refuses_with_measured_drift():
    pts, _meta = table_panel_grid(_curved_table(), (30.0, 70.0),
                                  (2.0, 8.0))
    with pytest.raises(Exception) as excinfo:
        unfold_panel(pts, ruling="u")
    assert "DOUBLY CURVED" in str(excinfo.value)


# ---------------------------------------------------------------------------
# A3/A4: registry + CLI contracts
# ---------------------------------------------------------------------------


def test_a9_registry_roundtrip_duplicate_and_missing_refusals(tmp_path):
    reg = tmp_path / "ws.json.models.json"
    entry = {"file": str(tmp_path / "real.igs"), "patch_count": 1}
    (tmp_path / "real.igs").write_text("placeholder")
    register_model(reg, "m1", entry)
    doc = load_registry(reg)
    assert doc["models"]["m1"]["patch_count"] == 1
    with pytest.raises(Exception) as dup:
        register_model(reg, "m1", entry)
    assert "already points at" in str(dup.value)
    with pytest.raises(Exception) as missing:
        register_model(reg, "m2", {"file": str(tmp_path / "nope.igs")})
    assert "existing model file" in str(missing.value)
    # a missing registry file reads as EMPTY, not broken
    assert load_registry(tmp_path / "fresh.models.json")["models"] == {}


def test_a10_cli_hull_model_register_and_duplicate_refusal(tmp_path):
    ws = tmp_path / "ws.json"
    ws0 = Workspace()
    ws0.register_hull(_box_table(), "box")
    ws0.save(ws)
    # a fair hull for the IGES (the box shell refuses the fit gate)
    from openhull import load_parent_offsets
    from openhull.iges import save_skin_iges

    iges = tmp_path / "skin.igs"
    save_skin_iges(fit_offsets_surface(load_parent_offsets()), str(iges))
    proc = _cli(["hull-model", str(iges), "--register", "box_handle",
                 "--workspace", str(ws)])
    assert proc.returncode == 0, proc.stderr
    doc = json.loads(proc.stdout)
    assert doc["registered_model_id"] == "box_handle"
    registry = load_registry(registry_path_for(ws))
    assert "box_handle" in registry["models"]
    dup = _cli(["hull-model", str(iges), "--register", "box_handle",
                "--workspace", str(ws)])
    assert dup.returncode == 2
    assert "already points at" in dup.stderr


def test_a11_cli_hull_unfold_contract(rig, tmp_path):
    """Subprocess: the success document carries the snapped window and
    numbers; the doubly-curved hull refuses with its measured drift
    (exit 2, the four elements verbatim)."""
    dxf = rig.root / "cli_plate.dxf"
    proc = _cli(["hull-unfold", "box", "--x", "25:75", "--z", "2:8",
                 "--dxf", str(dxf), "--workspace", str(rig.ws_path)])
    assert proc.returncode == 0, proc.stderr
    doc = json.loads(proc.stdout)
    assert doc["ok"] and doc["area_rel_diff"] < 1e-9
    assert doc["panel"]["x_used_m"] == [25.0, 75.0]
    assert Path(doc["dxf"]).is_file()
    curved = _cli(["hull-unfold", "curved", "--x", "30:70", "--z", "2:8",
                   "--workspace", str(rig.ws_path)])
    assert curved.returncode == 2
    assert "DOUBLY CURVED" in curved.stderr



def test_a16_proportional_pinch_on_a_risen_bottom_table():
    """The review's refusal case, now green: a zero-flat-floor ship
    (116.6 m style - baseline AND low waterline rows all zero) takes a
    mild pinch WITHOUT refusing, and nothing crosses the centreline -
    proportional scaling keeps y' = y*(1+amp*w) >= 0 for any amp > -1."""
    stations = np.linspace(0.0, 100.0, 21)
    waterlines = np.linspace(0.0, 10.0, 11)
    y = np.zeros((21, 11))
    y[:, 3:] = 3.0                 # risen bottom: no hull below z = 3
    table = OffsetsTable(lpp=100.0, beam=8.0, stations=stations,
                         waterlines=waterlines, half_breadths=y)
    slim, report = bulge_table(table, x_frac=0.35, amp=-0.05,
                               length_frac=0.25)
    assert slim.half_breadths.min() >= 0.0
    assert (slim.half_breadths[:, 0] == 0.0).all()      # keel row pinned
    # stations OUTSIDE the window are untouched (the AP/FP posts keep
    # their original breadths - zero stays zero, no phantom growth)
    assert np.array_equal(slim.half_breadths[0], y[0])
    assert np.array_equal(slim.half_breadths[-1], y[-1])
    # a windowed section shrank by almost exactly amp*window of itself
    assert report["amplitude_realized"] == pytest.approx(-0.05, abs=2e-3)


def test_a17_live_sync_fingerprint_covers_the_model_registry(rig):
    """Registering a model while the workbench is open must trip the
    SSE watcher exactly like a hull registration - the fingerprint
    covers the registry file beside the ledger (review round)."""
    from openhull.gui_server import _ledger_fingerprint

    before = _ledger_fingerprint(str(rig.ws_path))
    time.sleep(0.01)               # mtime resolution on some systems
    register_model(registry_path_for(rig.ws_path), "second_model", {
        "file": str(rig.root / "s60_skin.igs"),
        "name": "second_model", "patch_count": 1,
        "symmetry": {"mode": "none", "y_offset_m": 0.0},
    })
    after = _ledger_fingerprint(str(rig.ws_path))
    assert after != before


# ---------------------------------------------------------------------------
# A5: workbench endpoints
# ---------------------------------------------------------------------------


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """The tests speak directly to the workbench; a redirect is a bug."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None                    # refuse every redirect


_OPENER = urllib.request.build_opener(_NoRedirect)


def _get(url: str, expect_error: bool = False):
    """GET a loopback workbench URL (SSRF hygiene, the four guards the
    test_gui_server helper carries: scheme and host literal pinned,
    the resolved address verified loopback, redirects refused)."""
    parsed = urllib.parse.urlparse(url)
    assert parsed.scheme == "http", "tests speak plain loopback HTTP"
    assert parsed.hostname == "127.0.0.1", "literal loopback host only"
    for info in socket.getaddrinfo(parsed.hostname, parsed.port):
        assert ipaddress.ip_address(info[4][0]).is_loopback, \
            "resolved address must stay on the loopback interface"
    request = urllib.request.Request(url)
    try:
        with _OPENER.open(request, timeout=30) as res:
            return json.loads(res.read())
    except urllib.error.HTTPError as error:
        if expect_error:
            return json.loads(error.read())
        raise


def test_a12_gui_models_list_and_mesh(rig):
    doc = _get(rig.url + "api/models")
    ids = [m["model_id"] for m in doc["models"]]
    assert "boxmodel" in ids
    listed = doc["models"][ids.index("boxmodel")]
    assert listed["patch_count"] == 1
    mesh_doc = _get(rig.url + "api/model/boxmodel")
    mesh = mesh_doc["mesh"]
    assert len(mesh["tri_patch"]) == len(mesh["triangles"])
    assert set(mesh["tri_patch"]) == {0}
    assert len(mesh["patch_spans"]) == len(mesh["grid_shapes"]) == 1
    assert "millimetres" in mesh_doc["note"]       # units declared
    refusal = _get(rig.url + "api/model/nope", expect_error=True)
    assert refusal["ok"] is False
    assert refusal["error"]["field"] == "model_id"


def test_a13_gui_unfold_endpoint_success_and_refusal(rig):
    doc = _get(rig.url + "api/hull/box/unfold?x=25:75&z=2:8")
    assert doc["ok"] and doc["area_rel_diff"] < 1e-9
    assert len(doc["flat"]) == 11 and len(doc["flat"][0]) == 7
    bad = _get(rig.url + "api/hull/curved/unfold?x=30:70&z=2:8",
               expect_error=True)
    assert bad["ok"] is False
    assert "DOUBLY CURVED" in bad["error"]["why"]
    empty = _get(rig.url + "api/hull/box/unfold?x=1:2&z=0:1",
                 expect_error=True)
    assert empty["ok"] is False


# ---------------------------------------------------------------------------
# A6: MCP tools (real subprocess calls)
# ---------------------------------------------------------------------------


def test_a14_mcp_ffd_and_unfold_deliver(rig, tmp_path, monkeypatch):
    """Both new tools run the real CLI: hull_ffd registers a new
    handle in the SHARED ledger; hull_unfold's plate DXF lands in a
    persistent directory and is listed as a live artifact (the A轮
    fix - the pre-round temp-dir default deleted its own deliveries)."""
    from openhull import mcp_server

    out = tmp_path / "mcp_out"
    monkeypatch.chdir(tmp_path)        # _default_out uses <cwd>/openhull_out
    payload = json.loads(mcp_server.tool_hull_ffd(
        "box", x_frac=0.5, amp=0.05, length_frac=0.4,
        as_hull_id="box_mcp", workspace=str(rig.ws_path)))
    assert payload["ok"], payload.get("stderr_tail")
    assert payload["result"]["deformed"]["hull_id"] == "box_mcp"
    assert payload["result"]["ffd"]["volume_rel_change"] != 0.0
    ledger = Workspace.load(rig.ws_path)
    assert "box_mcp" in ledger.hull_ids()

    payload = json.loads(mcp_server.tool_hull_unfold(
        "box", x_range="25:75", z_range="2:8",
        workspace=str(rig.ws_path), output_dir=str(out)))
    assert payload["ok"], payload.get("stderr_tail")
    assert payload["result"]["area_rel_diff"] < 1e-9
    plate = Path(payload["artifacts"]["plate.dxf"])
    assert plate.is_file() and plate.stat().st_size > 0
    # the refusal path surfaces verbatim with ok=false
    payload = json.loads(mcp_server.tool_hull_unfold(
        "curved", x_range="30:70", z_range="2:8",
        workspace=str(rig.ws_path), output_dir=str(out)))
    assert not payload["ok"]
    assert "DOUBLY CURVED" in payload["stderr_tail"]


def test_a15_mcp_lines_artifact_survives_the_call(rig, tmp_path,
                                                  monkeypatch):
    """The same A轮 delivery fix for the EXISTING lines tool: the
    curve file is a live artifact after the call returns (previously
    written into the deleted per-call temp dir)."""
    from openhull import mcp_server

    out = tmp_path / "lines_out"
    monkeypatch.chdir(tmp_path)
    payload = json.loads(mcp_server.tool_hull_lines(
        "s60", planes="station@140,waterline@8",
        workspace=str(rig.ws_path), output_dir=str(out)))
    assert payload["ok"], payload.get("stderr_tail")
    curves = Path(payload["artifacts"]["curves.json"])
    assert curves.is_file()
    doc = json.loads(curves.read_text(encoding="utf-8"))
    assert doc["schema"] == "openhull-curves-v1"
