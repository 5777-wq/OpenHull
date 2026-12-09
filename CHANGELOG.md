# Changelog

All notable changes to OpenHull are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/); versioning
is semantic (MAJOR.MINOR.PATCH).

## [Unreleased]

### Added

- **ITC 1969 tonnage (`tonnage`)** — the gross/net tonnage calculator
  from declared volumes: GT = K1·V with K1 = 0.2 + 0.02 lg V and
  NT = K2·Vc·(4T/3D)² + K3·(N1 + N2/10), with the convention's three
  limits (ratio ≤1, cargo floor 0.25 GT, net floor 0.30 GT) reported
  as applied.  A hull helper closes the body above the tabulated top
  waterline WALL-SIDED to the declared tonnage deck and flags how much
  of V is approximated.  This is a calculator fed by measured volumes,
  not a surveyor's tonnage measurement; the domestic-rule variant is
  refused.
- **Inclining experiment (`inclining`)** — least-squares reduction of
  a trial to GM and zG (and xG when the trim, xB and zB are supplied):
  GM = Σ(M_i·tanφ_i)/(Δ·Σtan²φ_i), zG = KM − GM, with the per-shift
  table and its scatter.  The book's Eq.(4-49)/(4-50)/(4-51) chain;
  degenerate or unphysical trial data refuse.
- **Floodable length (`floodable-length`)** — the Ship Theory 6-4
  tangent limit-damage-waterline method: the margin line is 76 mm
  below the deck at side, each tangent line gives the lost-buoyancy
  volume and centroid (Eq.6-2), and the compartment holding that
  volume under the margin-line section-area curve is solved (with
  permeability μ and an optional statutory subdivision factor F).
  Flat decks yield one horizontal tangent line; a deck sheer profile
  (Python API) yields the fan.  The upper hull is closed wall-sided to
  the declared deck, and that approximation is reported.
- **Design-loop tool surface and workbench comb** — the three new
  commands are exposed over MCP (`openhull_hull_cage`,
  `openhull_hull_curvature`, `openhull_fbm_probe`; 29 tools on main),
  and the local workbench gained a 曲率梳 toggle backed by
  `/api/hull/<id>/curvature`.  The endpoint cuts the section from the
  registered cage when one exists, otherwise from the offsets table;
  the comb is drawn in the body plan and on the station plane in 3D.
  Picking a station line (2D or 3D) refocuses the comb, and a hull or
  cage refresh invalidates it.  The page still computes nothing — every
  point comes from the Python side.
- **Offsets table → editable subdivision cage (`hull-cage`)** — a
  registered hull can now be reconstructed as a sparse, symmetric
  Catmull-Clark control cage instead of only being re-drawn.  The
  conversion samples the tabulated sections at cosine-clustered
  parameters, inverts the uniform cubic B-spline system
  (`(C[i-1] + 4 C[i] + C[i+1]) / 6` with the end controls pinned), adds
  the two centreline rows and flat-bottom/lid creases, and registers
  the cage in the workspace subdivision sidecar, so the local GUI can
  drag and refair the same hull.  On the 280 m Series 60 parent the
  default 13×9 cage reproduces the offsets with 1.03 m maximum / 0.28 m
  RMS deviation (0.6 % of B/2) and displacement within 0.83 %; a 17×11
  cage meets the AGENTS.md §4 hydrostatic gates (displacement ≤1 %,
  Cb ≤0.005, KM ≤2 %).  `--report` prints both measurements;
  `cage_deviation` / `cage_hydrostatic_report` expose them to Python.
  The original offsets table remains the validated analysis source —
  the cage is the design starting point.
- **Curvature comb (`hull-curvature`)** — a section's classical plane
  curvature is sampled on the offsets table or the cage limit surface
  and drawn as a normal comb; `--svg` writes a review sheet, `--out`
  the full points/normals/segments JSON.  The comb is a diagnostic;
  `fairness.py` remains the acceptance gate.
- **DELFTship `.fbm` container reader (`fbm-probe`)** — reads the
  envelope (magic, JPEG preview, zlib `TFreeFileBuffer` stream) and its
  fixed metadata (version 9, type marker 311/216, source path,
  printable project strings), and can write the preview and the
  decompressed stream.  The geometry/entity block is explicitly not
  decoded yet (dossier D.5), so this is a read-only inspection step,
  not a hull importer.

### Changed

- **Design chain extracted from the CLI (`openhull.chains`)** — the
  first step of the CLI package split: `run_taskbook` and the 20-symbol
  helper closure it uses (task-book loading, schema refusal, propeller
  sizing, hydrostatics rows) moved verbatim to `chains.py`; all 20
  definitions are byte-identical to the previous `cli.py`. `cli`
  re-exports the same names, so `openhull.cli.run_taskbook` /
  `run_captured` keep working, while `calcbook` now imports
  `chains.run_taskbook` instead of `cli.run_taskbook` — the reverse
  dependency that would have become an import cycle once `cli` turns
  into a package. No numerical or behavioural change; the 922-test fast
  lane and the full suite pin it.
- **CLI is now a package (`openhull.cli`)** — `cli.py` became
  `cli/__init__.py` with a `cli/__main__.py`, so both the
  `openhull.cli:main` console entry point and `python -m openhull.cli`
  (the MCP server's subprocess path) keep working. Inside the package
  the 68 relative imports were rebased one level (`from .x` →
  `from ..x`), and the lazy `write_tradeoff_chart` export now resolves
  `..optimize` instead of `.optimize` — the one behaviour the MCP
  optimize test caught before the suite ran. Pure move otherwise; the
  fast lane and the full suite pin it.
- **Statutory commands moved to `cli/statutory.py`** — the `tonnage`,
  `inclining` and `floodable-length` handlers moved verbatim (3/3 AST
  segments identical to the package `__init__`); the dispatch table
  imports them after the shared JSON emitter and hull-context helpers
  are defined. No behaviour change; 40 targeted tests and the 922-test
  fast lane pin it.
- **Performance commands moved to `cli/performance.py`** — the
  `mercier-savitsky`, `manoeuvring` and `energy-efficiency` handlers
  moved verbatim (3/3 AST segments identical to the package
  `__init__`); they import the chain-level `_path` /
  `_load_yaml_mapping` helpers and the package JSON emitter. No
  behaviour change; 43 targeted tests and the fast lane pin it.

### Fixed

- **CLI stdout is UTF-8 regardless of the Windows locale** — the
  process-boundary JSON contract broke on Chinese Windows: the child
  encoded a character such as the em dash as cp936 (`0xA1…`) while a
  UTF-8 caller decoded the pipe, so `run --json` stopped being valid
  JSON at byte 153.  `cli.main` now reconfigures stdout/stderr to
  UTF-8 at entry (the in-process `run_captured` wrappers were already
  UTF-8), and a new test forces `PYTHONIOENCODING=cp936` so the
  guarantee is pinned on every platform.  Found by the 2026-12-08
  third-party review (P0-1).
- **Atomic workspace save** — `Workspace.save` writes a sibling
  temporary file and `os.replace`s it, so a crash or a concurrent GUI
  save cannot leave a truncated ledger that refuses to load (review
  P1-3).  A simulated replace failure leaves the old bytes intact and
  no `.tmp` sibling behind.  The CI workflows also gain a pinned ruff
  job and a 45-minute pytest timeout (review P1-2/P0-2 first step).
- **Review follow-up (2026-12-08 report)** — `.gitattributes` pins the
  worktree to LF (the index was already LF; this stops Windows editors
  from producing phantom whole-file diffs), the duplicate `ci.yml` is
  merged into `tests.yml` (the matrix `python-version` is now wired to
  setup-uv, the official-index env keeps runners working until the
  lockfile is regenerated, ruff stays a job), `tool_fbm_probe` exposes
  `timeout_s` like every other tool, and `docs/mcp.md` marks the six
  main-only tools with † and states 23 released / 29 on main.
- **Chinese whitelist completed (review round 4)** — `AGENTS_zh.md` §5
  gains the three sections that had been left untranslated (deterministic
  damage stability, the geomdl lines-plan skin, longitudinal strength),
  so the dangling “see the 2026-10-05 entry” references now resolve and
  the Chinese and English section lists match (25 each).  The tonnage
  `K2 = 0.2 + 0.021 lg Vc` has NO hidden cap — Vc = 60 000 m³ gives
  0.300341, not 0.3 — and a test pins it; VALIDATION now gives the hand
  path for the inclining and floodable figures so the Series 60 values
  are not read as independent anchors.
- **Lines-plan fairing (table-only drawing path)** — station sections
  are now chord-length-parameterised curves instead of
  height-over-half-breadth single-valued curves.  A parallel midbody
  holds the same half-breadth over many metres of height, so the old
  fairing dropped every repeated point and truncated the midbody
  section at z = 4.13 m (Series 60 parent) instead of drawing it to the
  top tabulated level; bulbous or flared sections that cross one
  half-breadth twice lost a branch.  Buttock heights are read off the
  same fair section, and buttock runs are split at NaN gaps instead of
  collapsing the whole line.  DXF offsets are sampled at ≤ 0.5 m chord
  and carry an ISO layer line-weight hierarchy (DWL 0.50 mm, sections
  0.25, waterlines/buttocks 0.18, grid 0.09); the PNG sheet gets the
  same hierarchy, and the engineering DXF export (cad_layout) snaps
  its layer widths to the ISO series with `$LWDISPLAY` on.  The
  table-only DXF golden was regenerated with the change
  (`test_a9_legacy_dxf_bytes_unchanged`).
- **Lockfile moved to the official PyPI index; ruff pinned in `dev`** —
  `uv.lock` recorded 1 303 Tsinghua mirror download URLs, so a clean
  checkout outside that network depended on a third-party mirror
  staying up.  Regenerated with
  `UV_INDEX_URL=https://pypi.org/simple uv lock`: zero mirror strings,
  79 official registry records.  `ruff==0.17.6` now sits in the dev
  dependency group, so local and CI lint use the same version from the
  lockfile (CI no longer fetches `uvx ruff@0.17.6` ad hoc), and the
  workflow runs `uv sync --frozen` / `uv run --frozen` so a lockfile
  that disagrees with `pyproject.toml` fails the build instead of being
  silently refreshed.  CONTRIBUTING records the regeneration command
  and the mirror-override rule (never `uv lock` through a mirror).
- **Test-suite wall time and hang protection** — the review-round-5
  chart-degradation test ran the default 192-point optimize grid to
  check an invariant that does not depend on the grid: 138.07 s for one
  test, now 0.14 s with a one-candidate grid and the same assertions.
  `pytest-timeout` caps fast tests at 120 s (the fast lane's slowest
  unmarked test is ~13 s) and the 19 `slow`-marked tests at 600 s, so a
  hung GUI wait or subprocess pipe fails the job instead of consuming
  the 45-minute CI budget, while a healthy 63 s test on a slow 2-core
  runner is not mistaken for a flake.  The 19 tests measured at ≥8 s
  carry the `slow` marker: `uv run pytest -m "not slow"` runs the other
  922 as the local fast lane (922 passed / 0 skipped in 373.12 s on a
  host carrying the private JBC archive), and CI keeps the full suite —
  the marker is a local loop, not a coverage reduction.
- **The MCP surface was never exercised in CI** — every workflow
  revision installed only `--extra seakeeping`, so the 8 tests behind
  the optional `mcp` extra were skipped on every push from the first
  version; they ran only when a maintainer happened to have `mcp`
  installed by hand. The lockfile cleanup exposed the hole: the suite
  reported 941 total but 933 passed + 8 skipped. CI now installs
  `--extra seakeeping --extra mcp` and runs `pytest -q -rs`; the two
  MCP test files go from 40 passed + 8 skipped to 48 passed; the full
  suite is 941 collected in 604.28 s — 941 passed / 0 skipped where the
  private JBC IGES archive is available locally, and 931 passed +
  10 skipped on CI, where those ten archive-gated tests skip by design
  (the archive is a private asset and stays out of the repository).
  CI reports the three counts separately instead of one ambiguous
  total (review round 6, items 15 and 16; the CI-condition count is
  pinned in round 7, item 17).

## [1.12.0] - 2026-12-05

The 2.0 blueprint's Stage 0–4 all land in this release: the project
moves from a single-hull bulk-carrier chain to a shared-workspace,
multi-type, multi-patch platform with a local workbench, engineering
deeper water and a teaching academy — plus the IMO energy-efficiency
indices.

### Added

- **Stage 0 — cleanroom governance** — trimmed-waterplane attitude
  module reworked against a box/wedge analytic anchor set; vocabulary
  neutralised to classical computational-geometry sources.
- **Stage 1 — shared workspace, dual-mode surfaces, local web GUI** —
  a `hull_id` ledger with SSE hot refresh, `mode="teaching" |
  "engineering"` on CLI and MCP, and an offline Three.js workbench
  (3D hull, 2D three-view lines, hydrostatic/stability panels,
  one-click single-file HTML 3D snapshot).
- **Stage 2 — multi-patch 3D hull kernel** — `HullModel` (NURBS
  patches, chines, mirror, backward-compatible with `OffsetsTable`);
  C1 importers (non-uniform CSV/JSON/TXT, scattered station points,
  multi-patch IGES-128); C2 sparse least-squares B-spline fitting; C3
  B-spline FFD deformation; C6 parametric templates for six hull
  families; 24-type principal-dimension statistics with
  owner-approved textbook sources; hard-chine plate unfolding;
  multi-patch seam diagnosis, T-junction splitting, zipper stitching,
  planar capping and unstructured mesh slicing.
- **Stage 3 — engineering deeper water** — B2 arbitrary floating
  attitude (draft + trim + heel, dual-path cross-check); true 3D
  compartments, capacity and sounding tables; standard loading
  conditions with corrected initial stability; deterministic damage
  stability by the lost-buoyancy method with the book's damage
  criteria; hull-girder longitudinal strength (still-water integrals,
  IACS/CCS rule wave bending, midship-section modulus checks); KN
  cross curves; Mercier-Savitsky transition-craft resistance from the
  1973 primary source; Nomoto K/T manoeuvrability (derivatives forward
  chain, measured inverse chain, explicit refusal for dimensions
  alone); watertight CFD STL batch export with parametric
  Cb/LCB/scale variants; ISO A3/A2/A1 multi-view CAD lines layout
  (12 layers, vector SVG, native vector PDF, optional ODA/AutoCAD
  DWG bridge).
- **Stage 4 — teaching academy and calculation book** — a unified
  `AuditTrace` and `openhull calcbook` engine (Markdown / offline
  standalone HTML / LaTeX, step-level JSON); the GUI teaching academy
  (five guided levels, 3D↔2D linked highlighting, KG capsize
  sandbox, term cards); five curriculum lab packs under
  `examples/curriculum/` and the public `BENCHMARKS.md` scoreboard.
- **Catmull-Clark crease subdivision kernel** — `subdiv_hull.py`
  implements DeRose-Kass-Truong crease rules in a cleanroom,
  port/starboard mirror watertight, with discrete Gaussian curvature
  and Laplacian fairness metrics, three presets (`subdiv_chine`,
  `subdiv_bulbous`, `subdiv_barge`) and a `hull-subdiv` CLI/MCP
  entry that delivers vector PDF/DXF/SVG and watertight STL directly.
- **Local workbench upgrades** — file import (grid CSV, scattered TXT,
  multi-patch IGES, subdiv JSON), in-viewport control-net sculpting,
  curvature-fairness heat map, and one-click PDF/DXF/SVG/STL export.
- **IMO energy efficiency (`openhull.energy_efficiency` /
  `openhull energy-efficiency` / MCP `openhull_energy_efficiency`)** —
  EEDI and EEXI attained-vs-required values
  (MEPC.364(79) §2.1 and MEPC.350(78) §2.1; the two guidelines share
  one formula skeleton, so a single kernel serves both) plus the
  annual CII A–E rating (MEPC.352(78) G1, MEPC.353(78) G2,
  MEPC.354(78) G4, MEPC.338(76) G3, MARPOL Annex VI Reg 28).  Every
  coefficient table — C_F (9 fuels), EEDI reference lines a/b/c, CII
  reference lines a/c with their capacity clamps, X/Y reduction
  factors, Z factors 2023–2026, dd rating vectors — was transcribed
  from the seven IMO resolution PDFs (downloaded from the official
  IMO CDN on 2026-12-05, page anchors quoted in the AGENTS.md §5
  entry) and whitelisted in AGENTS.md §5 before implementation.
  Declared refusals: GT-capacity ship types (no GT chain), CII for
  2027–2030 (Z not yet set by the Organization), required EEDI/EEXI
  for ship types whose Reg 24/25 rows are not transcribed,
  diesel-electric/turbine/hybrid arrangements, dual-fuel f_DFgas.
  The task book takes an optional `energy:` block (MCR, SFC, fuel,
  auxiliary power, annual fuel and distance); without it the run
  payload and the report are identical to v1.11.0.  MCP tool
  surface: 23 tools.

### Changed

- Core performance: lazy module loading, in-process MCP CLI dispatch
  and smoother GUI rendering.
- The MCP tool surface grows from 5 to 23 tools across the four
  stages (hull handles, templates, models, FFD, unfolding, KN,
  loading, damage, strength, STL, transition resistance,
  manoeuvrability, subdivision, calculation book, energy efficiency).

### Fixed

- Blueprint overlaps, legend collisions and the offsets band on
  A3/A2/A1 sheets; bulbous-bow profile and multi-island station deck
  lines now close cleanly (150 dpi visual verification on four
  sheets).
- Eight review findings across Stage 2/3, each reproduced before the
  fix (mirror volume, mesh grid shape, draft exponent transcription,
  fake developability, beam shrinkage, keel-line semantics,
  zero-width waterplane guard, MCP write sentinels).

## [1.11.0] - 2026-10-12

### Added

- **IGES export of the offsets skin (`openhull.iges`)** — the
  lines-plan quick win's increment 2: `save_skin_iges()` writes the
  fitted surface as one spec-complete IGES entity 128 (Rational
  B-Spline Surface) in SHIP COORDINATES (X from AP, Y = moulded half
  breadth, Z above keel; metres), so Rhino / FreeCAD / MAXSURF can
  open the hull directly.  The header layout was pinned against the
  OFFICIAL NMRI JBC IGES file and the IGES defining relations
  (N = K - M + 1, A = N + 2M); the reader accepts spec-complete and
  Rhino-style short headers (the JBC file omits the last flag and
  writes N1/N2 = 0 for the reader to derive).  geomdl 5.x ships no
  IGES exchange — the writer and reader here are hand-rolled on the
  public standard, ~270 lines.
- 6 new tests (`tests/test_iges.py`): round-trip (the rebuilt surface
  reproduces the offsets table to 1.7e-13 m), axis assignment and
  unit weights, fixed-column structure (80-column lines, S/G/D/P/T
  order, terminate counts), and — when the archived file is present —
  the OFFICIAL JBC file: all 45 entity-128 surfaces rebuild, the
  first surface's hand-decoded header values pinned exactly.
- Known declared limitation: the JBC file's control-net bounding box
  (≈1.1 × 0.6 × 7.7 m against the published 280 m ship) does not
  match the full-scale ship — scale/axis semantics of that
  particular export are NOT anchored here; the CAD-side visual
  acceptance is the owner's check, deferred to the 93 m sea trial.

## [1.10.0] - 2026-10-05

### Added

- **Lines-plan surface skin (`openhull.surface`, the lines-plan quick
  win)** — the drawing-grade route to fair lines plans: fit a bicubic
  (degree 3x3) interpolating B-spline surface through the tabulated
  offsets grid, then RE-CUT the dense stations and waterlines from
  that skin — the lines plan becomes a projection of a smooth surface
  instead of PCHIP-connected sparse points (the way commercial tools
  draw them).  The engine is geomdl (MIT, NURBS-Python), added as a
  core dependency under the capytaine/ezdxf precedent — it supplies
  geometry only and replaces no whitelisted formula (AGENTS.md §5
  entry, 2026-10-05; the hand-transcribed NURBS Book route stays
  deferred until the book is legally obtained).  Physical-coordinate
  re-sampling goes by bisection on the surface's own x(u)/z(v)
  (geomdl parameterises non-uniformly; x depends only on u, z only on
  v — probe-verified to 1e-15).  Anchors: knot reproduction (5e-14 m
  on the packaged Series 60 parent, gate 1e-6·B/2) and the
  hydrostatics round-trip (the dense re-cut at x2/x4 grids keeps
  displacement volume within +0.003 %/+0.015 %, Cb ±0.005, LCB
  ±0.05 %Lpp, KM within 1 % — the skin does not change the ship).
  Simpson parity survives densification (odd in, odd out); negative
  cubic undershoots at the zero rows are clipped and declared.  New
  `curvature_report()` adds sampled plane-curve curvature diagnostics
  per waterline (classical κ = |y''|/(1+y'²)^{3/2}, declared in the
  same §5 entry) — a diagnostic only; the task-2.6 difference-based
  `check_fairness` remains the acceptance gate.
- Drawing: dense skins feed `draw_lines_plan` /
  `save_lines_plan_dxf` unchanged through
  `raw_offsets_for_drawing()` (the `fractions` key the drawing layer
  already documented); waterline labels are THINNED to at most nine
  on dense grids and moved to the waterlines' bow ends so they fan
  out instead of stacking at the deck edge (visual-judge verified).
- Example: `examples/lines_plan_series60_dense.png/.dxf` — the same
  Series 60 parent, tabulated (25x8) next to skinned-and-re-cut
  (41x53).
- 9 new tests (`tests/test_surface.py`): both anchors, sparse-grid
  and interval guards, Simpson parity, dead-row skip, injected
  unfairness detection, drawing-chain integration.

## [1.9.0] - 2026-10-05

### Added

- **Selectable resistance method (`performance.resistance_method`)** —
  the constitution §8 registry pattern (v1.8.0's `hull_form.parent`)
  realised for effective power: the task book selects `ayre` (the
  default — the pre-1.9 chain, byte-identical, pinned by the rest of
  the suite) or `holtrop_mennen`, the v1.5.0 page-verified library
  module, now wired behind the registry dispatcher
  `chain_effective_power()`.  The Holtrop path keeps the run's
  ONE-waterline discipline (the same declared / 1.025·Lpp LWL the
  propeller factors use), converts the balance displacement on
  1.025 t/m³ seawater, enforces the registered applicability band
  (Fr ≤ 0.55 on LWL — refused, never extrapolated), and surfaces every
  substituted zero (appendage / transom / bulb / c_stern / Cb on LWL)
  in `propeller_design.resistance.defaults_applied` — never silent.
  The run summary carries a `resistance` provenance block (method /
  citation / applicability / defaults / P_E / method detail); the
  Ayre-only C0-family diagnostics and the Admiralty corridor are
  declared skipped on a holtrop run instead of pretending.  The
  design-space scan keeps its Ayre internals (per-candidate balance,
  band guards, reference classification) and REFUSES a holtrop_mennen
  task book naming the scan's reason, rather than silently running a
  different method than the one declared.  Unknown ids are refused
  naming the registry (the v1.8.0 contract).
- 11 new tests (`tests/test_holtrop_chain.py`): registry provenance,
  both dispatcher identities (ayre == the pre-1.9 call verbatim,
  holtrop == the module call verbatim), the Fr guard, unknown-id
  refusal, chain summary blocks on both methods, the TB-001
  refusal-shape pin (the JBC service speed sits below the Ayre
  speed-length band — the declared demo refusal, unchanged), and the
  scan refusal.
- Example task book `examples/taskbook_bulk_carrier_holtrop.yaml`
  (TB-001H).
- §5 whitelist unchanged: no new formulas — the Holtrop-Mennen entries
  date from v1.5.0; the Fr ≤ 0.55 band is registry applicability data
  travelling with the refusal (AGENTS.md §6 discipline).

## [1.8.0] - 2026-10-04

### Added

- **Selectable parent hulls (`hull_form.parent`)** — the constitution
  §8 registry pattern realised for the mother hull: the task book
  selects between `series60_digitised` (the packaged DTMB 1712 Table 7
  digitisation — the default, byte-identical to the pre-1.8 chain) and
  the analytic JBC-family parent `jbc_analytic` (declared in §5 as a
  CONSTRUCTION, not a book formula: taper-form build with the (p_a,
  p_f) Simpson fit pinned to the task-book Cb, plus declared JBC
  anchor defaults).  Applicability travels with the registry as data
  (Series 60 Cb ≈ 0.60–0.80; JBC family Cb ≈ 0.80–0.87); unknown ids
  are refused naming the registry.  The analytic parent's Cm/LCB take
  new optional `hull_form` keys and its KM target is the task book's
  OWN KG + GM when both are present — anything not pinned falls back
  to a JBC anchor default that is SURFACED in
  `parent_hull.defaults_applied`, never applied silently; without a KM
  anchor the wall-sided base form (k = 0) is built and KM is measured,
  not tuned.  All three hull-building call sites (run / rao /
  design_space_scan) pass the selection through; the run summary
  carries a `parent_hull` provenance block and `hull_source` is now
  registry-driven.  Example task book
  `examples/taskbook_bulk_carrier_jbcparent.yaml` (TB-001J).
- 12 new tests (`tests/test_parent_hull.py`): registry provenance,
  both refusal paths, Cb/LCB/KM anchors on the analytic parent
  (KM 18.57 m vs the 18.59 m anchor, ±2 % gate), the JBC-anchored
  chain run (volume −0.80 % vs the NMRI 178,369.9 m³, Cb +0.0001),
  scan-path integration, and default-path identity.

### Fixed

- docs/quickstart-zh.md: the Kwon speed-loss entry still said "CLI
  integration on the roadmap" — wired since v1.3.0; rewritten and a
  hull-form selection section added.

## [1.7.0] - 2026-10-03

### Added

- **MCP server surface (`openhull[mcp]`, optional extra)** — the
  agent-native invocation path the constitution §8 "agent-facing
  contract" promised: a stdio MCP server (`openhull-mcp`) whose five
  tools (`openhull_version` / `openhull_check` / `openhull_run` /
  `openhull_optimize` / `openhull_rao`) shell out to
  `python -m openhull.cli` in a child process and return the CLI's
  JSON stdout contract verbatim — no numerics touched, the SDK is
  imported lazily (importing the module never requires the extra),
  and the toolchain disciplines (whitelist provenance, refusal
  guards, "report, never decide") carry over unchanged.  A resource
  `openhull://taskbook-template` serves the JBC-anchored task book
  (byte-pinned to the canonical example).  Registration snippets for
  Codex, ZCode, Claude Desktop and generic MCP harnesses (DeepSeek
  et al.): `docs/mcp.md`.  14 new tests (473 total), including the
  cross-process spawn pin and both refusal paths — a band-edge
  predicted refusal stays `ok=true` with `refusal_predicted`, a
  validation refusal (40 kn on a full-form hull) surfaces `ok=false`
  with the stated reason in `stderr_tail`.

- **The load-line freeboard check is wired into `run`** (task 1.6
  discharge; library-complete and validated since v0.1.0, previously
  reachable only as a library call): the chain now computes the type-B
  summer minimum per Lin Yan Table 3-9 + the five corrections on the
  BALANCE dimensions and reports it in the summary JSON
  (`freeboard`, with a declared `skipped` state outside the 24–365 m
  table range), the console, and report section 1.  The report/JSON
  numbers use the balance calibre (one-design-draft rule); the
  module-level VALIDATION anchor row (L 280 / Ds 25 / T 16.5 →
  6,555.8 mm minimum, PASS, 1,944 mm margin) is re-pinned.

### Changed

- **Static-check gate** (round 9 read-through follow-up): `[tool.ruff]`
  + `[tool.pytest.ini_options]` (marker registration) land in
  pyproject.toml.  The first pass over src+tests surfaced 89 findings —
  all dispositioned: 1 forward-reference slip in the new shared
  propeller helper, 2 except-clause hygiene fixes (`from error`), a
  dead DOF-order list in the BEM layer replaced by an explicit
  Heave/Roll/Pitch membership guard, dead stores and unused imports
  removed, blind `pytest.raises(Exception)` tightened to
  `SpecValidationError`, and `zip`-without-strict recorded as a policy
  ignore (converting 38 numeric-chain sites is a behaviour change,
  not a lint batch).
- **Duplicate-code extraction** (round 9 follow-up, all behaviour-
  preserving): the two optimum-propeller engines share one
  scan+golden-section skeleton (`propeller._max_eta_over_j`); the
  three even-keel draft bisections of stability.py share
  `_even_keel_draft_of`; the three DTMB Table-7 CSV loaders of
  geometry.py share `_read_dtmb_table`/`_station_xi`; magic numbers
  named (`METRIC_HP_TO_KW` with the book citation, seawater density
  via `SEAWATER_DENSITY`); trivia (stale "33 waterlines" comment,
  `Tuple3` used-before-definition, `__import__` leftovers) cleaned.

### Fixed

- **Read-through round 9 (2026-09-30, full-source review)** — six
  findings from an independent read of all 23 modules, each with a
  regression test; details in VALIDATION item 33:
  - **R9-1 (A)** the wetted surface of the Holtrop 5-38 auxiliary
    chain (propulsion module) was transcribed with a linear Cm; the
    book prints sqrt(Cm) (vol. 2, p.59, rendered-scan re-check — the
    2026-09-21 page pass missed the radical), agreeing with the 1982
    paper and the independent holtrop module.  Corrected to the
    printed form; a cross-module identity test pins
    S(propulsion) = S(holtrop); the DTMB 1712 anchors re-measured
    inside their declared bands (item 14 correction note).
  - **R9-2 (A)** Ayre table 7-7(a) row 0.60 / column 1.2 = 1.0: the
    book itself prints 1.0 (vol. 1, p.305, rendered-scan re-check)
    where the 0.50–0.58 plateau rows print 1.6 — a suspected misprint
    in the SOURCE, kept as printed per the charter; declared at the
    table and in AGENTS §5, frozen by a transcription-fidelity pin.
  - **R9-3 (B)** the optimum-propeller engines' fallback unpacked a
    bare eta_o float when the converged midpoint is infeasible (a
    low-probability TypeError crash path); it now falls back to the
    best feasible candidate tuple, and the dead retry line is gone.
  - **R9-4 (B)** the `optimize` task-book parsing bypassed the input
    contract (raw `int()`/`float()`, and `rpm or 127.0` — the OH-04
    falsy-0 pattern on the scan path); every number now goes through
    `_number`, blade counts must be integral, and rpm ≤ 0 is refused
    instead of silently defaulted.
  - **R9-6 (B)** documentation drift: the cli.py docstring claimed the
    CLI writes no files (false since the report/chart flags landed);
    the README (zh+en) install tag was pinned @v1.4.0 with 440 tests
    and a 1.4.0 citation — synced to v1.6.0 / 451 tests / 1.6.0.

### Changed

- **R9-5 (B)** the propeller diameter-retry loop, previously
  duplicated between the CLI run and the design-space scan (the
  two-calibres-of-one-quantity class that produced the v1.0.4/1.0.5
  scan defects), is extracted to
  `openhull.propeller.design_propeller_with_diameter_retry`; both call
  sites are rewired and the waterline calibres stay with their owners
  (run: declared LWL or 1.025*Lpp; scan: 1.025*Lpp per candidate).

## [1.6.0] - 2026-09-28

### Added

- **Hard-draft scan mode** (round-8 backlog): with
  `draft_is_hard: true`, `optimize` sweeps L/B x Cb and SOLVES B/T per
  candidate (the R2-A bisection, +-1 cm) - the scan's feasibility map
  and the single-point `run` finally live in the same design space
  (v1.4.0 refused the combination).  The B/T grid axis must be pinned
  to one value; the solved B/T lands in every row and the scan
  summary declares the mode.  Unreachable candidates are recorded as
  `hard_draft` refusals with the endpoint numbers.  The weather
  default in hard mode derives from the hard balance's freeboard.
- The grid-axis parser accepts a pinned single-value axis
  (`lo:lo:1`), used by the hard-draft scan.

### Changed

- The resistance registry and module docs no longer describe
  Holtrop-Mennen as "awaiting the source paper" (stale since v1.5.0).

## [1.5.0] - 2026-09-28

### Added

- **Holtrop-Mennen (1982) effective-power method** (round-8 backlog:
  the registered section-3.1 placeholder discharged).  The source
  paper was located on a public university mirror, archived with the
  1984 re-analysis, PAGE-VERIFIED against rendered images, and the
  section-5 whitelist amended BEFORE coding (f61578d).
  `openhull.holtrop` implements the full resistance chain - form
  factor, wetted area, ITTC-1957 friction, appendages, wave
  resistance with the humps term, bulb and transom pressure
  resistances, correlation allowance - as a LIBRARY module for
  validation and cross-check (deliberately not wired into the default
  chain yet; the Kwon library-first pattern).  Acceptance anchor: the
  paper's own section-5 worked example reproduces with ZERO declared
  defects - all twenty printed quantities (S, 1+k1, CF, iE, m1, m2,
  lambda, CA, RF, RW, RB, RA, Rtotal 1793.26 kN, PE 23063 kW, ...)
  pinned by tests/test_holtrop.py.

### Changed

- **JBC-band external anchor declared OPEN**: the Tokyo 2015 EFD
  tables (workshop proceedings) were not secured at implementation
  time; the planned plus/minus 10-15 % acceptance row lands when they
  are.

## [1.4.0] - 2026-09-28

### The task-book input contract (round-7 end-to-end QA)

An independent QA pass on v1.3.2 (45 probe batteries, source
read-through) confirmed the numeric chain healthy and byte-for-byte
reproducible, and located the entire gap at the INPUT layer: unknown
keys, type errors, duplicate keys and partial blocks all passed
silently or crashed.  All 16 findings dispositioned; the input
contract now exists.

### Added

- **Key whitelist with spelling suggestions** (OH-03): unknown or
  misspelled keys are refused naming the path and suggesting
  `did you mean 'kg_m'?` (case-folded) — a typo can no longer remove
  a whole report section without a trace.
- **Duplicate-key refusal** (OH-15): a strict YAML loader refuses
  repeated keys with the line number, instead of the last value
  silently winning.
- **Number coercion through `_number`** (OH-02): every task-book
  number becomes a field-named refusal instead of a bare
  `ValueError` traceback.
- **Catch-all in `main()`** (OH-02): nothing user-facing surfaces as
  a bare traceback any more; exit 1 stays exclusive to `check`'s
  predicted-refusal verdict (crash exit-1 collision removed);
  `OPENHULL_DEBUG=1` re-raises for debugging.
- **Typed chart-degrade notes** (OH-06): a dependency gap, an
  unwritable path and an unexpected failure now declare themselves
  differently — one fixed "reinstall" message for every exception was
  itself a misdiagnosis.
- **`cavitation_skipped`** (OH-05): a missing `shaft_immersion_m`
  declares the un-run check in JSON and the report, completing the
  unchecked-is-not-passed contract (the console already declared it).
- **Task-book contract tests** (OH-16): 11 tests, one per refusal,
  asserting exit code + field name + no traceback.
- **Report §5 carries the shaft power PS line** (OH-13), the
  main-engine selection input.
- **check labels statistical-constant gates** (OH-09):
  `PASS (statistical constant)` on L/B, L/D (and B/T in soft mode),
  in the console and as `by_construction` in JSON.

### Changed

- **`ship_type` is refused unless `bulk_carrier`** (OH-14): the field
  took no part in any computation, so a tanker task book produced a
  bulk-carrier design under a wrong label.
- **`optimize` refuses `draft_is_hard`** (OH-07): the scan varies B/T
  per candidate while hard mode solves it — running the scan anyway
  silently evaluated a different ship.  run/check/rao share ONE
  balance resolver.
- **Auto-created parent directories** for `--report/--json/--csv`,
  charts and DXF outputs (OH-02 #8).
- **The flagship example is documented as a real-domain refusal**
  (OH-08): TB-001 at JBC's true 14.5 kn sits below the Ayre band, so
  its power section is declined by design; README (zh+en) and the
  demo README say so up front and point at the minimal taskbook for
  the full chain.
- **demo_outputs regenerated** from the current chain (OH-10) — the
  committed CSV was 15 versions stale and carried stray stderr lines.
- **README numbers/tonnage corrected** (OH-12): 440 tests, v1.4.0,
  and the example named as a ~150,000 t deadweight Capesize (the
  "25万吨" claim was wrong).
- **AGENTS.md draft_is_hard acceptance amended** (OH-09): anchors the
  solved quantities (B/T vs JBC 2.727, draft ±1 cm) and declares the
  held-L/B calibre, instead of an L test that passed by construction.

### Fixed

- **OH-01 (P0)**: `run` without `kg_m` crashed with an
  `UnboundLocalError` although the field is documented optional —
  two initialisations sat inside the `if kg_m` block.  Documented
  behaviour restored.

## [1.3.2] - 2026-09-27

### Fixed

- **The `run` chart options are guarded like `optimize`'s** (round-6
  review): `--hydro-curve-chart` / `--arrangement-chart` used to abort
  the whole chain on a broken plotting stack — exit 1, a bare
  17-line third-party traceback, and with `--report` the primary
  deliverable was lost to an optional chart.  The round-5 guard is
  generalised to `_write_optional_chart`, shared by all three chart
  call sites: a broken stack now degrades to a declared note (stderr
  + `chart_notes` in the JSON) carrying the reinstall remedy, and the
  report always ships.
- **No phantom chart paths in outputs** (round-6 residual): a
  degraded scan listed the PNG that was never written, violating the
  v1.0.1 invariant that every file listed in `outputs` is really on
  disk.  `outputs.chart` now appears only when the chart exists; the
  declared note replaces it.  (Also removed a duplicated `return` in
  `run_taskbook`.)

### Added

- **`check` surface for missing plotting deps** (round-6, the
  zero-cost channel): one console line via `importlib.util.find_spec`
  existence probes — milliseconds, not an import; the exit-code
  contract (0 = all gates pass, 1 = a refusal is predicted) stays
  about the design only, and the hint never enters `--json`.

### Changed

- The round-5 chart tests were re-pointed at the shared helper and
  extended with the phantom-path invariant; five new round-6 tests
  pin the run-path guards and the check hint.

## [1.3.1] - 2026-09-26

### Fixed

- **Stale SKILL paragraph rewritten** (round-5 review, item 6.1): the
  FAQ entry on speed loss still said "not yet wired into `run`" — a
  v1.2.0-era residue contradicting the same file's v1.3.0 section.
  Agents copy SKILL.md verbatim, so the contradiction mattered.
- **The `optimize` chart degrades to a declared note** (item 6.2):
  a broken optional plotting stack used to surface as a bare
  third-party traceback; the chart call now catches it, prints a
  declared note, records `outputs.chart_note` in the scan summary,
  and the CSV/JSON products stay complete.

### Added

- **SKILL install recovery notes** (items 6.2/§7): the uv
  `os error 5` malformed-tool recovery and the slow-network tarball
  fallback.
- **Machine-readable field path quickref** (item 6.3): where
  `resistance_sensitivity`, `cavitation_unchecked`,
  `feasibility_hint` and `seakeeping.speed_loss` actually live in
  the `--json` payloads.
- **README bilingual rework** (owner-directed): `README.md` becomes
  the Chinese full version (the repo default view), English moves to
  `README.en.md`, `README_zh.md` is a redirect stub, and the eight
  minor-language stubs are retired.

### Changed

- **Console Kwon line reads "1.7% slower"** (item 6.4) instead of a
  bare "-1.7%" that reads like a speed gain at a glance.
- Recorded (item 6.5): the changelog's 4.8324 quote came from the
  100,000 t book; the verifier measured 4.8322 on the 45,000 t one.

## [1.3.0] - 2026-09-26

### Added

- **`openhull check` preflight** (P1-3): seconds-level prediction of
  which guard bands a task book would trip — weight balance, Froude,
  L/B, B/T, L/D, the Ayre speed band, the C0 family band, and the
  draft declaration — with the numbers and exit 0 (all clear) / 1 (a
  refusal is predicted); `--json` for agents.  The reviewer's Cb 0.84
  case predicts the C0 refusal at 4.8324, matching their sweep's
  4.832.  The full-chain-only stages are listed, not guessed.
- **Kwon speed loss wired into `run`** (P1-1b):
  `seakeeping.speed_loss: {beaufort, direction}` runs the whitelisted
  method (library-implemented and tested since 2026-09-23); the
  report, console and JSON carry dV/V1, the speed ratio and the lost
  knots; the honest domain is kept (Cb 0.80 at Fr 0.19 refuses —
  page-verified applicability); without the block the report states
  that all powers are calm-water.
- **`weather_criterion: default`** (P1-5): the [ASSUMED] geometric
  derivation productised (area = Lpp x freeboard with the deckhouse
  neglected — the non-conservative direction, declared; lever =
  depth/2; bilge keels 0; LWL = 1.025 x Lpp) in both `run` and
  `optimize`; report section 4 shows the whole derivation.
- **Feasibility hints on refusals** (P1-2 first half): an ayre refusal
  now carries the nearest feasible Cb under the declared held-(Δ,
  ratios) rule (the reviewer's Cb 0.84 case: bound in (0.78, 0.82],
  matching their measured 0.80–0.82 boundary), or the reachable speed
  window for a speed-band refusal — plus the `optimize` pointer
  (already shipped in v1.2.0).

### Changed

- **`--json` / `--csv` accept optional PATHs and combine** (P2-1):
  bare flags keep the historical stdout behaviour; two bare flags
  refuse with guidance since stdout serves one stream; the JSON
  purity contract is re-pinned at the process boundary.
- **`--csv-step`** (P2-2): the hydrostatics table defaults to 0.1 T
  (10 rows, aligned with the curves chart); 0.25 restores the
  historical 4 rows.
- **`seakeeping.wave_periods`** (P2-4) replaces the two reference
  seas; the report's two roll periods now carry a calibre footnote
  (IS Code 2.3 simple form vs the book's Eqs 3-27/3-49) (P2-3); the
  optimize grid help says how the speed shifts the Cb band (P2-6).
- SKILL.md: the check-first workflow, the new flags and the new
  task-book blocks.  Tests 405 → 419.  Froude band hoisted to
  `FN_BAND`, the C0 band to `C0_FAMILY_BAND` (single sources).

### Deferred (still on the books)

- PyPI wheels (P1-4, waiting on the parked licensing decision), R2-B
  second anchor and Wigley referee (source hunts), the feasible-Cb
  hint's weight-re-balance refinement, P2-8 count automation, the
  two-method resistance cross-check (Holtrop transcription).

## [1.2.0] - 2026-09-25

### Added

- **C0-peak sensitivity diagnostics** (product review round 6, P0-1):
  the digitised C0 family peaks at V/√L = 0.70 on all six curves, and
  near that peak the C4 correction cancels or inflates the V³ power
  growth — the reviewer's ship grew +9.9 %/kn at 15→17 kn where pure
  V³ gives +21 %, so a single-point power figure there is
  trend-unreliable for machinery selection.  The tool now computes,
  from the whitelisted digitised table itself, whether the operating
  point sits in the family's own peak zone, the local slope (%/0.05),
  and an Admiralty-coefficient corridor Ac = Δ^(2/3)·V³/PE at
  V−1/V/V+1 — DISPLAY ONLY (§5 amended before coding, commit 6a78084:
  diagnostics add text, never numbers).  Surfaces: a ⚠ declaration in
  report §5, a console line, and `resistance_sensitivity` in the JSON.
- **Cavitation unchecked contract** (P0-2): an out-of-band sigma now
  renders as ⚠ **未校核（非通过）** — not "declaratively skipped" —
  with the side (low side = the higher-risk direction), qualitative
  direction hints (lower rpm / larger AE/A0 / deeper shaft), and
  `cavitation_unchecked` (sigma, band, side) in the JSON.
- **stdout quickness section** (P0-3): `run` now ends with a
  speed-&-propeller section in ALL states — result (series, D, P/D,
  ηo, PD/PS, cavitation status, sensitivity), refused (stage + one
  line + see --report), not requested.  stdout is the agent-facing
  contract; `--json` purity is unchanged.
- Refusal blocks point to `openhull optimize --grid-cb …` for the
  feasibility sweep instead of leaving the user to blind retries
  (P1-2); the seakeeping section states Kwon speed loss is implemented
  and tested in the library but not yet wired into `run`, and that all
  powers are calm-water (P1-1a); the provenance note is no longer
  truncated mid-sentence (P2-5); SKILL.md's guard table gains the C0
  peak-zone row and the cavitation wording.

### Deferred (recorded as backlog)

- `openhull check` preflight subcommand (P1-3), PyPI wheel publication
  (P1-4, interacts with the parked licensing decision), weather-
  criterion default mode (P1-5), Kwon wiring into `run` (P1-1b),
  refusal-block feasible-Cb bound (P1-2 first half), P2-1/2/3/4/6,
  and the mid-term two-method resistance cross-check.

## [1.1.0] - 2026-09-25

### Added

- **Hard design draft** (`requirements.drafts.draft_is_hard: true`,
  owner-approved R2-A of the draft decision): the declared draft
  becomes the CONSTRAINT and B/T the solved variable — bisection over
  the guard band [2.00, 3.50] with one full Norman balance per trial,
  converged to ±1 cm, under the same held-(L/B, Cb) rule the v1.0.3
  hint declares; the one-shot residual is gone (hint and hard solve
  agree to 0.27 %).  A draft the band cannot reach is refused with the
  band-edge numbers (exit 2).  Acceptance = the review's own
  precondition: the JBC reverse anchor lands the solved dimensions
  within ±5 % of the NMRI particulars (L −1.94 %, B +1.69 %).  The
  whitelist §5 entry was amended before coding; the second (Panamax-
  class) reverse anchor stays open as R2-B pending a page-verifiable
  source.  Default behaviour is untouched: the flag is absent from
  every existing task book.
- Surfaces: `draft_is_hard` / `hard_draft_b_over_t` /
  `hard_draft_iterations` in the JSON summary, a §1 report line, a
  console line.  Tests 384 → 393; VALIDATION item 24.

### Added (from the unreleased docs batch)


- The waterline convention is stated where it bites (AGENTS.md §5,
  SKILL.md): one waterline per `run` — the declared task-book value
  when present, else Ayre's standard 1.025*Lpp — and, in the scan, each
  candidate uses its own 1.025*Lpp while the declared task-book L_WL
  feeds only the weather criterion.  Scaling a declared L_WL/Lpp ratio
  with the candidates is recorded as an open direction, deliberately
  not implemented (review round 5: all v1.0.5 claims independently
  reproduced, no new defects; both suggestions adopted).
- `.gitignore` covers the session temp files (`_commit_*.txt`,
  `_release_*.md`, `_probe_*.py`) — a second lock behind the
  stage-explicit-paths rule after the v1.0.5 slip.

## [1.0.5] - 2026-09-24

### Fixed

- **The scan evaluated two different ships per candidate.** The
  reference-speed solve took the task book's ABSOLUTE
  `length_waterline_m` (285 m — the JBC's own waterline) while the
  design point's effective-power call took Ayre's default
  (1.025*Lpp).  Candidates span Lpp 231-301 m, so for a 301 m
  candidate the two calls disagreed by 8.4 % in effective power, and
  a hull could appear to absorb more than the reference power at the
  Ayre band floor yet less at its own design speed — impossible for
  one hull — and was refused as unbalanceable.  One waterline rule now
  applies to the whole scan (`_candidate_lwl`, Ayre's standard); the
  task book's LWL keeps its declared role in the weather criterion.
  The identity "PE at the design speed / eta_D = recorded shaft power"
  now holds to 1.1 % over every candidate and is pinned by a test; it
  was 8.4 %.
- The CLI run had the same split (effective power with Ayre's
  standard, the propeller factors with Lpp): one value is now used for
  both — the declared LWL when the task book carries one, else
  1.025*Lpp.  Move on the 45,000 t in-band case: D 7.425 -> 7.417 m,
  eta_o 0.5632 -> 0.5647, delivered 13,473.8 -> 13,440.6 kW.
- Off-axis disclosure is per candidate and classified
  (`reference_speed_note` on every design, `off_reference_causes` in
  the scan summary): **balance below band** / **balance above band** /
  **validity gap**.  v1.0.4's single sentence ("absorbs more than the
  reference at the Ayre band floor") was wrong for part of the
  population; the acceptance run now shows 17 off-axis designs, all
  `below band`, and 26 of 61 designs on the Pareto front (was 8 — the
  spurious refusals had been shrinking the pool).
- The reference-power refusal names both powers
  (`DHP 41,336 kW x eta_D 0.512 x eta_S 1.00 -> required P_E 21,000 kW`)
  instead of quoting "target 21000 kW" next to "dhp_kw 41336", which
  read like a contradiction.
- Tolerated two more constructed boundaries (same class as N3): the
  tip-clearance gate (D <= 0.75 T, the search window's own edge) and
  the eta_o sanity band, both via `spec.within_band`.

### Changed

- Acceptance (TB-001S, 192 points, 16 kn): 61 feasible, Pareto 26,
  median reference power 41,336.0 kW, refusals Ayre C_0 69 / Ayre band
  35 / propeller wake 18 / weather 9.  Reviewer's 100,000 t / 20 kn
  grid unchanged at 101 feasible / 41 Pareto / 59,919.5 kW.
- Test counts move to 384 (376 passed + 8 skipped without the optional
  seakeeping extra).

## [1.0.4] - 2026-09-24

### Fixed

- **The design-space scan ran its propulsion stage at 3.78x the ship
  speed.** `optimize.py` converted the service speed as
  `service_kn / 0.514444` — dividing where knots->m/s multiplies — so
  every scan since task 3.6 handed `Va = 25.7 m/s` to a 20 kn ship and
  every downstream gate judged that phantom vessel: whole bands were
  refused on `d_bounds_m` (empty J intersection) and `thrust_n`, and
  where the search still bracketed, it reported propellers designed
  for the phantom speed (TB-001S: D 10.09-11.25 m, eta_o 0.737-0.750,
  22.5-27.3 MW; corrected: D 7.74-8.42 m, eta_o 0.406-0.467, 36.0-49.5
  MW).  Corrected numbers and the before/after table are in VALIDATION
  item 17; the reviewer's 100,000 t / 20 kn grid — the basis of the
  "20 kn is not attainable for this ship" reading — goes from 0 to 100
  feasible designs (median reference power 59,946.3 kW).  Pinned by a
  check on every recorded design: the implied advance speed J*n*D must
  lie in [0.55, 1.0] x V.
- **Band guards no longer compare exactly** (`spec.within_band`, 1e-9
  relative): the chain recomputes the guarded ratios through a
  cube-root round trip, so the grid endpoint B/T = 3.5 — the guard
  band's own ceiling — became 3.5000000000000004 for some L/B and the
  point was refused as a floating-point artifact (review N3: the
  producer had been snapped to the endpoint, the consumer kept
  comparing exactly).  Real overshoots are unaffected.  Applied to the
  L/B, B/T, L/D and Froude guards and to both Ayre band guards.
- The propeller diameter window and the series J domain are
  intersected through one shared guard that prints both bands, the
  revolutions and the advance speed on refusal — a unit slip and a bad
  window used to look identical from the outside (R-4).
- Report: the two deltas (§1 weight-balance closure, §2 hull
  integration) are distinguished by a 口径注 with their gap size (R-2),
  and the draft mismatch reads by direction ("声明值低于平衡值
  0.425 m") instead of a signed number (R-3).
- Test collection: `tests/test_seakeeping_bem.py` used a module-level
  `importorskip`, which reports one skip while collecting none of the
  tests — without the optional extra a run printed "collected N"
  smaller than "passed + skipped" and hid how many cases went unrun.
  Marked instead, so the arithmetic is exact (R-5).

### Changed

- The scan summary declares `off_reference_axis`: feasible designs that
  already absorb more than the reference power at the Ayre band floor
  have no in-band balance, are refused rather than extrapolated, and
  stay out of the Pareto test by design (26 of 61 in the acceptance
  run).  The sparse attainable-speed axis is declared, not discovered.
- Acceptance and test counts move to 381 (373 passed + 8 skipped
  without the optional seakeeping extra).

## [1.0.3] - 2026-09-24

### Added

- **Draft-declaration back-solve hint** (owner-approved Plan 0 of the
  R2 decision, 2026-09-24): a task book whose declared design draft
  differs from the weight-balance draft by more than 5 cm now gets the
  B/T the declaration would need, under one explicitly stated rule —
  hold the displacement volume, Cb and L/B, i.e. L and B both scale,
  so B/T ~ T^-1.5 — reported in the console summary, in the Markdown
  report text, and as `draft_mismatch_hint` in the JSON summary.  The
  verdict is taken against the chain's own B/T guard band [2.00, 3.50]
  and on the value a reader would type (3 decimals); a required ratio
  outside the band is declared un-extrapolable instead of being quoted
  as a design point.  Two limits travel with the number instead of
  hiding in a docstring: it is a ONE-SHOT back-solve (the weight
  balance re-iterates on the new dimensions, so acting on it lands
  short of the declared draft by 0.3-1.3 % — measured, pinned by a
  test), and B/T is a statistic of the dimension algorithm rather than
  a task-book field, so the actionable path is stated.  HINT ONLY: the
  statistics, the guards and the weight balance are untouched — no
  automatic re-design, and the R2 question (design draft as a hard
  constraint) stays open pending a reverse-anchor decision.
- `required_b_over_t_at_draft` and the band constants
  `L_OVER_B_BAND` / `B_OVER_T_BAND` / `L_OVER_DEPTH_BAND` are public
  (package `__all__`), so a frontend can ask the same question.

### Changed

- The chain-solve guard bands now come from those constants instead of
  being written twice, so a ratio the hint calls acceptable is one the
  guard accepts.  Regression: 16 new tests (-> 375 total),
  including the T^-1.5 law against an independent volume-based solve,
  the identity at the current draft, and a boundary test pinning the
  rounding semantics (a raw 3.5002 shown as 3.500 counts as IN band,
  because 3.500 is what the guard accepts).

### Fixed

- CHANGELOG bookkeeping: the roll-damping block that sat under
  `[Unreleased]` has shipped since v1.0.0 and is folded into that
  section; the "speed loss stays unimplemented" clause it carried had
  been overtaken by the Kwon implementation listed in the same release.

## [1.0.2] - 2026-09-24

### Fixed (v1.0.1 re-verification batch)

The external reviewer re-tested v1.0.1 on a cold install: 8 of the 9
earlier findings confirmed fixed; four NEW residual defects were
found on the success path and are fixed here (each with a regression
test), plus the reviewer's data-quality suggestion:

- **N1 report rendered the propeller fields as em-dashes**: the
  report asked for `blades_z` / `eta_o`, neither of which the summary
  carried (actual key `eta_open_water`; `blades_z` never written).
  The in-band success report now shows 叶数 Z and ηo with real
  numbers; regression asserts no "= —" in the propeller section.
- **N2 floating-point draft guard missed the scan path**: the scan
  built [0.9T, T] raw and six grid points were refused by a
  sub-nanometre overshoot.  The clamp is now a shared helper
  (`hydrostatic_draft_rows` in hydrostatics.py) used by the CLI
  (three call sites) and the scan - one implementation, one guard.
- **N3 a grid line deleted itself**: the B/T = 3.5 endpoint
  generated as 3.5000000000000004 and was refused by the
  `2.0 <= B/T <= 3.5` band, silently dropping an entire grid line.
  Grid axes now snap their endpoints to the declared bounds.
- **N4 `--json` was not composable**: the artefact confirmation
  lines printed to stdout after the JSON body, breaking the
  machine-readable contract for `--json` (and polluting `--csv`
  redirections).  Confirmations now go to stderr; a regression test
  parses `--json --report` output with json.loads.
- **Refusal breakdown by violating field** (reviewer section 3): the
  scan summary now exports `refusal_fields` (stage + the violating
  field parsed from the refusal text) alongside the stage
  histogram, so data gaps are not reported as design verdicts.
- Documentation alignment: the skill's inline task-book example now
  matches the shipped asset, the mis-attributed skip example is
  corrected, and the documented test count matches reality
  (359; seakeeping cases skip without the optional extra).

## [1.0.1] - 2026-09-24

### Fixed (external review batch — all nine findings)

- **P0 propeller chain on the in-band path**: three stale attribute
  names (wake_fraction/thrust_deduction) crashed every run whose
  service point passed the resistance band; the helper is now
  thrust-led (same route as the scan) with STAGED refusals
  (stage: ayre / propeller) and the cavitation check degrades to a
  declared note when sigma leaves the verified Burrill band.  Pinned
  by a regression test on an in-band task book.
- **P0 one design draft**: the whole chain (hull grid, hydrostatics
  table, charts, RAO) now uses the weight-balance draft; the declared
  task-book draft is checked and any mismatch beyond 5 cm is REPORTED
  in the summary and the report instead of crashing or silently
  mixing two values.  Fixed a rounding guard where draft rows could
  overshoot the deepest tabulated waterline by fractions of a mm.
- **P0/P1 deliverables answer the question**: the report renders a
  staged refusal as a structured Chinese block (refusing stage,
  effective L/Delta^(1/3) in the book's own tonnes convention,
  verbatim reason for traceability, likely causes, actionable
  directions, professional-judgement note) and distinguishes
  NOT-REQUESTED from REFUSED; `reference power` prints as
  "unavailable (no feasible design)" instead of a bare None.
- **P1 optimize truthfulness**: every artefact in `outputs` is now
  actually written (feasible CSV always, header-only when empty);
  the full rejected-point list is exported (rejected_points.csv +
  scan_summary.json); a zero-feasible scan renders a refusal scatter
  coloured by refusing stage instead of silently producing nothing.
- **P2 install path**: uv.lock regenerated against the official PyPI
  index (no downstream mirror 403s); the skill pins installs to the
  release tag.
- Report header now records the tool version; the optimize progress
  output is one line per candidate (readable redirected logs).

## [1.0.0] - 2026-09-23

### Added

- Stage 5 — documentation and community release: MkDocs site
  (auto-assembled from VALIDATION/CHANGELOG/CONTRIBUTING on GitHub
  Pages), bilingual CONTRIBUTING guide, bug/formula-proposal issue
  templates, PR provenance checklist, repository description and
  topics.
- Roll damping quantification from the whitelisted source itself
  (pp.392-394, page-verified): table 3-6 extinction law, table 3-7
  class values (large cargo ships print B15 = 0.0190 -> B20 ~
  0.0173; general preliminary estimate B20 = 0.0200), the mu ranges
  (0.035-0.05 / 0.055-0.07), Eq.(3-26) general magnification, and
  the Eq.(3-59) energy-equivalent quadratic-damping chain — the
  resonant roll amplitude now solves from a declared sea state
  (A = alpha_m0/(2 mu(A))).  The BEM RAO layer injects a
  book-mu-calibrated equivalent viscous damping on the roll DOF
  (capytaine radiation adds on top, conservative).  The GZ paper
  anchor is accepted as documented; the Wigley referee remains open.
- Kwon speed-loss estimation (owner-approved open-source retrieval):
  whitelisted from the open-access transcription (Cheng et al.,
  JMSE 2025, 13(1), 42, section 2.2, page-verified against the
  archived PDF; primary literature Kwon 1981 Newcastle thesis
  archived).  Percent speed loss and weather/calm speed ratio by
  block coefficient, Froude number, Beaufort number, displacement,
  weather direction and loading; the paper's own KCS comparison
  reproduces within 0.01 of f_w; non-positive corrections are
  refused, not faked.

### Changed

- Backlog dispositions recorded (AGENTS.md section 5): speed loss
  implemented via Kwon; ShipD confirmed MIT-licensed (compatible);
  Wigley exact-table referee remains open pending a page-verifiable
  table source.

## [0.4.0] - 2026-09-23

### Added

- General-arrangement schematic (plan task 4.2): `arrangement.py`
  models the compartment layout as data — the task book's optional
  `arrangement` block overrides everything, otherwise a declared
  default bulk-carrier scheme applies (aft peak / engine room /
  five cargo holds / fore peak, double bottom at max(B/20, 1.0 m)).
  Renders a side-view + deck-plan schematic (`run
  --arrangement-chart`) and exports a layered DXF
  (`--arrangement-dxf`, layers GA-SIDE/GA-PLAN/GA-DB/GA-LABELS).
  Declarative only: no formula, no feedback into calculations.
  The rendered schematic passed an independent visual review after
  the narrow-aft-peak labelling defect was fixed.
- Design report generation (plan task 4.3): `report.py` assembles
  the run summary into a Chinese Markdown report — principal
  dimensions, hydrostatics, IS Code stability tables, propeller
  design (or its declared skip), first-level seakeeping verdicts,
  the arrangement table and an embedded chart reference; new
  `run --report PATH` flag.  The report restates computed results
  and adds no numbers of its own.
- Hydrostatic curves chart (plan task 4.1): `hydrostatics_chart.py`
  renders the classic textbook layout (draft axis vertical,
  increasing downward) with twelve panels from the task 1.4 table —
  displacement, KB, BMT, KM, BML, TPC, MTC, LCB, LCF, Cb, Cw; new
  `run --hydro-curve-chart PATH` flag.  Pure visualization: no new
  formulas, the drawn numbers are exactly the tabulated ones.
  First render was failed by an independent visual review on the
  draft-axis direction and re-passed after the fix.
- Stage-2 seakeeping: zero-speed rigid-body RAOs via capytaine
  (task 3.8 stage 2).  New optional dependency
  (`pip install openhull[seakeeping]`, lazy import, clean refusal
  without it — owner decision 2026-09-23).  `seakeeping_bem.py`
  lofts the task 2.6 offsets table into a closed panel mesh
  (baseline-tangent keel strip, wall-sided deck, perpendicular
  caps, outward winding) and capytaine supplies hydrodynamics only;
  the RAO mass/inertia/stiffness matrices come from the whitelisted
  chain (task 1.4 displacement, Duell roll inertia Eq. 3-39,
  KYY = 0.25 L, rho*g*Aw, rho*grad*GM).  New `openhull rao`
  subcommand (table or JSON).  Validation = independent-path
  cross-checks (mesh volume vs table 0.1 %, long-wave heave -> 1,
  short-wave -> 0, head-sea roll symmetry, roll peak vs stage-1
  period).  Declared: radiation-only damping (resonance amplitudes
  qualitative), zero speed, surge/sway/yaw suppressed.
- First-level seakeeping estimate (plan task 3.8, stage 1):
  `seakeeping.py` implements the whitelisted textbook layer —
  deep-water wave relations (Eq. 2-7), encounter period/frequency
  (Eqs. 2-98/2-99), the regulation roll natural period (Eqs.
  3-49/3-48 with the 3-39/3-27 chain as derivation check, GM > 0.15 m
  guard), the effective wave-slope coefficient (Eq. 3-3 with the
  regulation clamp), resonant roll amplification 1/(2 mu) and the
  0.7-1.3 resonance band, and pitch/heave periods (Eqs. 4-55/4-57/
  4-60 and 4-62 in its derivation-restored form).  Resonance verdicts
  against two reference seas (East China Sea T ~ 6 s, ocean swell
  T = 8 s) are reported in the `run` output and JSON, and ride along
  as scan columns on every feasible design (reported, not gating —
  resonance avoidance is professional judgement).  Wave speed loss
  is out of scope: the source defines the indicator but prints no
  estimation formula.  Whitelist amendment (AGENTS.md section 5)
  precedes implementation; two print defects of the source are
  recorded there and excluded from the code.

## [0.3.0] - 2026-09-23

### Added

- Design-space scan and trade-off extraction (plan task 3.6):
  `optimize.py` sweeps the dimension-ratio grid (L/B, B/T, C_b),
  evaluates every candidate through the full whitelisted chain
  (weight balance, Lackenby hull, hydrostatics, IS Code criteria,
  weather criterion, Ayre resistance, B-series propeller design)
  and records every refusal at its refusing stage.  New CLI
  subcommand `openhull optimize` writes the feasible-design CSV,
  a speed-displacement-GM trade-off chart and a JSON summary.
  Acceptance (TB-001S 16 kn scan scenario): 192 candidates ->
  64 feasible designs, all stability criteria passing, 14-design
  Pareto front; TB-001 at its 14.5 kn service speed returns an
  empty set with every refusal declared.  *(Superseded in v1.0.4: the
  scan's propulsion stage ran at 3.78x the ship speed, so these
  numbers are hull-independent but power-wrong — the same grid now
  gives 61 feasible / 8-design front at 41,336.0 kW, see VALIDATION
  item 17.)*
- Wageningen B-series open-water regression, optimum-propeller
  engine and terminal design (plan task 3.3): `b_series.py` carries
  the page-referenced coefficient transcription of Bernitsas/Ray/
  Kinley, U-M Report No. 237 (May 1981) — 39 K_T + 47 K_Q polynomial
  terms at Rn = 2e6 plus 9 + 13 Reynolds-correction terms, valid
  Z 2-7, A_E/A_0 0.30-1.05, P/D 0.50-1.40.  `propeller.py` adds the
  `OpenWaterSeries` plug-in interface, `solve_optimal_propeller`
  (the section 8-2 optimum-line construction realised numerically:
  J-sweep, torque-demand inversion for pitch, golden-section eta_o
  maximisation), `terminal_design` (the table 8-12 / figure 8-9
  attainable-speed procedure) and `solve_speed_thrust_balance` for a
  fixed propeller.  Acceptance: the report's own figure 41 overlay;
  the textbook table 8-12 optimum-line readings within 1.5 % (B5-50
  vs the AU5-50 chart); the NMRI MP687 measured open-water table at
  mean |d eta_o| < 4 % (declared cross-family, model-scale-Rn
  caveats); the 25,000 t bulk-carrier terminal design run with B5-50
  reproduces the book's attainable speed to 0.07 kn.  The CLI
  `propeller` task-book block designs at the service point and
  reports the Burrill cavitation verdict; TB-001 itself skips with a
  declared reason (its 14.5 kn service speed lies below the Ayre
  speed-length band for a 280 m ship).
- Burrill cavitation check (plan task 3.3, stage 1): `check_cavitation`
  and helpers in `propeller.py` implement the Ship Theory vol. 2
  section 6-5 chain — cavitation number at 0.7R (Eq. 6-14 with the
  printed relative-velocity square), thrust loading (Eq. 6-15), the
  projected/expanded area relation (Eq. 6-16, verified against the
  table 6-2 arithmetic), and the required expanded area ratio.  The
  commercial-ship limit line is carried at the book's own four
  chart-read anchors (tables 6-2/8-29) and refuses sigma outside that
  verified band (0.387..0.483).  Acceptance: the table 6-2 chain of
  the 25,000 t bulk-carrier example reproduces end to end (sigma
  0.481, tau_c 0.175, required AE/A0 0.642 vs the designed 0.65), and
  the table 8-29 sigma values of the MAU4 example reproduce to
  ±0.0015.
- Propulsion factors and service-speed solver (plan task 3.2):
  `propulsion_factors` evaluates the Holtrop wake fraction, thrust
  deduction and hull efficiency as transcribed in Ship Theory vol. 2
  sections 5-2/5-3 (Eqs. 5-38..5-52, with the full auxiliary chain —
  ITTC 1957 friction, correlation allowance, bulb and stern
  coefficients, wetted surface); `solve_service_speed` iterates the
  speed whose bare-hull effective power (task 3.1) balances the
  delivered power times eta_D = eta_o*eta_R*eta_h.  Validated against
  the published self-propulsion results of DTMB Report 1712 for the
  digitised Series 60 parent (Table 31/39): the implied open-water
  efficiency stays at 0.63-0.67 across the published 14-17 kn range,
  and service speeds reproduce within ±0.5 kn (14 kn within 0.75, the
  declared chart-knee tolerance).  Applicability guards refuse
  nonphysical wake/thrust values and out-of-band open-water
  efficiencies.
- Ayre resistance estimation (plan task 3.1 v1):
  `ayre_effective_power` implements the Ayre method as transcribed in
  Ship Theory vol. 1 section 7-1 — the standard-form effective power
  (Eq. 7-21) with the figure 7-3 C₀ coefficient digitised from the
  scanned chart, the four corrections (block coefficient via Eq. 7-22
  / table 7-6, B/T via Eq. 7-23, LCB via Eq. 7-24 / tables 7-7a,b
  with the three-part suppression rule, waterline length via
  Eq. 7-25) reported as an audit chain, and the bare-hull power of
  Eq. 7-27.  Guards: V/√L 0.50–1.20 (knots/√ft — the worked example
  pins the units) and the digitised C₀ band L/Δ^(1/3) 4.88–6.41.
  Acceptance: the published table 7-8 example reproduces to
  +0.1 % / +0.0 % on effective power (C₄ 441.3/400.7 vs 441/401).
  Holtrop & Mennen remains a registered placeholder pending its
  source paper; a selectable-algorithm registry is in place.
- Severe wind and rolling criterion (plan task 3.5b):
  `weather_criterion` evaluates IMO 2008 IS Code part A 2.3 end to
  end — the wind levers (lw1 = P·A·Z/(1000·g·Δ) at 504 Pa, gust
  lw2 = 1.5·lw1), the 2.3.4 roll chain (X1/X2/k/s factor tables with
  linear interpolation, r = 0.73 + 0.6·OG/d, rolling period
  T = 2·C·B/√GM on the free-surface-corrected GM, φ₁ = 109·k·X1·X2·
  √(r·s)), the steady-wind heel against the 16° / 80 %-deck-edge
  limits, and the normative areas a and b with the b ≥ a verdict.
  Applicability guards refuse ships outside B/d < 3.5,
  KG/d − 1 = −0.3…0.5, T < 20 s (2.3.5; MSC.1/Circ.1200 model tests
  are the alternative).  Sources: criterion text and tables verified
  verbatim against a public reproduction of the code and
  cross-checked against IMO resolution A.562(14) — which restores the
  B/d = 3.3 X1 row the reproduction omits.  TB-001 passes with wide
  margins (a 0.345 vs b 1.527 m·rad); the task book now carries the
  windage block ([ASSUMED] hull-side area, deckhouse neglected).
- Intact stability criteria (plan task 3.5): `intact_stability_criteria`
  evaluates IMO 2008 IS Code Part A 2.2 — the three GZ-curve area
  requirements (0.055/0.09/0.03 m·rad with down-flooding angle
  handling), the 0.2 m lever at 30° or greater, the 25° maximum-angle
  requirement and GM0 ≥ 0.15 m — one JSON-serializable verdict per
  criterion.  `free_surface_arm` applies the Ship Theory vol. 1
  sec. 5-4 free-surface correction (50 %-fill rule, prismatic
  rectangular tanks) to the arm curve; `Tank` now carries optional
  moulded prism dimensions.  The CLI `run` prints the criteria table
  after the GZ curve; the task book takes an optional
  `constraints.stability.flooding_angle_deg`.  TB-001 full load: all
  six criteria PASS (areas 0.748/1.181/0.433 m·rad, GM0 5.306 m).
- Large-angle stability — the static stability curve (plan task 3.4):
  `gz_curve(table, displacement, kg, depth)` computes l(φ) by the
  equal-displacement method (Ship Theory vol. 1, sec. 5-2): per heel
  angle the equal-volume heeled waterline is iterated on the tabulated
  sections (exact polygon clipping; no draft-direction quadrature) and
  the arm assembled from Eq. (5-1).  The result carries per-angle audit
  points, the maximum arm and its angle (0.25 deg refinement), the
  vanishing angle (bisected) and the dynamic stability arm of sec. 5-6.
  The CLI `run` prints the curve when the task book carries
  `requirements.kg_m` (TB-001: NMRI 13.29 m).  Zero-circularity
  acceptance: a wall-sided box hull reproduces its closed-form GZ curve
  to 1e-8; the curve's origin slope equals GM (sec. 5-5); every point
  holds |Δ−Δ_φ|/Δ ≤ 0.1 %.  A published JBC full-load GZ analysis
  (Hussain & Amin 2021, JMSA 20(3), Table 7: max 3.309 m at 40.9°) is
  recorded as a wide demonstration band — see VALIDATION.md for the
  attribution of the differences.
- Layered DXF lines-plan export (plan task 2.7):
  `save_lines_plan_dxf` writes the three views (body plan / sheer /
  half-breadth plan) onto an A3 frame with one layer per content class
  (sections, waterlines, buttocks, deck, heavy design waterline, grid,
  labels), curves as PCHIP-faired polylines.  All TEXT entities are
  pure ASCII so AutoCAD opens the file without mojibake in any locale;
  a non-ASCII title is ASCII-folded.  Example:
  `examples/lines_plan_series60_to_jbc.dxf`.

## [0.2.0] - 2026-09-14

### Added

- Mother-ship geometry chain (plan task 2.6): the CLI and library now
  build the hull from REAL tabulated offsets — the packaged digitised
  Series 60 parent (`openhull/data/`, byte-identical to the examples
  CSV), affine-scaled onto the balanced task-book dimensions
  (`scale_offsets`, coefficients invariant) and Lackenby-transformed
  onto the task-book block coefficient (`parent_to_taskbook`).
  Acceptance at the JBC anchors: displacement volume within ±1 %,
  Cb ±0.005, KM ±2 %, LCB ±0.02 %Lpp — all met; Bonjean integration
  stays consistent with the hydrostatics volume (rel 1e-4).
- Lackenby hull-form transform (plan task 2.3): `lackenby_transform`
  with fore/aft prismatic-coefficient split, parallel-middle-body
  shift, table-level convergence iteration and guard rails; selectable
  algorithm registry with citation/applicability metadata.
- Lines-plan three-view drawing and offsets CSV export (plan task 2.4):
  `draw_lines_plan` renders body / sheer / half-breadth views from the
  RAW tabulated grid with hand-written Fritsch–Carlson monotone spline
  fairing; waterlines above the DWL dashed, Lackenby-shifted tables
  supported.
- Numerical fairness checks (plan task 2.5): `check_fairness` runs
  first/second-difference alarms over the tabulated half-breadths with
  robust LOCAL-CONTRAST detection (MAD against neighbouring second
  differences), single-lobe monotonicity above 0.5 draft, and
  parallel-middle-body constancy.  Acceptance: the digitised Series 60
  parent passes with ZERO issues; planted spike/kink/lobe-break/wobble
  defects are all flagged.
- Real-ship verification data path: the 116.6 m cargo ship and the
  94 m coastal open-top container ship were rebuilt from their DXF
  offset tables (text-layer extraction → offsets table → lines plan);
  the 94 m rebuild was later verified cell-by-cell against the
  authoritative printed offsets table supplied by the owner
  (see Corrected).

### Corrected

- An earlier claim that the 2.5 checker "flags three stern-bottom
  cells" of the 94 m ship was an artefact of the DEMO grid
  construction (stations whose bottom sits above the baseline were
  left-filled with their 1 m-waterline breadth at z = 0), not a
  defect of the rebuilt table.  The owner then supplied the printed
  offsets table: all 273 cells match, four cells differing between
  the CAD text layer and the printed sheet (st1 4000WL, st5/st14
  baseline width, st18 6000WL) were corrected to the printed values.
  With the demo grid fixed the checker reports no mid-body defects;
  the printed non-monotone bow waterlines at st20 are a feature of
  the design and were carried as printed.

### Fixed

- Sheer-view buttock heights: topmost-crossing convention for bulbous
  sections whose half-breadths are NOT monotone in height (np.interp
  silently misanswered such descending columns); NaN-safe sparse
  columns; whole-section-wider sections correctly map to the bottom.
- CI: force the official PyPI index (mirror URLs recorded in uv.lock
  by a local uv configuration returned 403 on GitHub runners).

## [0.1.0] - 2026-09-11

First public release — stage 1 of the roadmap: the principal-dimension
and hydrostatics core, driven by a YAML task book and validated against
the public JBC benchmark ship.

### Added

- Task-book container `ShipSpec` with explanatory validation errors
  (every rejected value states the violated constraint AND the physical
  reason).
- Principal-dimension estimation behind a selectable algorithm registry
  (`deadweight_ratio_statistical`, `parent_hull_ratio`;
  `watson_1977` registered pending its source).
- Weight-buoyancy balance iteration: deadweight-ratio, component-cubic
  and component-exponent lightweight algorithms, Norman-coefficient
  diagnostic, convergence per |W−B|/W ≤ 0.1 %.
- Analytic JBC parent hull fitted to the task-book anchors (Cb, Cm, LCB,
  KM) over a stations × waterlines offsets container.
- Hydrostatics: in-package Simpson/trapezoid integration, waterplane
  data, even-keel volume/KB, BMT/BML/MTC, hydrostatics tables, Bonjean
  interface.
- Initial stability (GM with free-surface corrections) and floating
  attitude (trim iteration on the Eqs. (3-25)/(3-26) scheme).
- Freeboard check against the load-line rules (ICLL 1966 tabulated
  basic freeboard + the five corrections).
- CLI: `openhull run taskbook.yaml` with `--csv` / `--json` streaming
  output.

### Validation

- JBC anchors: displacement volume +0.21 %, KM +0.000 %, Cb +0.0018,
  LCB −0.008 %Lpp; ballast drafts recovered within −0.7 %/−1.0 %;
  freeboard verdict PASS with 1.94 m margin.
- Zero-circularity anchors: the Xie Yunping worked example (7,384 t /
  7,378 t steel weights) and the published ballast condition.
- Full tables: [VALIDATION.md](VALIDATION.md).

[0.1.0]: https://github.com/5777-wq/OpenHull/releases/tag/v0.1.0
