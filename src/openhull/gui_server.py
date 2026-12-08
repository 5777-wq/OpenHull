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
import math
import tempfile
import threading
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import as_file, files
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import numpy as np

from .attitude import (  # same-package internals
    Attitude,
    _hull_registry,
    buoyancy_at_attitude,
)
from .b2 import _buoyancy_heel_trim, _refined_rings
from .hydrostatics import hydrostatics_at
from .intersections import (
    curves_for_drawing,
    cut_all,
    parse_plane_spec,
    skin_mesh,
)
from .model_registry import (
    get_subdiv_cage,
    load_registry,
    register_model,
    registry_path_for,
    save_subdiv_cage,
    subdiv_path_for,
)
from .plate_unfold import table_panel_grid, unfold_panel
from .spec import SpecValidationError
from .stability import gz_curve, intact_stability_criteria
from .surface import fit_offsets_surface
from .teaching import TEACHING_NOTES, get_teaching_pack
from .workspace import Workspace

__all__ = ["GuiServer"]

#: ledger fingerprint poll interval (s) - the live-sync budget is the
#: plan's g2 anchor: external change -> SSE push well inside 500 ms
POLL_SECONDS = 0.25

#: static asset names the server may serve (whitelist, section 6 style:
#: anything else refuses - no arbitrary file reads)
_STATIC_ASSETS = ("index.html", "app.js", "style.css", "three.min.js")

MESH_NU, MESH_NV = 200, 80      # display calibre (declared in /api/hull)

#: multi-patch model display calibre (A轮): per patch, so the official
#: 45-patch JBC archive lands near 30k vertices - smooth enough to read
#: the patch seams, light enough for the loopback JSON round trip
MODEL_NU, MODEL_NV = 24, 24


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
    """mtime+size of the ledger AND its model registry (the live-sync
    trigger).  The registry beside the ledger is part of the served
    state since the A轮: registering a multi-patch model from the CLI
    while the workbench is open must refresh the page exactly like a
    hull registration does (review round, 2026-11-30)."""
    sigs = []
    for candidate in (Path(path), Path(str(path) + ".models.json")):
        try:
            stat = candidate.stat()
            sigs.append(f"{stat.st_mtime_ns}:{stat.st_size}")
        except OSError:
            sigs.append("missing")
    return "|".join(sigs)


def _load_workspace(path: str) -> Workspace:
    """Load the ledger; a missing file means an empty (not broken) GUI.

    The workbench legitimately starts BEFORE the first hull is
    registered - an empty ledger is a normal state here, unlike the
    CLI tools where it hides a mistake."""
    if Path(path).is_file():
        return Workspace.load(path)
    return Workspace()


def _span(spec: str, name: str) -> tuple[float, float]:
    """A ``lo:hi`` metre window (the unfold card's x/z inputs)."""
    parts = str(spec).split(":")
    if len(parts) != 2:
        raise _ApiError(
            f"{name} span", spec, "lo:hi  (e.g. 40:60)",
            "the panel window is two colon-separated metre values.")
    try:
        lo, hi = float(parts[0]), float(parts[1])
    except ValueError as error:
        raise _ApiError(
            f"{name} span", spec, "lo:hi  (e.g. 40:60)",
            "both bounds must be numbers.") from error
    if not hi > lo:
        raise _ApiError(
            f"{name} span", spec, "lo < hi",
            f"got lo {lo} / hi {hi}; an empty span covers no panel.")
    return lo, hi


def _heeled_buoyancy(
    table, draft_mid_m: float, trim_deg: float, heel_deg: float,
    x_mid_m: float, rings=None,
) -> dict:
    """Heeled buoyancy from the Stage 3.1 B2 section machinery.

    The attitude module's geometric clip declares heel = 0 only, so the
    heel slider reads the chain that carries heel for real
    (``b2._buoyancy_heel_trim`` — the same per-station Sutherland-
    Hodgman clip against the heeled/trimmed plane that the large-angle
    chain has always used).  The GUI never recomputes anything: this is
    a direct call into a whitelisted core function.
    """
    if not math.isfinite(heel_deg) or abs(heel_deg) > 80.0:
        raise _ApiError(
            "heel", heel_deg, "|heel| <= 80 deg",
            "the heeled section clip runs inside the wall-sided "
            "domain; past 80 deg the deck closure stops being the "
            "declared approximation.")
    lpp = float(table.stations[-1])
    if rings is None:
        rings = _refined_rings(table, float(np.max(table.waterlines)))
    xs = np.asarray(table.stations, dtype=float)
    volume, xb, yb, zb = _buoyancy_heel_trim(
        rings, xs, x_mid_m, float(draft_mid_m), float(trim_deg),
        float(heel_deg))
    return {
        "draft_mid_m": float(draft_mid_m),
        "trim_deg": float(trim_deg),
        "heel_deg": float(heel_deg),
        "volume_m3": float(volume),
        "lcb_m": float(xb),
        "vcb_m": float(zb),
        # a single path carries no two-path residual: -1 signals "not
        # measured" rather than fabricating a zero difference
        "volume_rel_diff": -1.0,
        "tcb_m": float(yb),
        "lcb_pct": float((xb - lpp / 2.0) / lpp * 100.0),
        "source": "b2_heel_trim_sections",
        "declaration": (
            "heeled buoyancy from the Stage 3.1 B2 per-station clip "
            "(the attitude chain's geometric clip declares heel = 0 "
            "only, so a two-path residual is not available here and "
            "is reported as -1); the workbench displays it, it never "
            "recomputes."),
    }


def _gui_arrangement(query: dict, snapshot, table):
    """Resolve the compartment arrangement for the 3D overlay.

    '' (no query source) -> the declared default bulk-carrier scheme
    (so a hull registered without a task book still shows its tanks);
    ``compartments=<path>`` -> that light compartment YAML.  The task
    book route is deliberately NOT offered here: the GUI only reads
    files the caller named explicitly, and a task book carries the
    whole design chain, not a compartment list.
    """
    from .arrangement import (
        arrangement_from_compartments_block,
        default_bulk_carrier_arrangement,
    )

    top_wl = float(np.max(table.waterlines))
    # _query() already flattens each parameter to a single STRING
    # (parse_qs yields lists; _query takes [0]).  Taking [0] again here
    # silently kept only the first CHARACTER of a real path, so
    # ?compartments=D:\dir\comp.yaml tried to open a file called "D".
    path = query.get("compartments") or ""
    if path:
        text = Path(path).expanduser().read_text(encoding="utf-8")
        import yaml  # local import: the GUI may run without the extra

        data = yaml.safe_load(text) or {}
        return arrangement_from_compartments_block(
            data, lpp_m=snapshot.lpp_m, depth_m=top_wl,
            beam_m=snapshot.beam_m)
    return default_bulk_carrier_arrangement(
        snapshot.lpp_m, top_wl, snapshot.beam_m)


def _resolved_bounds_for_gui(comp, table) -> dict | None:
    """The compartment's metre bounds, validated against the hull
    envelope; a box that cannot resolve is skipped (not drawn) rather
    than drawn wrong."""
    from .compartments import _resolved_bounds

    try:
        return _resolved_bounds(
            comp, float(table.stations[-1]), float(table.beam),
            float(np.max(table.waterlines)))
    except SpecValidationError:
        return None


class GuiServer:
    """Loopback workbench server; port 0 binds an ephemeral port."""

    def __init__(self, workspace: str, *, port: int = 0,
                 host: str = "127.0.0.1") -> None:
        self.workspace = workspace
        self._cache_lock = threading.Lock()
        # key: (hull_id, sha256(table arrays), nu, nv) -> (mesh, verts, faces)
        # deterministic per hull geometry: avoids refitting/remeshing on every
        # slider move without risking stale geometry if the ledger changes
        self._ws_cache: tuple[str, Workspace] | None = None
        self._rings_cache: dict[tuple, list] = {}
        self._mesh_cache: dict[tuple, tuple] = {}
        self._groups_cache: dict[tuple, dict[str, list[int]]] = {}
        self._lines_cache: dict[tuple, dict] = {}
        self._stability_cache: dict[tuple, dict] = {}
        # multi-patch model bundles (A轮): key (model_id, file
        # fingerprint, nu, nv) -> mesh doc; assembling 45 patches costs
        # seconds, the cache keeps slider-free model browsing instant
        self._model_cache: dict[tuple, dict] = {}
        self._subdiv_mesh_cache: dict[tuple, tuple] = {}
        self._fairness_cache: dict[tuple, list[float]] = {}

        class Handler(_GuiHandler):
            pass

        Handler.server_ref = self
        self.httpd = ThreadingHTTPServer((host, port), Handler)
        self.httpd.daemon_threads = True
        self.port = int(self.httpd.server_address[1])

    def workspace_obj(self) -> Workspace:
        """Return cached Workspace when the ledger file signature is unchanged."""
        sig = self._file_sig(self.workspace)
        with self._cache_lock:
            if self._ws_cache is not None and self._ws_cache[0] == sig:
                return self._ws_cache[1]
        ws = _load_workspace(self.workspace)
        with self._cache_lock:
            self._ws_cache = (sig, ws)
        return ws

    def hull_rings(self, hull_id: str, table) -> list:
        """Return cached refined B2 section rings for ``(hull_id, table)``."""
        sig = self._table_sig(table)
        top_wl = float(np.max(table.waterlines))
        key = (hull_id, sig, top_wl)
        with self._cache_lock:
            cached = self._rings_cache.get(key)
        if cached is not None:
            return cached
        rings = _refined_rings(table, top_wl)
        with self._cache_lock:
            self._rings_cache[key] = rings
        return rings

    def invalidate_hull(self, hull_id: str) -> None:
        """Drop cached meshes, lines, rings, and stability for ``hull_id``."""
        with self._cache_lock:
            self._ws_cache = None
            for cache in (
                self._mesh_cache,
                self._groups_cache,
                self._lines_cache,
                self._rings_cache,
                self._stability_cache,
                self._subdiv_mesh_cache,
                self._fairness_cache,
            ):
                for key in [k for k in cache if k and k[0] == hull_id]:
                    del cache[key]

    def subdiv_cage(self, hull_id: str):
        """Return ``SubdivControlNet`` if ``hull_id`` has an editable cage sidecar."""
        from .subdiv_hull import SubdivControlNet

        sfile = subdiv_path_for(self.workspace)
        raw = get_subdiv_cage(sfile, hull_id)
        if raw is None:
            return None
        return SubdivControlNet.from_dict(raw)

    def subdiv_model_mesh(self, hull_id: str, net) -> tuple:
        """Return cached subdivided ModelMesh + vertex/face lists + fairness."""
        sig = hashlib.sha256(
            json.dumps(net.to_dict(), sort_keys=True).encode("utf-8")
        ).hexdigest()
        key = (hull_id, sig)
        with self._cache_lock:
            cached = self._subdiv_mesh_cache.get(key)
        if cached is not None:
            return cached
        from .subdiv_hull import subdiv_fairness_metrics, subdiv_to_model_mesh

        mm = subdiv_to_model_mesh(net)
        verts_list = [[float(c) for c in v] for v in mm.vertices]
        faces_list = [[int(a), int(b), int(c)] for a, b, c in mm.triangles]
        fair = subdiv_fairness_metrics(mm)
        res = (mm, verts_list, faces_list, fair)
        with self._cache_lock:
            self._subdiv_mesh_cache[key] = res
        return res

    def hull_fairness(self, hull_id: str, table) -> list[float]:
        """Compute per-vertex fairness metric (angle deficit) matching displayed mesh."""
        net = self.subdiv_cage(hull_id)
        if net is not None:
            _mm, _vl, _fl, fair = self.subdiv_model_mesh(hull_id, net)
            return list(fair["vertex_fairness"])
        sig = self._table_sig(table)
        key = (hull_id, sig, MESH_NU, MESH_NV)
        with self._cache_lock:
            cached = self._fairness_cache.get(key)
        if cached is not None:
            return cached
        from .hull_mesh import ModelMesh
        from .subdiv_hull import subdiv_fairness_metrics

        _mesh, verts, faces = self.hull_bundle(hull_id, table)
        mm = ModelMesh(
            vertices=np.asarray(verts, dtype=float),
            triangles=np.asarray(faces, dtype=np.int64),
            patch_images=("hull",),
            patch_spans=((0, len(verts)),),
            symmetry={"mode": "port_starboard", "y_offset_m": 0.0},
            grid_shapes=(),
        )
        fair = subdiv_fairness_metrics(mm)
        vals = list(fair["vertex_fairness"])
        with self._cache_lock:
            self._fairness_cache[key] = vals
        return vals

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
        net = self.subdiv_cage(hull_id)
        if net is not None:
            from .hull_stitch import cut_triangle_mesh

            mm, _vl, _fl, _fair = self.subdiv_model_mesh(hull_id, net)
            planes = parse_plane_spec(spec, table)
            raw = []
            for pl in planes:
                try:
                    raw.extend(cut_triangle_mesh(mm.vertices, mm.triangles, pl))
                except SpecValidationError:
                    continue
            return curves_for_drawing(raw)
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

    def hull_stability(
        self,
        hull_id: str,
        table,
        draft: float,
        kg: float | None,
        depth: float | None,
        density: float,
    ) -> dict:
        """Compute intact GM0, GZ(phi), and IS Code 2.2 criteria (cached)."""
        hydro = hydrostatics_at(table, draft, density)
        top_wl = float(np.max(table.waterlines))
        depth_assumed = depth is None
        depth_m = (
            round(max(top_wl * 1.55, float(hydro.km) + 4.0), 4)
            if depth_assumed else float(depth)
        )
        kg_assumed = kg is None
        kg_m = (
            round(
                min(max(0.55 * float(hydro.km), 0.25 * float(hydro.draft)),
                    max(0.5, depth_m - 0.5)),
                3,
            )
            if kg_assumed else float(kg)
        )
        sig = self._table_sig(table)
        key = (
            hull_id, sig, round(float(hydro.draft), 4),
            round(kg_m, 4), round(depth_m, 4), round(float(density), 6),
        )
        with self._cache_lock:
            cached = self._stability_cache.get(key)
        if cached is not None:
            return dict(cached)

        displacement_t = float(hydro.displacement_volume) * float(density)
        crit = intact_stability_criteria(
            table, displacement_t, kg_m, depth_m, density,
        )
        curve = gz_curve(
            table, displacement_t, kg_m, depth_m, density,
            angles_deg=(5.0, 10.0, 15.0, 20.0, 25.0, 30.0,
                        40.0, 50.0, 60.0, 70.0, 80.0),
        )
        points = [{
            "angle_deg": 0.0,
            "gz_m": 0.0,
            "shape_arm_m": 0.0,
            "yb_m": 0.0,
            "zb_m": float(hydro.kb),
        }] + [
            {
                "angle_deg": float(p.angle_deg),
                "gz_m": float(p.gz_m),
                "shape_arm_m": float(p.shape_arm_m),
                "yb_m": float(p.yb_m),
                "zb_m": float(p.zb_m),
            }
            for p in curve.points
        ]
        doc = {
            "ok": True,
            "hull_id": hull_id,
            "draft_m": float(hydro.draft),
            "displacement_t": float(displacement_t),
            "density": float(density),
            "depth_m": float(depth_m),
            "depth_assumed": depth_assumed,
            "depth_declaration": (
                "workbench stability sandbox closes sections wall-sided to "
                "max(1.55*T_top, KM+4m) when ?depth is omitted so high-KG "
                "negative-GM capsize remains observable"
                if depth_assumed else "caller-declared depth_m"
            ),
            "kg_m": float(kg_m),
            "kg_assumed": kg_assumed,
            "kb_m": float(hydro.kb),
            "bmt_m": float(hydro.bmt),
            "km_m": float(hydro.km),
            "gm0_m": float(crit.gm0_m),
            "capsizing_warning": bool(crit.gm0_m < 0.0),
            "marginal_warning": bool(0.0 <= crit.gm0_m < 0.15),
            "gz_max_m": float(curve.gz_max_m),
            "angle_max_deg": float(curve.angle_max_deg),
            "angle_vanishing_deg": (
                float(curve.angle_vanishing_deg)
                if curve.angle_vanishing_deg is not None else None
            ),
            "all_passed": bool(crit.all_passed),
            "criteria": [
                {
                    "criterion_id": c.criterion_id,
                    "description": c.description,
                    "required": float(c.required),
                    "unit": c.unit,
                    "actual": float(c.actual),
                    "passed": bool(c.passed),
                }
                for c in crit.criteria
            ],
            "points": points,
            "rule": crit.rule,
            "whitelist_ref": (
                "AGENTS.md §5 — Ship Theory Vol.1 Eq.(4-19), Eq.(5-1) & "
                "IMO 2008 IS Code 2.2"
            ),
        }
        with self._cache_lock:
            self._stability_cache[key] = doc
        return dict(doc)

    @staticmethod
    def _table_sig(table) -> str:
        return hashlib.sha256(
            table.stations.tobytes()
            + table.waterlines.tobytes()
            + table.half_breadths.tobytes()
        ).hexdigest()

    @staticmethod
    def _file_sig(path: str) -> str:
        try:
            stat = Path(path).stat()
            return f"{stat.st_mtime_ns}:{stat.st_size}"
        except OSError:
            return "missing"

    def model_bundle(self, model_id: str) -> dict:
        """The cached multi-patch mesh doc for one registered model.

        The registry (beside the ledger) is the ONLY source of file
        paths - a route that took an arbitrary path would hand this
        loopback server's file reader to any local web page.  The mesh
        is served in the model's OWN units, declared in the doc.
        """
        registry = load_registry(registry_path_for(self.workspace))
        entry = registry["models"].get(model_id)
        if entry is None:
            known = ", ".join(registry["models"]) or "(none)"
            raise _ApiError(
                "model_id", model_id,
                f"one of the registered models: {known}",
                "no model is registered under this handle; register one "
                "with `openhull hull-model FILE --register MODEL_ID`.")
        source = str(entry.get("file", ""))
        key = (model_id, self._file_sig(source), MODEL_NU, MODEL_NV)
        with self._cache_lock:
            cached = self._model_cache.get(key)
        if cached is not None:
            return cached
        from .hull_mesh import assemble_model_mesh
        from .hull_model import HullModel

        model = HullModel.from_iges(source, name=str(
            entry.get("name", model_id)))
        mesh = assemble_model_mesh(model, nu=MODEL_NU, nv=MODEL_NV)
        tri_patch: list[int] = []
        for index, (_start, _count) in enumerate(mesh.patch_spans):
            rows, cols = mesh.grid_shapes[index]
            tri_patch.extend([index] * (2 * (rows - 1) * (cols - 1)))
        doc = {
            "ok": True,
            "model_id": model_id,
            "name": model.name,
            "patch_count": len(model.patches()),
            "symmetry": model.symmetry.to_dict(),
            "file": Path(source).name,
            "mesh": {
                "vertices": [[float(c) for c in v] for v in mesh.vertices],
                "triangles": [[int(a) for a in t] for t in mesh.triangles],
                "tri_patch": tri_patch,
                "patch_images": list(mesh.patch_images),
                "patch_spans": [list(s) for s in mesh.patch_spans],
                "grid_shapes": [list(s) for s in mesh.grid_shapes],
                "calibre": {"nu": MODEL_NU, "nv": MODEL_NV},
            },
            "note": ("as-modelled units, no conversion (the official "
                     "JBC archive is millimetres at model scale 1:40); "
                     "raw multi-patch models stay OUT of the shared "
                     "ledger - this is a viewer, not a snapshot"),
        }
        with self._cache_lock:
            self._model_cache[key] = doc
        return doc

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

    def _read_json_body(self, max_bytes: int = 8 * 1024 * 1024) -> dict:
        raw_len = self.headers.get("Content-Length") or "0"
        try:
            n_bytes = int(raw_len)
        except ValueError as err:
            raise _ApiError("Content-Length", raw_len, "positive byte length", str(err)) from err
        if n_bytes <= 0 or n_bytes > max_bytes:
            raise _ApiError(
                "body_bytes", n_bytes, f"1..{max_bytes} bytes",
                "JSON upload payload missing or exceeds 8 MB safety bound.",
            )
        raw = self.rfile.read(n_bytes)
        try:
            doc = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as err:
            raise _ApiError("body", "<json>", "valid UTF-8 JSON object", str(err)) from err
        if not isinstance(doc, dict):
            raise _ApiError("body", type(doc).__name__, "JSON object", "expected JSON object.")
        return doc

    def _send_bytes(
        self, body: bytes, content_type: str, *, filename: str | None = None,
    ) -> None:
        try:
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            if filename:
                safe = "".join(ch if (ch.isalnum() or ch in "._-") else "_" for ch in filename)
                self.send_header("Content-Disposition", f'attachment; filename="{safe}"')
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return

    def _unique_hull_id(self, ws: Workspace, preferred: str) -> str:
        stem = "".join(
            ch if (ch.isalnum() or ch in "_-") else "_"
            for ch in (preferred or "hull").strip()
        ).strip("_") or "hull"
        if stem not in ws.hull_ids():
            return stem
        idx = 2
        while f"{stem}_{idx}" in ws.hull_ids():
            idx += 1
        return f"{stem}_{idx}"

    def do_POST(self) -> None:  # noqa: N802 (stdlib API)
        path = urlparse(self.path).path
        try:
            body = self._read_json_body()
            ws_path = Path(self.server_ref.workspace)
            ws = Workspace.load(ws_path) if ws_path.is_file() else Workspace()

            if path == "/api/import":
                self._post_import(ws, ws_path, body)
            elif path == "/api/template":
                self._post_template(ws, ws_path, body)
            elif path == "/api/subdiv/edit":
                self._post_subdiv_edit(ws, ws_path, body)
            else:
                raise _ApiError(
                    "route", path,
                    "/api/import, /api/template, or /api/subdiv/edit",
                    "unknown POST workbench route.",
                )
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return
        except (SpecValidationError, _ApiError) as error:
            self._refuse(error, 400)
        except Exception as error:  # noqa: BLE001
            self._refuse(error, 500)

    def _post_import(self, ws: Workspace, ws_path: Path, body: dict) -> None:
        from .geometry import load_offsets_csv
        from .hull_import import load_scattered_offsets
        from .hull_model import HullModel
        from .subdiv_hull import SubdivControlNet, subdiv_to_offsets_table

        filename = str(body.get("filename") or "uploaded_hull.csv")
        text = str(body.get("text") or "")
        if not text.strip():
            raise SpecValidationError(
                "file content", "<empty>", "non-empty hull CSV, IGES, or subdiv JSON/YAML",
                "the uploaded file is empty.",
            )
        ext = Path(filename).suffix.lower()
        explicit_id = str(body.get("hull_id") or "").strip()

        if ext in (".igs", ".iges"):
            model_dir = ws_path.parent / "imported_models"
            model_dir.mkdir(parents=True, exist_ok=True)
            safe_stem = self._unique_hull_id(ws, explicit_id or Path(filename).stem)
            iges_file = model_dir / f"{safe_stem}{ext}"
            iges_file.write_text(text, encoding="utf-8")
            model = HullModel.from_iges(str(iges_file), name=safe_stem)
            mm = model.to_model_mesh(nu=MODEL_NU, nv=MODEL_NV)
            lo, hi = mm.bounds()
            reg_id = safe_stem
            reg_path = registry_path_for(ws_path)
            existing = set(load_registry(reg_path)["models"])
            idx = 2
            while reg_id in existing:
                reg_id = f"{safe_stem}_{idx}"
                idx += 1
            register_model(reg_path, reg_id, {
                "file": str(iges_file.resolve()),
                "name": model.name,
                "patch_count": len(model.patches()),
                "symmetry": model.symmetry.to_dict(),
                "bounds_model_units": {
                    "min": [round(float(v), 3) for v in lo],
                    "max": [round(float(v), 3) for v in hi],
                },
            })
            self._send_json({
                "ok": True,
                "kind": "iges_model",
                "model_id": reg_id,
                "patch_count": len(model.patches()),
            })
            return

        # Subdivision JSON/YAML control net
        is_subdiv = ext in (".json", ".yaml", ".yml") or ('"vertices"' in text and '"faces"' in text)
        if is_subdiv:
            import yaml

            parsed = yaml.safe_load(text)
            if isinstance(parsed, dict) and "vertices" in parsed and "faces" in parsed:
                net = SubdivControlNet.from_dict(parsed)
                hull_id = explicit_id or self._unique_hull_id(ws, net.name or Path(filename).stem)
                table = subdiv_to_offsets_table(net, draft_m=body.get("draft"))
                snap = ws.register_hull(table, hull_id, label=str(body.get("label") or net.name))
                ws.save(ws_path)
                save_subdiv_cage(subdiv_path_for(ws_path), hull_id, net.to_dict())
                self.server_ref.invalidate_hull(hull_id)
                self._send_json({
                    "ok": True,
                    "kind": "subdiv",
                    "hull_id": hull_id,
                    "snapshot": snap.to_dict(),
                })
                return

        # CSV / scattered XYZ offsets
        hull_id = explicit_id or self._unique_hull_id(ws, Path(filename).stem)
        lpp = float(body["lpp_m"]) if body.get("lpp_m") else None
        beam = float(body["beam_m"]) if body.get("beam_m") else None
        draft = float(body["draft_m"]) if body.get("draft_m") else None
        audit: dict | None = None
        if lpp is not None and beam is not None and draft is not None and "," in text and "station_m" not in text.lower():
            # Allow classic DTMB matrix CSV when explicit L/B/T provided
            first_row = [ln for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("#")][0]
            if len([t for t in first_row.split(",") if t.strip()]) > 3:
                with tempfile.TemporaryDirectory(prefix="openhull_gui_dtmb_") as td:
                    p = Path(td) / "dtmb.csv"
                    p.write_text(text, encoding="utf-8")
                    table = load_offsets_csv(str(p), lpp=lpp, beam=beam, draft=draft)
                audit = {"format": "dtmb_csv", "lpp_m": lpp, "beam_m": beam, "draft_m": draft}
            else:
                table, audit = load_scattered_offsets(text, is_text=True, lpp=lpp, beam=beam, draft=draft)
        else:
            table, audit = load_scattered_offsets(text, is_text=True, lpp=lpp, beam=beam, draft=draft)
        snap = ws.register_hull(table, hull_id, label=str(body.get("label") or hull_id), draft=draft)
        ws.save(ws_path)
        self.server_ref.invalidate_hull(hull_id)
        self._send_json({
            "ok": True,
            "kind": "offsets",
            "hull_id": hull_id,
            "import_audit": audit,
            "snapshot": snap.to_dict(),
        })

    def _post_template(self, ws: Workspace, ws_path: Path, body: dict) -> None:
        from .hull_templates import build_template
        from .subdiv_hull import SUBDIV_PRESETS, preset_subdiv_hull, subdiv_to_offsets_table

        parent = str(body.get("parent") or "subdiv_chine").strip()
        hull_id = str(body.get("hull_id") or "").strip() or self._unique_hull_id(ws, parent)
        lpp_m = float(body.get("lpp_m") or 60.0)
        beam_m = float(body.get("beam_m") or 12.0)
        draft_m = float(body.get("draft_m") or 4.0)
        depth_m = float(body.get("depth_m") or max(draft_m * 1.45, draft_m + 1.5))

        if parent in SUBDIV_PRESETS:
            net = preset_subdiv_hull(
                parent,
                lpp_m=lpp_m, beam_m=beam_m, depth_m=depth_m,
                draft_m=draft_m, levels=int(body.get("levels") or 3),
                name=hull_id,
            )
            table = subdiv_to_offsets_table(net, draft_m=draft_m)
            snap = ws.register_hull(table, hull_id, label=str(body.get("label") or parent), draft=draft_m)
            ws.save(ws_path)
            save_subdiv_cage(subdiv_path_for(ws_path), hull_id, net.to_dict())
            self.server_ref.invalidate_hull(hull_id)
            self._send_json({
                "ok": True, "kind": "subdiv", "hull_id": hull_id,
                "snapshot": snap.to_dict(), "subdiv": net.to_dict(),
            })
            return

        cb = float(body["cb"]) if body.get("cb") not in (None, "", 0, 0.0) else None
        lcb = float(body["lcb_pct"]) if body.get("lcb_pct") not in (None, "") else None
        tb = build_template(
            parent,
            lpp_m=lpp_m, beam_m=beam_m, draft_m=draft_m,
            target_cb=cb, target_lcb_pct=lcb,
            ship_type=body.get("ship_type"),
        )
        snap = ws.register_hull(tb.table, hull_id, label=str(body.get("label") or parent), draft=draft_m)
        ws.save(ws_path)
        self.server_ref.invalidate_hull(hull_id)
        self._send_json({
            "ok": True, "kind": "template", "hull_id": hull_id,
            "snapshot": snap.to_dict(), "template": tb.to_dict(),
        })

    def _post_subdiv_edit(self, ws: Workspace, ws_path: Path, body: dict) -> None:
        from .subdiv_hull import SubdivControlNet, _canon_edge, subdiv_to_offsets_table

        hull_id = str(body.get("hull_id") or "").strip()
        ws.hull(hull_id)  # §6 refusal if unknown handle
        net = self.server_ref.subdiv_cage(hull_id)
        if net is None:
            raise SpecValidationError(
                "hull_id", hull_id, "a subdivision-backed hull with editable control cage",
                f"'{hull_id}' is an offsets/NURBS hull, not a Catmull-Clark control cage.",
            )

        if isinstance(body.get("net"), dict):
            net = SubdivControlNet.from_dict(body["net"])
        elif body.get("vertex_id") is not None and isinstance(body.get("xyz"), (list, tuple)):
            vid = int(body["vertex_id"])
            xyz = body["xyz"]
            if len(xyz) != 3:
                raise SpecValidationError("xyz", xyz, "[x, y, z] triple", "vertex coordinates require 3 numbers.")
            net = net.moved_vertex(vid, (float(xyz[0]), float(xyz[1]), float(xyz[2])))
        elif isinstance(body.get("toggle_crease"), (list, tuple)) and len(body["toggle_crease"]) == 2:
            ek = _canon_edge(int(body["toggle_crease"][0]), int(body["toggle_crease"][1]))
            creases = set(net.crease_edges)
            if ek in creases:
                creases.remove(ek)
            else:
                creases.add(ek)
            net = SubdivControlNet(
                name=net.name, vertices=net.vertices, faces=net.faces,
                crease_edges=frozenset(creases), symmetry=net.symmetry,
                levels=net.levels, draft_m=net.draft_m,
            )
        else:
            raise _ApiError(
                "subdiv_edit", body,
                "one of 'net', ('vertex_id' + 'xyz'), or 'toggle_crease'",
                "specify which control vertex or crease edge to modify.",
            )

        table = subdiv_to_offsets_table(net, draft_m=net.draft_m)
        snap = ws.update_hull(table, hull_id, draft=min(float(net.draft_m or table.waterlines[-1]), float(table.waterlines[-1])))
        ws.save(ws_path)
        save_subdiv_cage(subdiv_path_for(ws_path), hull_id, net.to_dict())
        self.server_ref.invalidate_hull(hull_id)
        _mm, _vl, _fl, fair = self.server_ref.subdiv_model_mesh(hull_id, net)
        self._send_json({
            "ok": True,
            "hull_id": hull_id,
            "snapshot": snap.to_dict(),
            "control_net": net.to_dict(),
            "fairness": {
                "rms_angle_deficit_rad": fair["rms_angle_deficit_rad"],
                "mean_laplacian_roughness_m": fair["mean_laplacian_roughness_m"],
            },
        })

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
            elif path == "/api/models":
                self._api_models()
            elif path == "/api/teaching/guide":
                self._send_json({"ok": True, **get_teaching_pack()})
            elif path.startswith("/api/model/"):
                self._send_json(self.server_ref.model_bundle(
                    path.removeprefix("/api/model/")))
            elif path.startswith("/api/hull/"):
                self._api_hull(path.removeprefix("/api/hull/"))
            elif path == "/events":
                self._serve_events()
            else:
                raise _ApiError(
                    "route", path, "/, /static/<asset>, /api/hulls, "
                    "/api/models, /api/teaching/guide, /api/model/<id>, "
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
        ws = self.server_ref.workspace_obj()
        self._send_json({"ok": True, "hull_ids": list(ws.hull_ids()),
                         "workspace": self.server_ref.workspace,
                         "mode_note": ("empty ledger: register a hull "
                                       "with `openhull hull-register`")})

    def _api_models(self) -> None:
        """The registered multi-patch models (identity only - geometry
        loads through /api/model/<id> on demand)."""
        registry = load_registry(registry_path_for(self.server_ref.workspace))
        models = []
        for model_id, entry in registry["models"].items():
            bounds = entry.get("bounds_model_units") or {}
            models.append({
                "model_id": model_id,
                "file": Path(str(entry.get("file", ""))).name,
                "patch_count": entry.get("patch_count"),
                "symmetry": entry.get("symmetry"),
                "bounds_model_units": bounds,
            })
        self._send_json({"ok": True, "models": models})

    def _hull_parts(self, rest: str) -> tuple[str, str]:
        """'s60/lines' -> ('s60', 'lines'); 's60' -> ('s60', '')."""
        if "/" in rest:
            hull_id, action = rest.split("/", 1)
            return hull_id, action
        return rest, ""

    def _api_hull(self, rest: str) -> None:
        hull_id, action = self._hull_parts(rest)
        ws = self.server_ref.workspace_obj()
        snapshot = ws.hull(hull_id)      # unknown handle: §6 refusal
        if action == "":
            doc = {"ok": True, "snapshot": snapshot.to_dict()}
            if self._query().get("mesh", "1") == "1":
                table = ws.table(hull_id)
                net = self.server_ref.subdiv_cage(hull_id)
                if net is not None:
                    _mm, verts_list, faces_list, fair = self.server_ref.subdiv_model_mesh(
                        hull_id, net,
                    )
                    doc["mesh"] = {
                        "vertices": verts_list,
                        "faces": faces_list,
                        "face_groups": {"skin": [0, len(faces_list)]},
                        "fairness": fair["vertex_fairness"],
                        "calibre": {"subdiv_levels": int(net.levels)},
                    }
                    doc["subdiv"] = net.to_dict()
                else:
                    _mesh, verts_list, faces_list = self.server_ref.hull_bundle(
                        hull_id, table)
                    doc["mesh"] = {
                        "vertices": verts_list,
                        "faces": faces_list,
                        "face_groups": self.server_ref.hull_face_groups(
                            hull_id, table),
                        "fairness": self.server_ref.hull_fairness(hull_id, table),
                        "calibre": {"nu": MESH_NU, "nv": MESH_NV},
                    }
            self._send_json(doc)
        elif action == "subdiv":
            net = self.server_ref.subdiv_cage(hull_id)
            if net is None:
                raise _ApiError(
                    "hull_id", hull_id, "a subdivision-backed hull",
                    f"'{hull_id}' has no subdivision control cage.",
                )
            _mm, _vl, _fl, fair = self.server_ref.subdiv_model_mesh(hull_id, net)
            self._send_json({
                "ok": True,
                "hull_id": hull_id,
                "control_net": net.to_dict(),
                "fairness": {
                    "rms_angle_deficit_rad": fair["rms_angle_deficit_rad"],
                    "mean_laplacian_roughness_m": fair["mean_laplacian_roughness_m"],
                },
            })
        elif action == "curvature":
            query = self._query()
            raw_station = query.get("station")
            try:
                station = float(raw_station)
            except (TypeError, ValueError):
                raise _ApiError(
                    "station", str(raw_station),
                    "a station position in m from AP",
                    "the curvature comb needs a station plane.",
                ) from None
            try:
                levels = int(query.get("levels", 3))
            except (TypeError, ValueError):
                raise _ApiError(
                    "levels", str(query.get("levels")),
                    "an integer 0..5",
                    "Catmull-Clark level must be an integer.",
                ) from None

            def _opt_length(name: str):
                text = query.get(name)
                if text in (None, ""):
                    return None
                try:
                    return float(text)
                except ValueError:
                    raise _ApiError(
                        name, str(text), "a finite length in m",
                        "curvature comb parameters are lengths.",
                    ) from None

            from .hull_curvature import section_curvature

            net = self.server_ref.subdiv_cage(hull_id)
            hull_obj = net if net is not None else ws.table(hull_id)
            comb = section_curvature(
                hull_obj, station, levels=levels,
                scale_m=_opt_length("scale"),
                max_comb_m=_opt_length("max"),
                smooth=query.get("smooth", "1") != "0",
            )
            self._send_json({"ok": True, "hull_id": hull_id, **comb})
        elif action.startswith("export/"):
            fmt = action.removeprefix("export/").strip().lower()
            if fmt not in ("pdf", "dxf", "svg", "stl", "dwg"):
                raise _ApiError(
                    "export format", fmt, "one of pdf, dxf, svg, stl, dwg",
                    "unsupported CAD/CFD export format.",
                )
            query = self._query()
            sheet = query.get("sheet", "A2").upper()
            table = ws.table(hull_id)
            net = self.server_ref.subdiv_cage(hull_id)
            with tempfile.TemporaryDirectory(prefix="openhull_gui_exp_") as td:
                tdir = Path(td)
                if fmt == "stl":
                    from .cfd_export import export_hull_stl

                    out_stl = tdir / f"{hull_id}.stl"
                    if net is not None:
                        mm, _vl, _fl, _fair = self.server_ref.subdiv_model_mesh(hull_id, net)
                        export_hull_stl(mm, out_stl, binary=True, solid_name=hull_id)
                    else:
                        export_hull_stl(table, out_stl, binary=True, solid_name=hull_id)
                    self._send_bytes(out_stl.read_bytes(), "application/octet-stream", filename=out_stl.name)
                    return

                from .cad_layout import (
                    save_engineering_lines_dwg,
                    save_engineering_lines_dxf,
                    save_engineering_lines_pdf,
                    save_engineering_lines_svg,
                )

                curves_arg = None
                principals_arg = {
                    "lpp_m": float(snapshot.lpp_m),
                    "beam_m": float(snapshot.beam_m),
                    "draft_m": float(snapshot.draft_m),
                    "cb": float(snapshot.cb),
                    "displacement_m3": float(snapshot.volume_m3),
                }
                if net is not None:
                    from .hull_stitch import cut_triangle_mesh
                    from .intersections import CutPlane

                    mm, _vl, _fl, _fair = self.server_ref.subdiv_model_mesh(hull_id, net)
                    x_lo, x_hi = float(mm.vertices[:, 0].min()), float(mm.vertices[:, 0].max())
                    z_lo, z_hi = float(mm.vertices[:, 2].min()), float(mm.vertices[:, 2].max())
                    hb = 0.5 * float(snapshot.beam_m)
                    planes = (
                        [CutPlane("station", x_lo + (x_hi - x_lo) * f, 1.0, 0.0, 0.0, -(x_lo + (x_hi - x_lo) * f), f"ST{f:.2f}")
                         for f in (0.01, 0.05, 0.10, 0.20, 0.30, 0.40, 0.50, 0.60, 0.70, 0.80, 0.90, 0.95, 0.99)]
                        + [CutPlane("waterline", z_lo + (z_hi - z_lo) * f, 0.0, 0.0, 1.0, -(z_lo + (z_hi - z_lo) * f), f"WL{f:.2f}")
                           for f in (0.08, 0.22, 0.40, 0.60, 0.80, 0.96)]
                        + [CutPlane("buttock", hb * f, 0.0, 1.0, 0.0, -(hb * f), f"BT{f:.2f}")
                           for f in (0.004, 0.20, 0.45, 0.70, 0.90)]
                    )
                    cuts = []
                    for pl in planes:
                        try:
                            cuts.extend(cut_triangle_mesh(mm.vertices, mm.triangles, pl))
                        except SpecValidationError:
                            continue
                    curves_arg = curves_for_drawing(cuts)
                    table_arg = table
                else:
                    table_arg = table

                out_file = tdir / f"{hull_id}_lines.{fmt}"
                title = f"{unquote(snapshot.label or hull_id)} LINES PLAN"
                writers = {
                    "pdf": (save_engineering_lines_pdf, "application/pdf"),
                    "dxf": (save_engineering_lines_dxf, "application/dxf"),
                    "svg": (save_engineering_lines_svg, "image/svg+xml; charset=utf-8"),
                    "dwg": (save_engineering_lines_dwg, "application/acad"),
                }
                fn, mime = writers[fmt]
                fn(table_arg, out_file, sheet=sheet, title=title,
                   curves=curves_arg, principals=principals_arg)
                self._send_bytes(out_file.read_bytes(), mime, filename=out_file.name)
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
            # the workbench's TRIM + HEEL sliders: the tilted-waterline
            # teaching moment (拖纵倾看船头翘起/下沉、拖横倾看船歪).
            # DECLARED: with heel = 0 the numbers come from the proven
            # two-path attitude chain (unchanged); with heel != 0 they
            # come from the Stage 3.1 B2 section machinery, which is the
            # whitelisted chain that actually carries heel (attitude's
            # geometric clip declares heel = 0 only).
            query = self._query()
            table = ws.table(hull_id)
            draft = float(query.get("draft", snapshot.draft_m))
            trim = float(query.get("trim", 0.0))
            heel = float(query.get("heel", 0.0))
            att = Attitude(draft_mid_m=draft, trim_deg=trim)
            x_mid = float(table.lpp) / 2.0
            if abs(heel) < 1e-12:
                mesh, _v, _f = self.server_ref.hull_bundle(hull_id, table)
                buoy = buoyancy_at_attitude(mesh, att, x_mid_m=x_mid)
                buoy_doc = buoy.to_dict()
                buoy_doc["source"] = "two_path_attitude_chain"
            else:
                rings = self.server_ref.hull_rings(hull_id, table)
                buoy_doc = _heeled_buoyancy(table, draft, trim, heel,
                                            x_mid, rings=rings)
            doc = {"ok": True,
                   "attitude": {**att.to_dict(), "heel_deg": heel},
                   "buoyancy": buoy_doc,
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
        elif action == "unfold":
            # A轮: the plate-unfolding card - one shell panel, gated by
            # the developability diagnostic INSIDE unfold_panel (a
            # doubly-curved panel refuses with its measured drift and
            # the workbench displays that refusal verbatim)
            query = self._query()
            table = ws.table(hull_id)
            x_lo, x_hi = _span(query.get("x", ""), "x")
            z_lo, z_hi = _span(query.get("z", ""), "z")
            points, meta = table_panel_grid(table, (x_lo, x_hi),
                                            (z_lo, z_hi))
            report = unfold_panel(points, ruling=query.get("ruling", "u"))
            self._send_json({
                "ok": True,
                "hull_id": hull_id,
                "ruling": query.get("ruling", "u"),
                "panel": meta,
                "area_3d_m2": float(report.area_3d_m2),
                "area_flat_m2": float(report.area_2d_m2),
                "area_rel_diff": float(report.area_rel_diff),
                "max_diag_residual_m": float(report.max_diag_residual_m),
                "grid_shape": list(points.shape[:2]),
                "flat": [[list(p) for p in row]
                         for row in report.unfolded],
            })
        elif action == "compartments":
            # Stage 3.7: the declared compartment boxes as translucent
            # 3D solids.  The geometry is the ARRANGEMENT module's
            # declared boxes (name/kind/bounds) - a schematic, exactly
            # what the loading and damage chains consume; the boxes are
            # NOT clipped to the hull here (that is compartments.py's
            # capacity job, and the schematic is the right draw for a
            # "where are the tanks" overlay).
            query = self._query()
            table = ws.table(hull_id)
            try:
                arrangement = _gui_arrangement(query, snapshot, table)
            except (SpecValidationError, OSError) as error:
                raise _ApiError(
                    "compartments", query.get("compartments", ""),
                    "a readable compartment YAML path",
                    f"the arrangement could not be resolved: {error}") \
                    from error
            if arrangement is None:
                self._send_json({
                    "ok": True, "hull_id": hull_id, "compartments": [],
                    "source": "none",
                    "note": ("no arrangement declared for this hull; "
                             "pass ?compartments=<yaml path> or register "
                             "a task book with an arrangement block"),
                })
                return
            boxes = []
            for c in arrangement.compartments:
                b = _resolved_bounds_for_gui(c, table)
                if b is None:
                    continue
                boxes.append({
                    "name": c.name,
                    "kind": c.kind,
                    "bounds_m": b,
                })
            self._send_json({
                "ok": True, "hull_id": hull_id,
                "compartments": boxes,
                "source": getattr(arrangement, "source", "declared"),
                "declaration": ("declared schematic boxes (the "
                                "arrangement module's geometry), not "
                                "hull-clipped net capacity - the "
                                "capacity chain lives in the loading "
                                "and damage tools"),
            })
        elif action == "stability":
            query = self._query()
            table = ws.table(hull_id)
            def _opt_float(key: str, default: float | None) -> float | None:
                raw = query.get(key)
                if raw is None or raw == "":
                    return default
                try:
                    return float(raw)
                except ValueError as err:
                    raise _ApiError(
                        key, raw, f"finite float for {key}",
                        f"{key} must be numeric.",
                    ) from err

            draft_val = _opt_float("draft", float(snapshot.draft_m))
            kg_val = _opt_float("kg", None)
            depth_val = _opt_float("depth", None)
            dens_val = _opt_float("density", 1.025)
            doc = self.server_ref.hull_stability(
                hull_id, table,
                float(draft_val), kg_val, depth_val, float(dens_val),
            )
            doc["snapshot"] = snapshot.to_dict()
            if query.get("mode") == "teaching":
                doc["teaching"] = TEACHING_NOTES["stability"]
            self._send_json(doc)
        else:
            raise _ApiError(
                "route", rest,
                "a hull handle optionally followed by /lines, "
                "/hydrostatics, /attitude, /stability, /unfold or /compartments",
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
