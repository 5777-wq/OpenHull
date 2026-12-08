"""Shared local workspace: hull handles, immutable snapshots, event log.

Stage 1 increment 1.1 of the OpenHull 2.0 blueprint (owner-approved
2026-11-27; ARCHITECTURE.md section 3.2).  The workspace is the state
layer shared by the three first-class surfaces (MCP / CLI / local GUI):
registering, looking up and summarising hulls happens through
lightweight string handles (``hull_id``) so no surface ever ships raw
3D vertex arrays across a tool boundary, and every mutation appends a
REPLAYABLE event so an attached local GUI can refresh live (the SSE/Web
transport is increment 1.3's gui_server; this module only owns the
log and the subscriber callbacks).

Constitution provenance: infrastructure only — no empirical formulas,
hence no AGENTS.md section 5 entry; governed by section 7 (AI-first
tri-surface product form, workspace handles) and section 8
(deterministic programs, no hidden globals — the workspace is an
EXPLICIT object passed around by its owner surface, never a module
singleton; results carry no wall-clock time, only deterministic step
ordinals).  Displacement figures quoted in a snapshot come from the
ALREADY-WHITELISTED even-keel hydrostatics chain (hydrostatics_at),
never recomputed here.

Every refusal states the four elements (field / value / allowed /
physical-or-structural reason) per section 6 discipline.
"""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from .geometry import OffsetsTable
from .hydrostatics import hydrostatics_at
from .spec import SpecValidationError

__all__ = [
    "HullSnapshot",
    "WORKSPACE_SCHEMA",
    "Workspace",
    "WorkspaceEvent",
]

#: ledger file schema tag - a refusal on mismatch beats guessing at an
#: unreadable file
WORKSPACE_SCHEMA = "openhull-workspace-v1"


@dataclass(frozen=True)
class HullSnapshot:
    """Immutable summary of one registered hull (JSON-serializable).

    ``draft_m`` is the table's deepest tabulated waterline (the design
    draft the parent was built for); ``volume_m3`` / ``cb`` are the
    even-keel displacement and block coefficient AT that draft from the
    whitelisted hydrostatics chain.  ``step`` is the workspace's
    deterministic registration ordinal (no wall clock anywhere).
    """

    hull_id: str
    label: str
    lpp_m: float
    beam_m: float
    draft_m: float
    volume_m3: float
    cb: float
    stations: int
    waterlines: int
    step: int

    def to_dict(self) -> dict:
        return {
            "hull_id": self.hull_id,
            "label": self.label,
            "lpp_m": float(self.lpp_m),
            "beam_m": float(self.beam_m),
            "draft_m": float(self.draft_m),
            "volume_m3": float(self.volume_m3),
            "cb": float(self.cb),
            "stations": int(self.stations),
            "waterlines": int(self.waterlines),
            "step": int(self.step),
        }


@dataclass(frozen=True)
class WorkspaceEvent:
    """One replayable workspace mutation (JSON-serializable).

    ``step`` is the global event ordinal (deterministic; the GUI uses
    it to detect missed refreshes, the tests use it to pin ordering).
    """

    step: int
    kind: str
    hull_id: str
    detail: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "step": int(self.step),
            "kind": self.kind,
            "hull_id": self.hull_id,
            "detail": dict(self.detail),
        }


class Workspace:
    """Explicit workspace object: hull handles + snapshots + event log.

    Deterministic by construction: identical operation sequences on two
    fresh workspaces produce identical ``to_dict()`` output — no wall
    clock, no iteration over unordered sets, no hidden global state
    (AGENTS.md section 8).
    """

    def __init__(self) -> None:
        self._hulls: dict[str, HullSnapshot] = {}
        # the geometry each handle stands for: summaries cross tool
        # boundaries (compact payloads, ARCHITECTURE.md 3.2), the full
        # offsets grid stays in the local ledger for the next call to
        # rebuild the skin/mesh from
        self._tables: dict[str, OffsetsTable] = {}
        self._events: list[WorkspaceEvent] = []
        self._subscribers: list[Callable[[WorkspaceEvent], None]] = []

    # ------------------------------------------------------------- core

    def register_hull(self, table: OffsetsTable, hull_id: str, *,
                      label: str = "",
                      draft: float | None = None) -> HullSnapshot:
        """Register a hull from an offsets table; returns the snapshot.

        The snapshot's displacement figures come from the whitelisted
        even-keel chain at ``draft`` — defaulting to the table's
        deepest tabulated waterline.  An EXPLICIT draft (e.g. the
        design draft of a grid whose columns continue above it) is
        used verbatim and validated to sit inside the tabulated range.
        Duplicate handles refuse: a revised ship registers under a NEW
        id (e.g. ``ship93m_rev2``), keeping every snapshot immutable
        and replayable.
        """
        if not isinstance(table, OffsetsTable):
            raise SpecValidationError(
                "hull source", type(table).__name__,
                "an OffsetsTable (tabulated moulded half-breadths)",
                "the workspace summarises hulls from the tabulated "
                "geometry the whole toolchain shares; registering any "
                "other object would put an unauditable summary into "
                "the shared state that MCP, CLI and GUI all trust.")
        if not isinstance(hull_id, str) or not hull_id.strip():
            raise SpecValidationError(
                "hull_id", hull_id, "a non-empty string handle",
                "the handle is the address MCP, CLI and GUI use to talk "
                "about this ship; an empty or non-string handle cannot "
                "address anything and would poison the shared ledger.")
        if hull_id in self._hulls:
            raise SpecValidationError(
                "hull_id", hull_id,
                "a handle not yet registered in this workspace",
                f"handle '{hull_id}' already holds the snapshot "
                f"registered at step "
                f"{self._hulls[hull_id].step}; overwriting it would "
                f"silently rewrite history.  Register the revised ship "
                f"under a fresh handle (e.g. '{hull_id}_rev2') so every "
                f"consumer can replay exactly what changed.")
        draft = (float(np.max(table.waterlines)) if draft is None
                 else float(draft))
        if not np.isfinite(draft) or not (
                0.0 < draft <= float(np.max(table.waterlines))):
            raise SpecValidationError(
                "draft", draft,
                f"0 < draft <= {float(np.max(table.waterlines))} m "
                "(the deepest tabulated waterline)",
                "the snapshot's displacement is evaluated at this "
                "draft; outside the tabulated range the offsets carry "
                "no shape information.")
        hydro = hydrostatics_at(table, draft)
        snapshot = HullSnapshot(
            hull_id=hull_id,
            label=label or hull_id,
            lpp_m=float(table.lpp),
            beam_m=float(table.beam),
            draft_m=draft,
            volume_m3=float(hydro.displacement_volume),
            cb=float(hydro.cb),
            stations=int(np.asarray(table.stations).size),
            waterlines=int(np.asarray(table.waterlines).size),
            step=len(self._events),
        )
        self._hulls[hull_id] = snapshot
        self._tables[hull_id] = table
        self._record("hull_registered", hull_id, {
            "lpp_m": snapshot.lpp_m, "beam_m": snapshot.beam_m,
            "draft_m": snapshot.draft_m, "volume_m3": snapshot.volume_m3,
            "cb": snapshot.cb,
        })
        return snapshot

    def update_hull(self, table: OffsetsTable, hull_id: str, *,
                    label: str | None = None,
                    draft: float | None = None) -> HullSnapshot:
        """Update an existing subdivision-sculpted hull snapshot in place."""
        prev = self.hull(hull_id)
        draft_val = (float(np.max(table.waterlines)) if draft is None
                     else float(draft))
        if not np.isfinite(draft_val) or not (
                0.0 < draft_val <= float(np.max(table.waterlines))):
            raise SpecValidationError(
                "draft", draft_val,
                f"0 < draft <= {float(np.max(table.waterlines))} m",
                "updated hull draft must stay inside tabulated waterlines.")
        hydro = hydrostatics_at(table, draft_val)
        snapshot = HullSnapshot(
            hull_id=hull_id,
            label=prev.label if label is None else label,
            lpp_m=float(table.lpp),
            beam_m=float(table.beam),
            draft_m=draft_val,
            volume_m3=float(hydro.displacement_volume),
            cb=float(hydro.cb),
            stations=int(np.asarray(table.stations).size),
            waterlines=int(np.asarray(table.waterlines).size),
            step=len(self._events),
        )
        self._hulls[hull_id] = snapshot
        self._tables[hull_id] = table
        self._record("hull_updated", hull_id, {
            "lpp_m": snapshot.lpp_m, "beam_m": snapshot.beam_m,
            "draft_m": snapshot.draft_m, "volume_m3": snapshot.volume_m3,
            "cb": snapshot.cb,
        })
        return snapshot

    def hull(self, hull_id: str) -> HullSnapshot:
        """The immutable snapshot behind one handle (refuses unknown)."""
        if hull_id not in self._hulls:
            known = ", ".join(self.hull_ids()) or "(none)"
            raise SpecValidationError(
                "hull_id", hull_id,
                f"one of the registered handles: {known}",
                f"no hull is registered under '{hull_id}' in this "
                f"workspace; an unknown handle cannot be summarised, "
                f"drawn or computed on - refusing beats guessing.")
        return self._hulls[hull_id]

    def hull_ids(self) -> tuple[str, ...]:
        """Registered handles in deterministic registration order."""
        return tuple(self._hulls)

    def events(self) -> tuple[WorkspaceEvent, ...]:
        """The full replayable mutation log, oldest first."""
        return tuple(self._events)

    def subscribe(self, callback: Callable[[WorkspaceEvent], None]) -> None:
        """Attach a live-refresh callback (the GUI server's hook).

        Subscribers fire in subscription order on every recorded event;
        the callback receives the same frozen event the log stores, so
        the live push and the replay can never disagree.
        """
        if not callable(callback):
            raise SpecValidationError(
                "callback", type(callback).__name__,
                "a callable accepting one WorkspaceEvent",
                "subscribers are the live-refresh hooks a GUI server "
                "hangs on the shared ledger; a non-callable cannot be "
                "invoked and would silently swallow every update.")
        self._subscribers.append(callback)

    # ------------------------------------------------------------ export

    def to_dict(self) -> dict:
        """Full JSON-serializable workspace state (hulls then events)."""
        return {
            "hulls": [s.to_dict() for s in self._hulls.values()],
            "events": [e.to_dict() for e in self._events],
        }

    def save(self, path: str | Path) -> Path:
        """Persist the ledger to a JSON file (the MCP/CLI handle store).

        The file layout is deterministic (schema tag first, hulls then
        events); saving twice without mutations writes identical bytes.

        The write is ATOMIC: the payload lands in a sibling temporary
        file and ``os.replace`` swaps it in.  The GUI server saves from
        several daemon threads, so a crash mid-write must leave the old
        ledger intact rather than a truncated JSON that refuses to load
        (third-party review 2026-12-08, P1-3).
        """
        target = Path(path)
        if target.parent and not target.parent.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
        doc = {"schema": WORKSPACE_SCHEMA, **self.to_dict(),
               "tables": {hull_id: self._table_to_dict(table)
                          for hull_id, table in self._tables.items()}}
        payload = json.dumps(doc, indent=2)
        fd, tmp_name = tempfile.mkstemp(
            prefix=f".{target.name}.", suffix=".tmp", dir=str(target.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(payload)
            os.replace(tmp_name, target)
        except BaseException:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise
        return target

    @classmethod
    def load(cls, path: str | Path) -> "Workspace":
        """Rebuild a ledger from its JSON file (refusals, not guesses).

        A missing file, malformed JSON or a foreign schema tag each
        refuse with the four elements - an empty Workspace is returned
        for nothing, because silently starting a fresh ledger beside a
        broken one would lose ships.
        """
        source = Path(path)
        if not source.is_file():
            raise SpecValidationError(
                "workspace file", str(source),
                "an existing ledger file (create one with "
                "`openhull hull-register`)",
                "the handle ledger does not exist at this path; every "
                "hull_id lookup would fail against an empty workspace "
                "- refusing beats silently starting a fresh, empty "
                "ledger beside your ships.")
        try:
            doc = json.loads(source.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as error:
            raise SpecValidationError(
                "workspace file", str(source),
                "valid JSON written by Workspace.save",
                f"the ledger file is unreadable ({error}); repairing or "
                f"rewriting it by hand risks losing hull handles - "
                f"refusing instead.") from error
        if not isinstance(doc, dict) or doc.get("schema") != WORKSPACE_SCHEMA:
            raise SpecValidationError(
                "workspace file", str(doc.get("schema")),
                f"schema tag {WORKSPACE_SCHEMA!r}",
                "the file is JSON but not an OpenHull workspace ledger "
                "(or it was written by another version); loading it "
                "would misread the hull handles - refusing.")
        ws = cls()
        for h in doc.get("hulls", []):
            snapshot = HullSnapshot(**h)
            ws._hulls[snapshot.hull_id] = snapshot
        for hull_id, grid in doc.get("tables", {}).items():
            ws._tables[hull_id] = OffsetsTable(**grid)
        for e in doc.get("events", []):
            ws._events.append(WorkspaceEvent(**e))
        return ws

    def table(self, hull_id: str) -> OffsetsTable:
        """The offsets grid behind one handle (refuses unknown)."""
        if hull_id not in self._tables:
            raise SpecValidationError(
                "hull_id", hull_id,
                f"one of the registered handles: "
                f"{', '.join(self.hull_ids()) or '(none)'}",
                f"no geometry is stored under '{hull_id}' in this "
                f"workspace; the skin, the mesh and every curve or "
                f"attitude computation needs the tabulated hull - "
                f"refusing beats guessing.")
        return self._tables[hull_id]

    @staticmethod
    def _table_to_dict(table: OffsetsTable) -> dict:
        return {
            "lpp": float(table.lpp),
            "beam": float(table.beam),
            "stations": [float(v) for v in table.stations],
            "waterlines": [float(v) for v in table.waterlines],
            "half_breadths": [[float(v) for v in row]
                              for row in table.half_breadths],
        }

    # ---------------------------------------------------------- internal

    def _record(self, kind: str, hull_id: str,
                detail: dict[str, Any]) -> None:
        event = WorkspaceEvent(step=len(self._events), kind=kind,
                               hull_id=hull_id, detail=dict(detail))
        self._events.append(event)
        for callback in self._subscribers:
            callback(event)
