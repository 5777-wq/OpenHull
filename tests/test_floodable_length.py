"""Floodable-length anchors: Ship Theory vol.1 sections 6-4/6-5."""

from __future__ import annotations

import numpy as np
import pytest

from openhull import OffsetsTable, load_parent_offsets
from openhull.floodable_length import floodable_length
from openhull.spec import SpecValidationError


def _barge():
    stations = np.linspace(0.0, 100.0, 21)
    waterlines = np.linspace(0.0, 10.0, 11)
    half = np.full((21, 11), 10.0)
    return OffsetsTable(lpp=100.0, beam=20.0, stations=stations,
                        waterlines=waterlines, half_breadths=half)


def _analytic_barge_length(mu: float = 1.0) -> float:
    # deck 12 m, margin 11.924 m, draft 6 m, vertical sides
    margin = 12.0 - 0.076
    lost = 100.0 * 20.0 * (margin - 6.0)
    area_margin = 20.0 * margin
    return lost / (mu * area_margin)


def test_flat_deck_barge_matches_the_hand_calculation():
    doc = floodable_length(_barge(), design_draft_m=6.0, depth_m=12.0)
    assert doc["n_records"] == 1          # one horizontal tangent line
    assert doc["floodable_length_m"] == pytest.approx(
        _analytic_barge_length(), rel=1e-9)
    comp = doc["compartment"]
    expected_l = _analytic_barge_length()
    assert comp["b_m"] - comp["a_m"] == pytest.approx(expected_l, rel=1e-9)
    assert comp["centroid_m"] == pytest.approx(50.0, abs=1e-6)
    assert doc["records"][0]["lost_buoyancy_m3"] == pytest.approx(
        100.0 * 20.0 * (11.924 - 6.0), rel=1e-9)


def test_permeability_scales_the_compartment_volume():
    doc = floodable_length(_barge(), design_draft_m=6.0, depth_m=12.0,
                           permeability=0.5)
    assert doc["floodable_length_m"] == pytest.approx(
        _analytic_barge_length(0.5), rel=1e-9)
    assert doc["records"][0]["target_gross_volume_m3"] == pytest.approx(
        2.0 * doc["records"][0]["lost_buoyancy_m3"], rel=1e-12)


def test_permeability_so_low_the_whole_ship_cannot_reach_the_limit():
    doc = floodable_length(_barge(), design_draft_m=6.0, depth_m=12.0,
                           permeability=0.4)
    rec = doc["records"][0]
    assert rec["whole_ship_below_limit"] is True
    assert rec["length_m"] == pytest.approx(100.0, abs=1e-9)


def test_subdivision_factor_scales_the_permissible_length():
    doc = floodable_length(_barge(), design_draft_m=6.0, depth_m=12.0,
                           subdivision_factor=0.5)
    assert doc["permissible_length_m"] == pytest.approx(
        doc["floodable_length_m"] * 0.5, rel=1e-12)


def test_series60_flat_deck_gives_a_finite_length():
    table = load_parent_offsets()
    doc = floodable_length(table, design_draft_m=16.5, depth_m=24.75)
    assert doc["n_records"] == 1
    length = doc["floodable_length_m"]
    assert 0.0 < length < table.lpp
    assert doc["records"][0]["lost_buoyancy_m3"] > 0.0
    assert doc["wall_sided_above_top"] is True


def test_a_deck_sheer_profile_produces_the_tangent_fan():
    table = load_parent_offsets()
    x = np.linspace(0.0, table.lpp, 21)
    sheer = 24.75 + 1.5 * np.sin(np.pi * x / table.lpp)
    profile = np.column_stack([x, sheer])
    doc = floodable_length(table, design_draft_m=16.5,
                           deck_profile=profile)
    assert doc["n_records"] >= 3
    assert all(rec["length_m"] > 0.0 for rec in doc["records"])
    # every tangent line sits at or below the margin line
    for rec in doc["records"]:
        slope = rec["trim_slope"]
        intercept = rec["limit_waterline_intercept_m"]
        margin = np.interp(x, x, sheer) - 0.076
        assert np.all(intercept + slope * x <= margin + 1e-9)


def test_refuses_a_deck_below_the_tabulated_top():
    with pytest.raises(SpecValidationError) as exc:
        floodable_length(_barge(), design_draft_m=6.0, depth_m=10.0)
    assert exc.value.field == "deck/margin line"


def test_refuses_a_draft_above_the_table_top():
    with pytest.raises(SpecValidationError) as exc:
        floodable_length(_barge(), design_draft_m=10.5, depth_m=12.0)
    assert exc.value.field == "design_draft_m"


def test_refuses_a_missing_deck():
    with pytest.raises(SpecValidationError) as exc:
        floodable_length(_barge(), design_draft_m=6.0)
    assert exc.value.field == "depth_m"


def test_refuses_bad_permeability_and_factor():
    for field, over in (
            ("permeability", {"permeability": 0.0}),
            ("permeability", {"permeability": 1.2}),
            ("subdivision_factor", {"subdivision_factor": 0.0}),
            ("subdivision_factor", {"subdivision_factor": 1.2})):
        kw = dict(design_draft_m=6.0, depth_m=12.0)
        kw.update(over)
        with pytest.raises(SpecValidationError) as exc:
            floodable_length(_barge(), **kw)
        assert exc.value.field == field


def test_floodable_length_cli_round_trip(tmp_path, capsys):
    import json

    from openhull import Workspace
    from openhull.cli import main as cli_main

    ws_path = tmp_path / "ws.json"
    ws = Workspace()
    ws.register_hull(_barge(), "barge")
    ws.save(ws_path)
    assert cli_main([
        "floodable-length", "barge", "--draft", "6", "--depth", "12",
        "--workspace", str(ws_path),
    ]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["floodable_length_m"] == pytest.approx(
        _analytic_barge_length(), rel=1e-9)
    assert doc["hull_id"] == "barge"


def test_floodable_length_cli_refusal_is_four_elements(tmp_path, capsys):
    from openhull import Workspace
    from openhull.cli import main as cli_main

    ws_path = tmp_path / "ws.json"
    ws = Workspace()
    ws.register_hull(_barge(), "barge")
    ws.save(ws_path)
    assert cli_main([
        "floodable-length", "barge", "--draft", "6", "--depth", "10",
        "--workspace", str(ws_path),
    ]) == 2
    err = capsys.readouterr().err
    assert "deck/margin line" in err and "wall-sided" in err
