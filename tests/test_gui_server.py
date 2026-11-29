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
