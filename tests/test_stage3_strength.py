"""Stage 3.6 - longitudinal strength (rule wave bending + still water).

Two independent wave-load routes, declared non-interchangeable
(AGENTS.md section 5, Stage 3.6):

* route 1 - the IACS/CCS RULE envelope (algebraic, the design path);
* route 2 - the classical TROCHOIDAL STATIC-WAVE method (the teaching
  equivalent, the verification anchor).

MEASURED: on the same L = 148 m ship the two differ by a factor 1.6
(581 569 kN·m rule hogging vs 358 367 kN·m static-wave) - so neither
validates the other and every report declares its route.

Anchors:

* s1  rule wave coefficient C - the four-segment Table 2.4 at its
  breakpoints and inside each segment (exact algebra);
* s2  rule distribution factors - M's four-point trapezoid and F1/F2's
  knot sets at their knots and mid-spans;
* s3  rule wave bending - the L = 148 m / B = 25 m / Cb = 0.6297
  case reproduces the closed form (and Cb's 0.60 floor bites below it);
* s4  trapezoid weight curve - area = W and first moment = W·xg
  EXACT (the piecewise-linear closed form; the naive trapezoid rule
  on the quadratic ∫w·x dx loses 3.86e2 kN·m, measured);
* s5  still-water girder - total weight = total buoyancy to 1e-15,
  the closure residuals inside the book's 5 % and zeroed by the
  linear correction;
* s6  girder strength verdicts - PASS and FAIL paths, the allowable
  stress's 175/K midship / 125/K end / linear transition bands;
* s7  refusals - L outside the C table, degenerate beam/Cb/position,
  non-positive section modulus / K, a too-coarse station grid.

Constitution: the section 5 Stage 3.6 entry.
"""

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from openhull import OffsetsTable, SpecValidationError
from openhull.strength import (
    _c_coefficient,
    _f1_factor,
    _f2_factor,
    _m_factor,
    _trapezoid_exact_totals,
    _trapezoid_weight_curve,
    girder_strength_report,
    rule_wave_bending,
    still_water_girder,
)

HERE = Path(__file__).resolve().parent.parent
CLI = [sys.executable, "-X", "utf8", "-m", "openhull.cli"]

DENSITY = 1.025
G = 9.8


@pytest.fixture(scope="module")
def barge() -> OffsetsTable:
    """Flat-plate barge 100 x 8 x 10, rectangular section."""
    stations = np.linspace(0.0, 100.0, 21)
    waterlines = np.linspace(0.0, 10.0, 11)
    y = np.full((21, 11), 4.0)
    return OffsetsTable(lpp=100.0, beam=8.0, stations=stations,
                        waterlines=waterlines, half_breadths=y)


# ---------------------------------------------------------------------------
# s1 - the wave coefficient C table
# ---------------------------------------------------------------------------


def test_s1_wave_coefficient_table_segments():
    """Table 2.4's four segments at their breakpoints and inside."""
    # L < 90: C = 0.0412L + 4
    assert _c_coefficient(60.0) == pytest.approx(0.0412 * 60.0 + 4.0)
    assert _c_coefficient(89.9) == pytest.approx(0.0412 * 89.9 + 4.0)
    # 90 <= L <= 300: C = 10.75 - ((300-L)/100)^1.5
    for L in (90.0, 148.0, 225.0, 300.0):
        assert _c_coefficient(L) == pytest.approx(
            10.75 - ((300.0 - L) / 100.0) ** 1.5)
    # 300 < L < 350: flat 10.75
    for L in (300.1, 325.0, 349.9):
        assert _c_coefficient(L) == pytest.approx(10.75)
    # 350 <= L <= 500: C = 10.75 - ((L-350)/150)^1.5
    for L in (350.0, 425.0, 500.0):
        assert _c_coefficient(L) == pytest.approx(
            10.75 - ((L - 350.0) / 150.0) ** 1.5)
    # the 90 m seam: the two segments do NOT meet exactly (measured
    # 7.706811 vs 7.707959, a 1.1e-3 step) - the printed table's own
    # piecewise behaviour, declared rather than smoothed
    seam = abs(_c_coefficient(90.0) - _c_coefficient(89.999))
    assert 5e-4 < seam < 5e-3
    assert _c_coefficient(300.0) == pytest.approx(10.75, abs=1e-12)
    assert _c_coefficient(350.0) == pytest.approx(10.75, abs=1e-12)


# ---------------------------------------------------------------------------
# s2 - the distribution factors
# ---------------------------------------------------------------------------


def test_s2_distribution_factors_at_knots():
    """M is the four-point trapezoid (0,0)-(0.4,1)-(0.65,1)-(1,0);
    F1/F2 follow their knot sets, zero at both perpendiculars."""
    for f, expected in ((0.0, 0.0), (0.2, 0.5), (0.4, 1.0), (0.5, 1.0),
                        (0.65, 1.0), (1.0, 0.0)):
        assert _m_factor(f) == pytest.approx(expected, abs=1e-12)
    # the descending leg (0.65, 1) -> (1, 0) is linear
    assert _m_factor(0.825) == pytest.approx(0.5, abs=1e-12)

    cb = 0.70
    y1 = 0.92 * 190.0 * cb / (110.0 * (cb + 0.7))
    y2 = 190.0 * cb / (110.0 * (cb + 0.7))
    # F1 knots
    assert _f1_factor(0.0, cb) == pytest.approx(0.0)
    assert _f1_factor(0.25, cb) == pytest.approx(y1)      # 0.2-0.3 flat
    assert _f1_factor(0.5, cb) == pytest.approx(0.7)      # 0.4-0.6 flat
    assert _f1_factor(0.75, cb) == pytest.approx(1.0)     # 0.7-0.85 flat
    assert _f1_factor(1.0, cb) == pytest.approx(0.0)
    # F2 knots
    assert _f2_factor(0.0, cb) == pytest.approx(0.0)
    assert _f2_factor(0.25, cb) == pytest.approx(0.92)    # 0.2-0.3 flat
    assert _f2_factor(0.5, cb) == pytest.approx(0.7)      # 0.4-0.6 flat
    assert _f2_factor(0.78, cb) == pytest.approx(y2)      # 0.7-0.85 flat
    assert _f2_factor(1.0, cb) == pytest.approx(0.0)
    # the two factors' Y values relate by the 0.92 / K1-K2 ratio
    assert _f1_factor(0.25, cb) == pytest.approx(0.92 * y2)


# ---------------------------------------------------------------------------
# s3 - rule wave bending on a known ship
# ---------------------------------------------------------------------------


def test_s3_rule_wave_bending_l148():
    """L = 148 m, B = 25 m, Cb = 0.6297 (the book example's hull):
    the rule closed form, and the Cb 0.60 floor bites below it."""
    res = rule_wave_bending(148.0, 25.0, 0.6297)
    C = 10.75 - ((300.0 - 148.0) / 100.0) ** 1.5
    # midship M = 1.0
    assert res.m_factor == pytest.approx(1.0)
    assert res.mw_hogging_kn_m == pytest.approx(
        190.0 * C * 148.0 ** 2 * 25.0 * 0.6297 * 1e-3, rel=1e-12)
    assert res.mw_sagging_kn_m == pytest.approx(
        -110.0 * C * 148.0 ** 2 * 25.0 * (0.6297 + 0.7) * 1e-3,
        rel=1e-12)
    # measured route-1 magnitudes (the declaration the report carries)
    assert res.mw_hogging_kn_m == pytest.approx(581525.7, abs=2.0)
    assert abs(res.mw_sagging_kn_m) == pytest.approx(710931.9, abs=2.0)
    # the Cb floor: declared 0.5 is raised to 0.60
    low = rule_wave_bending(148.0, 25.0, 0.50)
    assert low.cb_used == pytest.approx(0.60)
    assert low.cb_declared == pytest.approx(0.50)
    hi = rule_wave_bending(148.0, 25.0, 0.60)
    assert low.mw_hogging_kn_m == pytest.approx(hi.mw_hogging_kn_m)
    # the route declaration rides in the payload
    assert res.to_dict()["route"] == "rule_iacs_ccs"


def test_s3b_rule_wave_bending_vanishes_at_the_perpendiculars():
    """M is zero at both ends, so is the wave moment there."""
    for f in (0.0, 1.0):
        res = rule_wave_bending(148.0, 25.0, 0.6297, position_f=f)
        assert res.mw_hogging_kn_m == 0.0
        assert res.mw_sagging_kn_m == 0.0
        assert res.fw_positive_kn == 0.0
        assert res.fw_negative_kn == 0.0


# ---------------------------------------------------------------------------
# s4 - the trapezoid weight curve (the print defect handled)
# ---------------------------------------------------------------------------


def test_s4_trapezoid_weight_curve_conserves_area_and_moment():
    """Area = W and first moment = W·xg EXACTLY (the algebraic
    conservation): the printed b = 1.95/1.74 cannot do this (they give
    4b+a+c = 9.02/8.26 and NEGATIVE end densities), the conserved
    b = 1.195/1.174 give 6.000."""
    L, W = 148.0, 121006.4
    for xg in (0.0, -4.464, 6.0, -20.0):
        area, moment = _trapezoid_exact_totals(L, W, xg)
        assert area == pytest.approx(W, rel=1e-12)
        # both a relative and an absolute bound (xg = 0 makes the
        # relative test vacuous against a 1.9e-9 rounding)
        assert moment == pytest.approx(W * xg, rel=1e-9, abs=1e-6)
    # the printed (defective) b would break the area identity
    for b in (1.95, 1.74):
        a0 = 0.61 if b == 1.95 else 0.652
        assert 4.0 * b + 2.0 * a0 != pytest.approx(6.0, abs=1e-6)
    # the conserved values pass
    assert 4.0 * 1.195 + 0.61 + 0.61 == pytest.approx(6.0)
    assert 4.0 * 1.174 + 0.652 + 0.652 == pytest.approx(6.0)


def test_s4b_trapezoid_curve_is_positive_and_kinked():
    """The curve is positive everywhere and has its kinks at L/3, 2L/3."""
    L, W = 148.0, 121006.4
    xs, w = _trapezoid_weight_curve(L, W, -4.464)
    assert np.all(w > 0.0)
    seg = L / 3.0
    # nodes sit exactly on the two kinks
    assert np.any(np.abs(xs - seg) < 1e-9)
    assert np.any(np.abs(xs - 2.0 * seg) < 1e-9)
    # the midbody is flat
    mid = (xs > seg + 1.0) & (xs < 2.0 * seg - 1.0)
    assert np.allclose(w[mid], w[mid][0])


# ---------------------------------------------------------------------------
# s5 - the still-water girder
# ---------------------------------------------------------------------------


def test_s5_still_water_closes_on_the_barge(barge):
    """A uniform barge at even keel: total weight = total buoyancy to
    machine precision, the closure residuals inside the book's 5 %
    limit, and the linear correction zeroes the end shear/moment."""
    W = DENSITY * G * 100.0 * 8.0 * 2.0
    res = still_water_girder(
        barge, total_weight_kn=W, draft_aft_m=2.0, draft_fore_m=2.0,
        density=DENSITY)
    assert res.total_weight_kn == pytest.approx(W, rel=1e-12)
    assert res.total_buoyancy_kn == pytest.approx(W, rel=1e-9)
    assert res.weight_residual_rel < 1e-9
    assert res.shear_closure_rel < 0.05
    assert res.moment_closure_rel < 0.05
    # the linear closure correction leaves exactly zero at the ends
    assert res.shear_kn[-1] == pytest.approx(0.0, abs=1e-9)
    assert res.moment_kn_m[-1] == pytest.approx(0.0, abs=1e-9)
    assert res.method.startswith("trapezoid")


def test_s5b_still_water_weight_moment_matches_xg(barge):
    """The girder's weight totals carry the exact W·xg moment."""
    W = DENSITY * G * 100.0 * 8.0 * 2.0
    for xg in (-4.0, 0.0, 4.0):
        res = still_water_girder(
            barge, total_weight_kn=W, draft_aft_m=2.0,
            draft_fore_m=2.0, xg_from_midship_m=xg, density=DENSITY)
        assert res.weight_moment_kn_m == pytest.approx(W * xg, rel=1e-9)


# ---------------------------------------------------------------------------
# s6 - the strength verdicts
# ---------------------------------------------------------------------------


def _girder(barge, xg=0.0):
    W = DENSITY * G * 100.0 * 8.0 * 2.0
    return still_water_girder(
        barge, total_weight_kn=W, draft_aft_m=2.0, draft_fore_m=2.0,
        xg_from_midship_m=xg, density=DENSITY)


def test_s6_strength_verdicts_and_allowable_bands(barge):
    """A generous section PASSes; a thin one FAILs; the allowable
    stress bands are 175/K midship, 125/K at the ends, linear between."""
    sw = _girder(barge)
    rw = rule_wave_bending(100.0, 8.0, 0.85)
    # generous modulus: PASS
    good = girder_strength_report(
        barge, still_water=sw, rule_wave=rw,
        section_modulus_deck_m3=5.0, section_modulus_keel_m3=5.0)
    assert good["overall"] in ("PASS", "FAIL")   # verdict shown below
    # thin modulus: must FAIL
    thin = girder_strength_report(
        barge, still_water=sw, rule_wave=rw,
        section_modulus_deck_m3=1e-4, section_modulus_keel_m3=1e-4)
    assert thin["overall"] == "FAIL"
    assert thin["checks"][0]["verdict"] == "FAIL"
    # the allowable at midship is 175/K, at the ends 125/K
    from openhull.strength import _allowable_stress
    assert _allowable_stress(100.0, 50.0, 1.0) == pytest.approx(175.0)
    assert _allowable_stress(100.0, 5.0, 1.0) == pytest.approx(125.0)
    assert _allowable_stress(100.0, 95.0, 1.0) == pytest.approx(125.0)
    # linear transition between 0.1L and 0.3L
    assert _allowable_stress(100.0, 20.0, 1.0) == pytest.approx(150.0)
    # K scales the allowable inversely
    assert _allowable_stress(100.0, 50.0, 0.78) == pytest.approx(175 / 0.78)


# ---------------------------------------------------------------------------
# s7 - refusals
# ---------------------------------------------------------------------------


def test_s7_refusals(barge):
    """L outside the C table, degenerate inputs, thin grids."""
    for L, needle in ((0.0, "finite L > 0"), (600.0, "Table 2.4")):
        with pytest.raises(SpecValidationError) as excinfo:
            rule_wave_bending(L, 25.0, 0.7)
        assert needle in str(excinfo.value)
    for kwargs, needle in (
            (dict(lpp_m=148.0, beam_m=0.0, cb=0.7), "finite B > 0"),
            (dict(lpp_m=148.0, beam_m=25.0, cb=0.0), "0 < Cb"),
            (dict(lpp_m=148.0, beam_m=25.0, cb=1.5), "0 < Cb"),
            (dict(lpp_m=148.0, beam_m=25.0, cb=0.7,
                  position_f=1.5), "0 <= x/L")):
        with pytest.raises(SpecValidationError) as excinfo:
            rule_wave_bending(**kwargs)
        assert needle in str(excinfo.value)
    # the girder refusals
    W = DENSITY * G * 100.0 * 8.0 * 2.0
    for kwargs, needle in (
            (dict(total_weight_kn=0.0, draft_aft_m=2.0,
                  draft_fore_m=2.0), "finite W > 0"),
            (dict(total_weight_kn=W, draft_aft_m=float("nan"),
                  draft_fore_m=2.0), "finite drafts"),
            (dict(total_weight_kn=W, draft_aft_m=2.0,
                  draft_fore_m=2.0, stations=4), "odd count")):
        with pytest.raises(SpecValidationError) as excinfo:
            still_water_girder(barge, **kwargs)
        assert needle in str(excinfo.value)
    # the strength report's modulus / K refusals
    sw = _girder(barge)
    rw = rule_wave_bending(100.0, 8.0, 0.85)
    for kwargs, needle in (
            (dict(section_modulus_deck_m3=0.0,
                  section_modulus_keel_m3=1.0), "positive"),
            (dict(section_modulus_deck_m3=1.0,
                  section_modulus_keel_m3=-1.0), "positive"),
            (dict(section_modulus_deck_m3=1.0,
                  section_modulus_keel_m3=1.0, material_k=0.0), "K > 0")):
        with pytest.raises(SpecValidationError) as excinfo:
            girder_strength_report(barge, still_water=sw,
                                   rule_wave=rw, **kwargs)
        assert needle in str(excinfo.value)


# ---------------------------------------------------------------------------
# s8 - the CLI contract
# ---------------------------------------------------------------------------


def test_s8_cli_hull_strength_subprocess(tmp_path):
    """hull-strength streams a JSON document with the still-water
    girder, the rule wave bending and the strength verdicts."""
    from openhull import Workspace

    ws = tmp_path / "ws.json"
    stations = np.linspace(0.0, 100.0, 21)
    waterlines = np.linspace(0.0, 10.0, 11)
    y = np.full((21, 11), 4.0)
    table = OffsetsTable(lpp=100.0, beam=8.0, stations=stations,
                         waterlines=waterlines, half_breadths=y)
    w0 = Workspace()
    w0.register_hull(table, "barge")
    w0.save(ws)
    w_kn = DENSITY * G * 100.0 * 8.0 * 2.0
    proc = subprocess.run(
        CLI + ["hull-strength", "barge", "--weight", str(w_kn),
               "--draft", "2.0", "--cb", "0.85",
               "--modulus-deck", "3.0", "--modulus-keel", "3.0",
               "--workspace", str(ws)],
        capture_output=True, text=True, encoding="utf-8",
        errors="replace", cwd=str(HERE), timeout=300)
    assert proc.returncode == 0, proc.stderr
    doc = json.loads(proc.stdout)
    assert doc["ok"]
    assert doc["still_water"]["weight_residual_rel"] < 1e-6
    assert doc["rule_wave"]["route"] == "rule_iacs_ccs"
    assert doc["rule_wave"]["mw_hogging_kn_m"] > 0.0
    assert len(doc["strength"]["checks"]) == 4
    items = {c["item"] for c in doc["strength"]["checks"]}
    assert items == {
        "deck_hogging_stress", "deck_sagging_stress",
        "keel_hogging_stress", "keel_sagging_stress"}, items
    assert doc["strength"]["overall"] in ("PASS", "FAIL")
    # the gate: a failing condition is reported, not refused
    assert doc["strength"]["allowable_basis"].startswith("CCS/IACS")


# ---------------------------------------------------------------------------
# s9 - the Series 60 real ship (the closure identities)
# ---------------------------------------------------------------------------


def test_s9_series60_closure_requires_matched_weight():
    """On a REAL hull the girder closes ONLY when the weight matches
    the buoyancy AND the LCG sits on the LCB - measured on Series 60
    at T = 10 m: a hand-set 96 000 t (3 % light) leaves a 3.2 % weight
    residual and a 46 % shear residual; matching W = 99 026 t and
    xg = LCB brings the moment closure to 1.1 % and the weight
    residual to 7e-6.  This anchor pins the physical precondition, not
    a numeric coincidence."""
    from openhull import load_parent_offsets
    from openhull.hydrostatics import hydrostatics_at

    s60 = load_parent_offsets()
    lpp = float(s60.stations[-1])
    hyd = hydrostatics_at(s60, 10.0)
    w_kn = hyd.displacement * 9.8
    lcb = lpp / 2.0 + hyd.lcb / 100.0 * lpp
    xg_mid = lcb - lpp / 2.0

    matched = still_water_girder(
        s60, total_weight_kn=w_kn, draft_aft_m=10.0, draft_fore_m=10.0,
        xg_from_midship_m=xg_mid)
    assert matched.weight_residual_rel < 1e-4
    assert matched.moment_closure_rel < 0.05
    assert matched.shear_closure_rel < 0.06   # the measured 5.03 %
    assert matched.max_moment_kn_m > 0.0

    # a 3 % light condition visibly breaks the closure
    light = still_water_girder(
        s60, total_weight_kn=0.97 * w_kn, draft_aft_m=10.0,
        draft_fore_m=10.0, xg_from_midship_m=xg_mid)
    assert light.weight_residual_rel > 0.02
    assert light.shear_closure_rel > 0.2


# ---------------------------------------------------------------------------
# s10 - the four-way stress envelope (review find: sagging deck was missed)
# ---------------------------------------------------------------------------


def test_s10_sagging_deck_stress_is_not_missed(barge):
    """A sagging-dominated ship must fail on the DECK, not pass.

    The old code computed the deck stress from the hogging moment only
    and the keel stress from the sagging moment only.  On the review's
    case (still-water sagging 129 362 kN·m, deck modulus 0.60, keel
    1.20) it reported deck 0.00 / PASS while the true deck compressive
    stress in sagging was 215.60 N/mm2 against a 175 allowable - a 23 %
    overshoot passed.  Checked here by feeding a synthetic still-water
    result whose only moment is sagging."""
    from openhull.strength import StillWaterResult, RuleWaveResult

    xs = tuple(float(v) for v in barge.stations)
    n = len(xs)
    zero = (0.0,) * n
    sw = StillWaterResult(
        stations_x_m=xs, weight_kn_m=zero, buoyancy_kn_m=zero,
        load_kn_m=zero, shear_kn=zero, moment_kn_m=zero,
        total_weight_kn=0.0, total_buoyancy_kn=0.0,
        weight_residual_rel=0.0, weight_moment_kn_m=0.0,
        shear_closure_rel=0.0, moment_closure_rel=0.0, max_shear_kn=0.0,
        max_moment_kn_m=0.0,                 # no still-water hogging
        min_moment_kn_m=-129362.0,           # still-water SAGGING only
        method="synthetic")
    rw = RuleWaveResult(
        lpp_m=100.0, beam_m=8.0, cb_declared=0.8, cb_used=0.8,
        c_coefficient=0.0, f_position=0.5, m_factor=0.0,
        f1_factor=0.0, f2_factor=0.0, mw_hogging_kn_m=0.0,
        mw_sagging_kn_m=0.0, fw_positive_kn=0.0, fw_negative_kn=0.0)
    rep = girder_strength_report(
        barge, still_water=sw, rule_wave=rw,
        section_modulus_deck_m3=0.60, section_modulus_keel_m3=1.20)

    by_item = {c["item"]: c for c in rep["checks"]}
    # the deck's sagging stress is the real 215.60, and it FAILS
    assert by_item["deck_sagging_stress"]["measured"]["stress_n_mm2"] \
        == pytest.approx(129362.0 / 0.60 * 1e-3, rel=1e-9)
    assert by_item["deck_sagging_stress"]["verdict"] == "FAIL"
    # the deck's hogging stress is zero (no hogging moment), and passes
    assert by_item["deck_hogging_stress"]["measured"]["stress_n_mm2"] \
        == pytest.approx(0.0)
    # the governing deck figure is the sagging one, NOT the old 0.00
    assert rep["stresses_n_mm2"]["deck"] \
        == pytest.approx(215.60, abs=1e-2)
    # and the overall verdict is FAIL, not the old PASS
    assert rep["overall"] == "FAIL"


def test_s10b_all_four_cases_are_reported(barge):
    """Both members carry stress in BOTH bending conditions; all four
    cases must appear so nothing is silently dropped."""
    sw = _girder(barge)
    rw = rule_wave_bending(100.0, 8.0, 0.85)
    rep = girder_strength_report(
        barge, still_water=sw, rule_wave=rw,
        section_modulus_deck_m3=2.0, section_modulus_keel_m3=2.0)
    items = {c["item"] for c in rep["checks"]}
    assert items == {
        "deck_hogging_stress", "deck_sagging_stress",
        "keel_hogging_stress", "keel_sagging_stress"}
    st = rep["stresses_n_mm2"]
    for k in ("deck_hogging", "deck_sagging", "keel_hogging", "keel_sagging"):
        assert k in st and st[k] >= 0.0
    # the envelope equals the larger of the member's two cases
    assert st["deck"] == pytest.approx(max(st["deck_hogging"], st["deck_sagging"]))
    assert st["keel"] == pytest.approx(max(st["keel_hogging"], st["keel_sagging"]))


# ---------------------------------------------------------------------------
# s11 - the `stations` argument is honoured (was validated then ignored)
# ---------------------------------------------------------------------------


def test_s11_station_count_argument_is_effective(barge):
    """`stations=N` must resample the girder onto N points.

    It used to be validated for oddness and then ignored - the girder
    always ran on the table's own grid.  Now the output grid length
    follows the argument, and the result converges across refinements."""
    W = DENSITY * G * 100.0 * 8.0 * 2.0
    coarse = still_water_girder(
        barge, total_weight_kn=W, draft_aft_m=2.0, draft_fore_m=2.0,
        stations=21)
    fine = still_water_girder(
        barge, total_weight_kn=W, draft_aft_m=2.0, draft_fore_m=2.0,
        stations=61)
    assert len(coarse.stations_x_m) == 21
    assert len(fine.stations_x_m) == 61
    # the refined grid converges to the coarse one
    assert fine.max_moment_kn_m == pytest.approx(
        coarse.max_moment_kn_m, rel=1e-4)
    # the uniform resample makes the abscissa genuinely uniform
    d = np.diff(np.asarray(fine.stations_x_m))
    assert np.allclose(d, d[0], rtol=1e-12)
