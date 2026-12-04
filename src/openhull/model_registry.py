"""Model registry: named handles for raw multi-patch model files.

The A轮 GUI wiring (2026-11-29).  The workspace ledger deliberately
does NOT take raw multi-patch models (their as-modelled units and
non-stitching seams would poison the ledger's metre/offsets semantics
- the wiring round's declared boundary), yet the local workbench needs
a handle-based way to VIEW them.  The registry is that missing piece:
a small JSON file beside the ledger file mapping a ``model_id`` handle
to the IGES file it stands for, plus the identity data the workbench
lists without re-reading geometry.

Why a registry instead of a query parameter: a GUI route that took an
arbitrary path would hand the loopback server's file reader to any
local web page; serving ONLY ids that were registered through the CLI
keeps the handle discipline of ARCHITECTURE.md section 3.2 (handles
cross tool boundaries, raw geometry stays in files) and the file-read
surface closed.

Constitution provenance: infrastructure only - no formulas, no AGENTS.md
section 5 entry.  Refusals carry the four elements per section 6.
"""

from __future__ import annotations

import json
from pathlib import Path

from .spec import SpecValidationError

__all__ = [
    "MODEL_REGISTRY_SCHEMA",
    "SUBDIV_REGISTRY_SCHEMA",
    "get_subdiv_cage",
    "load_registry",
    "load_subdiv_registry",
    "register_model",
    "registry_path_for",
    "save_subdiv_cage",
    "subdiv_path_for",
]

#: registry file schema tag - a refusal on mismatch beats guessing
MODEL_REGISTRY_SCHEMA = "openhull-model-registry-v1"
SUBDIV_REGISTRY_SCHEMA = "openhull-subdiv-registry-v1"


def registry_path_for(workspace_path: str | Path) -> Path:
    """The registry file that belongs to one workspace ledger.

    ``ws.json`` -> ``ws.models.json``: a sibling file, so one ledger and
    its model handles travel together (copy both, lose neither).
    """
    return Path(str(workspace_path) + ".models.json")


def load_registry(path: str | Path) -> dict:
    """Read the registry; a missing file is an EMPTY registry, not an
    error (the workbench legitimately starts before the first model is
    registered - the same contract as the GUI's ledger loading)."""
    source = Path(path)
    if not source.is_file():
        return {"schema": MODEL_REGISTRY_SCHEMA, "models": {}}
    try:
        doc = json.loads(source.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise SpecValidationError(
            "model registry file", str(source),
            "valid JSON written by register_model",
            f"the registry is unreadable ({error}); editing it by hand "
            "risks losing model handles - refusing instead.") from error
    if not isinstance(doc, dict) or doc.get("schema") != MODEL_REGISTRY_SCHEMA:
        raise SpecValidationError(
            "model registry file", str(doc.get("schema")),
            f"schema tag {MODEL_REGISTRY_SCHEMA!r}",
            "the file is JSON but not an OpenHull model registry (or it "
            "was written by another version); loading it would misread "
            "the model handles - refusing.")
    if not isinstance(doc.get("models"), dict):
        raise SpecValidationError(
            "model registry file", type(doc.get("models")).__name__,
            "a mapping of model_id -> entry",
            "the registry's models block is not a mapping; a hand-edited "
            "registry cannot be trusted - refusing.")
    return doc


def register_model(path: str | Path, model_id: str, entry: dict) -> dict:
    """Put one model under a handle; refuses duplicates and missing
    files (the GUI would otherwise list a handle that cannot render)."""
    if not isinstance(model_id, str) or not model_id.strip():
        raise SpecValidationError(
            "model_id", model_id, "a non-empty string handle",
            "the handle is the address the CLI, MCP and the workbench "
            "use to talk about this model; an empty handle addresses "
            "nothing.")
    source = Path(str(entry.get("file", "")))
    if not source.is_file():
        raise SpecValidationError(
            "model file", str(source), "an existing model file",
            "the registry lists handles the workbench can render; a "
            "missing file would be a dead handle - refusing beats "
            "registering it.")
    doc = load_registry(path)
    models = doc.setdefault("models", {})
    if model_id in models:
        raise SpecValidationError(
            "model_id", model_id,
            "a handle not yet registered in this registry",
            f"handle '{model_id}' already points at "
            f"{models[model_id].get('file')}; overwriting it would "
            "silently re-point every consumer - register the revised "
            f"model under a fresh handle (e.g. '{model_id}_rev2').")
    doc["schema"] = MODEL_REGISTRY_SCHEMA
    doc["models"] = {**models, model_id: dict(entry)}
    target = Path(path)
    if target.parent and not target.parent.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(doc, indent=2, ensure_ascii=False),
                      encoding="utf-8")
    return doc


def subdiv_path_for(workspace_path: str | Path) -> Path:
    """Sibling file storing editable Catmull-Clark control cages keyed by hull_id."""
    return Path(str(workspace_path) + ".subdiv.json")


def load_subdiv_registry(path: str | Path) -> dict:
    """Read editable subdivision control-cage sidecar (missing file -> empty dict)."""
    source = Path(path)
    if not source.is_file():
        return {"schema": SUBDIV_REGISTRY_SCHEMA, "cages": {}}
    try:
        doc = json.loads(source.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise SpecValidationError(
            "subdiv registry file", str(source),
            "valid JSON written by OpenHull",
            f"subdivision sidecar is unreadable ({error}).",
        ) from error
    if not isinstance(doc, dict) or doc.get("schema") != SUBDIV_REGISTRY_SCHEMA:
        raise SpecValidationError(
            "subdiv registry file", str(doc.get("schema") if isinstance(doc, dict) else type(doc).__name__),
            f"schema tag {SUBDIV_REGISTRY_SCHEMA!r}",
            "invalid subdivision sidecar schema.",
        )
    if not isinstance(doc.get("cages"), dict):
        raise SpecValidationError(
            "subdiv registry file", type(doc.get("cages")).__name__,
            "mapping of hull_id -> control cage dict",
            "subdivision sidecar 'cages' block must be a mapping.",
        )
    return doc


def save_subdiv_cage(path: str | Path, hull_id: str, net_dict: dict) -> dict:
    """Persist or update one hull_id's subdivision control net beside the workspace."""
    if not isinstance(hull_id, str) or not hull_id.strip():
        raise SpecValidationError(
            "hull_id", hull_id, "non-empty hull_id handle",
            "a subdivision control cage needs a hull_id handle.",
        )
    doc = load_subdiv_registry(path)
    cages = doc.setdefault("cages", {})
    doc["schema"] = SUBDIV_REGISTRY_SCHEMA
    doc["cages"] = {**cages, hull_id: dict(net_dict)}
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(doc, indent=2, ensure_ascii=False), encoding="utf-8")
    return doc


def get_subdiv_cage(path: str | Path, hull_id: str) -> dict | None:
    """Return the stored control cage dict for ``hull_id``, or ``None``."""
    doc = load_subdiv_registry(path)
    entry = doc["cages"].get(hull_id)
    return dict(entry) if isinstance(entry, dict) else None
