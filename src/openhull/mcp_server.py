"""MCP server surface for OpenHull (v1.7.0).

The constitution (AGENTS.md section 8, "Agent-facing contract") pins the
stable invocation boundary: the CLI plus YAML task books, so that future
MCP servers, skills, or plugins wrap the toolkit without touching the
numerics.  This module is exactly that wrapper: a Model Context Protocol
(MCP) stdio server whose tools shell out to ``python -m openhull.cli``
and return the CLI's JSON stdout contract verbatim.

Why a subprocess wrapper instead of in-process imports:

- the CLI stdout contract is tested cross-process; reusing the CLI as a
  child process inherits exactly that tested behaviour (the 2026-09-24
  lesson: import-time prints can pollute a JSON stream only when the
  consumer shares the process);
- every call starts from a clean process state (matplotlib, capytaine);
- the MCP SDK stays an optional extra (``openhull[mcp]``) imported
  lazily inside :func:`build_server` / :func:`main` — importing this
  module never requires the SDK, mirroring the seakeeping precedent.

Every tool returns a JSON *text* payload::

    {
      "ok": bool,              # exit 0 and stdout parsed as JSON
      "exit_code": int | null, # null only on spawn failure / timeout
      "command": [...],        # the argv passed to openhull.cli
      "result": {...},         # the CLI's JSON document (or raw tail)
      "stderr_tail": "...",    # last 2000 chars: notes, refusals, hints
      "artifacts": {name: absolute path},  # only files that exist
      "error": null | "..."    # timeout / contract-violation explanation
    }

OpenHull discipline carried over unchanged: the toolchain refuses
out-of-applicability inputs with a stated reason instead of guessing,
and every number is traceable to the formula whitelist.  Stability
criteria outcomes are reported, never decided — the naval architect
owns the verdict.

Run ``openhull-mcp`` (console script) or ``python -m openhull.mcp_server``;
register that command in any MCP-capable harness (Codex, ZCode, Claude,
DeepSeek, ...).  Configuration snippets: ``docs/mcp.md``.
"""

import json
import os
import subprocess
import sys
import tempfile
from importlib.metadata import PackageNotFoundError, version as _package_version
from importlib.resources import as_file, files
from pathlib import Path

__all__ = [
    "build_server",
    "main",
    "taskbook_template_text",
    "tool_calcbook",
    "tool_check",
    "tool_fbm_probe",
    "tool_floodable_length",
    "tool_hull_attitude",
    "tool_hull_cage",
    "tool_hull_curvature",
    "tool_inclining",
    "tool_tonnage",
    "tool_hull_damage",
    "tool_hull_ffd",
    "tool_hull_iges",
    "tool_hull_kn",
    "tool_hull_lines",
    "tool_hull_loading",
    "tool_hull_model",
    "tool_hull_register",
    "tool_hull_stl",
    "tool_hull_strength",
    "tool_hull_subdiv",
    "tool_hull_template",
    "tool_hull_unfold",
    "tool_energy_efficiency",
    "tool_manoeuvring",
    "tool_mercier_savitsky",
    "tool_optimize",
    "tool_rao",
    "tool_run",
    "tool_version",
]

# conservative per-call ceilings; each tool exposes timeout_s so the
# calling agent can raise it for slow BEM scans
_DEFAULT_TIMEOUT_S = {"check": 120, "run": 900, "optimize": 1800, "rao": 1800,
                      "hull": 300}
_STDOUT_TAIL_CHARS = 4000
_STDERR_TAIL_CHARS = 2000

_INSTALL_HINT_MCP = (
    "the MCP SDK is not installed in this environment; install the "
    "optional extra first: pip install 'openhull[mcp]' (or uv tool "
    "install --extra mcp ...)"
)
_INSTALL_HINT_SEAKEEPING = (
    "the rao tool needs the optional seakeeping extra (capytaine): "
    "pip install 'openhull[seakeeping]'"
)


def _cli_version() -> str:
    """Return the ``openhull --version`` banner, or an error string."""
    from . import cli

    try:
        code, stdout, _stderr = cli.run_captured(["--version"])
    except Exception as exc:  # pragma: no cover - defensive fallback
        return f"unreachable: {exc}"
    return stdout.strip() if code == 0 else f"exit {code}"


def tool_version() -> str:
    """Report the toolchain versions and which optional extras are live.

    Inputs: none.  Output: JSON with the OpenHull version, the Python
    running the MCP server, the MCP SDK version, an ``extras`` map
    (``seakeeping`` = capytaine RAOs available, ``mcp`` = this server's
    SDK) and the CLI banner produced by the exact spawn command the
    other tools use.  Call this first when a harness session starts so
    the agent knows which capabilities are installed.
    """
    import importlib.util
    import platform

    extras = {
        "seakeeping": importlib.util.find_spec("capytaine") is not None,
        "mcp": importlib.util.find_spec("mcp") is not None,
    }
    try:
        sdk = _package_version("mcp")
    except PackageNotFoundError:
        sdk = None
    payload = {
        "ok": True,
        "openhull": _package_version("openhull"),
        "python": platform.python_version(),
        "mcp_sdk": sdk,
        "extras": extras,
        "cli": _cli_version(),
        "install_hints": {
            "mcp": _INSTALL_HINT_MCP if not extras["mcp"] else None,
            "seakeeping": (_INSTALL_HINT_SEAKEEPING
                           if not extras["seakeeping"] else None),
        },
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def _run_cli_subprocess(args: list[str], cwd: Path, timeout_s: int) -> dict:
    """Subprocess fallback (used for compiled BEM solvers like capytaine)."""
    cmd = [sys.executable, "-X", "utf8", "-m", "openhull.cli", *args]
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    base = {
        "ok": False, "exit_code": None, "stdout": "", "stderr": "",
        "command": args, "error": None,
    }
    try:
        proc = subprocess.run(
            cmd, cwd=str(cwd), env=env, timeout=timeout_s,
            capture_output=True, text=True, encoding="utf-8",
            errors="replace", stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired as exc:
        tail = exc.stderr if isinstance(exc.stderr, str) else ""
        base["stderr"] = tail or ""
        base["error"] = (
            f"CLI timed out after {timeout_s}s; raise timeout_s or shrink "
            "the job (e.g. fewer grid points / periods)")
        return base
    except OSError as exc:
        base["error"] = f"failed to spawn the CLI interpreter: {exc}"
        return base
    base.update(
        ok=proc.returncode == 0, exit_code=proc.returncode,
        stdout=proc.stdout, stderr=proc.stderr,
    )
    return base


def _run_cli(args: list[str], cwd: Path, timeout_s: int) -> dict:
    """Run ``openhull.cli <args>`` and capture the streams cleanly.

    Returns ``{ok, exit_code, stdout, stderr, command, error}``.
    Pure-Python / NumPy commands run in-process with ContextVar stream and
    cwd isolation so repeated MCP calls pay zero subprocess/import overhead
    while never touching the host stdio transport pipe.  ``rao`` delegates
    to a child process (with ``stdin=DEVNULL``) to isolate compiled C/Fortran
    extensions (capytaine) from native fd 1.
    """
    if args and args[0] == "rao":
        return _run_cli_subprocess(args, cwd, timeout_s)
    from . import cli

    code, stdout, stderr = cli.run_captured(args, cwd=cwd)
    return {
        "ok": code == 0,
        "exit_code": code,
        "stdout": stdout,
        "stderr": stderr,
        "command": args,
        "error": None,
    }


def _with_ephemeral_note(
    payload: str,
    suffix: str = " (ephemeral ledger: pass `workspace` to persist hull_id handles)",
) -> str:
    doc = json.loads(payload)
    doc["workspace_ephemeral"] = True
    doc["note"] = str(doc.get("note") or "") + suffix
    return json.dumps(doc, ensure_ascii=False, indent=2)


def _payload(run: dict, artifacts: dict[str, Path] | None = None,
             note: str | None = None) -> str:
    """Assemble the tool payload: parse stdout JSON, list live files."""
    stdout = run.get("stdout", "")
    result: object
    parsed = False
    if stdout.strip():
        try:
            result = json.loads(stdout)
            parsed = True
        except json.JSONDecodeError:
            result = {"raw_stdout_tail": stdout[-_STDOUT_TAIL_CHARS:]}
    else:
        result = None
    ok = bool(run.get("ok")) and parsed
    error = run.get("error")
    if run.get("ok") and not parsed:
        error = ("CLI exited 0 but stdout is not a JSON document - "
                 "invocation-contract violation; raw tail attached")
    live = {}
    for name, path in (artifacts or {}).items():
        try:
            if path.is_file():
                live[name] = str(path.resolve())
        except OSError:  # unreadable path: never fabricate an artifact
            pass
    payload = {
        "ok": ok,
        "exit_code": run.get("exit_code"),
        "command": run.get("command", []),
        "result": result,
        "stderr_tail": run.get("stderr", "")[-_STDERR_TAIL_CHARS:],
        "artifacts": live,
        "error": error,
    }
    if note:
        payload["note"] = note
    return json.dumps(payload, ensure_ascii=False, indent=2)


def _write_taskbook(taskbook_yaml: str, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(taskbook_yaml, encoding="utf-8", newline="\n")


def _default_out(output_dir: str, stage: str) -> Path:
    """Resolve the artifact directory (absolute); default cwd/openhull_out.

    An explicitly given ``output_dir`` is used as-is (the caller owns the
    layout); the default is namespaced per stage so repeated ad-hoc
    calls do not mix run and optimize outputs.
    """
    if output_dir:
        return Path(output_dir).expanduser().resolve()
    return (Path.cwd() / "openhull_out" / stage).resolve()


def tool_check(taskbook_yaml: str, timeout_s: int = _DEFAULT_TIMEOUT_S["check"]) -> str:
    """Preflight one task book: gates in seconds, no full design chain.

    Inputs: ``taskbook_yaml`` — the task book YAML *text* (units: m, t,
    kn; SI inside).  Output: JSON whose ``result`` is the CLI's gate
    list; ``refusal_predicted`` is true when at least one guard predicts
    a refusal (the CLI then exits 1 — a meaningful outcome, not a
    failure of this tool).  Call this before run/optimize: OpenHull
    refuses out-of-applicability inputs with a stated reason instead of
    computing a number, so a predicted refusal tells the agent what to
    fix (dimensions, ratios, or the task book itself).
    """
    with tempfile.TemporaryDirectory(prefix="openhull_mcp_check_") as tmp:
        tb = Path(tmp) / "taskbook.yaml"
        _write_taskbook(taskbook_yaml, tb)
        run = _run_cli(["check", str(tb), "--json"], cwd=Path(tmp),
                       timeout_s=timeout_s)
    payload = _payload(run)
    doc = json.loads(payload)
    if (doc["exit_code"] == 1 and doc["result"] is not None
            and doc["error"] is None):
        # a predicted refusal is the preflight doing its job, not a
        # tool failure: the gate list was produced and parsed cleanly
        doc["ok"] = True
    doc["refusal_predicted"] = run.get("exit_code") == 1
    return json.dumps(doc, ensure_ascii=False, indent=2)


def tool_run(
    taskbook_yaml: str,
    output_dir: str = "",
    report: bool = True,
    arrangement_dxf: bool = True,
    arrangement_chart: bool = True,
    hydro_curve_chart: bool = True,
    lines_pdf: bool | None = None,
    lines_dxf: bool | None = None,
    csv_step: float = 0.1,
    timeout_s: int = _DEFAULT_TIMEOUT_S["run"],
) -> str:
    """Run the full design chain for one task book and collect artifacts.

    Inputs: ``taskbook_yaml`` — task book YAML text (m, t, kn); optional
    ``output_dir`` (absolute path recommended; default
    ``<cwd>/openhull_out/run``); toggles for the report / arrangement
    DXF / arrangement & hydrostatic-curve charts; ``csv_step`` —
    hydrostatic table draft step as a fraction of design draft (default
    0.1 → 10 rows).  Output: JSON whose ``result`` is the full summary
    (main dimensions, weight balance, hydrostatics, stability verdicts,
    resistance & propulsion, propeller, seakeeping) and whose
    ``artifacts`` maps taskbook/result.json/design_report.md/
    ga_schematic.dxf/ga_schematic.png/hydrostatic_curves.png to absolute
    paths that really exist.  Charts degrade to declared notes instead
    of failing the chain.  Every number is whitelist-traceable; refusals
    (with reasons) appear in ``result`` / ``stderr_tail``.
    """
    out = _default_out(output_dir, "run")
    out.mkdir(parents=True, exist_ok=True)
    tb = out / "taskbook.yaml"
    _write_taskbook(taskbook_yaml, tb)
    args = ["run", str(tb), "--json", "--csv-step", str(csv_step)]
    if report:
        args += ["--report", str(out / "design_report.md")]
    if arrangement_dxf:
        args += ["--arrangement-dxf", str(out / "ga_schematic.dxf")]
    if arrangement_chart:
        args += ["--arrangement-chart", str(out / "ga_schematic.png")]
    if hydro_curve_chart:
        args += ["--hydro-curve-chart", str(out / "hydrostatic_curves.png")]
    want_any_visual = any((report, arrangement_dxf, arrangement_chart, hydro_curve_chart))
    emit_lines_pdf = want_any_visual if lines_pdf is None else bool(lines_pdf)
    emit_lines_dxf = want_any_visual if lines_dxf is None else bool(lines_dxf)
    if emit_lines_pdf:
        args += ["--lines-pdf", str(out / "lines_plan_engineering.pdf")]
    if emit_lines_dxf:
        args += ["--lines-dxf", str(out / "lines_plan_engineering.dxf")]
    run = _run_cli(args, cwd=out, timeout_s=timeout_s)
    artifacts = {
        "taskbook": tb,
        "design_report.md": out / "design_report.md",
        "ga_schematic.dxf": out / "ga_schematic.dxf",
        "ga_schematic.png": out / "ga_schematic.png",
        "hydrostatic_curves.png": out / "hydrostatic_curves.png",
        "lines_plan_engineering.pdf": out / "lines_plan_engineering.pdf",
        "lines_plan_engineering.dxf": out / "lines_plan_engineering.dxf",
    }
    text = _payload(run, artifacts=artifacts)
    doc = json.loads(text)
    if doc["ok"] and doc["result"] is not None:
        result_json = out / "result.json"
        result_json.write_text(json.dumps(doc["result"], ensure_ascii=False,
                                          indent=2), encoding="utf-8")
        if result_json.is_file():
            doc["artifacts"]["result.json"] = str(result_json.resolve())
    return json.dumps(doc, ensure_ascii=False, indent=2)


def tool_calcbook(
    taskbook_yaml: str,
    format: str = "md",
    mode: str = "teaching",
    output_dir: str = "",
    csv_step: float = 0.1,
    timeout_s: int = _DEFAULT_TIMEOUT_S["run"],
) -> str:
    """Build a textbook-traceable AuditTrace calculation book (Stage 4).

    Inputs: ``taskbook_yaml`` — task book YAML text; ``format`` —
    ``md`` (Markdown + LaTeX, default), ``html`` (standalone offline
    HTML, zero external CDN), or ``tex`` (standalone LaTeX); ``mode`` —
    ``teaching`` (default, with plain physical intuition notes) or
    ``engineering``; ``output_dir`` (default ``<cwd>/openhull_out/calcbook``).
    Output: JSON with ``result`` (``openhull-calcbook-v1`` schema carrying
    every §5 formula citation, substituted values, and §6 guard status)
    and ``artifacts`` pointing to ``calcbook.<ext>``.
    """
    ext = format.lower()
    if ext == "latex":
        ext = "tex"
    out = _default_out(output_dir, "calcbook")
    out.mkdir(parents=True, exist_ok=True)
    tb = out / "taskbook.yaml"
    _write_taskbook(taskbook_yaml, tb)
    target = out / f"calcbook.{ext}"
    argv = [
        "calcbook", str(tb),
        "--format", ext,
        "--mode", mode,
        "--csv-step", str(csv_step),
        "--out", str(target),
        "--json",
    ]
    run = _run_cli(argv, cwd=out, timeout_s=timeout_s)
    return _payload(run, artifacts={"taskbook": tb, target.name: target})


def tool_optimize(
    taskbook_yaml: str,
    grid_lob: str = "5.2:7.0:8",
    grid_bt: str = "2.5:3.5:6",
    grid_cb: str = "0.81:0.87:4",
    output_dir: str = "",
    timeout_s: int = _DEFAULT_TIMEOUT_S["optimize"],
) -> str:
    """Scan the dimension-ratio space for feasible designs (task 3.6).

    Inputs: task book YAML text; grids as ``lo:hi:steps`` — ``grid_lob``
    (L/B), ``grid_bt`` (B/T), ``grid_cb`` (Cb); ``output_dir`` (default
    ``<cwd>/openhull_out/optimize``).  Output: JSON whose ``result`` is
    the scan summary and whose ``artifacts`` lists every file written to
    the scan directory (CSV table, JSON, PNG map).  Sizing hint: the
    Ayre C0 family band rejects fat hulls at higher speeds — shift the
    Cb grid DOWN for fast ships and preflight with ``openhull_check``.
    Grid volume is steps-cubed; each candidate runs the resistance
    chain, so keep grids small first, then refine.
    """
    out = _default_out(output_dir, "optimize")
    scan = out / "scan"
    out.mkdir(parents=True, exist_ok=True)
    tb = out / "taskbook.yaml"
    _write_taskbook(taskbook_yaml, tb)
    args = ["optimize", str(tb),
            "--grid-lob", grid_lob, "--grid-bt", grid_bt,
            "--grid-cb", grid_cb, "--out", str(scan), "--json"]
    run = _run_cli(args, cwd=out, timeout_s=timeout_s)
    artifacts = {"taskbook": tb}
    if scan.is_dir():
        for path in sorted(scan.iterdir()):
            if path.is_file():
                artifacts[path.name] = path
    return _payload(run, artifacts=artifacts)


def tool_rao(
    taskbook_yaml: str,
    periods: str = "5,6,7,8,10,12,16,20",
    timeout_s: int = _DEFAULT_TIMEOUT_S["rao"],
) -> str:
    """Zero-speed rigid-body RAOs via capytaine (task 3.8 stage 2).

    Inputs: task book YAML text; ``periods`` — comma-separated wave
    periods in seconds (default 5,6,7,8,10,12,16,20).  Output: JSON
    whose ``result`` carries heave/roll/pitch RAO magnitudes per period.
    Needs the optional seakeeping extra (``openhull[seakeeping]``); when
    capytaine is missing the payload is ``ok=false`` with an install
    hint instead of a traceback.  BEM cost grows with the period count —
    probe with 2-3 periods first.  Remember the discipline: resonance
    amplitudes and criterion outcomes are reported, not decided.
    """
    with tempfile.TemporaryDirectory(prefix="openhull_mcp_rao_") as tmp:
        tb = Path(tmp) / "taskbook.yaml"
        _write_taskbook(taskbook_yaml, tb)
        run = _run_cli(["rao", str(tb), "--periods", periods, "--json"],
                       cwd=Path(tmp), timeout_s=timeout_s)
    note = None if run.get("ok") else _INSTALL_HINT_SEAKEEPING
    return _payload(run, note=note)


# ---------------------------------------------------------------------------
# Stage 1 (blueprint 2026-11-27): handle-based hull tools over the shared
# workspace ledger.  Same subprocess-wrapper discipline as the task-book
# tools above; ARCHITECTURE.md section 3.2: tools exchange hull_id
# HANDLES and compact summaries - raw vertex arrays only ever land in
# artifact files.  Handles persist ONLY inside the `workspace` ledger
# path: pass the SAME path on every call of a working session.
# ---------------------------------------------------------------------------

def _workspace_arg(workspace: str, tmp: str) -> str:
    """Resolve the ledger path: caller's path, or an ephemeral per-call
    one (declared in the payload so the agent knows handles die)."""
    if workspace:
        target = Path(workspace).expanduser()
        target.parent.mkdir(parents=True, exist_ok=True)
        return str(target)
    return str(Path(tmp) / "workspace.json")


def tool_hull_register(
    table_csv: str = "",
    parent: str = "",
    hull_id: str = "",
    label: str = "",
    lpp: float = 0.0,
    beam: float = 0.0,
    draft: float = 0.0,
    scattered: bool = False,
    workspace: str = "",
    timeout_s: int = _DEFAULT_TIMEOUT_S["hull"],
) -> str:
    """Register a hull under a hull_id handle in the shared ledger.

    Two sources, exactly one: ``table_csv`` — an offsets CSV text — or
    ``parent`` — a packaged parent name (``series60_digitised`` |
    ``jbc_analytic``).  Two CSV formats: the DTMB format needs
    ``lpp``/``beam``/``draft`` (moulded scales, m); the SELF-DESCRIBING
    grid format (``station_m`` + ``wl_<height>`` columns) DERIVES its
    scales from the data — pass ``draft`` (m) to declare the design
    draft when the grid tabulates above it, leave the scales out.
    Output: the immutable snapshot JSON (Lpp/B/draft/displacement/Cb).
    Handles persist ONLY inside the ``workspace`` ledger path — pass the
    SAME path to hull_lines/hull_attitude/hull_iges of the same session;
    with ``workspace`` empty the ledger is ephemeral for this call.
    Duplicate ids refuse (register revisions under a NEW id).
    """
    with tempfile.TemporaryDirectory(prefix="openhull_mcp_hull_") as tmp:
        ws_path = _workspace_arg(workspace, tmp)
        argv = ["hull-register", "--hull-id", hull_id,
                "--workspace", ws_path]
        if label:
            argv += ["--label", label]
        if table_csv:
            csv_path = Path(tmp) / "table.csv"
            csv_path.write_text(table_csv, encoding="utf-8")
            argv.append(str(csv_path))
            if scattered:
                argv.append("--scattered")
            # the scales are DECLARATIONS: only pass what was actually
            # given (0.0 is the "not given" default, NOT a value — the
            # grid format derives its scales, the DTMB format refuses
            # without them)
            if lpp:
                argv += ["--lpp", str(lpp)]
            if beam:
                argv += ["--beam", str(beam)]
            if draft:
                argv += ["--draft", str(draft)]
        elif parent:
            argv += ["--parent", parent]
        run = _run_cli(argv, cwd=Path(tmp), timeout_s=timeout_s)
    payload = _payload(run)
    if not workspace:
        payload = _with_ephemeral_note(payload)
    return payload


def tool_hull_lines(
    hull_id: str,
    planes: str,
    workspace: str = "",
    mirror: bool = False,
    curve_file: bool = True,
    dxf: bool = False,
    mode: str = "engineering",
    output_dir: str = "",
    cad_dxf: bool = False,
    svg: bool = False,
    pdf: bool = False,
    dwg: bool = False,
    sheet: str = "A2",
    scale_denom: int = 0,
    timeout_s: int = _DEFAULT_TIMEOUT_S["hull"],
) -> str:
    """Cut true lines-plan curves for a registered hull handle.

    ``planes``: comma-separated kind@value tokens — station / waterline /
    buttock take one value (m), diagonal takes diagonal@height@angle_deg
    (e.g. ``waterline@8,station@140,diagonal@2@45``).  ``mirror`` also
    cuts the y->-y side and merges the halves.  ``dxf`` emits the legacy
    lines-plan DXF; ``cad_dxf``, ``svg``, ``pdf``, and ``dwg`` invoke
    the unified-scale ISO A3/A2/A1 engineering drafting layout engine
    (shared datum scale, title block, principal particulars table,
    Lpp/T dimensions; ``dwg`` requires an external ODA/AutoCAD converter).
    """
    out_dir = _default_out(output_dir, "hull_lines")
    out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="openhull_mcp_lines_") as tmp:
        ws_path = _workspace_arg(workspace, tmp)
        argv = ["hull-lines", hull_id, "--planes", planes,
                "--workspace", ws_path, "--mode", mode]
        if mirror:
            argv.append("--mirror")
        artifacts: dict[str, Path] = {}
        if curve_file:
            out = out_dir / "curves.json"
            argv += ["--out", str(out)]
            artifacts["curves.json"] = out
        if dxf:
            dxf_path = out_dir / "lines_plan.dxf"
            argv += ["--dxf", str(dxf_path)]
            artifacts["lines_plan.dxf"] = dxf_path
        if cad_dxf:
            cad_path = out_dir / "lines_plan_engineering.dxf"
            argv += ["--cad-dxf", str(cad_path), "--sheet", sheet]
            if scale_denom > 0:
                argv += ["--scale-denom", str(scale_denom)]
            artifacts["lines_plan_engineering.dxf"] = cad_path
        if svg:
            svg_path = out_dir / "lines_plan_engineering.svg"
            argv += ["--svg", str(svg_path), "--sheet", sheet]
            if scale_denom > 0:
                argv += ["--scale-denom", str(scale_denom)]
            artifacts["lines_plan_engineering.svg"] = svg_path
        if pdf:
            pdf_path = out_dir / "lines_plan_engineering.pdf"
            argv += ["--pdf", str(pdf_path), "--sheet", sheet]
            if scale_denom > 0:
                argv += ["--scale-denom", str(scale_denom)]
            artifacts["lines_plan_engineering.pdf"] = pdf_path
        if dwg:
            dwg_path = out_dir / "lines_plan_engineering.dwg"
            argv += ["--dwg", str(dwg_path), "--sheet", sheet]
            if scale_denom > 0:
                argv += ["--scale-denom", str(scale_denom)]
            artifacts["lines_plan_engineering.dwg"] = dwg_path
        run = _run_cli(argv, cwd=Path(tmp), timeout_s=timeout_s)
    return _payload(run, artifacts=artifacts)


def tool_hull_attitude(
    hull_id: str,
    draft_mid_m: float,
    trim_deg: float = 0.0,
    workspace: str = "",
    mode: str = "engineering",
    timeout_s: int = _DEFAULT_TIMEOUT_S["hull"],
) -> str:
    """Trimmed-waterplane buoyancy + waterplane particulars (two paths).

    ``draft_mid_m`` — midship draft, m (within the tabulated span);
    ``trim_deg`` — trim by the bow positive, |trim| <= 3 deg, heel is
    NOT this tool's (large-angle stability chain).  Output: displacement
    volume / LCB / VCB from two independent paths (sectional Simpson vs
    closed-polyhedron clip; a relative difference beyond 1e-3 refuses)
    plus the tilted waterplane area / LCF / inertias.  ``mode="teaching"``
    attaches plain-language notes and sources.  Needs the same
    ``workspace`` ledger path the hull was registered in.
    """
    with tempfile.TemporaryDirectory(prefix="openhull_mcp_att_") as tmp:
        ws_path = _workspace_arg(workspace, tmp)
        run = _run_cli(["hull-attitude", hull_id,
                        "--draft", str(draft_mid_m),
                        "--trim", str(trim_deg),
                        "--workspace", ws_path, "--mode", mode],
                       cwd=Path(tmp), timeout_s=timeout_s)
    return _payload(run)


def tool_hull_template(
    parent: str,
    lpp: float,
    beam: float,
    draft: float,
    hull_id: str,
    cb: float | None = None,
    lcb_pct: float | None = None,
    ship_type: str = "",
    label: str = "",
    workspace: str = "",
    timeout_s: int = _DEFAULT_TIMEOUT_S["hull"],
) -> str:
    """Build a parametric hull template and register it under hull_id.

    ``parent``: a registered template parent (``series60`` | ``jbc``).
    The build stretches the parent onto ``lpp``/``beam``/``draft`` (m)
    by the classical mother-ship method, then Lackenby-transforms onto
    ``cb`` / ``lcb_pct`` when given (``None`` = not requested; a given
    ``0.0`` IS a value — ``lcb_pct=0.0`` moves the LCB to midship, and
    the transform refuses its own out-of-band requests).
    ``ship_type`` (optional): a registered ship_types id — the build
    then carries the ADVISORY statistical fit report (L/B, B/d vs the
    textbook bands; flags, never refuses).  Output: the snapshot JSON
    + the full declaration (parent provenance, Lackenby
    achieved-vs-requested, type fit).  Handles persist ONLY inside the
    ``workspace`` ledger path; with ``workspace`` empty the ledger is
    ephemeral for this call.
    """
    with tempfile.TemporaryDirectory(prefix="openhull_mcp_hull_") as tmp:
        ws_path = _workspace_arg(workspace, tmp)
        argv = ["hull-template", "--parent", parent,
                "--lpp", str(lpp), "--beam", str(beam),
                "--draft", str(draft), "--hull-id", hull_id,
                "--workspace", ws_path]
        if cb is not None:
            argv += ["--cb", str(cb)]
        if lcb_pct is not None:
            argv += ["--lcb-pct", str(lcb_pct)]
        if ship_type:
            argv += ["--ship-type", ship_type]
        if label:
            argv += ["--label", label]
        run = _run_cli(argv, cwd=Path(tmp), timeout_s=timeout_s)
    payload = _payload(run)
    if not workspace:
        payload = _with_ephemeral_note(payload)
    return payload


def tool_hull_model(
    file: str,
    mesh_out: str = "",
    register: str = "",
    workspace: str = "",
    nu: int = 24,
    nv: int = 24,
    diagnose_seams: bool = False,
    stitch: bool = False,
    weld_tol: float = 1e-5,
    gap_tol: float = 0.0,
    cap_planar: bool = False,
    stl_out: str = "",
    timeout_s: int = _DEFAULT_TIMEOUT_S["hull"],
) -> str:
    """Inspect (and optionally stitch/STL-export) a multi-patch IGES model."""
    argv = ["hull-model", file]
    if mesh_out:
        argv += ["--mesh", mesh_out]
    if diagnose_seams:
        argv.append("--diagnose-seams")
    if stitch:
        argv += ["--stitch", "--weld-tol", str(weld_tol),
                 "--gap-tol", str(gap_tol)]
        if cap_planar:
            argv.append("--cap-planar")
    elif weld_tol != 1e-5:
        argv += ["--weld-tol", str(weld_tol)]
    artifacts: dict[str, Path] = {}
    if stl_out:
        stl_p = Path(stl_out)
        argv += ["--stl", str(stl_p)]
        artifacts[stl_p.name] = stl_p
    with tempfile.TemporaryDirectory(prefix="openhull_mcp_model_") as tmp:
        ws_path = _workspace_arg(workspace, tmp) if register else None
        if register:
            argv += ["--register", register, "--workspace", ws_path]
        argv += ["--nu", str(nu), "--nv", str(nv)]
        run = _run_cli(argv, cwd=Path.cwd(), timeout_s=timeout_s)
    payload = _payload(run, artifacts=artifacts)
    if register and not workspace:
        # the registry handle just written dies with the temp ledger's
        # sibling unless the caller pins the workspace path
        payload = _with_ephemeral_note(
            payload,
            " (ephemeral ledger: pass `workspace` to keep the model "
            "handle the GUI renders)",
        )
    return payload


def tool_hull_ffd(
    hull_id: str,
    x_frac: float,
    amp: float,
    length_frac: float,
    as_hull_id: str,
    label: str = "",
    workspace: str = "",
    timeout_s: int = _DEFAULT_TIMEOUT_S["hull"],
) -> str:
    """Deform a registered hull with a real FFD breadth bulge/pinch.

    A local breadth variation an offsets-table edit cannot express:
    every section inside a longitudinal window grows PROPORTIONALLY to
    its own breadth (``amp`` > 0 fuller, ``amp`` < 0 slimmer —
    y' = y*(1 + amp*window)), with a raised-cosine taper to zero at
    the window ends and the CENTRELINE LAYER PINNED: the keel and the
    stem/stern posts never leave y = 0, and any amp > -1 keeps the
    shell one side of the centreline (peak growth in metres =
    ``amp`` x the widest half-breadth at the window centre).  ``x_frac`` = window centre as a share of Lpp (0 = AP, 1 =
    FP); ``length_frac`` = window length as a share of Lpp.  The
    deformed table registers under ``as_hull_id`` (NEW handle — the
    source snapshot stays immutable) and is a FULL ledger citizen:
    hull_lines / hull_attitude / hull_iges and the GUI all work on it.
    Output: before/after snapshots plus the FFD declaration (window in
    ship terms, requested vs realized amplitude, volume change at the
    same draft).  Needs the same ``workspace`` ledger path the hull
    was registered in.
    """
    with tempfile.TemporaryDirectory(prefix="openhull_mcp_ffd_") as tmp:
        ws_path = _workspace_arg(workspace, tmp)
        argv = ["hull-ffd", hull_id,
                "--bulge", str(x_frac), str(amp), str(length_frac),
                "--as-hull-id", as_hull_id, "--workspace", ws_path]
        if label:
            argv += ["--label", label]
        run = _run_cli(argv, cwd=Path(tmp), timeout_s=timeout_s)
    payload = _payload(run)
    if not workspace:
        payload = _with_ephemeral_note(payload)
    return payload


def tool_hull_unfold(
    hull_id: str,
    x_range: str,
    z_range: str,
    workspace: str = "",
    ruling: str = "u",
    dxf: bool = True,
    output_dir: str = "",
    timeout_s: int = _DEFAULT_TIMEOUT_S["hull"],
) -> str:
    """Flatten one shell panel of a registered hull (developability
    gated) and deliver the 1:1 plate DXF.

    ``x_range``/``z_range``: ``lo:hi`` metre windows (from AP / above
    keel); bounds snap to the tabulated stations/waterlines inside and
    the snapped window is declared in the result.  ``ruling``: the
    axis the rulings run on — ``u`` = along the ship (the prismatic
    midbody convention), ``v`` = girth direction.  A DOUBLY-CURVED
    panel refuses with its measured normal drift — that refusal is the
    engineering answer (a doubly curved plate cannot be flattened
    without stretching), not a tool failure.  With ``dxf`` true the
    flattened panel lands as a 1:1 metres parts drawing (outline +
    ruling grid + area annotation) in ``output_dir`` (default
    ``<cwd>/openhull_out/unfold`` — persistent, so the artifact
    survives the call).  Needs the same ``workspace`` ledger path the
    hull was registered in.
    """
    argv: list[str] = ["hull-unfold", hull_id, "--x", x_range,
                       "--z", z_range, "--ruling", ruling]
    artifacts: dict[str, Path] = {}
    if dxf:
        out_dir = _default_out(output_dir, "unfold")
        out_dir.mkdir(parents=True, exist_ok=True)
        dxf_path = out_dir / f"plate_{hull_id}.dxf"
        argv += ["--dxf", str(dxf_path)]
        artifacts["plate.dxf"] = dxf_path
    with tempfile.TemporaryDirectory(prefix="openhull_mcp_unf_") as tmp:
        ws_path = _workspace_arg(workspace, tmp)
        argv += ["--workspace", ws_path]
        run = _run_cli(argv, cwd=Path(tmp), timeout_s=timeout_s)
    return _payload(run, artifacts=artifacts)


def tool_hull_iges(
    hull_id: str,
    output_dir: str = "",
    workspace: str = "",
    timeout_s: int = _DEFAULT_TIMEOUT_S["hull"],
) -> str:
    """Export a registered hull's fitted skin as IGES entity 128.

    The file lands in ``output_dir`` (default ``<cwd>/openhull_out/
    hull_iges`` — persistent, so the artifact path stays alive after
    the call; the pre-A轮 default used the call's deleted temp dir and
    the delivery silently vanished) and round-trips through the
    packaged reader.  Needs the same ``workspace`` ledger path the hull
    was registered in.
    """
    out_dir = (Path(output_dir).expanduser() if output_dir
               else _default_out("", "hull_iges"))
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / "skin.igs"
    with tempfile.TemporaryDirectory(prefix="openhull_mcp_iges_") as tmp:
        ws_path = _workspace_arg(workspace, tmp)
        run = _run_cli(["hull-iges", hull_id, "--out", str(out),
                        "--workspace", ws_path],
                       cwd=Path(tmp), timeout_s=timeout_s)
    artifacts: dict[str, Path] = {}
    if Path(str(out)).is_file():
        artifacts["skin.igs"] = Path(str(out))
    return _payload(run, artifacts=artifacts)


def _write_condition(condition_yaml: str, tmp: str) -> str:
    """Write a caller-supplied condition YAML into the call's temp dir.

    The loading/damage tools take the condition as TEXT (an agent has
    no filesystem of its own to point at); the CLI reads a PATH, so the
    text lands in the call's temp dir and dies with it.  An empty text
    is refused by the CLI's own contract, not silently invented here.
    """
    path = Path(tmp) / "condition.yaml"
    path.write_text(condition_yaml, encoding="utf-8", newline="\n")
    return str(path)


def tool_hull_kn(
    hull_id: str,
    displacements: str,
    depth_m: float,
    angles: str = "",
    volume_tol: float = 1e-3,
    csv_dir: str = "",
    workspace: str = "",
    timeout_s: int = _DEFAULT_TIMEOUT_S["hull"],
) -> str:
    """KN cross curves (KG-independent shape ordinates) for a hull.

    ``displacements``: comma-separated displacements in tonnes (at
    least two distinct values).  ``angles``: comma-separated heel
    angles in degrees 0 < a <= 80 (omit for the default grid).
    ``depth_m``: moulded depth — the wall-sided closure height, the
    same declared approximation the large-angle chain makes.  Output:
    the KN matrix plus, per node, the assembled GZ = KN − KG·sin(phi)
    re-read; TRIMMED KN is deliberately NOT offered (nonzero trim
    breaks the classical assembly — trimmed GZ belongs to the loading
    conditions' B2 balance).  Needs the same ``workspace`` ledger path
    the hull was registered in.
    """
    argv = ["hull-kn", hull_id, "--displacements", displacements,
            "--depth", str(depth_m), "--volume-tol", str(volume_tol)]
    if angles:
        argv += ["--angles", angles]
    artifacts: dict[str, Path] = {}
    if csv_dir:
        out_dir = Path(csv_dir).expanduser()
        out_dir.mkdir(parents=True, exist_ok=True)
        csv_path = out_dir / f"kn_{hull_id}.csv"
        argv += ["--csv", str(csv_path)]
        artifacts["kn.csv"] = csv_path
    with tempfile.TemporaryDirectory(prefix="openhull_mcp_kn_") as tmp:
        ws_path = _workspace_arg(workspace, tmp)
        argv += ["--workspace", ws_path]
        run = _run_cli(argv, cwd=Path(tmp), timeout_s=timeout_s)
    return _payload(run, artifacts=artifacts)


def tool_hull_loading(
    hull_id: str,
    condition_yaml: str,
    compartments_yaml: str = "",
    depth_m: float = 0.0,
    workspace: str = "",
    timeout_s: int = _DEFAULT_TIMEOUT_S["hull"],
) -> str:
    """Assemble one standard loading condition and report its attitude.

    ``condition_yaml``: the light condition as YAML TEXT (name /
    lightship{weight_t, lcg_m, vcg_m[, tcg_m]} / items[{compartment,
    fill_ratio[, density_t_m3]}]) — written to the call's temp dir and
    read by the loading chain.  ``compartments_yaml``: optional light
    compartment file text (the task-book arrangement block's fields);
    omit to use the declared default bulk-carrier scheme.  Output: the
    assembled displacement / centres, the B2 balanced attitude, the
    corrected initial-stability summary (Eq. 4-38 with free surfaces)
    and the capacity table the fill ratios were inverted against.
    ``depth_m`` > 0 declares the wall-sided closure height.  Needs the
    same ``workspace`` ledger path the hull was registered in.
    """
    artifacts: dict[str, Path] = {}
    with tempfile.TemporaryDirectory(prefix="openhull_mcp_load_") as tmp:
        ws_path = _workspace_arg(workspace, tmp)
        argv = ["hull-loading", hull_id,
                "--condition", _write_condition(condition_yaml, tmp),
                "--workspace", ws_path]
        if compartments_yaml:
            comp_path = Path(tmp) / "compartments.yaml"
            comp_path.write_text(compartments_yaml, encoding="utf-8",
                                 newline="\n")
            argv += ["--compartments", str(comp_path)]
        if depth_m > 0.0:
            argv += ["--depth", str(depth_m)]
        run = _run_cli(argv, cwd=Path(tmp), timeout_s=timeout_s)
    return _payload(run, artifacts=artifacts)


def tool_hull_damage(
    hull_id: str,
    condition_yaml: str,
    damage: str,
    compartments_yaml: str = "",
    angles: str = "",
    depth_m: float = 0.0,
    workspace: str = "",
    timeout_s: int = _DEFAULT_TIMEOUT_S["hull"],
) -> str:
    """Deterministic damage stability (lost buoyancy) on a condition.

    ``damage``: the breach grammar — comma-separated
    ``Name[=mu][@S]``, where ``Name`` is a declared compartment, ``mu``
    overrides the Table 6-1 kind permeability (0 <= mu <= 1; mu = 0 is
    the already-full liquid space) and ``@S`` floods the starboard
    slice alone (wing boxes only; the default ``@PS`` mirrors the pair).
    Output: the damaged equilibrium (fixed displacement), the residual
    GZ curve reported RESTORING-POSITIVE along the injury side (its
    reported equilibrium IS the curve's zero), and the deterministic
    criteria checks (GM >= 0.05 m, heel 7/12 deg, residual GZ >= 0.10 m
    over >= 15 deg, area >= 0.015 m·rad).  DECLARED v1 boundaries: no
    probabilistic SOLAS 2009, instantaneous flooding, no down-flooding
    angle (the area runs to the vanishing angle, flagged
    ``range_truncated_at_grid_edge`` when the grid ends first), the
    margin-line criterion reported as residual freeboard to the deck
    line.  Needs the same ``workspace`` ledger path.
    """
    with tempfile.TemporaryDirectory(prefix="openhull_mcp_dmg_") as tmp:
        ws_path = _workspace_arg(workspace, tmp)
        argv = ["hull-damage", hull_id,
                "--condition", _write_condition(condition_yaml, tmp),
                "--damage", damage, "--workspace", ws_path]
        if compartments_yaml:
            comp_path = Path(tmp) / "compartments.yaml"
            comp_path.write_text(compartments_yaml, encoding="utf-8",
                                 newline="\n")
            argv += ["--compartments", str(comp_path)]
        if angles:
            argv += ["--angles", angles]
        if depth_m > 0.0:
            argv += ["--depth", str(depth_m)]
        run = _run_cli(argv, cwd=Path(tmp), timeout_s=timeout_s)
    return _payload(run)


def tool_hull_strength(
    hull_id: str,
    weight_kn: float,
    cb: float,
    section_modulus_deck_m3: float,
    section_modulus_keel_m3: float,
    draft_m: float = 0.0,
    xg_m: float = 0.0,
    full_form: bool = False,
    material_k: float = 1.0,
    density: float = 1.025,
    workspace: str = "",
    timeout_s: int = _DEFAULT_TIMEOUT_S["hull"],
) -> str:
    """Longitudinal strength: still-water girder + rule wave bending.

    ``weight_kn``: the total weight to distribute along the girder
    (kN).  ``cb``: the block coefficient the RULE formulas use (floored
    at 0.60).  ``section_modulus_deck_m3`` /
    ``section_modulus_keel_m3``: the midship section moduli in m^3.
    ``draft_m``: even-keel draft (0 = the ledger snapshot's design
    draft).  ``xg_m``: LCG offset from midship, POSITIVE toward the
    BOW.  ``full_form``: the full-form trapezoid midbody (b = 1.174)
    instead of the thin form (b = 1.195).  ``material_k``: the material
    conversion K (1.0 mild steel, 0.78 at 315 N/mm2, 0.72 at 355,
    0.68 at 390).  Output: the still-water weight/buoyancy/load/shear/
    moment curves with their closure residuals, the IACS/CCS rule wave
    moment and shear, and the deck-hogging / keel-sagging stress
    verdicts against [sigma] = 175/K midship, 125/K at the ends.

    Two declarations the caller must respect: (1) the wave load is the
    RULE route ONLY — the classical trochoidal static-wave route is a
    teaching equivalent that differs by a factor 1.62 on a measured
    ship, so the two are never mixed; (2) the girder closes only when
    the declared weight matches the buoyancy AND the LCG sits on the
    LCB — a mismatched call reports the residuals, it does not hide
    them.  Needs the same ``workspace`` ledger path.
    """
    with tempfile.TemporaryDirectory(prefix="openhull_mcp_str_") as tmp:
        ws_path = _workspace_arg(workspace, tmp)
        argv = ["hull-strength", hull_id,
                "--weight", str(weight_kn), "--cb", str(cb),
                "--modulus-deck", str(section_modulus_deck_m3),
                "--modulus-keel", str(section_modulus_keel_m3),
                "--xg", str(xg_m), "--material-k", str(material_k),
                "--density", str(density), "--workspace", ws_path]
        if draft_m > 0.0:
            argv += ["--draft", str(draft_m)]
        if full_form:
            argv += ["--full-form"]
        run = _run_cli(argv, cwd=Path(tmp), timeout_s=timeout_s)
    return _payload(run)


def tool_hull_stl(
    hull_id: str,
    workspace: str = "",
    ascii_stl: bool = False,
    scale_factor: float = 1.0,
    nu: int = 120,
    nv: int = 48,
    batch_cb: str = "",
    batch_lcb: str = "",
    with_iges: bool = False,
    output_dir: str = "",
    timeout_s: int = _DEFAULT_TIMEOUT_S["hull"],
) -> str:
    """Export watertight CFD STL or parametric CFD batch + manifest."""
    out_dir = _default_out(output_dir, "hull_stl")
    out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="openhull_mcp_stl_") as tmp:
        ws_path = _workspace_arg(workspace, tmp)
        argv = [
            "hull-stl", hull_id, "--workspace", ws_path,
            "--scale", str(scale_factor), "--nu", str(nu), "--nv", str(nv),
        ]
        if ascii_stl:
            argv.append("--ascii")
        artifacts: dict[str, Path] = {}
        if batch_cb or batch_lcb:
            bdir = out_dir / f"{hull_id}_batch"
            argv += ["--batch-dir", str(bdir)]
            if batch_cb:
                argv += ["--batch-cb", batch_cb]
            if batch_lcb:
                argv += ["--batch-lcb", batch_lcb]
            if with_iges:
                argv.append("--with-iges")
            artifacts["cfd_batch_manifest.json"] = bdir / "cfd_batch_manifest.json"
        else:
            stl_path = out_dir / f"{hull_id}.stl"
            argv += ["--out", str(stl_path)]
            artifacts[f"{hull_id}.stl"] = stl_path
        run = _run_cli(argv, cwd=Path(tmp), timeout_s=timeout_s)
    return _payload(run, artifacts=artifacts)


def tool_mercier_savitsky(
    lpp_m: float,
    beam_m: float,
    draft_m: float,
    displacement_m3: float,
    speed_ms: float,
    half_entry_angle_deg: float,
    transom_area_m2: float,
    midship_section_area_m2: float,
    cb: float | None = None,
    timeout_s: int = _DEFAULT_TIMEOUT_S["hull"],
) -> str:
    """Mercier-Savitsky (1973) transition-craft resistance (Fr_vol 1..2, M 4..9)."""
    argv = [
        "mercier-savitsky",
        "--lpp", str(lpp_m),
        "--beam", str(beam_m),
        "--draft", str(draft_m),
        "--displacement-m3", str(displacement_m3),
        "--speed", str(speed_ms),
        "--half-entry", str(half_entry_angle_deg),
        "--transom-area", str(transom_area_m2),
        "--midship-area", str(midship_section_area_m2),
    ]
    if cb is not None:
        argv += ["--cb", str(cb)]
    with tempfile.TemporaryDirectory(prefix="openhull_mcp_ms_") as tmp:
        run = _run_cli(argv, cwd=Path(tmp), timeout_s=timeout_s)
    return _payload(run)


def tool_manoeuvring(
    lpp_m: float,
    k_per_s_per_rad: float | None = None,
    t_s: float | None = None,
    v0_ms: float | None = None,
    derivatives_yaml: str = "",
    ship_type: str = "",
    rudder_deg: float = 15.0,
    beam_m: float | None = None,
    draft_m: float | None = None,
    timeout_s: int = _DEFAULT_TIMEOUT_S["hull"],
) -> str:
    """Nomoto K/T indices from measured trials or 10 derivatives (refuses L/B/T alone)."""
    with tempfile.TemporaryDirectory(prefix="openhull_mcp_mn_") as tmp:
        argv = ["manoeuvring", "--lpp", str(lpp_m), "--rudder-deg", str(rudder_deg)]
        if derivatives_yaml:
            dpath = Path(tmp) / "derivatives.yaml"
            dpath.write_text(derivatives_yaml, encoding="utf-8")
            argv += ["--derivatives", str(dpath)]
        if k_per_s_per_rad is not None:
            argv += ["--k", str(k_per_s_per_rad)]
        if t_s is not None:
            argv += ["--t", str(t_s)]
        if v0_ms is not None:
            argv += ["--speed", str(v0_ms)]
        if ship_type:
            argv += ["--ship-type", ship_type]
        if beam_m is not None:
            argv += ["--beam", str(beam_m)]
        if draft_m is not None:
            argv += ["--draft", str(draft_m)]
        run = _run_cli(argv, cwd=Path(tmp), timeout_s=timeout_s)
    return _payload(run)


def tool_energy_efficiency(
    ship_type: str,
    capacity_dwt_t: float,
    v_ref_kn: float,
    mcr_kw: float,
    sfc_g_per_kwh: float,
    fuel: str,
    auxiliary_kw: float = 0.0,
    auxiliary_sfc_g_per_kwh: float | None = None,
    mcr_lim_kw: float | None = None,
    phase: int = 3,
    annual_fuel_t: float | None = None,
    annual_distance_nm: float | None = None,
    cii_year: int = 2025,
    timeout_s: int = _DEFAULT_TIMEOUT_S["hull"],
) -> str:
    """IMO EEDI/EEXI attained vs required and the annual CII A-E rating."""
    argv = [
        "energy-efficiency",
        "--ship-type", ship_type,
        "--capacity-dwt", str(capacity_dwt_t),
        "--v-ref-kn", str(v_ref_kn),
        "--mcr-kw", str(mcr_kw),
        "--sfc-g-per-kwh", str(sfc_g_per_kwh),
        "--fuel", fuel,
        "--auxiliary-kw", str(auxiliary_kw),
        "--phase", str(phase),
        "--cii-year", str(cii_year),
    ]
    if auxiliary_sfc_g_per_kwh is not None:
        argv += ["--auxiliary-sfc-g-per-kwh", str(auxiliary_sfc_g_per_kwh)]
    if mcr_lim_kw is not None:
        argv += ["--mcr-lim-kw", str(mcr_lim_kw)]
    if annual_fuel_t is not None:
        argv += ["--annual-fuel-t", str(annual_fuel_t)]
    if annual_distance_nm is not None:
        argv += ["--annual-distance-nm", str(annual_distance_nm)]
    with tempfile.TemporaryDirectory(prefix="openhull_mcp_en_") as tmp:
        run = _run_cli(argv, cwd=Path(tmp), timeout_s=timeout_s)
    return _payload(run)


def tool_hull_subdiv(
    control_net_yaml: str = "",
    preset: str = "",
    lpp_m: float = 48.0,
    beam_m: float = 9.0,
    depth_m: float = 4.5,
    draft_m: float = 0.0,
    levels: int = 3,
    hull_id: str = "",
    workspace: str = "",
    pdf: bool = True,
    cad_dxf: bool = True,
    svg: bool = False,
    dwg: bool = False,
    stl: bool = False,
    sheet: str = "A2",
    output_dir: str = "",
    timeout_s: int = _DEFAULT_TIMEOUT_S["hull"],
) -> str:
    """Create a DELFTship-style crease Catmull-Clark hull and export PDF/DXF/STL."""
    out_dir = _default_out(output_dir, "hull_subdiv")
    out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="openhull_mcp_subdiv_") as tmp:
        argv = ["hull-subdiv", "--levels", str(levels), "--sheet", sheet]
        if control_net_yaml:
            npath = Path(tmp) / "control_net.yaml"
            npath.write_text(control_net_yaml, encoding="utf-8")
            argv += ["--net", str(npath)]
        elif preset:
            argv += [
                "--preset", preset,
                "--lpp", str(lpp_m),
                "--beam", str(beam_m),
                "--depth", str(depth_m),
            ]
        if draft_m > 0.0:
            argv += ["--draft", str(draft_m)]
        if hull_id:
            ws_path = _workspace_arg(workspace, tmp)
            argv += ["--as-hull-id", hull_id, "--workspace", ws_path]
        stem = hull_id or preset or "subdiv_hull"
        artifacts: dict[str, Path] = {}
        net_out = out_dir / f"{stem}_control_net.json"
        argv += ["--net-out", str(net_out)]
        artifacts[net_out.name] = net_out
        if pdf:
            p_pdf = out_dir / f"{stem}_lines.pdf"
            argv += ["--pdf", str(p_pdf)]
            artifacts[p_pdf.name] = p_pdf
        if cad_dxf:
            p_dxf = out_dir / f"{stem}_lines.dxf"
            argv += ["--cad-dxf", str(p_dxf)]
            artifacts[p_dxf.name] = p_dxf
        if svg:
            p_svg = out_dir / f"{stem}_lines.svg"
            argv += ["--svg", str(p_svg)]
            artifacts[p_svg.name] = p_svg
        if dwg:
            p_dwg = out_dir / f"{stem}_lines.dwg"
            argv += ["--dwg", str(p_dwg)]
            artifacts[p_dwg.name] = p_dwg
        if stl:
            p_stl = out_dir / f"{stem}.stl"
            argv += ["--stl", str(p_stl)]
            artifacts[p_stl.name] = p_stl
        run = _run_cli(argv, cwd=Path(tmp), timeout_s=timeout_s)
    return _payload(run, artifacts=artifacts)


def tool_hull_cage(
    hull_id: str,
    ctrl_u: int = 13,
    ctrl_v: int = 9,
    levels: int = 3,
    name: str = "",
    draft_m: float = 0.0,
    report: bool = True,
    register: bool = True,
    workspace: str = "",
    output_dir: str = "",
    timeout_s: int = _DEFAULT_TIMEOUT_S["hull"],
) -> str:
    """Reconstruct an editable Catmull-Clark control cage from the hull's
    offsets table (design loop, not a replacement for the validated table).

    The station sections are sampled at cosine-clustered parameters, the
    uniform cubic B-spline control points are recovered with the
    ``(C[i-1] + 4 C[i] + C[i+1]) / 6 = P[i]`` system (end controls
    pinned), two centreline rows and flat-bottom/lid creases are added,
    and the result is registered in the workspace subdivision sidecar so
    the local GUI can drag it.  ``report`` measures the cage-vs-offsets
    deviation and indicative hydrostatics at the design draft.  Control
    counts: 13 x 9 is the default design starting point; use 17 x 11
    when the displacement/Cb/KM gates of AGENTS.md section 4 must hold.
    """
    out_dir = _default_out(output_dir, "hull_cage")
    out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="openhull_mcp_cage_") as tmp:
        ws_path = _workspace_arg(workspace, tmp)
        argv = ["hull-cage", hull_id,
                "--ctrl-u", str(int(ctrl_u)), "--ctrl-v", str(int(ctrl_v)),
                "--levels", str(int(levels)), "--workspace", ws_path]
        if name:
            argv += ["--name", name]
        if draft_m > 0.0:
            argv += ["--draft", str(float(draft_m))]
        if report:
            argv.append("--report")
        if not register:
            argv.append("--no-register")
        net_out = out_dir / f"{hull_id}_cage.json"
        argv += ["--net-out", str(net_out)]
        run = _run_cli(argv, cwd=Path(tmp), timeout_s=timeout_s)
    payload = _payload(run, artifacts={net_out.name: net_out})
    if not workspace:
        payload = _with_ephemeral_note(payload)
    return payload


def tool_hull_curvature(
    hull_id: str,
    station_m: float,
    workspace: str = "",
    levels: int = 3,
    scale_m2: float = 0.0,
    max_comb_m: float = 0.0,
    smooth: bool = True,
    comb_json: bool = True,
    svg: bool = True,
    output_dir: str = "",
    timeout_s: int = _DEFAULT_TIMEOUT_S["hull"],
) -> str:
    """Curvature comb of one hull section, table or editable cage.

    The section is cut at ``station_m`` (m from AP) from the registered
    cage when one exists, else from the offsets table, faired with the
    shape-preserving parametric PCHIP and combed with the classical plane
    curvature.  ``scale_m2`` is comb length per unit curvature (auto
    when 0); ``max_comb_m`` caps a single segment.  This is a diagnostic
    — ``fairness``/the deviation report stay the acceptance gates.  The
    JSON carries the section points, normals, curvature and comb
    segments; the SVG is a ready review sheet.
    """
    out_dir = _default_out(output_dir, "hull_curvature")
    out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="openhull_mcp_curv_") as tmp:
        ws_path = _workspace_arg(workspace, tmp)
        argv = ["hull-curvature", hull_id,
                "--station", str(float(station_m)),
                "--levels", str(int(levels)), "--workspace", ws_path]
        if scale_m2 > 0.0:
            argv += ["--scale-m", str(float(scale_m2))]
        if max_comb_m > 0.0:
            argv += ["--max-comb", str(float(max_comb_m))]
        if not smooth:
            argv.append("--no-smooth")
        artifacts: dict[str, Path] = {}
        if comb_json:
            p_json = out_dir / f"{hull_id}_curvature.json"
            argv += ["--out", str(p_json)]
            artifacts[p_json.name] = p_json
        if svg:
            p_svg = out_dir / f"{hull_id}_curvature.svg"
            argv += ["--svg", str(p_svg)]
            artifacts[p_svg.name] = p_svg
        run = _run_cli(argv, cwd=Path(tmp), timeout_s=timeout_s)
    payload = _payload(run, artifacts=artifacts)
    if not workspace:
        payload = _with_ephemeral_note(payload)
    return payload


def tool_fbm_probe(
    path: str,
    preview: bool = True,
    stream: bool = False,
    output_dir: str = "",
    timeout_s: int = _DEFAULT_TIMEOUT_S["hull"],
) -> str:
    """Read a DELFTship ``.fbm`` project envelope (inspection only).

    Returns the container metadata (header, version, identifier, type
    marker, source path, printable project strings) and can write the
    embedded JPEG preview and/or the decompressed TFreeFileBuffer stream.
    The geometry/entity block after the metadata is NOT decoded (the
    dossier's D.5 open item), so this is not a hull importer: the project
    refuses to guess geometry it has not verified.

    ``path`` is read on the caller's real filesystem, so the CLI runs in
    the server's current directory (not a per-call temp dir); the other
    wrappers write artifacts into a temp/output directory and run there.
    A large project can raise ``timeout_s`` like every other tool.
    """
    out_dir = _default_out(output_dir, "fbm_probe")
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = Path(path).stem or "project"
    argv = ["fbm-probe", path]
    artifacts: dict[str, Path] = {}
    if preview:
        p_jpg = out_dir / f"{stem}_preview.jpg"
        argv += ["--preview", str(p_jpg)]
        artifacts[p_jpg.name] = p_jpg
    if stream:
        p_bin = out_dir / f"{stem}_stream.bin"
        argv += ["--stream", str(p_bin)]
        artifacts[p_bin.name] = p_bin
    run = _run_cli(argv, cwd=Path.cwd(), timeout_s=timeout_s)
    return _payload(run, artifacts=artifacts)


def tool_tonnage(
    enclosed_volume_m3: float,
    cargo_volume_m3: float = 0.0,
    draft_m: float = 0.0,
    depth_m: float = 0.0,
    passengers_small: int = 0,
    passengers_other: int = 0,
) -> str:
    """ITC 1969 gross and net tonnage from declared volumes.

    ``enclosed_volume_m3`` is V, the total moulded enclosed volume after
    the convention's exemptions; ``cargo_volume_m3`` is Vc.  GT is
    always returned; NT needs Vc, the assigned draft T and the moulded
    depth D (the module refuses to invent either).  The three statutory
    limits are reported as applied: (4T/3D)^2 <= 1, the 0.25*GT cargo
    floor and the 0.3*GT net floor; fewer than 13 passengers earn no
    passenger term.  This is a calculator, not a survey: the caller owns
    the measured volumes.
    """
    argv = ["tonnage", "--volume", str(float(enclosed_volume_m3))]
    if cargo_volume_m3 > 0.0:
        argv += ["--cargo-volume", str(float(cargo_volume_m3))]
    if draft_m > 0.0:
        argv += ["--draft", str(float(draft_m))]
    if depth_m > 0.0:
        argv += ["--depth", str(float(depth_m))]
    if passengers_small:
        argv += ["--n1", str(int(passengers_small))]
    if passengers_other:
        argv += ["--n2", str(int(passengers_other))]
    with tempfile.TemporaryDirectory(prefix="openhull_mcp_tonnage_") as tmp:
        run = _run_cli(argv, cwd=Path(tmp), timeout_s=_DEFAULT_TIMEOUT_S["hull"])
    return _payload(run)


def tool_inclining(
    displacement_t: float,
    shifts: str,
    km_m: float = 0.0,
    zb_m: float = 0.0,
    bm_m: float = 0.0,
    trim_angle_deg: float | None = None,
    xb_m: float | None = None,
) -> str:
    """Reduce an inclining experiment to GM and zG.

    ``shifts`` is a semicolon-separated list of ``P,L,HEEL`` triples
    (moved weight t, transverse distance m, observed heel deg), e.g.
    ``"100,10,5.71;100,-10,-5.71"``.  Pass ``km_m`` or both
    ``zb_m``/``bm_m``; the least-squares GM and zG are returned with the
    per-shift table and its scatter.  ``trim_angle_deg`` and ``xb_m``
    additionally yield xG.
    """
    argv = ["inclining", "--displacement", str(float(displacement_t))]
    if km_m > 0.0:
        argv += ["--km", str(float(km_m))]
    if zb_m > 0.0:
        argv += ["--zb", str(float(zb_m))]
    if bm_m > 0.0:
        argv += ["--bm", str(float(bm_m))]
    if trim_angle_deg is not None:
        argv += ["--trim", str(float(trim_angle_deg))]
    if xb_m is not None:
        argv += ["--xb", str(float(xb_m))]
    for chunk in str(shifts).split(";"):
        text = chunk.strip()
        if text:
            argv += ["--shift", text]
    with tempfile.TemporaryDirectory(prefix="openhull_mcp_incl_") as tmp:
        run = _run_cli(argv, cwd=Path(tmp), timeout_s=_DEFAULT_TIMEOUT_S["hull"])
    return _payload(run)


def tool_floodable_length(
    hull_id: str,
    draft_m: float,
    depth_m: float,
    workspace: str = "",
    permeability: float = 1.0,
    subdivision_factor: float = 0.0,
) -> str:
    """Floodable length on the margin line for a registered hull.

    Implements the Ship Theory 6-4 tangent limit-damage-waterline
    method: the margin line is 76 mm below the deck at side, each limit
    waterline gives a lost-buoyancy volume and centroid (Eq.6-2), and
    the compartment holding that volume under the margin-line
    section-area curve is solved.  The upper hull above the tabulated
    top waterline is closed WALL-SIDED to ``depth_m`` (declared).  A
    flat deck yields one horizontal tangent line; a sheer profile (the
    Python API takes ``deck_profile``) yields the fan.  ``permeability``
    is mu in (0,1]; ``subdivision_factor`` is the statutory F (0 = not
    declared), and the permissible length is l*F.
    """
    with tempfile.TemporaryDirectory(prefix="openhull_mcp_flood_") as tmp:
        ws_path = _workspace_arg(workspace, tmp)
        argv = ["floodable-length", hull_id,
                "--draft", str(float(draft_m)),
                "--depth", str(float(depth_m)),
                "--permeability", str(float(permeability)),
                "--workspace", ws_path]
        if subdivision_factor > 0.0:
            argv += ["--subdivision-factor", str(float(subdivision_factor))]
        run = _run_cli(argv, cwd=Path(tmp), timeout_s=_DEFAULT_TIMEOUT_S["hull"])
    payload = _payload(run)
    if not workspace:
        payload = _with_ephemeral_note(payload)
    return payload


def taskbook_template_text() -> str:
    """Return the packaged task book template (JBC-anchored example).

    Every quantity carries a provenance tag — [NMRI] (official
    benchmark value), [DERIV] (formula stated inline), [ASSUMED]
    (owner-approved engineering assumption).  Copy it, change the
    numbers, keep the tags: provenance is the discipline that keeps the
    whitelist auditable.
    """
    ref = files("openhull").joinpath("data", "taskbook_template.yaml")
    with as_file(ref) as path:
        return Path(path).read_text(encoding="utf-8")


def build_server():
    """Build the FastMCP server (requires ``openhull[mcp]``).

    The SDK import is deliberately inside this factory: importing the
    module (and running the tests) must not require the optional extra.
    """
    from mcp.server.fastmcp import FastMCP

    mcp = FastMCP(
        "openhull",
        instructions=(
            "OpenHull — parametric ship preliminary design (SI units: "
            "m, t, kW, s; speeds kn at the boundary).  Workflow: 1) "
            "openhull_version to see installed capabilities; 2) fetch "
            "resource openhull://taskbook-template and adapt it into a "
            "task book; 3) openhull_check to preflight the guards; 4) "
            "openhull_run for the full design chain (dimensions, weight, "
            "hydrostatics, IMO IS Code stability, resistance/propulsion, "
            "propeller, seakeeping) or openhull_optimize to sweep "
            "dimension ratios; 5) openhull_rao for zero-speed RAOs "
            "(needs the seakeeping extra).  Handle-based hull tools "
            "(Stage 1): openhull_hull_register puts a hull under a "
            "hull_id in a workspace ledger; openhull_hull_lines / "
            "openhull_hull_attitude / openhull_hull_iges then work on "
            "the HANDLE — pass the SAME workspace path on every call of "
            "a session, or handles do not persist.  openhull_hull_"
            "template grows a NEW parametric ship from a registered "
            "parent (series60 | jbc) onto your dimensions with an "
            "optional Lackenby Cb/LCB target and an advisory ship-type "
            "fit report (Stage 2); openhull_hull_model inspects a "
            "multi-patch IGES file (as-modelled units declared, not "
            "registered into the ledger) and can put it under a model "
            "handle the local GUI renders.  openhull_hull_ffd "
            "deforms a registered hull with a real FFD breadth "
            "bulge/pinch and registers the result under a NEW handle; "
            "openhull_hull_unfold flattens one shell panel "
            "(developability gated - a doubly-curved panel refuses "
            "with its measured drift) and delivers the 1:1 plate DXF. "
            "Stage 3 adds the engineering deeper water: "
            "openhull_hull_kn gives KN cross curves (KG-independent "
            "shape ordinates); openhull_hull_loading assembles a "
            "declared loading condition and reports the balanced "
            "attitude plus the corrected initial-stability summary; "
            "openhull_hull_damage runs the deterministic lost-buoyancy "
            "damage case (residual GZ reported restoring-positive along "
            "the injury side, its equilibrium IS the curve's zero) "
            "with the statutory criteria checks; openhull_hull_strength "
            "returns the still-water and IACS/CCS rule-wave shear / "
            "bending with the deck and keel stress verdicts (the "
            "trochoidal static-wave route is a teaching equivalent that "
            "differs by a factor 1.62 and is never mixed in); "
            "openhull_hull_stl exports watertight CFD STL (or a parametric "
            "variant batch); openhull_mercier_savitsky evaluates pre-planing "
            "transom craft resistance; openhull_manoeuvring computes Nomoto "
            "K/T indices from measured trials or 10 derivatives (explicitly "
            "refusing L/B/T alone); openhull_energy_efficiency computes the "
            "IMO EEDI/EEXI attained-vs-required values and the annual CII "
            "A-E rating (MEPC.364(79)/350(78)/352-354(78)/338(76) and "
            "MARPOL Annex VI Reg 24/25/28); openhull_calcbook exports structured "
            "engineering calculation books with step-by-step audit traces; "
            "openhull_hull_subdiv builds DELFTship-style crease-weighted "
            "Catmull-Clark subdivision hulls (subdiv_chine, subdiv_bulbous, "
            "subdiv_barge, or custom control nets) and delivers vector "
            "PDF/DXF lines plans and watertight CFD STL directly. "
            "The design loop (2026-12-08): openhull_hull_cage turns a "
            "registered offsets table into an editable Catmull-Clark "
            "control cage (13x9 default; 17x11 to hold the section-4 "
            "hydrostatic gates) registered for GUI dragging; "
            "openhull_hull_curvature cuts one section from the table or "
            "the cage and returns its curvature comb (JSON + SVG review "
            "sheet, diagnostic only); openhull_fbm_probe reads a DELFTship "
            ".fbm project envelope (preview/metadata/stream; the geometry "
            "block is not decoded, so it is inspection, not an importer). "
            "Statutory inputs (2026-12-09): openhull_tonnage computes the "
            "ITC 1969 GT/NT from declared volumes with the three "
            "convention limits (a calculator, not a survey); "
            "openhull_inclining reduces an inclining trial to GM/zG by "
            "least squares on the shift moments; "
            "openhull_floodable_length builds the margin-line tangent "
            "limit waterlines and the compartment that floods to each "
            "(wall-sided above the tabulated top; flat deck = one line). " +
            "The toolchain "
            "refuses out-of-applicability inputs with a stated reason — "
            "never bypass a refusal by editing the guard; fix the task "
            "book.  Stability criteria outcomes are reported, never "
            "decided: the verdict belongs to the naval architect."
        ),
    )
    # explicit wire names: harnesses flatten tool lists across servers,
    # so generic names like "check" would collide — every tool carries
    # the openhull_ prefix (the code-side names stay tool_*)
    for fn, name in (
        (tool_version, "openhull_version"),
        (tool_check, "openhull_check"),
        (tool_run, "openhull_run"),
        (tool_calcbook, "openhull_calcbook"),
        (tool_optimize, "openhull_optimize"),
        (tool_rao, "openhull_rao"),
        (tool_hull_register, "openhull_hull_register"),
        (tool_hull_lines, "openhull_hull_lines"),
        (tool_hull_attitude, "openhull_hull_attitude"),
        (tool_hull_iges, "openhull_hull_iges"),
        (tool_hull_template, "openhull_hull_template"),
        (tool_hull_subdiv, "openhull_hull_subdiv"),
        (tool_hull_cage, "openhull_hull_cage"),
        (tool_hull_curvature, "openhull_hull_curvature"),
        (tool_fbm_probe, "openhull_fbm_probe"),
        (tool_tonnage, "openhull_tonnage"),
        (tool_inclining, "openhull_inclining"),
        (tool_floodable_length, "openhull_floodable_length"),
        (tool_hull_model, "openhull_hull_model"),
        (tool_hull_ffd, "openhull_hull_ffd"),
        (tool_hull_stl, "openhull_hull_stl"),
        (tool_hull_unfold, "openhull_hull_unfold"),
        (tool_hull_kn, "openhull_hull_kn"),
        (tool_hull_loading, "openhull_hull_loading"),
        (tool_hull_damage, "openhull_hull_damage"),
        (tool_hull_strength, "openhull_hull_strength"),
        (tool_mercier_savitsky, "openhull_mercier_savitsky"),
        (tool_manoeuvring, "openhull_manoeuvring"),
        (tool_energy_efficiency, "openhull_energy_efficiency"),
    ):
        mcp.tool(name=name)(fn)
    mcp.resource("openhull://taskbook-template")(taskbook_template_text)
    return mcp


def main() -> int:
    """Console-script entry: serve MCP over stdio (blocks)."""
    server = build_server()
    server.run()
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
