"""Tonnage anchors: ITC 1969 GT/NT (Lin Yan section 3.5.1)."""

from __future__ import annotations

import math

import pytest

from openhull import load_parent_offsets
from openhull.spec import SpecValidationError
from openhull.tonnage import (
    enclosed_volume_below_deck,
    gross_tonnage,
    net_tonnage,
    tonnage,
    tonnage_from_hull,
)


def test_gt_anchor_at_v_10000():
    """K1 = 0.2 + 0.02*lg(10000) = 0.28; GT = 2800 exactly."""
    doc = gross_tonnage(10000.0)
    assert doc["k1"] == pytest.approx(0.28, abs=1e-12)
    assert doc["gt"] == pytest.approx(2800.0, abs=1e-9)


def test_gt_anchor_at_v_one_million():
    doc = gross_tonnage(1_000_000.0)
    assert doc["k1"] == pytest.approx(0.32, abs=1e-12)
    assert doc["gt"] == pytest.approx(320_000.0, abs=1e-6)


def test_gt_refuses_non_positive_volume():
    for bad in (0.0, -5.0, float("nan")):
        with pytest.raises(SpecValidationError) as exc:
            gross_tonnage(bad)
        assert exc.value.field == "enclosed_volume_m3"


def test_nt_is_the_formula_above_all_floors():
    """GT=10000, Vc=20000, T=10, D=15: the cargo term governs."""
    gt = 10000.0
    doc = net_tonnage(gross_tonnage_value=gt, cargo_volume_m3=20000.0,
                      draft_m=10.0, depth_m=15.0)
    k2 = 0.2 + 0.021 * math.log10(20000.0)
    ratio = (4 * 10.0 / (3 * 15.0)) ** 2
    expect = k2 * 20000.0 * ratio
    assert doc["k2"] == pytest.approx(k2, abs=1e-12)
    assert doc["ratio_4t_3d_squared"] == pytest.approx(ratio, abs=1e-12)
    assert doc["cargo_term"] == pytest.approx(expect, abs=1e-6)
    assert doc["nt"] == pytest.approx(expect, abs=1e-6)
    assert doc["caps"]["cargo_floor_0_25_gt_applied"] is False
    assert doc["caps"]["nt_floor_0_30_gt_applied"] is False


def test_nt_applies_the_0_25_gt_cargo_floor_then_the_0_30_gt_floor():
    gt = 10000.0
    doc = net_tonnage(gross_tonnage_value=gt, cargo_volume_m3=5000.0,
                      draft_m=10.0, depth_m=15.0)
    assert doc["cargo_term_raw"] < 0.25 * gt
    assert doc["cargo_term"] == pytest.approx(0.25 * gt, abs=1e-9)
    assert doc["caps"]["cargo_floor_0_25_gt_applied"] is True
    assert doc["nt"] == pytest.approx(0.3 * gt, abs=1e-9)
    assert doc["caps"]["nt_floor_0_30_gt_applied"] is True


def test_nt_caps_the_4t_3d_ratio_at_one():
    doc = net_tonnage(gross_tonnage_value=50000.0, cargo_volume_m3=30000.0,
                      draft_m=20.0, depth_m=12.0)
    assert doc["ratio_4t_3d_squared"] > 1.0
    assert doc["ratio_used"] == 1.0
    assert doc["caps"]["ratio_capped"] is True
    assert doc["cargo_term_raw"] == pytest.approx(doc["k2"] * 30000.0)


def test_nt_zeroes_fewer_than_13_passengers():
    """The book's explicit rule: N1+N2 < 13 -> both counts zero."""
    doc = net_tonnage(gross_tonnage_value=10000.0, cargo_volume_m3=20000.0,
                      draft_m=10.0, depth_m=15.0,
                      passengers_small=5, passengers_other=5)
    assert doc["passengers_small"] == 0
    assert doc["passengers_other"] == 0
    assert doc["passenger_term"] == 0.0
    assert "zero" in doc["passenger_rule"]


def test_nt_counts_13_or_more_passengers():
    doc = net_tonnage(gross_tonnage_value=10000.0, cargo_volume_m3=20000.0,
                      draft_m=10.0, depth_m=15.0,
                      passengers_small=10, passengers_other=10)
    k3 = 1.25 * (10000.0 + 10000.0) / 10000.0
    assert doc["k3"] == pytest.approx(k3, abs=1e-12)
    assert doc["passenger_term"] == pytest.approx(k3 * (10 + 1.0), abs=1e-9)
    assert doc["nt"] == pytest.approx(doc["cargo_term"]
                                      + doc["passenger_term"], abs=1e-9)


def test_nt_k2_has_no_hidden_cap():
    """K2 = 0.2 + 0.021 lg Vc runs straight through: Vc = 60 000 gives
    0.300341..., not a rounded/capped 0.3 (review round 4, item 10)."""
    doc = net_tonnage(gross_tonnage_value=30000.0, cargo_volume_m3=60000.0,
                      draft_m=16.5, depth_m=24.75)
    assert doc["k2"] == pytest.approx(0.30034117625805656, abs=1e-15)
    assert doc["k2"] != pytest.approx(0.3, abs=1e-9)
    doc = net_tonnage(gross_tonnage_value=30000.0, cargo_volume_m3=100000.0,
                      draft_m=16.5, depth_m=24.75)
    assert doc["k2"] == pytest.approx(0.305, abs=1e-15)


def test_tonnage_returns_gt_only_without_cargo_volume():
    doc = tonnage(enclosed_volume_m3=10000.0)
    assert doc["gt"] == pytest.approx(2800.0, abs=1e-9)
    assert doc["nt"] is None
    assert "cargo-space volume" in doc["nt_note"]


def test_tonnage_refuses_nt_without_draft_or_depth():
    with pytest.raises(SpecValidationError) as exc:
        tonnage(enclosed_volume_m3=10000.0, cargo_volume_m3=5000.0,
                draft_m=None, depth_m=15.0)
    assert exc.value.field == "draft_m/depth_m"


def test_tonnage_refuses_cargo_volume_above_the_enclosed_volume():
    with pytest.raises(SpecValidationError) as exc:
        tonnage(enclosed_volume_m3=10000.0, cargo_volume_m3=12000.0,
                draft_m=10.0, depth_m=15.0)
    assert exc.value.field == "cargo_volume_m3"


def test_hull_helper_extends_the_top_ring_wall_sided():
    table = load_parent_offsets()
    doc = enclosed_volume_below_deck(table, 24.75)
    top = float(table.waterlines[-1])
    assert doc["top_waterline_m"] == pytest.approx(top)
    assert doc["wall_sided_above_top"] is True
    assert doc["wall_sided_extension_m3"] == pytest.approx(
        doc["waterplane_area_top_m2"] * (24.75 - top), abs=1e-6)
    assert doc["enclosed_volume_m3"] == pytest.approx(
        doc["volume_to_top_waterline_m3"]
        + doc["wall_sided_extension_m3"], abs=1e-6)


def test_hull_helper_refuses_a_deck_below_the_tabulated_top():
    table = load_parent_offsets()
    with pytest.raises(SpecValidationError) as exc:
        enclosed_volume_below_deck(table, 10.0)
    assert exc.value.field == "depth_m"


def test_tonnage_from_hull_series60_is_positive_and_declared():
    table = load_parent_offsets()
    doc = tonnage_from_hull(table, depth_m=24.75, draft_m=16.5,
                            cargo_volume_m3=100000.0)
    assert doc["ok"] is True
    assert doc["gt"] > 0.0 and doc["nt"] > 0.0
    assert doc["volume_breakdown"]["wall_sided_above_top"] is True
    assert doc["volume_breakdown"]["total_m3"] == pytest.approx(
        doc["volume_breakdown"]["body_below_deck_m3"]
        + doc["volume_breakdown"]["above_deck_m3"])
    # deterministic: the same declared inputs give the same numbers
    again = tonnage_from_hull(table, depth_m=24.75, draft_m=16.5,
                              cargo_volume_m3=100000.0)
    assert again["gt"] == doc["gt"] and again["nt"] == doc["nt"]


def test_tonnage_cli_declared_path(capsys):
    import json

    from openhull.cli import main as cli_main

    assert cli_main(["tonnage", "--volume", "10000"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["gt"] == pytest.approx(2800.0, abs=1e-9)
    assert doc["nt"] is None

    assert cli_main([
        "tonnage", "--volume", "10000", "--cargo-volume", "5000",
        "--draft", "10", "--depth", "15",
    ]) == 0
    doc = json.loads(capsys.readouterr().out)
    expect = net_tonnage(
        gross_tonnage_value=gross_tonnage(10000.0)["gt"],
        cargo_volume_m3=5000.0, draft_m=10.0, depth_m=15.0)
    assert doc["nt"] == pytest.approx(expect["nt"], abs=1e-9)


def test_tonnage_cli_needs_a_volume_or_a_hull(capsys):
    from openhull.cli import main as cli_main

    assert cli_main(["tonnage"]) == 2
    err = capsys.readouterr().err
    assert "volume" in err and "declared enclosed volume" in err
