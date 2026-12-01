"""Stage 3.4 - standard loading conditions.

A condition = the DECLARED lightship + compartment fill items.  The
assembly conserves weight and moments exactly, the B2 balance
returns the floating attitude, and the initial-stability summary
applies the free-surface correction with the EXACT geometric surface
inertia of the loaded compartments.  Anchors:

* l1  assembly identity - hand-computed weighted totals reproduce
  EXACTLY (weight, LCG, VCG);
* l2  read-back - the B2 balance displaces EXACTLY the assembled
  weight (Archimedes read-back, rel <= 1e-6) and puts B under LCG;
* l3  zero-load degeneration - a bare lightship condition rides the
  PROVEN two-degree-of-freedom chain (same drafts within tolerance);
* l4  fill inversion - 0.5 on a prismatic compartment lands EXACTLY
  on the mid level with half the volume; fill 1/0 carry no surface;
* l5  free-surface closed form - the mirrored rectangle pair gives
  i_x = l*B^3/12 on the full-beam box and the shifted pair value on
  the wing band; the report's correction == sum(rho*i)/Delta;
* l6  real ship - the default scheme on the Series 60 parent loads
  to a converged attitude (heel ~ 0 for symmetric items, positive
  corrected GM, read-back inside the gate);
* l7  CLI hull-loading subprocess contract + refusals (unknown
  compartment, overfill, an unfloatable over-heavy condition).

Constitution: assembly + whitelisted stability chains - no section 5
entry.
"""

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from openhull import (
    OffsetsTable,
    load_parent_offsets,
    floating_position,
)
from openhull.arrangement import (
    Arrangement,
    Compartment,
    default_bulk_carrier_arrangement,
)
from openhull.loading import (
    ConditionSpec,
    LoadItem,
    load_condition,
)

HERE = Path(__file__).resolve().parent.parent
CLI = [sys.executable, "-X", "utf8", "-m", "openhull.cli"]


@pytest.fixture(scope="module")
def barge() -> OffsetsTable:
    stations = np.linspace(0.0, 100.0, 21)
    waterlines = np.linspace(0.0, 10.0, 11)
    y = np.full((21, 11), 4.0)
    return OffsetsTable(lpp=100.0, beam=8.0, stations=stations,
                        waterlines=waterlines, half_breadths=y)


@pytest.fixture(scope="module")
def s60() -> OffsetsTable:
    return load_parent_offsets()


@pytest.fixture(scope="module")
def two_box() -> Arrangement:
    return Arrangement(
        compartments=(
            Compartment("Hold", "hold", 20.0, 80.0, 2.0, 6.0),
            Compartment("Wing", "tank", 20.0, 80.0, 2.0, 6.0, 1.0, 3.0),
        ), lpp_m=100.0, depth_m=10.0, beam_m=8.0,
        double_bottom_top_m=1.0, source="test scheme")


def test_l1_assembly_identity(two_box, barge):
    """The assembled totals are the EXACT weighted sums of the
    declared lightship and the computed liquid items."""
    cond = ConditionSpec(
        name="identity", lightship_weight_t=1000.0,
        lightship_lcg_m=50.0, lightship_vcg_m=2.5,
        items=(LoadItem("Hold", 1.0, 1.025), LoadItem("Wing", 0.5, 1.0)))
    res = load_condition(barge, two_box, cond, crosscheck_columns=8)
    hold, wing = res.items
    assert hold.volume_m3 == pytest.approx(2 * 60 * 4 * 4, abs=1e-9)
    assert hold.weight_t == pytest.approx(1920 * 1.025, abs=1e-9)
    assert hold.vcg_m == pytest.approx(4.0, abs=1e-9)
    assert wing.volume_m3 == pytest.approx(480.0, abs=1e-9)
    assert wing.vcg_m == pytest.approx(3.0, abs=1e-9)
    assert res.displacement_t == pytest.approx(3448.0, abs=1e-9)
    assert res.lcg_m == pytest.approx(50.0, abs=1e-9)
    assert res.vcg_m == pytest.approx(
        (1000 * 2.5 + 1920 * 1.025 * 4.0 + 480 * 3.0) / 3448.0, abs=1e-9)
    assert res.cargo_share_t == pytest.approx(
        1920 * 1.025 + 480.0, abs=1e-9)


def test_l2_b2_readback(two_box, barge):
    """The balance displaces exactly the assembled weight and puts B
    under G longitudinally - Archimedes by construction."""
    cond = ConditionSpec(
        name="readback", lightship_weight_t=1000.0,
        lightship_lcg_m=52.0, lightship_vcg_m=2.5,
        items=(LoadItem("Hold", 1.0, 1.025),))
    res = load_condition(barge, two_box, cond, crosscheck_columns=8)
    assert res.readback_rel_diff <= 1e-6
    assert res.attitude.volume_m3 * 1.025 == pytest.approx(
        res.displacement_t, rel=1e-6)
    assert res.attitude.xb_m == pytest.approx(res.lcg_m, abs=1e-3)
    assert res.attitude.heel_deg == pytest.approx(0.0, abs=1e-6)


def test_l3_zero_items_degenerate_to_the_proven_chain(two_box, barge):
    """No load items -> the condition IS the lightship; the B2
    attitude must reproduce the proven two-DOF chain."""
    cond = ConditionSpec(
        name="bare", lightship_weight_t=1000.0, lightship_lcg_m=50.0,
        lightship_vcg_m=2.5)
    res = load_condition(barge, two_box, cond, crosscheck_columns=8)
    ref = floating_position(barge, 1000.0, 50.0, 1.025)
    assert res.attitude.draft_aft_m == pytest.approx(
        ref.draft_aft, abs=0.03)
    assert res.attitude.draft_fore_m == pytest.approx(
        ref.draft_fore, abs=0.03)
    assert abs(res.attitude.heel_deg) < 0.01


def test_l4_fill_inversion_levels(two_box, barge):
    """Half fill on a prismatic box lands EXACTLY on the mid level
    with half the volume; full/empty carry no free surface."""
    cond = ConditionSpec(
        name="fills", lightship_weight_t=1000.0, lightship_lcg_m=50.0,
        lightship_vcg_m=2.5,
        items=(LoadItem("Wing", 0.5, 1.0), LoadItem("Hold", 0.0, 1.025)))
    res = load_condition(barge, two_box, cond, crosscheck_columns=8)
    wing, hold = res.items
    assert wing.level_m == pytest.approx(4.0, abs=1e-12)
    assert wing.volume_m3 == pytest.approx(480.0, abs=1e-9)
    assert hold.level_m == pytest.approx(2.0, abs=1e-12)
    assert hold.volume_m3 == 0.0
    assert hold.weight_t == 0.0
    assert hold.free_surface_ix_m4 == 0.0
    assert wing.free_surface_ix_m4 > 0.0
    # a FULL compartment has no free surface
    cond_full = ConditionSpec(
        name="full", lightship_weight_t=1000.0, lightship_lcg_m=50.0,
        lightship_vcg_m=2.5,
        items=(LoadItem("Hold", 1.0, 1.025),))
    res_full = load_condition(barge, two_box, cond_full,
                              crosscheck_columns=8)
    assert res_full.items[0].free_surface_ix_m4 == 0.0
    assert res_full.stability.free_surface_correction == 0.0


def test_l5_free_surface_closed_form(two_box, barge):
    """The mirrored rectangle pair: i_x = l*B^3/12 on the full-beam
    box, the shifted-pair value on the wing band; the report's
    correction == sum(rho*i)/Delta exactly."""
    cond_full_beam = ConditionSpec(
        name="fs", lightship_weight_t=1000.0, lightship_lcg_m=50.0,
        lightship_vcg_m=2.5,
        items=(LoadItem("Hold", 0.5, 1.0),))
    res = load_condition(barge, two_box, cond_full_beam,
                         crosscheck_columns=8)
    assert res.items[0].free_surface_ix_m4 == pytest.approx(
        60.0 * 8.0 ** 3 / 12.0, rel=1e-9)               # 2560 m^4
    # the wing pair sits [1, 3] (+ mirror): 2*l*(b^3/12 + b*yc^2),
    # yc = 2 from the centreline -> 1040 m^4
    cond_wing = ConditionSpec(
        name="fsw", lightship_weight_t=1000.0, lightship_lcg_m=50.0,
        lightship_vcg_m=2.5,
        items=(LoadItem("Wing", 0.5, 1.0),))
    res_w = load_condition(barge, two_box, cond_wing, crosscheck_columns=8)
    assert res_w.items[0].free_surface_ix_m4 == pytest.approx(
        1040.0, rel=1e-9)
    # the whitelisted Eq. (4-38) assembly rides unchanged
    assert res_w.stability.free_surface_correction == pytest.approx(
        1040.0 / res_w.displacement_t, rel=1e-9)
    assert res_w.stability.tank_contributions[0][0] == "Wing"
    assert res_w.stability.tank_contributions[0][1] == pytest.approx(
        1040.0 / res_w.displacement_t, rel=1e-9)


def test_l6_real_ship_condition(s60):
    """The default scheme on the Series 60 parent: two loaded holds +
    a slack fore peak converge to a sane attitude (heel ~ 0, read-back
    inside the gate, positive corrected GM)."""
    top = float(np.max(s60.waterlines))
    arr = default_bulk_carrier_arrangement(
        float(s60.lpp), top, float(s60.beam))
    cond = ConditionSpec(
        name="departure", lightship_weight_t=26000.0,
        lightship_lcg_m=141.0, lightship_vcg_m=8.6,
        items=(LoadItem("Cargo Hold 2", 0.95),
               LoadItem("Cargo Hold 3", 0.95),
               LoadItem("Fore Peak Tank", 0.6)))
    res = load_condition(s60, arr, cond, crosscheck_columns=12)
    assert res.attitude.converged
    assert res.readback_rel_diff <= 1e-4
    assert abs(res.attitude.heel_deg) < 1e-6
    assert 0.0 < res.attitude.draft_mid_m <= top
    assert res.stability.gm > 0.0
    assert res.stability.free_surface_correction > 0.0
    # weight conservation across the boundary
    assert res.displacement_t == pytest.approx(
        res.lightship_share_t + res.cargo_share_t, rel=1e-12)


def test_l7_cli_contract_and_refusals(tmp_path, s60):
    """Subprocess contract (the CLI stdout lesson): hull-register,
    a light compartment file + condition file -> JSON parses; an
    unknown compartment, an overfill and an unfloatable condition
    refuse with exit 2."""
    from openhull import Workspace

    ws = tmp_path / "ws.json"
    ws0 = Workspace()
    ws0.register_hull(load_parent_offsets(), "s60")
    ws0.save(ws)
    comps = tmp_path / "comps.yaml"
    comps.write_text(
        "compartments:\n"
        "  - name: Hold A\n"
        "    kind: hold\n"
        "    x0_m: 120.0\n"
        "    x1_m: 160.0\n"
        "    z0_m: 4.0\n"
        "    z1_m: 16.0\n",
        encoding="utf-8")
    cond = tmp_path / "cond.yaml"
    cond.write_text(
        "condition:\n"
        "  name: Trial\n"
        "  lightship:\n"
        "    weight_t: 60000\n"
        "    lcg_m: 141\n"
        "    vcg_m: 8.0\n"
        "  items:\n"
        "    - compartment: Hold A\n"
        "      fill_ratio: 0.5\n",
        encoding="utf-8")
    proc = subprocess.run(
        CLI + ["hull-loading", "s60", "--condition", str(cond),
               "--compartments", str(comps), "--columns", "8",
               "--workspace", str(ws)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        cwd=str(HERE), timeout=600)
    assert proc.returncode == 0, proc.stderr
    doc = json.loads(proc.stdout)
    assert doc["ok"]
    assert doc["condition"]["name"] == "Trial"
    assert doc["items"][0]["compartment"] == "Hold A"
    assert doc["assembly"]["displacement_t"] == pytest.approx(
        60000.0 + doc["items"][0]["weight_t"], rel=1e-9)
    assert "gm" in doc["stability"]

    def refuse(extra_args, needle):
        bad = subprocess.run(
            CLI + ["hull-loading", "s60", "--condition", str(cond),
                   "--compartments", str(comps), "--columns", "8",
                   "--workspace", str(ws)] + extra_args,
            capture_output=True, text=True, encoding="utf-8",
            errors="replace", cwd=str(HERE), timeout=600)
        assert bad.returncode == 2, bad.stderr
        assert needle in bad.stderr

    # an unknown compartment refuses with the declared names
    bad_cond = tmp_path / "bad_name.yaml"
    bad_cond.write_text(cond.read_text(encoding="utf-8").replace(
        "Hold A", "No Such Tank"), encoding="utf-8")
    refuse(["--condition", str(bad_cond)], "No Such Tank")
    # an overfill refuses
    bad_fill = tmp_path / "bad_fill.yaml"
    bad_fill.write_text(
        cond.read_text(encoding="utf-8").replace(
            "fill_ratio: 0.5", "fill_ratio: 1.5"), encoding="utf-8")
    refuse(["--condition", str(bad_fill)], "fill_ratio")
    # an unfloatable over-heavy condition refuses from the chain
    heavy = tmp_path / "heavy.yaml"
    heavy.write_text(
        cond.read_text(encoding="utf-8").replace(
            "weight_t: 60000", "weight_t: 190000"), encoding="utf-8")
    refuse(["--condition", str(heavy)], "floatable")
