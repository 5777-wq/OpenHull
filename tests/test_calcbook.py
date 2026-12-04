"""Tests for Stage 4.1 AuditTrace & Calculation Book engine (`calcbook.py`).

Three-tier verification per AGENTS.md §8:
  Tier 1: structured AuditTrace schema, §5 whitelist citations, mode &
          format refusal guards, offline HTML zero-external-URL invariant,
          LaTeX escaping;
  Tier 2: teaching vs engineering dual-mode consistency, skipped/refused
          propulsion & missing-KG state honesty (unchecked != pass);
  Tier 3: JBC task-book end-to-end calculation book (MD / HTML / LaTeX),
          CLI `openhull calcbook`, and MCP `tool_calcbook`.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from openhull import (
    CalcBook,
    SpecValidationError,
    build_calcbook,
    build_calcbook_from_summary,
    render_calcbook_html,
    render_calcbook_latex,
    render_calcbook_markdown,
    write_calcbook,
)
from openhull.cli import main as cli_main
from openhull.mcp_server import tool_calcbook

TASKBOOK = "examples/taskbook_bulk_carrier.yaml"


@pytest.fixture(scope="module")
def jbc_book() -> CalcBook:
    return build_calcbook(TASKBOOK, mode="teaching")


# ---------------------------------------------------------------------------
# Tier 1: schema, citations, offline HTML, LaTeX escaping, §6 guards
# ---------------------------------------------------------------------------


def test_jbc_calcbook_contains_full_audit_trace_chain(jbc_book: CalcBook):
    doc = jbc_book.to_dict()
    assert doc["schema"] == "openhull-calcbook-v1"
    assert doc["taskbook_id"] == "TB-001"
    ids = [t["step_id"] for t in doc["traces"]]
    for expected in (
        "dimensions.weight_balance",
        "freeboard.icll_type_b",
        "hydrostatics.kb_bmt_km",
        "stability.intact_is_code",
        "stability.weather_criterion",
        "propulsion.propeller",
        "seakeeping.natural_periods",
    ):
        assert expected in ids, ids
    for trace in doc["traces"]:
        assert trace["whitelist_ref"].startswith("AGENTS.md §5")
        assert trace["formula_latex"]
        assert trace["substitution"]
        assert "status" in trace["guard_status"]
        assert "teaching_note" in trace


def test_offline_html_has_no_external_urls(jbc_book: CalcBook):
    html_text = render_calcbook_html(jbc_book)
    assert "<!DOCTYPE html>" in html_text
    assert "http://" not in html_text
    assert "https://" not in html_text
    assert "TB-001" in html_text
    assert "KM = " in html_text


def test_latex_renderer_escapes_special_characters(jbc_book: CalcBook):
    # Inject a special character into a copy of taskbook_id to check escaping
    patched = build_calcbook_from_summary(
        {**jbc_book.summary, "taskbook_id": "TB_001 & 100%"},
        mode="teaching",
    )
    tex = render_calcbook_latex(patched)
    assert r"\documentclass" in tex
    assert r"\end{document}" in tex
    assert r"TB\_001 \& 100\%" in tex
    assert r"\begin{tabular}" in tex


def test_invalid_mode_and_format_refuse(jbc_book: CalcBook, tmp_path: Path):
    with pytest.raises(SpecValidationError) as exc_mode:
        build_calcbook_from_summary(jbc_book.summary, mode="fancy")
    assert exc_mode.value.field == "mode"

    with pytest.raises(SpecValidationError) as exc_fmt:
        write_calcbook(jbc_book, tmp_path / "out.docx", fmt="docx")
    assert exc_fmt.value.field == "format"


# ---------------------------------------------------------------------------
# Tier 2: engineering vs teaching mode & declared-skip honesty
# ---------------------------------------------------------------------------


def test_engineering_mode_omits_teaching_notes(jbc_book: CalcBook):
    eng = build_calcbook_from_summary(jbc_book.summary, mode="engineering")
    eng_doc = eng.to_dict()
    assert all("teaching_note" not in t for t in eng_doc["traces"])
    md_eng = render_calcbook_markdown(eng)
    md_teach = render_calcbook_markdown(jbc_book)
    assert "原理说明" not in md_eng
    assert "原理说明" in md_teach
    # Numeric substitutions stay identical across both modes
    assert eng_doc["principals"] == jbc_book.to_dict()["principals"]


def test_missing_kg_records_explicit_skipped_trace():
    no_kg = build_calcbook_from_summary({
        "taskbook_id": "NO-KG",
        "ship_type": "bulk_carrier",
        "lpp_m": 200.0,
        "beam_m": 32.0,
        "depth_m": 18.0,
        "draft_m": 11.5,
        "displacement_t": 58000.0,
        "deadweight_t": 45000.0,
        "lightship_t": 13000.0,
        "cb_target": 0.80,
        "deadweight_ratio_achieved": 0.7759,
        "iterations": 3,
        "hydrostatics": [{
            "draft_m": 11.5,
            "displacement_volume_m3": 56585.0,
            "displacement_t": 58000.0,
            "waterplane_area_m2": 5700.0,
            "kb_m": 6.0,
            "bmt_m": 8.0,
            "bml_m": 240.0,
            "km_m": 14.0,
            "tpc_t_per_cm": 58.4,
            "mtc_tm_per_cm": 690.0,
            "cb": 0.80,
            "cw": 0.89,
            "lcb_pct_lpp": 1.2,
            "lcf_pct_lpp": 0.4,
        }],
    })
    by_id = {t.step_id: t for t in no_kg.traces}
    assert by_id["stability.intact_is_code"].guard_status["status"] == "SKIPPED"
    assert by_id["propulsion.propeller"].guard_status["status"] == "SKIPPED"


# ---------------------------------------------------------------------------
# Tier 3: in-band propeller + CLI subcommand + MCP tool integration
# ---------------------------------------------------------------------------


_IN_BAND_YAML = """\
schema_version: 1
taskbook_id: CALC-45K
ship_type: bulk_carrier
requirements:
  deadweight_t: 45000
  service_speed_kn: 16.0
  kg_m: 9.5
  drafts:
    design_draft_m: 11.6
constraints:
  block_coefficient_design: 0.80
propeller:
  blades_z: 4
  expanded_area_ratio: 0.55
  rpm: 100
  shaft_immersion_m: 6.0
  shaft_efficiency: 0.98
  relative_rotative_eff: 0.99
"""


def test_cli_calcbook_writes_all_three_formats_and_json(tmp_path: Path, capsys):
    tb = tmp_path / "tb.yaml"
    tb.write_text(_IN_BAND_YAML, encoding="utf-8")

    for fmt in ("md", "html", "tex"):
        out = tmp_path / f"book.{fmt}"
        rc = cli_main([
            "calcbook", str(tb), "--format", fmt, "--out", str(out), "--json",
        ])
        assert rc == 0
        assert out.is_file() and out.stat().st_size > 400
        payload = json.loads(capsys.readouterr().out)
        assert payload["schema"] == "openhull-calcbook-v1"
        steps = {t["step_id"]: t for t in payload["traces"]}
        assert "propulsion.power_and_propeller" in steps
        assert steps["propulsion.power_and_propeller"]["guard_status"]["status"] == "PASS"


def test_mcp_tool_calcbook_generates_artifact(tmp_path: Path):
    doc = json.loads(tool_calcbook(
        _IN_BAND_YAML, format="html", mode="teaching", output_dir=str(tmp_path),
    ))
    assert doc["ok"] is True, doc.get("stderr_tail")
    assert doc["result"]["schema"] == "openhull-calcbook-v1"
    html_path = Path(doc["artifacts"]["calcbook.html"])
    assert html_path.is_file()
    html_text = html_path.read_text(encoding="utf-8")
    assert "http://" not in html_text and "https://" not in html_text
    assert "CALC-45K" in html_text
