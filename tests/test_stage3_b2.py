"""Stage 3.1 - B2 arbitrary floating attitude (draft + trim + heel).

The third degree of freedom enters the balance: a declared transverse
centre of gravity (TCG) heels the ship until the buoyancy centre sits
under the weight (y_B = TCG).  Anchors, per the Stage 3 plan:

* b1  closed form — a flat-plate barge under a heeled waterline has an
  EXACT equilibrium (the plane stays inside the rectangular section, so
  the volume is heel-independent and the transverse balance reduces to
  tan(heel) = a closed-form share); the solver must land on it;
* b2  zero-heel regression — with TCG = 0 the solver must reproduce the
  PROVEN two-degree-of-freedom chain (stability.floating_position);
* b3  sign symmetry — mirrored TCG mirrors the heel;
* b4  path-B gate — the table-lofted tetrahedron clip agrees with the
  section-Simpson path inside the declared gate (carried on b1);
* b5  refusals — W, LCG, TCG, depth and the heel band each refuse with
  the four elements;
* b6  pin_trim keeps the seed trim exactly (the prismatic-hull mode).

Constitution: geometry + balance iteration only — no section 5 entry.
"""

import math

import numpy as np
import pytest

from openhull import SpecValidationError, load_parent_offsets
from openhull.b2 import b2_balance
from openhull.geometry import OffsetsTable
from openhull.hydrostatics import hydrostatics_at
from openhull.stability import floating_position

DENSITY = 1.025


@pytest.fixture(scope="module")
def barge() -> OffsetsTable:
    """Flat-plate barge 100 x 8 x 10: breadth 4 at EVERY row including
    the keel - a true rectangular section, so the closed-form anchors
    below are exact (a keel row of 0 would read as a V-bottom)."""
    stations = np.linspace(0.0, 100.0, 21)
    waterlines = np.linspace(0.0, 10.0, 11)
    y = np.full((21, 11), 4.0)
    return OffsetsTable(lpp=100.0, beam=8.0, stations=stations,
                        waterlines=waterlines, half_breadths=y)


@pytest.fixture(scope="module")
def s60() -> OffsetsTable:
    return load_parent_offsets()


def test_b1_closed_form_heeled_equilibrium(barge):
    """The exact equilibrium of the flat barge: the waterline plane
    z = 3 + 0.35*y stays inside the rectangular section (top 1.6 m
    below the deck, bottom 1.6 m above the keel), so the immersed
    volume is heel-independent (2400 m^3) and the transverse balance
    tan(heel) = 0.35 is closed-form.  The solver must land on BOTH."""
    tcg = 0.35 * 128.0 / 3.0 / 24.0        # y_B of the rectangular cut
    res = b2_balance(
        barge, displacement_t=DENSITY * 2400.0, lcg_m=50.0, tcg_m=tcg,
        depth_m=10.0, pin_trim=True, max_iterations=25)
    assert res.heel_deg == pytest.approx(
        math.degrees(math.atan(0.35)), abs=0.05)
    assert res.draft_mid_m == pytest.approx(3.0, abs=0.01)
    assert res.yb_m == pytest.approx(tcg, abs=5e-4)
    assert res.xb_m == pytest.approx(50.0, abs=1e-3)
    assert res.trim_deg == pytest.approx(0.0, abs=1e-6)   # pinned
    assert res.cross_check_rel_diff < 1e-3


def test_b2_zero_heel_reproduces_the_proven_two_dof_chain(s60):
    """TCG = 0 must degenerate to the PROVEN draft+trim balance:
    same weight, same LCG -> the same drafts (within the two chains'
    declared tolerances) and heel ~ 0."""
    even = hydrostatics_at(s60, 10.0)
    w_t = even.displacement
    lcg_m = s60.lpp / 2.0 + even.lcb / 100.0 * s60.lpp
    ref = floating_position(s60, w_t, lcg_m, DENSITY)
    res = b2_balance(s60, displacement_t=w_t, lcg_m=lcg_m, tcg_m=0.0,
                     depth_m=18.0, density=DENSITY, max_iterations=30)
    assert abs(res.heel_deg) < 0.01
    assert res.draft_aft_m == pytest.approx(ref.draft_aft, abs=0.03)
    assert res.draft_fore_m == pytest.approx(ref.draft_fore, abs=0.03)
    assert res.xb_m == pytest.approx(lcg_m, abs=0.02)


def test_b3_mirrored_tcg_mirrors_the_heel(s60):
    """+TCG heels to starboard, -TCG to port, by the SAME amount (the
    hull is symmetric - the two solves are mirror images)."""
    even = hydrostatics_at(s60, 10.0)
    w_t = even.displacement
    lcg_m = s60.lpp / 2.0 + even.lcb / 100.0 * s60.lpp
    kw = dict(displacement_t=w_t, lcg_m=lcg_m, depth_m=18.0,
              density=DENSITY, max_iterations=30)
    stbd = b2_balance(s60, tcg_m=0.30, **kw)
    port = b2_balance(s60, tcg_m=-0.30, **kw)
    assert stbd.heel_deg > 0.0 and port.heel_deg < 0.0
    assert stbd.heel_deg == pytest.approx(-port.heel_deg, abs=1e-6)
    # the buoyancy centre sits under the weight on both sides
    assert stbd.yb_m == pytest.approx(0.30, abs=1e-3)
    assert port.yb_m == pytest.approx(-0.30, abs=1e-3)


def test_b4_barge_breadth_refuses_tcg_outside_beam(barge):
    with pytest.raises(SpecValidationError) as excinfo:
        b2_balance(barge, displacement_t=2460.0, lcg_m=50.0, tcg_m=4.0,
                   depth_m=10.0)
    assert "|TCG| < B/2" in str(excinfo.value)


def test_b5_degenerate_inputs_refuse(barge):
    for kwargs, needle in (
            (dict(displacement_t=0.0, lcg_m=50.0, tcg_m=0.0,
                  depth_m=10.0), "finite W > 0"),
            (dict(displacement_t=2460.0, lcg_m=120.0, tcg_m=0.0,
                  depth_m=10.0), "0 < LCG < Lpp"),
            (dict(displacement_t=2460.0, lcg_m=50.0, tcg_m=0.0,
                  depth_m=9.0), "deepest tabulated waterline")):
        with pytest.raises(SpecValidationError) as excinfo:
            b2_balance(barge, **kwargs)
        assert needle in str(excinfo.value)


def test_b6_heel_band_guard_refuses_a_runaway_balance(s60):
    """An absurd transverse load must refuse on the band, not wander."""
    even = hydrostatics_at(s60, 10.0)
    w_t = even.displacement
    lcg_m = s60.lpp / 2.0 + even.lcb / 100.0 * s60.lpp
    with pytest.raises(SpecValidationError) as excinfo:
        b2_balance(s60, displacement_t=w_t, lcg_m=lcg_m, tcg_m=2.0,
                   depth_m=18.0, density=DENSITY, heel_band_deg=1.0,
                   max_iterations=30)
    assert "wall-sided band" in str(excinfo.value)


def test_b7_pin_trim_keeps_the_seed_trim(barge):
    """pin_trim solves (T, heel) only; the returned trim IS the seed's
    trim (0 for this even-keel seed) - the prismatic-hull mode."""
    res = b2_balance(barge, displacement_t=DENSITY * 2400.0, lcg_m=50.0,
                     tcg_m=0.0, depth_m=10.0, pin_trim=True)
    assert res.trim_deg == 0.0
    assert res.heel_deg == pytest.approx(0.0, abs=1e-8)
    assert res.draft_mid_m == pytest.approx(3.0, abs=0.01)
