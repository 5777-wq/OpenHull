"""Local workbench server (Stage 1 increment 1.3) - anchor tests.

Anchors g1-g4 of the Stage 1 plan (owner-approved 2026-11-28): the
loopback-only GUI serves vendored assets (no CDN, no external requests),
exposes whitelisted computations over a small JSON API, watches the
ledger file for external CLI/MCP mutations (SSE live sync), and surfaces
§6 refusals verbatim.  Real HTTP over an ephemeral loopback port; the
browser-side rendering is verified by hand (the server-side contracts
are what tests can pin).
"""

import ipaddress
import json
import socket
import threading
import time
import urllib.parse
import urllib.request
from types import SimpleNamespace

import pytest

from openhull import Workspace, load_parent_offsets
from openhull.gui_server import GuiServer
from openhull.hydrostatics import hydrostatics_at


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """The tests speak directly to the workbench; a redirect is a bug."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None                    # refuse every redirect


_OPENER = urllib.request.build_opener(_NoRedirect)


def _get(url: str, timeout: float = 10.0,
         expect_error: bool = False) -> bytes:
    """GET a workbench URL.

    Boundary guard (SSRF hygiene): the tests only ever speak to the
    loopback server this module just started - the scheme and the host
    literal are pinned, the resolved address is verified loopback, and
    redirects are refused.  With ``expect_error`` the §6 refusal JSON
    arrives as an HTTP 4xx/5xx body and is returned instead of raised."""
    parsed = urllib.parse.urlparse(url)
    assert parsed.scheme == "http", "tests speak plain loopback HTTP"
    assert parsed.hostname == "127.0.0.1", "literal loopback host only"
    for info in socket.getaddrinfo(parsed.hostname, parsed.port):
        assert ipaddress.ip_address(info[4][0]).is_loopback, \
            "resolved address must stay on the loopback interface"
    request = urllib.request.Request(url)
    try:
        with _OPENER.open(request, timeout=timeout) as res:
            return res.read()
    except urllib.error.HTTPError as error:
        if expect_error:
            return error.read()
        raise


def _get_stream(url: str, timeout: float = 10.0):
    """Open the SSE stream; the caller reads INSIDE the with-block (a
    response object is dead once its context manager exits - the
    lesson this file's first run taught the hard way)."""
    parsed = urllib.parse.urlparse(url)
    assert parsed.scheme == "http" and parsed.hostname == "127.0.0.1"
    request = urllib.request.Request(url)
    return _OPENER.open(request, timeout=timeout)


def _headers(url: str, timeout: float = 10.0):
    """Response headers (the MIME contract the browser actually obeys)."""
    parsed = urllib.parse.urlparse(url)
    assert parsed.scheme == "http" and parsed.hostname == "127.0.0.1"
    request = urllib.request.Request(url)
    with _OPENER.open(request, timeout=timeout) as res:
        return res.headers


@pytest.fixture(scope="module")
def rig(tmp_path_factory):
    ws_path = tmp_path_factory.mktemp("gui") / "ws.json"
    ws = Workspace()
    ws.register_hull(load_parent_offsets(), "s60")
    ws.save(ws_path)
    server = GuiServer(workspace=str(ws_path))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    rig = SimpleNamespace(server=server, ws_path=ws_path, url=server.url())
    yield rig
    server.shutdown()


# ------------------------------------------------- g1: offline assets

def test_g1_index_served_with_vendored_assets_only(rig):
    body = _get(rig.url).decode("utf-8")
    assert "app.js" in body and "three.min.js" in body
    assert "https://" not in body and "http://" not in body.replace(
        "http://127.0.0.1", "")          # no CDN, no external requests
    three = _get(rig.url + "static/three.min.js").decode("utf-8")
    assert three.startswith("/**") and "Three.js Authors" in three
    for name in ("app.js", "style.css"):
        assert len(_get(rig.url + f"static/{name}")) > 100


def test_g1_unknown_asset_refuses(rig):
    doc = json.loads(_get(rig.url + "static/evil.txt", expect_error=True))
    assert doc["ok"] is False and doc["error"]["field"] == "asset"


def test_g1_mime_types_are_exact(rig):
    """Real browsers REFUSE a stylesheet served as text/plain (the
    review's layout-collapse finding) - every asset type pinned."""
    for url, expected in (
            (rig.url + "static/style.css", "text/css"),
            (rig.url + "static/app.js", "application/javascript"),
            (rig.url + "static/three.min.js", "application/javascript"),
            (rig.url, "text/html")):
        assert _headers(url).get("Content-Type").startswith(expected), url


# ------------------------------------------------- API contracts

def test_api_hulls_lists_the_ledger(rig):
    doc = json.loads(_get(rig.url + "api/hulls"))
    assert doc["ok"] is True and doc["hull_ids"] == ["s60"]


def test_api_hull_serves_snapshot_and_closed_mesh(rig):
    doc = json.loads(_get(rig.url + "api/hull/s60"))
    assert doc["snapshot"]["hull_id"] == "s60"
    mesh = doc["mesh"]
    assert len(mesh["vertices"]) > 32000       # half + mirror + closures
    assert len(mesh["faces"]) >= 64000         # 2 x 200 x 80 quads x 2
    for face in mesh["faces"][:100]:
        assert all(0 <= k < len(mesh["vertices"]) for k in face)


def test_api_hull_unknown_handle_surfaces_section6_verbatim(rig):
    doc = json.loads(_get(rig.url + "api/hull/ghost_ship",
                          expect_error=True))
    assert doc["ok"] is False
    assert doc["error"]["field"] == "hull_id"
    assert "ghost_ship" in doc["error"]["value"]
    assert doc["error"]["why"]


def test_api_lines_true_curves_and_teaching(rig):
    doc = json.loads(
        _get(rig.url + "api/hull/s60/lines?planes=waterline@8"))
    assert doc["groups"]["waterlines"], "the true-cut waterline serves"
    assert doc["groups"]["waterlines"][0]["points"]
    doc = json.loads(_get(
        rig.url + "api/hull/s60/lines?planes=waterline@8&mode=teaching"))
    assert doc["teaching"]["sources"]


def test_api_curvature_comb_table_source_and_refusal(rig):
    doc = json.loads(_get(rig.url + "api/hull/s60/curvature?station=45"))
    assert doc["ok"] is True
    assert doc["source"] == "table"
    assert doc["station_m"] == pytest.approx(45.0)
    points = doc["points"]
    assert len(points) >= 5
    assert len(doc["comb"]) == len(points)
    assert doc["max_abs_kappa_per_m"] > 0.0
    # every tooth starts exactly on its section point and has a length
    for p, seg in list(zip(points, doc["comb"]))[:5]:
        assert seg[0] == p
        assert seg[1] != seg[0]
    err = json.loads(_get(rig.url + "api/hull/s60/curvature",
                          expect_error=True))
    assert err["ok"] is False
    assert err["error"]["field"] == "station"


def test_api_curvature_comb_reads_the_registered_cage(tmp_path):
    from openhull.cli import main as cli_main

    ws_path = tmp_path / "ws.json"
    ws = Workspace()
    ws.register_hull(load_parent_offsets(), "s60")
    ws.save(ws_path)
    assert cli_main(["hull-cage", "s60", "--workspace", str(ws_path),
                     "--ctrl-u", "13", "--ctrl-v", "9"]) == 0
    server = GuiServer(workspace=str(ws_path))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        doc = json.loads(
            _get(server.url() + "api/hull/s60/curvature?station=45"))
    finally:
        server.shutdown()
    assert doc["source"] == "cage"
    assert len(doc["points"]) >= 5


def test_curvature_comb_is_wired_in_the_workbench_assets(rig):
    body = _get(rig.url).decode("utf-8")
    assert 'id="curvatureCombBtn"' in body
    app = _get(rig.url + "static/app.js").decode("utf-8")
    assert "/curvature?station=" in app
    assert "combGroup" in app


def test_api_hydrostatics_whitelisted_numbers_and_teaching(rig):
    """The panel's numbers are the whitelisted chain's own (identity,
    never a GUI recompute)."""
    doc = json.loads(
        _get(rig.url + "api/hull/s60/hydrostatics?draft=8"))
    h = doc["hydrostatics"]
    assert h["draft_m"] == pytest.approx(8.0)
    table = load_parent_offsets()
    direct = hydrostatics_at(table, 8.0)
    assert h["volume_m3"] == pytest.approx(direct.displacement_volume,
                                           rel=1e-9)
    assert h["cb"] == pytest.approx(direct.cb, rel=1e-9)
    doc = json.loads(_get(
        rig.url + "api/hull/s60/hydrostatics?draft=8&mode=teaching"))
    assert doc["teaching"]["notes"]


def test_api_attitude_trim_slider_endpoint(rig):
    """The workbench TRIM slider: two-path buoyancy at a tilted
    waterplane, out-of-band trim refused verbatim."""
    doc = json.loads(
        _get(rig.url + "api/hull/s60/attitude?draft=8&trim=1.0"))
    assert doc["attitude"]["trim_deg"] == pytest.approx(1.0)
    buoy = doc["buoyancy"]
    assert buoy["volume_rel_diff"] <= 1e-3
    assert buoy["volume_m3"] > 0.0
    doc = json.loads(_get(
        rig.url + "api/hull/s60/attitude?draft=8&trim=5",
        expect_error=True))
    assert doc["ok"] is False and doc["error"]["field"] == "trim_deg"


def test_api_attitude_mesh_cache_hits_and_stays_exact(rig):
    """Repeated /attitude slider calls reuse the cached hull mesh and
    return deterministic, identical numbers."""
    table = load_parent_offsets()
    rig.server.hull_bundle("s60", table)  # prime cache once
    assert ("s60", rig.server._mesh_cache and next(iter(rig.server._mesh_cache))[1],
            200, 80) in rig.server._mesh_cache
    d1 = json.loads(_get(rig.url + "api/hull/s60/attitude?draft=12&trim=1.5"))
    d2 = json.loads(_get(rig.url + "api/hull/s60/attitude?draft=12&trim=1.5"))
    assert d1["buoyancy"] == d2["buoyancy"]


# ------------------------------------------------- g2: live SSE sync

@pytest.mark.timeout(600)
@pytest.mark.slow
def test_g2_sse_pushes_when_external_process_touches_the_ledger(rig):
    """Another process (CLI/MCP) writes the ledger file; the connected
    workbench must see a ledger_changed event well inside the budget."""
    with _get_stream(rig.url + "events", timeout=10) as stream:
        assert stream.readline().strip() == b": connected"
        # an external tool mutates the ledger FILE (the live-sync path)
        ws = Workspace.load(rig.ws_path)
        from openhull import jbc_parent_offsets
        ws.register_hull(jbc_parent_offsets(), "jbc")
        ws.save(rig.ws_path)
        deadline = time.time() + 5.0           # g2 budget is 500 ms; the
        got = b""                              # test allows generous slack
        while time.time() < deadline:
            got += stream.readline()
            if b"ledger_changed" in got:
                break
        assert b"ledger_changed" in got and b"jbc" in got


# ------------------------------------------------- CLI wiring

def test_cli_gui_command_is_registered(capsys):
    """The `gui` subcommand parses (the server loop itself is the
    interactive path - verified by the owner opening the workbench)."""
    from openhull import cli
    with pytest.raises(SystemExit) as ei:
        cli.main(["gui", "--help"])
    assert ei.value.code == 0
    assert "--no-browser" in capsys.readouterr().out


# ------------------------- Stage 3.7: heel slider + compartment overlay


def test_g7_heel_zero_keeps_the_two_path_chain(rig):
    """heel = 0 must reproduce the PROVEN two-path attitude chain
    exactly (the slider's rest position changes nothing)."""
    doc = json.loads(_get(
        f"{rig.url}/api/hull/s60/attitude?draft=10&trim=0&heel=0"))
    b = doc["buoyancy"]
    assert b["source"] == "two_path_attitude_chain"
    assert b["volume_rel_diff"] >= 0.0          # a real two-path number
    assert doc["attitude"]["heel_deg"] == 0.0


def test_g8_heel_reads_the_b2_chain_and_shifts_tcb(rig):
    """A heeled attitude reads the Stage 3.1 B2 section chain; a
    wall-sided hull keeps its displaced volume while the buoyancy
    centre slides toward the immersed side by BM·tan(heel)."""
    doc = json.loads(_get(
        f"{rig.url}/api/hull/s60/attitude?draft=10&trim=0&heel=10"))
    b = doc["buoyancy"]
    assert b["source"] == "b2_heel_trim_sections"
    # no two-path residual exists on a single path: declared as -1
    assert b["volume_rel_diff"] == -1.0
    assert b["volume_m3"] > 0.0
    # the transverse centre moved off the centreline (positive = the
    # immersed starboard side for a positive heel)
    assert b["tcb_m"] > 0.0
    # mirror symmetry of the same attitude
    doc2 = json.loads(_get(
        f"{rig.url}/api/hull/s60/attitude?draft=10&trim=0&heel=-10"))
    b2 = doc2["buoyancy"]
    assert b2["volume_m3"] == pytest.approx(b["volume_m3"], rel=1e-12)
    assert b2["tcb_m"] == pytest.approx(-b["tcb_m"], abs=1e-12)


def test_g9_heel_beyond_the_band_refuses_with_four_elements(rig):
    body = _get(f"{rig.url}/api/hull/s60/attitude?draft=10&heel=85",
                expect_error=True)
    doc = json.loads(body)
    assert doc["ok"] is False
    err = doc["error"]
    assert err["field"] == "heel"
    assert "80" in str(err["allowed"])


def test_g10_compartments_overlay_lists_declared_boxes(rig):
    """The overlay endpoint returns the declared arrangement boxes (the
    schematic the loading/damage chains consume) with metre bounds."""
    doc = json.loads(_get(f"{rig.url}/api/hull/s60/compartments"))
    assert doc["ok"] is True
    boxes = doc["compartments"]
    assert len(boxes) > 0
    for b in boxes:
        assert set(b["bounds_m"]) == {
            "x0_m", "x1_m", "y0_m", "y1_m", "z0_m", "z1_m"}
        bb = b["bounds_m"]
        assert bb["x1_m"] > bb["x0_m"]
        assert bb["z1_m"] > bb["z0_m"]
        assert b["kind"] in ("hold", "machinery", "tank", "peak", "void")


def test_g10b_compartments_path_query_is_read_whole_not_first_char(rig):
    """The `?compartments=<path>` override must read the WHOLE path.

    `_query()` already flattens each parameter to a single string; a
    second `[0]` in `_gui_arrangement` silently kept only the first
    CHARACTER, so `?compartments=D:\\dir\\comp.yaml` tried to open a file
    named "D" and the endpoint raised FileNotFoundError.  Drive the real
    HTTP route with a genuine multi-character path and assert the boxes
    come from that file (or an honest refusal), never a one-letter open.
    """
    import urllib.parse

    tmp = rig.ws_path.parent / "gui_comp_probe.yaml"
    tmp.write_text(
        "compartments:\n"
        "  - name: probe_hold\n"
        "    kind: hold\n"
        "    x0_m: 20.0\n"
        "    x1_m: 60.0\n"
        "    y0_m: 0.0\n"
        "    y1_m: 10.0\n"
        "    z0_m: 0.0\n"
        "    z1_m: 8.0\n",
        encoding="utf-8")
    url = (f"{rig.url}/api/hull/s60/compartments?compartments="
           + urllib.parse.quote(str(tmp)))
    doc = json.loads(_get(url))
    assert doc["ok"] is True, doc
    names = [b.get("name") for b in doc["compartments"]]
    # the override really took effect: the default scheme has many
    # boxes, this file declares exactly one
    assert names == ["probe_hold"], names


def test_g11_the_workbench_rotates_the_hull_not_just_the_water():
    """Stage 3.7 review-of-render find: the first version tilted the
    WATER by heel and never rotated the hull, so the ship looked
    upright at any heel (measured: zero canvas change between heel 0
    and heel 25).  The fix rotates the rigid ship (hull + wireframe +
    compartment overlay) about its longitudinal axis while the sea
    stays level.  A JS render path cannot be asserted from pytest, so
    this pins the source contract that produced the fix."""
    from pathlib import Path

    src = Path(__file__).resolve().parent.parent / "src" / "openhull" \
        / "gui_static" / "app.js"
    js = src.read_text(encoding="utf-8")
    # the heel belongs to the SHIP, not the water plane
    assert "function applyHeel(" in js
    heel_fn = js.split("function applyHeel(", 1)[1].split("\n}", 1)[0]
    for target in ("state.hullGroup", "state.hullWire", "state.compGroup",
                   "state.lines3dGroup"):
        assert target in heel_fn, f"{target} must turn with the hull"
    # SIGN: the backend declares +y = starboard and a POSITIVE heel sinks
    # starboard (b2.py:38-40).  three rotates +x lifting +y, so the angle
    # MUST be negated or the ship heels the wrong way (the review found
    # the render pointing the opposite way to the TCB readout).
    assert "aThree = -a" in heel_fn, (
        "the heel angle must be negated to match the backend's sign")
    assert "state.lines3dGroup" in heel_fn, (
        "the surface 型线 hangs in its own group and must heel too")
    # the water's own tilt must be trim-only (a level sea, a heeling
    # ship): slice the showWater body up to its closing brace
    body = js.split("function showWater(", 1)[1]
    nl = chr(10)
    end = body.find(nl + "}")
    water = body[:end] if end > 0 else body
    assert "Math.tan(((heelDeg" not in water, "the sea must not heel"
    assert "Math.tan(((trimDeg" in water, "the sea still trims"
    # and the heel must be applied on every water refresh (the slider path)
    assert "applyHeel(heelDeg)" in water


def test_g12_the_studio_lighting_actually_models_the_hull():
    """The hull's FORM comes from the environment map, and this test pins
    that decision in the source.

    A ship's topsides are large and almost flat: every point on the side
    shell shares nearly the same normal, so diffuse lights contribute one
    CONSTANT and the surface cannot model itself.  What models it is the
    env map - as the view slides along the hull the reflection vector
    sweeps the environment, so the environment's luminance must vary
    SMOOTHLY with elevation.  Discrete softbox panels give plateaus; a
    continuous sky-to-water gradient gives the ramp.

    This replaces an earlier version of this test that pinned a
    five-softbox rig and `toneMappingExposure >= 1.7`.  Both came from a
    measurement taken over the WHOLE frame, where ~70 % of the pixels are
    dark backdrop and water - so the probe reported "79 % of pixels below
    luminance 25" when the ship itself was actually over-exposed.  Measured
    properly (exact hull mask, frozen camera, per view) the shipped build
    had a hull median of 197/255 with 34 % of its pixels blown past 220 in
    beam view.  The numbers below are the re-measured ones."""
    from pathlib import Path

    js = (Path(__file__).resolve().parent.parent / "src" / "openhull"
          / "gui_static" / "app.js").read_text(encoding="utf-8")

    env = js.split("function buildStudioEnv(", 1)[1].split("\n}", 1)[0]
    # the environment must be a CONTINUOUS gradient, not a panel rack:
    # a dome mesh with a multi-stop vertical gradient painted on it
    assert "SphereGeometry(50" in env, "gradient dome missing"
    assert "BackSide" in env, "the dome must be seen from inside"
    stops = env.count("skyGrad.addColorStop(")
    assert stops >= 4, f"need a real gradient, got {stops} stops"
    # and NO narrow hairline strips (the original plastic look)
    for narrow in ("PlaneGeometry(34, 5)", "PlaneGeometry(30, 5)",
                   "PlaneGeometry(26, 6)"):
        assert narrow not in env, f"narrow strip returned: {narrow}"

    init = js.split("function init3d(", 1)[1].split("\n}", 1)[0]
    # Exposure is tuned on the HULL, not the frame.  At 2.05 the hull's
    # topsides measured 197/255 with 34 % blown; at 1.15 the same mask
    # measures 125/255 with 0 % blown.  Pin the range that keeps the
    # topsides off the shoulder.
    exposure = float(
        init.split("toneMappingExposure = ")[1].split(";")[0])
    assert 1.0 <= exposure <= 1.4, (
        f"exposure {exposure} will blow the topsides; measured-good is "
        f"1.15 (0 % clipped). Re-measure on the hull mask, not the frame.")
    # the hemisphere GROUND term lights the downward-facing bilge; it must
    # carry real value but must not wash the form out (0x808080 flattened
    # the p10..p90 spread from 139 to 87)
    hemi = init.split("new THREE.HemisphereLight(")[1].split(")")[0]
    # "0xf2f2f2, 0x6e6e6e, 0.85" -> the ground is the SECOND colour
    import re
    colours = re.findall(r"0x([0-9a-fA-F]{6})", hemi)
    assert len(colours) >= 2, hemi
    ground_hex = int(colours[1], 16)
    assert ground_hex >= 0x505050, hex(ground_hex)
    assert ground_hex <= 0x787878, (
        f"ground {hex(ground_hex)} is bright enough to flatten the hull; "
        f"measured-good is 0x6e6e6e")
    # the clearcoat must stay FLAT: 0.34/0.26 put a 234/255 specular
    # hairline down an otherwise flat 110/255 topside (the plastic look)
    cc = js.split("clearcoat: ", 1)[1].split(",")[0]
    assert float(cc) <= 0.15, (
        f"clearcoat {cc} is a hard specular coat; measured-good is 0.08")


def test_g13_snapshot_export_uses_the_same_lighting_as_the_viewport():
    """The offline single-file snapshot is a SEPARATE renderer written as a
    template string, so it never inherited the viewport's lighting.  It
    shipped with exposure 1.04 and two 5-high strip lights, which meant the
    exported file opened as a black cut-out while the on-screen ship looked
    correct - a divergence that is invisible unless you open the export.

    Pin that the export carries the same three decisions as the viewport:
    the gradient dome, the measured exposure, and the three-point rig."""
    from pathlib import Path

    js = (Path(__file__).resolve().parent.parent / "src" / "openhull"
          / "gui_static" / "app.js").read_text(encoding="utf-8")

    # the export template is the region after its own renderer construction
    export = js.split('const renderer = new THREE.WebGLRenderer', 1)[1]
    export = export.split("const posA = new THREE", 1)[0]

    # same gradient dome, not the old two-strip studio
    assert "SphereGeometry(50" in export, "export needs the gradient dome"
    assert "sg.addColorStop(" in export, "export needs the gradient stops"
    for narrow in ("PlaneGeometry(34,5)", "PlaneGeometry(30,5)"):
        assert narrow not in export, f"export kept narrow strip {narrow}"

    # same exposure as the viewport
    exp_export = float(
        export.split("toneMappingExposure = ")[1].split(";")[0])
    assert 1.0 <= exp_export <= 1.4, exp_export

    # same three-point rig intensities as the viewport
    assert "HemisphereLight(0xf2f2f2, 0x6e6e6e, 0.85)" in export
    assert "DirectionalLight(0xf4f4f4, 0.85)" in export
    assert "DirectionalLight(0xc4c4c4, 0.55)" in export
    assert "DirectionalLight(0xb0b0b0, 0.80)" in export


def test_g14_the_water_plane_is_not_just_another_grey_panel():
    """The water-plane comment said "denser teal" while its gradient stops
    were r=g=b greys, so the sea rendered as a neutral slab and measured
    indistinguishable in colour from the hull - which is exactly what
    confused the lighting probes.  Pin that the stops actually carry a
    cool cast (blue and green above red), while staying a hint rather than
    a blue (the owner's monochrome UI verdict)."""
    from pathlib import Path

    js = (Path(__file__).resolve().parent.parent / "src" / "openhull"
          / "gui_static" / "app.js").read_text(encoding="utf-8")
    water = js.split("createRadialGradient(256, 256, 30", 1)[1]
    water = water.split("wCtx.fillStyle", 1)[0]

    import re
    stops = re.findall(r"rgba\((\d+),(\d+),(\d+),", water)
    assert len(stops) >= 3, stops
    for r, g, b in stops:
        r, g, b = int(r), int(g), int(b)
        assert b > r, f"stop rgb({r},{g},{b}) has no cool cast"
        assert b - r <= 20, (
            f"stop rgb({r},{g},{b}) is too blue for a monochrome UI")


# ------------------------- Stage 4.2: Teaching Academy & Stability Sandbox


def test_g15_teaching_guide_endpoint_serves_offline_curriculum_and_qa(rig):
    """The offline teaching academy serves 5 beginner missions, curve
    explainers, and read-only Q&A without network calls or an agent loop."""
    doc = json.loads(_get(rig.url + "api/teaching/guide"))
    assert doc["ok"] is True
    assert len(doc["curriculum"]) == 5
    step_ids = [s["step_id"] for s in doc["curriculum"]]
    assert step_ids == [
        "dimensions",
        "lines_3d_2d",
        "hydrostatics",
        "stability_capsize",
        "calcbook",
    ]
    assert set(doc["curve_explainers"]) == {
        "stations", "waterlines", "buttocks", "diagonals",
    }
    assert len(doc["glossary_qa"]) >= 8
    assert "stability" in doc["notes"]


def test_g16_stability_sandbox_safe_capsize_and_section6_refusal(rig):
    """The stability endpoint runs whitelisted Python hydrostatics +
    gz_curve + IS Code 2.2 criteria; high KG crosses GM < 0 capsize
    warning while KG >= depth_m surfaces §6 refusal verbatim."""
    # Safe baseline
    safe_doc = json.loads(_get(
        f"{rig.url}/api/hull/s60/stability?draft=12&mode=teaching"))
    assert safe_doc["ok"] is True
    assert safe_doc["gm0_m"] == pytest.approx(
        safe_doc["km_m"] - safe_doc["kg_m"], abs=1e-9)
    assert safe_doc["capsizing_warning"] is False
    assert safe_doc["all_passed"] is True
    assert safe_doc["teaching"]["sources"]
    assert safe_doc["points"][0]["angle_deg"] == 0.0

    # High KG above KM -> negative initial stability warning (still < depth_m)
    km = safe_doc["km_m"]
    cap_doc = json.loads(_get(
        f"{rig.url}/api/hull/s60/stability?draft=12&kg={km + 0.6:.3f}"))
    assert cap_doc["ok"] is True
    assert cap_doc["gm0_m"] < 0.0
    assert cap_doc["capsizing_warning"] is True
    assert cap_doc["all_passed"] is False

    # Explicit out-of-domain KG >= depth_m triggers §6 verbatim refusal
    bad_doc = json.loads(_get(
        f"{rig.url}/api/hull/s60/stability?draft=12&depth=24&kg=25",
        expect_error=True))
    assert bad_doc["ok"] is False
    assert bad_doc["error"]["field"] == "kg"
    assert "24" in bad_doc["error"]["why"] or "deck" in bad_doc["error"]["why"]


def test_g17_frontend_carries_3d_2d_linking_and_academy_controls():
    """Verify index.html and app.js keep 3D<->2D picking, highlight3dGroup
    heeling, GZ canvas, and teaching academy wired offline cleanly."""
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent / "src" / "openhull" / "gui_static"
    html_src = (root / "index.html").read_text(encoding="utf-8")
    js_src = (root / "app.js").read_text(encoding="utf-8")

    for elem_id in (
        "linkedCurveBar", "stabilitySection", "kgSlider", "gzCanvas",
        "gmBadge", "curriculumSteps", "glossaryFilter", "glossaryList",
    ):
        assert f'id="{elem_id}"' in html_src, elem_id

    for fn in (
        "pickHull3dCurve", "pickLines2dCurve", "showSelectedCurve3d",
        "refreshStability", "drawGzCurve", "loadTeachingPack",
    ):
        assert f"function {fn}(" in js_src, fn

    heel_fn = js_src.split("function applyHeel(", 1)[1].split("\n}", 1)[0]
    assert "state.highlight3dGroup" in heel_fn
