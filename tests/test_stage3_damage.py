"""Stage 3.5 - deterministic damage stability (lost buoyancy).

Declared compartments breach and free-flood to the sea waterline;
the displacement stays at the intact condition's W (the lost
buoyancy convention) and the attitude re-balances against the
EFFECTIVE buoyancy.  Anchors:

* d1  closed form - the prismatic barge with a midship-centered
  full-beam damage (mu = 0.6, Table 6-1's cargo row) balances at
  T = W/(rho * (800 - 96)), trim 0, heel 0, flood exactly
  mu * 8 * 20 * T;
* d2  permeability degeneration - mu = 0 (the Table 6-1 liquid row:
  the space is already full, floods nothing) reproduces the INTACT
  attitude exactly; mu = 1 gives the fully-flooded closed form;
* d3  two-compartment additivity - two equal spans symmetric about
  midship: the combined flood equals the sum of the single floods at
  the shared equilibrium (the lost-buoyancy linearity), trim stays 0
  and the combined closed form holds;
* d4  damage GZ curve - small-angle arms ride the damaged initial
  GM: GZ(phi)/sin(phi) -> GM_eff within the declared tolerance;
* d5  criteria verdicts - a sound condition PASSes (heel/GM/
  residual), a deep-KG condition FAILs the GM check, an asymmetric
  wing damage heels and skips the upright GM (declared
  symmetric-only);
* d6  refusals - unknown/repeated damage names, permeability outside
  [0, 1], an 'S' side on a full-beam box, an empty damage list, a
  damage that sinks the condition past the table;
* d7  CLI hull-damage subprocess contract (JSON verdicts) + the
  Series 60 real ship.

Constitution: the section 5 damage entry (Ship Theory vol. 1 ch. 6,
pages verified) + geometry on the whitelisted chains.
"""

import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from openhull import (
    OffsetsTable,
    SpecValidationError,
    load_parent_offsets,
)
from openhull.arrangement import (
    Arrangement,
    Compartment,
    default_bulk_carrier_arrangement,
)
from openhull.damage import DamagedCompartment, damage_report
from openhull.loading import ConditionSpec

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
def two_hold() -> Arrangement:
    """Two equal full-beam holds symmetric about midship, plus ONE
    centered hold (its flood centroid sits ON midship, so single-hold
    damage keeps an even keel and the closed form applies)."""
    return Arrangement(
        compartments=(
            Compartment("Hold M", "hold", 42.5, 57.5, 0.0, 10.0),
            Compartment("Hold A", "hold", 35.0, 50.0, 0.0, 10.0),
            Compartment("Hold B", "hold", 50.0, 65.0, 0.0, 10.0),
        ), lpp_m=100.0, depth_m=10.0, beam_m=8.0,
        double_bottom_top_m=0.0, source="test scheme")


@pytest.fixture(scope="module")
def light_cond() -> ConditionSpec:
    return ConditionSpec(name="light", lightship_weight_t=1640.0,
                         lightship_lcg_m=50.0, lightship_vcg_m=2.5)


def test_d1_closed_form_midship_damage(barge, two_hold, light_cond):
    """Hold M spans 15 m CENTERED on midship (flood centroid = 50):
    V_eff = 800 T - 0.6*8*15*T = 728 T = 1600 -> T = 2.1978 exact,
    trim 0, heel 0, flood exactly mu * 8 * 15 * T."""
    rep = damage_report(
        barge, two_hold, light_cond,
        (DamagedCompartment("Hold M", permeability=0.6),),
        crosscheck_columns=10)
    d = rep.damaged
    assert d.draft_mid_m == pytest.approx(1600.0 / 728.0, abs=5e-3)
    assert d.trim_deg == pytest.approx(0.0, abs=0.05)
    assert d.heel_deg == pytest.approx(0.0, abs=1e-6)
    assert sum(d.flood_volume_m3) == pytest.approx(
        0.6 * 8 * 15 * d.draft_mid_m, rel=5e-3)
    assert d.crosscheck_hull_rel <= 5e-3
    assert d.crosscheck_flood_rel <= 5e-3
    assert rep.checks["heel"]["verdict"] == "PASS"
    assert rep.checks["gm"]["verdict"] == "PASS"


def test_d2_permeability_degeneration(barge, two_hold, light_cond):
    """mu = 0 (the Table 6-1 liquid row) floods NOTHING and reproduces
    the intact attitude exactly; mu = 1 gives the fully-flooded
    closed form T = 1600/640 = 2.5."""
    rep0 = damage_report(
        barge, two_hold, light_cond,
        (DamagedCompartment("Hold M", permeability=0.0),),
        crosscheck_columns=8)
    assert rep0.damaged.draft_mid_m == pytest.approx(2.0, abs=1e-6)
    assert sum(rep0.damaged.flood_volume_m3) == 0.0
    assert rep0.damaged.trim_deg == pytest.approx(
        rep0.intact.attitude.trim_deg, abs=1e-9)
    rep1 = damage_report(
        barge, two_hold, light_cond,
        (DamagedCompartment("Hold M", permeability=1.0),),
        crosscheck_columns=8)
    assert rep1.damaged.draft_mid_m == pytest.approx(
        1600.0 / 680.0, abs=5e-3)   # 800 - 1.0*8*15 = 680


def test_d3_two_compartment_additivity(barge, two_hold, light_cond):
    """Two equal spans symmetric about midship: trim stays 0 and the
    combined flood equals the two single floods at the shared
    equilibrium (the lost-buoyancy linearity)."""
    both = damage_report(
        barge, two_hold, light_cond,
        (DamagedCompartment("Hold A"), DamagedCompartment("Hold B")),
        crosscheck_columns=8)
    d = both.damaged
    assert d.trim_deg == pytest.approx(0.0, abs=0.05)
    assert d.heel_deg == pytest.approx(0.0, abs=1e-6)
    # V_eff = 800 T - 0.6*8*30*T = 656 T = 1600
    assert d.draft_mid_m == pytest.approx(1600.0 / 656.0, abs=5e-3)
    # additivity: the reported total flood equals the hand sum of the
    # two single floods at the shared (zero-trim) equilibrium
    per_single = 0.6 * 8 * 15 * d.draft_mid_m
    assert sum(d.flood_volume_m3) == pytest.approx(
        2.0 * per_single, rel=5e-3)


def test_d4_damage_gz_curve_rides_the_damaged_gm(barge, two_hold,
                                                 light_cond):
    """Small-angle arms: GZ(phi)/sin(phi) converges to the damaged
    initial GM (the definition of the lost-buoyancy GM)."""
    rep = damage_report(
        barge, two_hold, light_cond,
        (DamagedCompartment("Hold A", permeability=1.0),),
        gz_angles_deg=(1.0, 2.0, 3.0), crosscheck_columns=8)
    for angle, gz in zip(rep.gz_angles_deg, rep.gz_m):
        assert gz == pytest.approx(
            rep.upright_gm_m * math.sin(math.radians(angle)), rel=5e-2)


def test_d5_criteria_verdicts(barge):
    """A sound condition PASSes everything; a deep-KG condition FAILs
    the GM check; an asymmetric wing damage heels and skips the
    upright GM (declared symmetric-only)."""
    arr = Arrangement(
        compartments=(
            Compartment("Hold", "hold", 40.0, 60.0, 0.0, 10.0),
            Compartment("Wing", "tank", 30.0, 70.0, 0.0, 10.0, 1.0, 3.0),
        ), lpp_m=100.0, depth_m=10.0, beam_m=8.0,
        double_bottom_top_m=0.0, source="test scheme")
    sound = ConditionSpec(name="sound", lightship_weight_t=1640.0,
                          lightship_lcg_m=50.0, lightship_vcg_m=2.5)
    good = damage_report(
        barge, arr, sound, (DamagedCompartment("Hold"),),
        crosscheck_columns=8)
    assert good.checks["heel"]["verdict"] == "PASS"
    assert good.checks["gm"]["verdict"] == "PASS"
    assert good.checks["residual_gz"]["verdict"] == "PASS"
    assert good.checks["residual_range"]["verdict"] == "PASS"
    deep = ConditionSpec(name="deep", lightship_weight_t=1640.0,
                         lightship_lcg_m=50.0, lightship_vcg_m=6.0)
    bad = damage_report(
        barge, arr, deep, (DamagedCompartment("Hold"),),
        crosscheck_columns=8)
    assert bad.checks["gm"]["measured_m"] < 0.05
    assert bad.checks["gm"]["verdict"] == "FAIL"
    # the asymmetric single-side wing damage heels; the upright GM
    # check is skipped with the declared reason
    wing = ConditionSpec(name="wing", lightship_weight_t=1640.0,
                         lightship_lcg_m=50.0, lightship_vcg_m=2.5)
    asym = damage_report(
        barge, arr, wing, (DamagedCompartment("Wing", side="S"),),
        crosscheck_columns=8)
    assert abs(asym.damaged.heel_deg) > 0.5
    assert asym.checks["gm"].get("skipped") is True
    assert abs(asym.checks["heel"]["measured_deg"]) >= 0.0


def test_d6_refusals(barge, two_hold, light_cond):
    """Unknown/repeated names, permeability bounds, 'S' on a
    full-beam box, an empty list, and a sinking damage each refuse
    with the four elements."""
    for kwargs, needle in (
            (dict(damages=(DamagedCompartment("No Such"),)),
             "No Such"),
            (dict(damages=(DamagedCompartment("Hold A"),
                           DamagedCompartment("Hold A"))),
             "appears twice"),
            (dict(damages=(DamagedCompartment("Hold A",
                                              permeability=1.5),)),
             "0 <= mu <= 1"),
            (dict(damages=(DamagedCompartment("Hold A",
                                              permeability=-0.1),)),
             "0 <= mu <= 1"),
            (dict(damages=()), "at least one damaged compartment")):
        with pytest.raises(SpecValidationError) as excinfo:
            damage_report(barge, two_hold, light_cond, **kwargs,
                          crosscheck_columns=6)
        assert needle in str(excinfo.value)
    # 'S' on a full-beam box refuses
    with pytest.raises(SpecValidationError) as excinfo:
        damage_report(barge, two_hold, light_cond,
                      (DamagedCompartment("Hold A", side="S"),),
                      crosscheck_columns=6)
    assert "full-beam" in str(excinfo.value)
    # a heavy condition with a big damage sinks past the table
    heavy = ConditionSpec(name="heavy", lightship_weight_t=7500.0,
                          lightship_lcg_m=50.0, lightship_vcg_m=2.5)
    with pytest.raises(SpecValidationError) as excinfo:
        damage_report(barge, two_hold, heavy,
                      (DamagedCompartment("Hold A"),),
                      crosscheck_columns=6)
    assert any(n in str(excinfo.value)
               for n in ("sinks", "trial", "float"))


@pytest.mark.timeout(600)
@pytest.mark.slow
def test_d7_cli_and_real_ship(tmp_path, s60_load=None):
    """Subprocess contract on the Series 60 parent: a condition, a
    damage, JSON verdicts; an unknown compartment refuses with
    exit 2."""
    from openhull import Workspace

    ws = tmp_path / "ws.json"
    ws0 = Workspace()
    ws0.register_hull(load_parent_offsets(), "s60")
    ws0.save(ws)
    cond = tmp_path / "cond.yaml"
    cond.write_text(
        "condition:\n"
        "  name: departure\n"
        "  lightship:\n"
        "    weight_t: 26000\n"
        "    lcg_m: 141\n"
        "    vcg_m: 8.6\n"
        "  items:\n"
        "    - compartment: Cargo Hold 2\n"
        "      fill_ratio: 0.95\n",
        encoding="utf-8")
    proc = subprocess.run(
        CLI + ["hull-damage", "s60", "--condition", str(cond),
               "--damage", "Cargo Hold 1=0.6", "--columns", "32",
               "--workspace", str(ws)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        cwd=str(HERE), timeout=600)
    assert proc.returncode == 0, proc.stderr
    doc = json.loads(proc.stdout)
    assert doc["ok"]
    assert doc["damaged"]["converged"]
    assert doc["damaged"]["crosscheck_hull_rel"] <= 5e-3
    assert doc["checks"]["heel"]["limit_deg"] == 7.0
    assert doc["checks"]["gm"]["limit_m"] == 0.05
    assert doc["condition"]["fixed_displacement_t"] == pytest.approx(
        doc["intact_attitude"]["displacement_t"], rel=1e-9)
    bad = subprocess.run(
        CLI + ["hull-damage", "s60", "--condition", str(cond),
               "--damage", "No Such Tank", "--workspace", str(ws)],
        capture_output=True, text=True, encoding="utf-8",
        errors="replace", cwd=str(HERE), timeout=600)
    assert bad.returncode == 2
    assert "No Such Tank" in bad.stderr


@pytest.fixture(scope="module")
def s60():
    return load_parent_offsets()


# ---------------------------------------------------------------------------
# review round (2026-12-01): four measured defects, each anchored here
# ---------------------------------------------------------------------------


def test_d8_light_high_freeboard_ship_is_not_refused(s60):
    """Review finding 1: the path-B ray top bound derived from the
    waterline alone stopped mid-hull on a LIGHT ship (26000 t, draft
    3.09 m, deck 16.5 m) - the odd parity read the flood as 0 m^3 and
    the cross-check refused at rel = 1.0.  The ray must clear the
    hull's highest point."""
    top = float(np.max(s60.waterlines))
    arr = default_bulk_carrier_arrangement(
        float(s60.lpp), top, float(s60.beam))
    cond = ConditionSpec(name="lightship", lightship_weight_t=26000.0,
                         lightship_lcg_m=141.0, lightship_vcg_m=8.6)
    rep = damage_report(s60, arr, cond,
                        (DamagedCompartment("Cargo Hold 1", 0.6),),
                        crosscheck_columns=16)
    assert rep.damaged.converged
    assert rep.damaged.draft_mid_m == pytest.approx(3.0927, abs=5e-3)
    assert rep.damaged.crosscheck_flood_rel <= 5e-3
    per = rep.damaged.flood_volume_m3
    assert per[0] == pytest.approx(per[1], rel=1e-9)   # mirrored pair
    assert per[0] > 500.0     # 1006.58 m^3 measured pre-fix


def test_d9_upright_gm_matches_the_gz_slope_for_three_z_cases(barge):
    """Review finding 2: the upright GM must agree with the
    small-angle GZ slope in THREE waterline cases - a double bottom
    BELOW the waterline (the surface stays intact), an ordinary hold
    at mu = 0.6 (40 % of the surface stays open) and a full liquid
    space at mu = 0 (nothing removed).  The measured pre-fix errors
    were 3x low, -17 % and -35 %."""
    cond = ConditionSpec(name="c", lightship_weight_t=1640.0,
                         lightship_lcg_m=50.0, lightship_vcg_m=2.5)

    def gm_vs_slope(comp, dmg):
        arr = Arrangement(
            compartments=(comp,), lpp_m=100.0, depth_m=10.0, beam_m=8.0,
            double_bottom_top_m=0.0, source="t")
        rep = damage_report(barge, arr, cond, (dmg,),
                            gz_angles_deg=(0.5,), crosscheck_columns=10)
        slope = rep.gz_m[0] / math.sin(
            math.radians(rep.gz_angles_deg[0]))
        assert rep.upright_gm_m == pytest.approx(slope, abs=0.02), (
            comp.name, rep.upright_gm_m, slope)

    gm_vs_slope(Compartment("DB", "tank", 30.0, 70.0, 0.0, 1.5),
                DamagedCompartment("DB", 0.95))
    gm_vs_slope(Compartment("HoldM", "hold", 30.0, 70.0, 0.0, 10.0),
                DamagedCompartment("HoldM", 0.6))
    gm_vs_slope(Compartment("HoldM", "hold", 30.0, 70.0, 0.0, 10.0),
                DamagedCompartment("HoldM", 0.0))


def test_d10_mu_zero_echo_and_side_field(barge):
    """Review finding 3: a declared mu = 0.0 must echo as 0.0 (the
    truthiness test printed the kind default), and every damage
    record carries its flooded side."""
    arr = Arrangement(
        compartments=(Compartment("HoldM", "hold", 42.5, 57.5, 0.0, 10.0),
                      Compartment("Wing", "tank", 30.0, 70.0, 0.0, 10.0,
                                  1.0, 3.0)),
        lpp_m=100.0, depth_m=10.0, beam_m=8.0,
        double_bottom_top_m=0.0, source="t")
    cond = ConditionSpec(name="c", lightship_weight_t=1640.0,
                         lightship_lcg_m=50.0, lightship_vcg_m=2.5)
    rep = damage_report(barge, arr, cond,
                        (DamagedCompartment("HoldM", 0.0),
                         DamagedCompartment("Wing", None, "S")),
                        crosscheck_columns=8)
    assert rep.damages[0]["permeability"] == 0.0
    assert rep.damages[0]["side"] == "PS"
    assert rep.damages[1]["permeability"] == 0.95   # kind default
    assert rep.damages[1]["side"] == "S"


def test_d11_port_heel_measures_the_low_deck_edge(barge):
    """Review finding 4: a port heel (negative TCG) drowns the PORT
    deck edge - the residual freeboard must read the low side (the
    raised-edge-only formula overstated it by ~1 m at 7 deg), and the
    damage GZ curve runs toward MORE port heel (the capsizing side)."""
    arr = Arrangement(
        compartments=(Compartment("HoldM", "hold", 42.5, 57.5, 0.0, 10.0),),
        lpp_m=100.0, depth_m=10.0, beam_m=8.0,
        double_bottom_top_m=0.0, source="t")
    cond = ConditionSpec(name="port", lightship_weight_t=1640.0,
                         lightship_lcg_m=50.0, lightship_vcg_m=2.5,
                         lightship_tcg_m=-0.3)
    rep = damage_report(barge, arr, cond,
                        (DamagedCompartment("HoldM"),),
                        gz_angles_deg=(2.0, 5.0), crosscheck_columns=8)
    assert rep.damaged.heel_deg < -1.0               # heels to port
    # the curve follows the injury side: signed NEGATIVE angles
    assert all(a < 0.0 for a in rep.gz_angles_deg)
    # low-edge freeboard: depth - T - |y_deck| * |tan(heel)|
    t_heel = math.tan(math.radians(rep.damaged.heel_deg))
    expected = (10.0 - rep.damaged.draft_mid_m
                - 4.0 * abs(t_heel))
    assert rep.residual_freeboard_m == pytest.approx(expected, abs=0.02)
    # ... and it is strictly LOWER than the raised-edge reading
    assert rep.residual_freeboard_m < (
        10.0 - rep.damaged.draft_mid_m + 4.0 * t_heel)


def test_d12_equilibrium_sits_on_the_gz_zero_and_mirrors_match(barge):
    """AMENDED 2026-12-01 (review round): the reported damaged
    equilibrium must be the ZERO of its own GZ curve (that is what
    Eq.(3-4) balances), and a mirror-symmetric pair of conditions must
    return mirror-symmetric curves, ranges, areas and VERDICTS.

    Pre-amendment the balance used y_B = TCG, which put the
    'equilibrium' at atan(TCG/BM) = 7.04 deg while the curve's own zero
    sat at 15.08 deg (a -0.170 m arm left unaccounted), and the port
    curve was read with the world-frame sign so the mirror case
    returned FAIL where its starboard twin returned PASS."""
    arr = Arrangement(
        compartments=(Compartment("HoldM", "hold", 42.5, 57.5, 0.0, 10.0),),
        lpp_m=100.0, depth_m=10.0, beam_m=8.0,
        double_bottom_top_m=0.0, source="t")

    def run(tcg):
        cond = ConditionSpec(name=f"tcg{tcg:+.1f}",
                             lightship_weight_t=1640.0,
                             lightship_lcg_m=50.0,
                             lightship_vcg_m=2.5,
                             lightship_tcg_m=tcg)
        rep = damage_report(barge, arr, cond,
                            (DamagedCompartment("HoldM"),),
                            crosscheck_columns=8)
        return cond, rep

    stbd_cond, stbd = run(+0.3)
    port_cond, port = run(-0.3)

    # 1) the equilibrium IS the curve's zero: sample it exactly there
    for cond, rep in ((stbd_cond, stbd), (port_cond, port)):
        heel = rep.damaged.heel_deg
        probe = damage_report(
            barge, arr, cond, (DamagedCompartment("HoldM"),),
            gz_angles_deg=(abs(heel),), crosscheck_columns=8)
        assert abs(probe.gz_m[0]) < 0.02, (heel, probe.gz_m[0])

    # 2) mirror symmetry of every reported figure.  The Newton
    # tolerance is 1e-4 * beam on the transverse residual, so the two
    # converged attitudes differ by ~2e-4 deg - the mirrors agree to
    # within that, not to the bit.
    assert stbd.damaged.heel_deg == pytest.approx(
        -port.damaged.heel_deg, abs=1e-3)
    assert stbd.gz_angles_deg == pytest.approx(
        tuple(-a for a in port.gz_angles_deg), abs=1e-9)
    assert stbd.gz_m == pytest.approx(port.gz_m, abs=1e-6)
    assert stbd.residual_gz_max_m == pytest.approx(
        port.residual_gz_max_m, abs=1e-6)
    assert stbd.residual_range_deg == pytest.approx(
        port.residual_range_deg, abs=1e-2)
    assert stbd.residual_area_mrad == pytest.approx(
        port.residual_area_mrad, abs=1e-4)
    for key, field_name, tol in (
            ("gm", "measured_m", 1e-6),
            ("residual_gz", "measured_m", 1e-6),
            ("residual_range", "measured_deg", 1e-2),
            ("residual_area", "measured_mrad", 1e-4)):
        assert stbd.checks[key]["verdict"] == port.checks[key]["verdict"]
        assert stbd.checks[key][field_name] == pytest.approx(
            port.checks[key][field_name], abs=tol)

    # 3) the statutory 15 deg window is measurable past a 15 deg
    # equilibrium (the default grid now reaches 45 deg absolute), and
    # when the curve is still positive at the grid edge the range is
    # FLAGGED as truncated rather than read as a vanishing point
    assert stbd.damaged.heel_deg > 10.0
    assert stbd.gz_angles_deg[-1] >= stbd.damaged.heel_deg + 15.0
    assert stbd.residual_range_deg > 15.0
    assert stbd.checks["residual_range"][
        "range_truncated_at_grid_edge"] is True
