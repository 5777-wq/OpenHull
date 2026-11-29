"""Local Web GUI server (Stage 1 increment 1.3; blueprint 2026-11-27).

The offline-capable local workbench (`openhull gui`, 方案 A): a
loopback-only HTTP server that serves the vendored static workbench
(Three.js 3D + 2D canvases + panels) and a small JSON API that TRIGGERS
core computations through the whitelisted modules - the GUI itself is a
thin view layer and never re-implements a formula (AGENTS.md section 7:
"the GUI must never alter core numerics or bypass §5/§6 guards").

Live sync (ARCHITECTURE.md section 3.2): MCP/CLI mutations land in the
workspace LEDGER FILE (another process), so the server watches the file
(mtime+size fingerprint, 0.25 s poll) and pushes SSE events; every
connected workbench refetches and the ship on screen follows the
ledger.  No cloud, no CDN, no external requests - the vendored
three.min.js ships inside the package (offline shipyards/university
labs).

Constitution provenance: infrastructure only - no formulas, no §5
entry; every number in an API response comes from the whitelisted
hydrostatics/intersection/geometry modules.  Refusals surface the §6
four-element messages verbatim (the GUI displays, never bypasses).
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import as_file, files
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .attitude import (  # same-package internals
    Attitude,
    _hull_registry,
    buoyancy_at_attitude,
)
from .hydrostatics import hydrostatics_at
from .intersections import (
    curves_for_drawing,
    cut_all,
    parse_plane_spec,
    skin_mesh,
)
from .surface import fit_offsets_surface
from .spec import SpecValidationError
from .teaching import TEACHING_NOTES
from .workspace import Workspace

__all__ = ["GuiServer"]

#: ledger fingerprint poll interval (s) - the live-sync budget is the
#: plan's g2 anchor: external change -> SSE push well inside 500 ms
POLL_SECONDS = 0.25

#: static asset names the server may serve (whitelist, section 6 style:
#: anything else refuses - no arbitrary file reads)
_STATIC_ASSETS = ("index.html", "app.js", "style.css", "three.min.js")

MESH_NU, MESH_NV = 200, 80      # display calibre (declared in /api/hull)


@dataclass(frozen=True)
class _ApiError(Exception):
    """A refusal carrying the four elements out to the browser."""

    field: str
    value: str
    allowed: str
    reason: str

    def to_dict(self) -> dict:
        return {"field": self.field, "value": self.value,
                "allowed": self.allowed, "why": self.reason}


def _ledger_fingerprint(path: str) -> str:
    """mtime+size of the ledger file (the live-sync trigger)."""
    try:
        stat = Path(path).stat()
        return f"{stat.st_mtime_ns}:{stat.st_size}"
    except OSError:
        return "missing"


def _load_workspace(path: str) -> Workspace:
    """Load the ledger; a missing file means an empty (not broken) GUI.

    The workbench legitimately starts BEFORE the first hull is
    registered - an empty ledger is a normal state here, unlike the
    CLI tools where it hides a mistake."""
    if Path(path).is_file():
        return Workspace.load(path)
    return Workspace()


class GuiServer:
    """Loopback workbench server; port 0 binds an ephemeral port."""

    def __init__(self, workspace: str, *, port: int = 0,
                 host: str = "127.0.0.1") -> None:
        self.workspace = workspace
        self._cache_lock = threading.Lock()
        # key: (hull_id, sha256(table arrays), nu, nv) -> (mesh, verts, faces)
        # deterministic per hull geometry: avoids refitting/remeshing on every
        # slider move without risking stale geometry if the ledger changes
        self._mesh_cache: dict[tuple, tuple] = {}
        self._groups_cache: dict[tuple, dict[str, list[int]]] = {}
        self._lines_cache: dict[tuple, dict] = {}

        class Handler(_GuiHandler):
            pass

        Handler.server_ref = self
        self.httpd = ThreadingHTTPServer((host, port), Handler)
        self.httpd.daemon_threads = True
        self.port = int(self.httpd.server_address[1])

    def hull_bundle(self, hull_id: str, table) -> tuple:
        """Return cached (mesh, verts, faces) for ``table``, building once."""
        sig = self._table_sig(table)
        key = (hull_id, sig, MESH_NU, MESH_NV)
        with self._cache_lock:
            cached = self._mesh_cache.get(key)
        if cached is not None:
            return cached
        mesh = skin_mesh(fit_offsets_surface(table), nu=MESH_NU, nv=MESH_NV)
        verts, faces, kinds = _hull_registry(mesh)
        verts_list = [[float(v[0]), float(v[1]), float(v[2])] for v in verts]
        faces_list = [[int(a), int(b), int(c)] for a, b, c in faces]
        face_groups: dict[str, list[int]] = {}
        for idx, kind in enumerate(kinds):
            if kind not in face_groups:
                face_groups[kind] = [idx, idx + 1]
            else:
                face_groups[kind][1] = idx + 1
        bundle = (mesh, verts_list, faces_list)
        with self._cache_lock:
            self._mesh_cache[key] = bundle
            self._groups_cache[key] = face_groups
        return bundle

    def hull_face_groups(self, hull_id: str, table) -> dict[str, list[int]]:
        """Return cached contiguous face-index spans per surface kind."""
        sig = self._table_sig(table)
        key = (hull_id, sig, MESH_NU, MESH_NV)
        self.hull_bundle(hull_id, table)
        with self._cache_lock:
            return dict(self._groups_cache.get(key, {}))

    def hull_lines_groups(self, hull_id: str, table, spec: str) -> dict:
        """Return cached lines groups for ``(hull_id, table, spec)``."""
        sig = self._table_sig(table)
        key = (hull_id, sig, spec, MESH_NU, MESH_NV)
        with self._cache_lock:
            cached = self._lines_cache.get(key)
        if cached is not None:
            return cached
        planes = parse_plane_spec(spec, table)
        mesh, _v, _f = self.hull_bundle(hull_id, table)
        groups = curves_for_drawing(cut_all(mesh, planes, mirror=True))
        with self._cache_lock:
            self._lines_cache[key] = groups
        return groups

    @staticmethod
    def _table_sig(table) -> str:
        return hashlib.sha256(
            table.stations.tobytes()
            + table.waterlines.tobytes()
            + table.half_breadths.tobytes()
        ).hexdigest()

    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/"

    def serve_forever(self) -> None:
        self.httpd.serve_forever()

    def shutdown(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


class _GuiHandler(BaseHTTPRequestHandler):
    """One request = one route; every response is JSON or an asset."""

    server_ref: "GuiServer"

    def log_message(self, *args) -> None:  # noqa: N802 (stdlib API)
        pass                     # keep the console clean; tests assert

    # ------------------------------------------------------------ helpers

    def _send_json(self, doc: dict, status: int = 200) -> None:
        body = json.dumps(doc, ensure_ascii=False).encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return

    def _refuse(self, error: Exception, status: int = 400) -> None:
        """Surface §6 refusals verbatim - the GUI displays, never fixes."""
        if isinstance(error, SpecValidationError):
            self._send_json({"ok": False, "error": {
                "field": error.field,
                "value": str(error.value),
                "allowed": "(see why)",
                "why": str(error)}}, status)
        elif isinstance(error, _ApiError):
            self._send_json({"ok": False, "error": error.to_dict()}, status)
        else:
            self._send_json({"ok": False, "error": {
                "field": "request", "value": self.path,
                "allowed": "a valid /api/ route",
                "why": str(error)}}, status)

    def _query(self) -> dict:
        return {k: v[0] for k, v in
                parse_qs(urlparse(self.path).query).items()}

    # ------------------------------------------------------------- routes

    def do_GET(self) -> None:  # noqa: N802 (stdlib API)
        path = urlparse(self.path).path
        try:
            if path == "/" or path == "/index.html":
                self._serve_asset("index.html", "text/html; charset=utf-8")
            elif path.startswith("/static/"):
                name = path.removeprefix("/static/")
                # exact MIME types: real browsers REFUSE a stylesheet
                # served as text/plain (the review's layout-collapse
                # finding) - never hand-wave content types here
                if name in ("three.min.js", "app.js"):
                    self._serve_asset(
                        name, "application/javascript; charset=utf-8")
                elif name == "style.css":
                    self._serve_asset(name, "text/css; charset=utf-8")
                else:
                    raise _ApiError(
                        "asset", name, f"one of {_STATIC_ASSETS}",
                        "the workbench serves its own vendored assets "
                        "only; arbitrary file reads refuse.")
            elif path == "/api/hulls":
                self._api_hulls()
            elif path.startswith("/api/hull/"):
                self._api_hull(path.removeprefix("/api/hull/"))
            elif path == "/events":
                self._serve_events()
            else:
                raise _ApiError(
                    "route", path, "/, /static/<asset>, /api/hulls, "
                    "/api/hull/<id>[...] or /events",
                    "unknown route.")
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return
        except _ApiError as error:
            self._refuse(error, 404)
        except SpecValidationError as error:
            self._refuse(error, 404)     # §6 refusals surface verbatim (g4)
        except Exception as error:   # noqa: BLE001 - surfaced, not hidden
            self._refuse(error, 500)

    def _serve_asset(self, name: str, content_type: str) -> None:
        source = files("openhull").joinpath("gui_static", name)
        with as_file(source) as actual:
            body = Path(actual).read_bytes()
        try:
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return

    # ------------------------------------------------------------- API

    def _api_hulls(self) -> None:
        ws = _load_workspace(self.server_ref.workspace)
        self._send_json({"ok": True, "hull_ids": list(ws.hull_ids()),
                         "workspace": self.server_ref.workspace,
                         "mode_note": ("empty ledger: register a hull "
                                       "with `openhull hull-register`")})

    def _hull_parts(self, rest: str) -> tuple[str, str]:
        """'s60/lines' -> ('s60', 'lines'); 's60' -> ('s60', '')."""
        if "/" in rest:
            hull_id, action = rest.split("/", 1)
            return hull_id, action
        return rest, ""

    def _api_hull(self, rest: str) -> None:
        hull_id, action = self._hull_parts(rest)
        ws = _load_workspace(self.server_ref.workspace)
        snapshot = ws.hull(hull_id)      # unknown handle: §6 refusal
        if action == "":
            doc = {"ok": True, "snapshot": snapshot.to_dict()}
            if self._query().get("mesh", "1") == "1":
                table = ws.table(hull_id)
                _mesh, verts_list, faces_list = self.server_ref.hull_bundle(
                    hull_id, table)
                doc["mesh"] = {
                    "vertices": verts_list,
                    "faces": faces_list,
                    "face_groups": self.server_ref.hull_face_groups(
                        hull_id, table),
                    "calibre": {"nu": MESH_NU, "nv": MESH_NV},
                }
            self._send_json(doc)
        elif action == "lines":
            query = self._query()
            table = ws.table(hull_id)
            spec = query.get(
                "planes",
                f"station@{snapshot.lpp_m / 4:.2f},"
                f"station@{snapshot.lpp_m / 2:.2f},"
                f"station@{3 * snapshot.lpp_m / 4:.2f},"
                f"waterline@{snapshot.draft_m / 2:.2f}")
            groups = self.server_ref.hull_lines_groups(hull_id, table, spec)
            doc = {"ok": True,
                   "groups": groups,
                   "snapshot": snapshot.to_dict()}
            if query.get("mode") == "teaching":
                doc["teaching"] = TEACHING_NOTES["hull-lines"]
            self._send_json(doc)
        elif action == "attitude":
            # the workbench's TRIM slider: the tilted-waterline teaching
            # moment (拖纵倾看船头翘起/下沉) - numbers from the whitelisted
            # two-path chain, GUI never recomputes
            query = self._query()
            table = ws.table(hull_id)
            att = Attitude(
                draft_mid_m=float(query.get("draft", snapshot.draft_m)),
                trim_deg=float(query.get("trim", 0.0)))
            x_mid = float(table.lpp) / 2.0
            mesh, _v, _f = self.server_ref.hull_bundle(hull_id, table)
            buoy = buoyancy_at_attitude(mesh, att, x_mid_m=x_mid)
            doc = {"ok": True,
                   "attitude": att.to_dict(),
                   "buoyancy": buoy.to_dict(),
                   "snapshot": snapshot.to_dict()}
            if query.get("mode") == "teaching":
                doc["teaching"] = TEACHING_NOTES["hull-attitude"]
            self._send_json(doc)
        elif action == "hydrostatics":
            query = self._query()
            table = ws.table(hull_id)
            draft = float(query.get("draft", snapshot.draft_m))
            hydro = hydrostatics_at(table, draft)
            doc = {"ok": True,
                   "hydrostatics": {
                       "draft_m": float(hydro.draft),
                       "volume_m3": float(hydro.displacement_volume),
                       "cb": float(hydro.cb),
                       "aw_m2": float(hydro.aw),
                       "kb_m": float(hydro.kb),
                       "bmt_m": float(hydro.bmt),
                       "bml_m": float(hydro.bml),
                       "tpc": float(hydro.tpc),
                       "lcb_pct": (float(hydro.lcb)
                                   if hydro.lcb is not None else None)},
                   "snapshot": snapshot.to_dict()}
            if query.get("mode") == "teaching":
                doc["teaching"] = TEACHING_NOTES["hydrostatics"]
            self._send_json(doc)
        else:
            raise _ApiError(
                "route", rest,
                "a hull handle optionally followed by /lines or "
                "/hydrostatics",
                "unknown hull route.")

    # ------------------------------------------------------------- SSE

    def _serve_events(self) -> None:
        """The live-sync stream: poll the ledger fingerprint; on change
        push one event (external CLI/MCP mutations are file writes)."""
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        try:
            self.wfile.write(b": connected\n\n")
            self.wfile.flush()
            last = _ledger_fingerprint(self.server_ref.workspace)
            while True:
                time.sleep(POLL_SECONDS)
                current = _ledger_fingerprint(self.server_ref.workspace)
                if current != last:
                    last = current
                    ws = _load_workspace(self.server_ref.workspace)
                    doc = json.dumps({"kind": "ledger_changed",
                                      "hull_ids": list(ws.hull_ids())},
                                     ensure_ascii=False)
                    self.wfile.write(f"data: {doc}\n\n".encode("utf-8"))
                    self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError,
                ConnectionAbortedError):
            return                     # the tab closed; end this stream
            # (Windows browsers raise ConnectionAbortedError on tab
            # close - the review's ugly-terminal-spam finding)
