"""Verification tests for the 5 Stage 4 curriculum lab packs (`examples/curriculum/`).

Ensures every published lab YAML config and documented workflow stays
executable, deterministic, and true to the §5/§6 scientific contract.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from openhull.cli import run_captured, run_taskbook
from openhull.manoeuvring import (
    kt_from_dimensions,
    kt_from_measured,
    kt_plausibility,
    turning_diameter_m,
)
from openhull.mercier_savitsky import mercier_savitsky_resistance
from openhull.spec import SpecValidationError

CURR_DIR = Path(__file__).resolve().parent.parent / "examples" / "curriculum"


def test_curriculum_pack_files_present():
    expected = (
        "README.md",
        "lab01_dimensions_balance.md",
        "lab01_taskbook.yaml",
        "lab02_hydrostatics_trim_heel.md",
        "lab03_stability_capsize.md",
        "lab03_high_kg_taskbook.yaml",
        "lab04_resistance_propulsion.md",
        "lab05_damage_strength_calcbook.md",
        "lab05_loading.yaml",
    )
    for name in expected:
        assert (CURR_DIR / name).is_file(), f"missing curriculum file: {name}"


def test_lab01_dimensions_freeboard_and_guard_refusal(tmp_path: Path):
    summary = run_taskbook(CURR_DIR / "lab01_taskbook.yaml")
    assert summary["taskbook_id"] == "LAB-01"
    assert summary["iterations"] == 3
    assert summary["displacement_t"] == pytest.approx(56622.0, abs=10.0)
    assert summary["freeboard"]["verdict"] == "PASS"
    assert summary["stability_criteria"]["gm0_m"] == pytest.approx(3.41, abs=0.05)

    bad_yaml = (CURR_DIR / "lab01_taskbook.yaml").read_text(
        encoding="utf-8",
    ).replace("block_coefficient_design: 0.800", "block_coefficient_design: 0.950")
    bad_path = tmp_path / "bad_lab01.yaml"
    bad_path.write_text(bad_yaml, encoding="utf-8")
    rc, out, _ = run_captured(["check", str(bad_path), "--json"])
    assert rc == 1
    doc = json.loads(out)
    assert doc["predicted_refusals"] >= 1
    assert any(not g["pass"] for g in doc["gates"])


def test_lab02_lines_attitude_ffd_and_unfold_guard(tmp_path: Path):
    ws = str(tmp_path / "ws2.json")
    rc, _, err = run_captured([
        "hull-register", "--parent", "series60_digitised",
        "--hull-id", "s60_lab", "--workspace", ws,
    ])
    assert rc == 0, err

    rc, out, err = run_captured([
        "hull-attitude", "s60_lab", "--draft", "12.0", "--trim", "1.5",
        "--workspace", ws, "--mode", "teaching",
    ])
    assert rc == 0, err
    att = json.loads(out)
    assert att["buoyancy"]["volume_rel_diff"] <= 1e-3

    rc, _, err = run_captured([
        "hull-template", "--parent", "series60", "--hull-id", "s60_tuned",
        "--lpp", "220", "--beam", "36", "--draft", "13.5", "--cb", "0.815",
        "--workspace", ws,
    ])
    assert rc == 0, err

    rc, _, err = run_captured([
        "hull-ffd", "s60_lab", "--bulge", "0.5", "0.06", "0.3",
        "--as-hull-id", "s60_bulged", "--workspace", ws,
    ])
    assert rc == 0, err

    rc, out_u, err_u = run_captured([
        "hull-unfold", "s60_lab", "--x", "60:120", "--z", "0:8",
        "--workspace", ws,
    ])
    # Doubly curved midship bilge refuses honestly under the §6 developability gate
    assert rc != 0
    assert "drift" in (out_u + err_u).lower() or "residual" in (out_u + err_u).lower()


def test_lab03_high_kg_degrades_is_code_versus_baseline():
    high = run_taskbook(CURR_DIR / "lab03_high_kg_taskbook.yaml")
    assert high["taskbook_id"] == "LAB-03-HIGH-KG"
    assert high["stability_criteria"]["gm0_m"] == pytest.approx(0.09, abs=0.02)
    assert all(not c["passed"] for c in high["stability_criteria"]["criteria"])


def test_lab04_resistance_mercier_savitsky_and_manoeuvring():
    ayre_jbc = run_taskbook("examples/taskbook_bulk_carrier.yaml")
    assert ayre_jbc["propeller_design"].get("resistance") is None

    holtrop_jbc = run_taskbook("examples/taskbook_bulk_carrier_holtrop.yaml")
    res = holtrop_jbc["propeller_design"]["resistance"]
    assert res["method"] == "holtrop_mennen"
    assert res["pe_bare_kw"] == pytest.approx(11103.0, abs=10.0)

    ms = mercier_savitsky_resistance(
        lpp_m=40.0, beam_m=8.0, draft_m=2.1, displacement_m3=320.0,
        speed_ms=11.0, half_entry_angle_deg=15.0,
        transom_area_m2=6.0, midship_section_area_m2=11.5,
    )
    assert ms.froude_volumetric == pytest.approx(1.343, abs=0.01)
    assert ms.resistance_kn == pytest.approx(225.42, abs=1.0)

    mn = kt_from_measured(
        k_per_s_per_rad=0.08, t_s=28.0, lpp_m=140.0, v0_ms=7.5,
    )
    plaus = kt_plausibility(
        k_prime=mn.k_prime, t_prime=mn.t_prime,
        lpp_m=140.0, ship_type="full_load_cargo",
    )
    diam = turning_diameter_m(
        k_per_s_per_rad=0.08, rudder_rad=math.radians(15.0),
        steady_speed_ms=7.5,
    )
    assert plaus["verdict"] == "in_band"
    assert diam == pytest.approx(716.2, abs=1.0)
    with pytest.raises(SpecValidationError):
        kt_from_dimensions(lpp_m=140.0, beam_m=22.0, draft_m=8.0)


@pytest.mark.timeout(600)
@pytest.mark.slow
def test_lab05_loading_damage_strength_and_calcbook(tmp_path: Path):
    ws = str(tmp_path / "ws5.json")
    rc, _, err = run_captured([
        "hull-register", "--parent", "series60_digitised",
        "--hull-id", "s60_final", "--workspace", ws,
    ])
    assert rc == 0, err

    rc, out_load, err = run_captured([
        "hull-loading", "s60_final",
        "--condition", str(CURR_DIR / "lab05_loading.yaml"),
        "--workspace", ws,
    ])
    assert rc == 0, err
    ld = json.loads(out_load)
    assert ld["assembly"]["displacement_t"] == pytest.approx(92900.7, abs=5.0)
    assert ld["stability"]["free_surface_correction"] == pytest.approx(9.848, abs=0.05)

    rc, out_dmg, err = run_captured([
        "hull-damage", "s60_final",
        "--condition", str(CURR_DIR / "lab05_loading.yaml"),
        "--damage", "Cargo Hold 3",
        "--workspace", ws,
    ])
    assert rc == 0, err
    dd = json.loads(out_dmg)
    assert dd["damaged"]["draft_mid_m"] == pytest.approx(10.503, abs=0.02)
    assert all(c["verdict"] == "PASS" for c in dd["checks"].values())

    rc, out_str, err = run_captured([
        "hull-strength", "s60_final",
        "--weight", "1669050", "--cb", "0.7985",
        "--modulus-deck", "62.0", "--modulus-keel", "72.0",
        "--full-form", "--workspace", ws,
    ])
    assert rc == 0, err
    sd = json.loads(out_str)
    assert sd["strength"]["overall"] == "PASS"

    cb_html = tmp_path / "lab05_calcbook.html"
    rc, _, err = run_captured([
        "calcbook", "examples/taskbook_bulk_carrier_holtrop.yaml",
        "--format", "html", "--mode", "teaching", "--out", str(cb_html),
    ])
    assert rc == 0, err
    assert "<!DOCTYPE html>" in cb_html.read_text(encoding="utf-8")
