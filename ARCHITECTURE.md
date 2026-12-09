# OpenHull Architecture (Baseline v1.11.0 → 2.0 Blueprint)

> Chinese constitution: [AGENTS_zh.md](AGENTS_zh.md) · Canonical rules: [AGENTS.md](AGENTS.md) · Roadmap: [ROADMAP.md](ROADMAP.md) · AI MCP contract: [docs/mcp-contract.md](docs/mcp-contract.md)

This document defines OpenHull's **five-layer decoupled architecture**, core **data contracts**, and **module boundaries**. It explicitly distinguishes **what is already shipped (`v1.11.0`)** from **target contracts under staged construction (`Stage 1–4`)**.

---

## 1. Architectural Philosophy

OpenHull is built as an **AI-first, offline-capable naval-architecture platform** serving two communities from one verified numeric kernel:

1. **Deterministic core first**: Every engineering number comes from pure, deterministic Python/NumPy functions over validated dataclasses, traced to whitelisted sources (`AGENTS.md §5`) and bounded by explicit applicability guards (`§6`).
2. **One core, three first-class surfaces**:
   - **MCP Server + Skills (`openhull[mcp]`)** — primary interface for external frontier AI agent harnesses.
   - **CLI + YAML taskbooks** — reproducible scripting, batch runs, and CI contract.
   - **Offline Local Web GUI (`openhull gui`)** — lightweight Three.js 3D + 2D Canvas/SVG workbench sharing workspace state with MCP and CLI.
3. **No brittle custom agent harness**: Complex planning, multi-turn exploration, and pedagogical dialogue live in the user's external AI harness driving MCP tools; OpenHull never embeds a second fragile tool-calling orchestrator inside its GUI or core.
4. **Dual modes without code forks**: `teaching` (zero-to-shipbuilder walkthroughs, live 3D ↔ 2D highlighting, textbook calculation books) and `engineering` (compact batch payloads, multi-ship workflows, production CAD/audit deliverables) consume the exact same validated solvers.

---

## 2. Five-Layer Architecture

```mermaid
flowchart TD
    subgraph L4["Layer 4: Invocation & Visualization Surfaces (Thin Shells)"]
        MCP["MCP Server + Skills (AI Harness Primary Interface)"]
        CLI["CLI + YAML Taskbooks (Batch / Scripting / CI)"]
        GUI["Offline Local Web GUI (Three.js 3D + 2D Canvas + Read-only Q&A Sidebar)"]
    end

    subgraph BUS["Shared Local Workspace Bus"]
        WS["Workspace Session (hull_id Handles + Snapshots + Live Refresh Events)"]
    end

    subgraph L3["Layer 3: Deliverable Engines"]
        LINES["Multi-View Lines Plan Layout Engine (DXF / SVG / Title Blocks)"]
        CADEX["CAD Exchange (Multi-Patch IGES 128 / STEP / Watertight STL / CSV)"]
        CALC["Textbook Calculation Book Engine (Markdown / HTML / LaTeX)"]
    end

    subgraph L2["Layer 2: Naval Architecture Solvers"]
        HYD["Hydrostatics & Arbitrary-Attitude Equilibrium (Stage 0-3)"]
        STAB["Intact / Damage Stability & Cross Curves"]
        COMP["3D Compartments, Tanks, Sounding & Loading Conditions"]
        STR["Longitudinal Hull-Girder Strength (Shear Q, Bending M, Section Modulus)"]
        HYDRO["Resistance, Propulsion, Seakeeping & Basic Maneuvering"]
        OPT["Parametric & Geometric Multi-Objective Optimization"]
    end

    subgraph L1["Layer 1: 3D Hull Geometry Kernel"]
        HM["HullModel (Multi-Patch NURBS P(u,v) + Feature/Crease Curves + Symmetry)"]
        LEGACY["OffsetsTable & OffsetSurface (v1.x Monotone Adapter)"]
        MESH["HullMesh & Plane-Intersection Slicer (Stations / Waterlines / Buttocks / Diagonals)"]
        OPS["Geometry Ops: C1 Import / C2 Fit / C3 3D FFD / C6 Templates / Unfolding"]
    end

    subgraph L0["Layer 0: Constitution & Verification Bedrock"]
        SPEC["ShipSpec & Unit-Checked Dataclasses (SpecValidationError)"]
        GUARD["§5 Formula Whitelist Registry + §6 Guard Refusals + AuditTrace"]
        LADDER["3-Tier Verification Ladder (Analytical -> Dual-Path -> Real Ships)"]
    end

    MCP <--> WS
    CLI <--> WS
    GUI <--> WS
    WS --> L3
    WS --> L2
    WS --> L1
    L3 --> L2
    L3 --> L1
    OPS --> HM
    LEGACY --> HM
    HM --> MESH
    MESH --> L2
    HM --> L2
    L1 --> L0
    L2 --> L0
    L3 --> L0
```

---

## 3. Core 2.0 Data Contracts

### 3.1 Geometry Evolution: `OffsetsTable` → `HullModel` (Stage 2 Target)

In `v1.11.0`, `OffsetSurface` (`src/openhull/surface.py`) fits a single bicubic surface over an `OffsetsTable` grid where $x$ depends strictly monotonically on $u$ and $z$ on $v$ — effectively a single-valued heightfield $y(x, z)$. That assumption prevents clean modeling of bulbous bows, tunnel sterns, sharp chines, overhangs, asymmetric hulls, or multihulls.

OpenHull 2.0 generalizes geometry into a **backward-compatible `HullModel`** (built from open NURBS/CAGD mathematics; `OffsetsTable` converts cleanly into a single smooth patch):

- **`SurfacePatch`**: Full 3D parametric NURBS patch $P(u, v) = (x(u,v), y(u,v), z(u,v))$ with knot vectors, degrees, control net, weights, and optional trim/boundary tags. Multiple patches assemble watertight hulls (e.g., main hull, bulbous bow, transom, skeg, demihull, superstructure).
- **`FeatureCurve`**: Explicit topological curves with continuity flag (`C0` crease/knuckle vs smooth `C2`) for `keel`, `stem`, `stern`, `chine`, `sheer`, `transom`, and `flat_of_bottom` / `flat_of_side`.
- **`SymmetrySpec`**: `"port_starboard"` (default half-hull mirrored across $y=0$), `"none"` (asymmetric hull), or `"multihull"` (demihull lateral offset & bridge clearance).
- **`HullMesh`**: Sealed, consistently oriented outward boundary triangulation (starboard, port mirror, bottom/transom/stem/deck caps) shared by `intersections.py` (arbitrary plane slicing), `attitude.py` (arbitrary trim/heel polyhedron clipping), CFD watertight STL export, and Three.js rendering.

### 3.2 Shared Local Workspace & Lightweight Handles (`Stage 1` Target)

Passing thousands of 3D control points or mesh vertices through CLI stdout or LLM tool calls is slow, fragile, and wastes context tokens.

- **Handle Lifecycle**: Creating, importing, or transforming a hull registers an immutable state snapshot in the local Workspace under a lightweight string ID (`hull_id`, e.g., `"jbc_design_01"` or `"ship93m_rev2"`).
- **Compact Payloads**: MCP tools accept and return handles (`hull_id`, `case_id`), bounding-box summaries, KPI metrics, refusal reasons, and artifact file paths (`DXF`, `IGES`, `HTML`, `MD`).
- **Live GUI Sync**: Mutations to the active workspace emit lightweight state-change events (`SSE` / `WebSocket`) so an attached `openhull gui` instance updates 3D viewports, 2D lines, and hydrostatic plots immediately.

### 3.3 `AuditTrace` & Dual-Mode Output Contract (`Stage 1–4` Target)

Every physics or engineering result attaches structured `AuditTrace` records so no quantity is ever a black box:

```json
{
  "step_id": "initial_stability.gm",
  "algorithm_id": "ship_theory_eq_4_19",
  "whitelist_ref": "AGENTS.md §5 — Ship Theory Vol.1 §4-3 Eq.(4-19)",
  "formula_latex": "GM = KB + BM - KG",
  "inputs": {"KB_m": 7.82, "BM_m": 10.77, "KG_m": 13.29},
  "result": {"value": 5.30, "unit": "m"},
  "guard_status": {"in_range": true, "band": "GM >= 0.15 m (IMO 2008 IS Code 2.2.4)"},
  "teaching_note": "Transverse metacentric height measures initial righting tendency at small heel."
}
```

- **`mode="engineering"`** emits compact numeric arrays, KPIs, guard flags, and deliverable paths.
- **`mode="teaching"`** retains full `AuditTrace` sequences, plain-language physical notes, and 2D/3D feature-highlighting coordinates for interactive study and textbook calculation books (`calcbook`).

### 3.4 Thin Local Web GUI (`openhull gui`, `Stage 1` Target)

- Served locally over loopback HTTP/WebSocket (optional thin native desktop wrapper via `openhull[gui]`); **zero cloud runtime dependency**, suitable for air-gapped shipyards and university labs.
- **Strictly presentation-only**: reads workspace snapshots and triggers core Python computations via well-defined API calls; never duplicates numerical formulas in JavaScript.
- Optional read-only Q&A / glossary sidebar inspects current `hull_id` state and `AuditTrace` text; it carries no tool-calling loop.

---

## 4. Verification & Cleanroom Discipline

Every module adheres to OpenHull's **three-tier verification ladder**:

1. **Tier 1 — Analytical Closed-Form & Guard Verification**: Exact mathematical checks on closed-form solids (boxes, wedges, cylinders) plus boundary/refusal enforcement (`SpecValidationError`).
2. **Tier 2 — Internal Dual-Path Cross-Checks**: Independent algorithms compared against one another (e.g., sectional Simpson vs. divergence-theorem signed-tetrahedron mesh clipping; IGES export/import round-trips; surface knot reproduction).
3. **Tier 3 — Benchmark & Real-Ship Anchors**: Published test hulls (`JBC`, `Series 60 / DTMB 1712`, `KCS`, `Wigley`, `Holtrop-Mennen 1982`, `NMRI MP687`, `93m` real vessel) and cleanroom black-box output comparisons against external tools.

**Cleanroom MIT Policy**: No proprietary software source code, decompiled routines, binary offsets/addresses, or copyleft (`GPL`/`AGPL`) code may enter `src/`, `tests/`, or public docs.

---

## 5. Module Inventory (Implemented vs. Planned)

### Implemented Baseline (`v1.11.0`, `src/openhull/`)

| Layer | Existing Modules | Current Role |
|---|---|---|
| **Spec & Core** | `spec.py`, `optimize.py` | Unit-checked `ShipSpec` & `SpecValidationError`, `L/B × B/T × Cb` design-space scan |
| **Design Chain** | `chains.py` | Shared `run_taskbook` entry point and its loading / propeller / hydrostatics helper closure, consumed by both the CLI and `calcbook.py`; `cli` re-exports the names so the command surface is unchanged |
| **Sizing & Weight** | `main_dimensions.py`, `weight_balance.py`, `freeboard.py`, `arrangement.py` | Bulk-carrier sizing, Norman displacement balance, ICLL-1966 Type-B freeboard, GA schematic |
| **Hull & CAD** | `geometry.py`, `linesplan.py`, `fairness.py`, `surface.py`, `iges.py`, `intersections.py`, `drawing.py` | Series 60 & analytic JBC offsets, Lackenby transform, fairness diagnostics, bicubic B-spline skin (`geomdl`), IGES-128 export/import, arbitrary plane slicing (`A`), DXF/SVG lines (`drawing.py`) |
| **Hydrostatics & Stability** | `hydrostatics.py`, `hydrostatics_chart.py`, `stability.py`, `attitude.py` *(WIP)* | Bonjean & even-keel hydrostatics, GZ curve, IMO 2008 IS Code & weather criterion, free surface; `attitude.py` (`B1` trimmed waterplane/clipping under Stage 0 completion) |
| **Hydrodynamics** | `resistance.py`, `holtrop.py`, `b_series.py`, `propeller.py`, `propulsion.py`, `seakeeping.py`, `seakeeping_bem.py` | Ayre & Holtrop-Mennen resistance, Wageningen B-series propeller & engine matching, textbook natural periods, Kwon speed loss, optional `capytaine` zero-speed RAOs |
| **Surfaces & Reports** | `report.py`, `cli/` (package), `mcp_server.py` | Chinese Markdown design report, `openhull` CLI (`run`/`check`/`optimize`/`rao`), `openhull-mcp` stdio server |
| **Shared State (Stage 1)** | `workspace.py`, CLI `hull-*` subcommands, MCP `openhull_hull_*` tools, `gui_server.py` (+ `gui_static/` vendored workbench) | `hull_id` handle ledger: immutable snapshots, replayable event log, live-refresh subscriber hooks; persisted ledger file (`openhull-workspace-v1`) carries the offsets grids; `hull-register/lines/attitude/iges` wired through CLI and MCP subprocess discipline with `mode="teaching" \| "engineering"` payloads; `openhull gui` = loopback-only local workbench (Three.js 3D + 2D lines + panels, SSE ledger watching, single-file snapshot export) |
| **Multi-Patch Kernel (Stage 2)** | `hull_model.py`, `hull_import.py`, `hull_fit.py`, `hull_mesh.py`, `hull_ffd.py`, `plate_unfold.py`, `hull_templates.py` | `HullModel` ordered patch container + `SurfacePatch` / `FeatureCurve` (C0 crease vs C2 smooth) / `SymmetrySpec` per ARCHITECTURE §3.1; the `from_offsets_table` bridge reuses the whitelisted skin so the whole pipeline keeps its numbers to the last float; C1 importers (non-uniform grid CSV, feature polylines, multi-patch IGES via `from_iges`) + C2 in-package least-squares fitter (Piegl & Tiller A9.7, declared deviation, near-interpolating regime guarded); **2.3**: multi-patch meshing (`hull_mesh.py` — in-package rational evaluator, assembled full-hull mesh over every patch and symmetry image, plane cuts chained across patches by position keys, divergence-theorem volume with watertightness refusal) + C3 FFD lattice (`hull_ffd.py`, volume-conservation anchors) + initial developable-plate unfolding (`plate_unfold.py`, drift diagnostic + area-identity anchors); **2.5**: multihull assembly, module stitching (`patch_from_offsets_skin`), C6 template mechanism (`hull_templates.py` — parent → mother-ship scale → Lackenby, six-type statistical bands BLOCKED on §5 data) |

### Planned 2.0 Modules (`Stage 1–4`, Subject to §5 Whitelist Approval)

| Stage | Target Modules | Responsibility |
|---|---|---|
| **Stage 1** | `gui_server.py` (+ static web assets), CLI/MCP updates | SSE live transport, `mode="teaching" \| "engineering"` payloads, `openhull gui`, CLI/MCP wiring for lines/IGES/attitude — the shared `hull_id` ledger itself already SHIPPED: `workspace.py` (handles + immutable snapshots + replayable event log) |
| **Stage 2** | `hull_model.py`, `hull_import.py`, `hull_fit.py`, `hull_mesh.py`, `hull_ffd.py`, `plate_unfold.py`, `hull_templates.py` | Multi-patch 3D NURBS & crease topology, C1 non-uniform offsets/chine/IGES import, C2 least-squares fitting, multi-patch meshing + plane cuts, C3 3D FFD, developable plate unfolding, multihull + module assembly, C6 parametric template mechanism, multi-ship-type dimension statistics (`ship_types.py`, §5 entry 2026-11-29: 林焰《船舶设计原理》§4.3 bands/formulas, advisory fit reports) |
| **Stage 3** | `compartments.py`, `loading.py`, `damage.py`, `strength.py`, `maneuvering.py`, lines layout upgrade in `drawing.py` | Arbitrary equilibrium (`B2`), 3D tanks/sounding, loading cases, deterministic damage stability, longitudinal `Q(x)`/`M(x)`/section modulus, Savitsky/multihull resistance & Clarke/Kijima maneuvering, multi-view CAD drafting + CFD STL batches |
| **Stage 4** | `calcbook.py`, `examples/curriculum/` | Structured `AuditTrace` calculation books (`HTML`/`MD`/`LaTeX`), interactive beginner curriculum & cleanroom benchmark scoreboard (`BENCHMARKS.md`) |
