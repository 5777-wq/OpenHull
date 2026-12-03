"""Stage 3 last item: the Mercier-Savitsky transition-craft resistance.

Three layers per the charter:
  m1  source fidelity — the 1973 coefficient table, and the fact that
      the seven textbook misprints are recorded but NOT used;
  m2  internal consistency — smoothness across the tabulated band, the
      monotone 1.0 -> 2.0 trend, no negative resistance anywhere;
  m3  independent referee — the NPL round-bilge figure 9-9 of the same
      textbook chapter, read by pixel at ONE abscissa (M = 6.5) for both
      sides, plus the refusal family.

The figure-9-9 referee is the interesting one: the figure plots
RESIDUAL resistance R_r/Delta, the regression returns TOTAL, so the
comparison adds the friction term back.  The tolerance is +-10 %, which
is what a scanned-curve read can honestly support (the measured spread
on the 1973 coefficients is -3.3 % .. +1.6 %).
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from openhull.mercier_savitsky import (
    MERCIER_SAVITSKY_FROUDE_BAND,
    MERCIER_SAVITSKY_M_BAND,
    MERCIER_SAVITSKY_STANDARD_DISPLACEMENT_T,
    _BOOK_MISPRINTS,
    _COEFFICIENTS,
    _interp_coefficients,
    mercier_savitsky_resistance,
)
from openhull.spec import SpecValidationError

# An NPL-shaped transitional hull: L/B = 5.41, M = L/nab^(1/3) = 6.5.
_NPL_L, _NPL_M, _NPL_LB = 39.0, 6.5, 5.41
_NPL_NAB = (_NPL_L / _NPL_M) ** 3
_NPL_B = _NPL_L / _NPL_LB
_NPL_T = _NPL_B / 3.73
_AM = _NPL_B * _NPL_T * 0.85
_AT = 0.40 * _AM


def _npl_point(fr: float, **over):
    """Evaluate the NPL-shaped hull at one volumetric Froude number."""
    speed = fr * math.sqrt(9.81 * _NPL_NAB ** (1.0 / 3.0))
    kw = dict(lpp_m=_NPL_L, beam_m=_NPL_B, draft_m=_NPL_T,
              displacement_m3=_NPL_NAB, speed_ms=speed,
              half_entry_angle_deg=10.0, transom_area_m2=_AT,
              midship_section_area_m2=_AM)
    kw.update(over)
    return mercier_savitsky_resistance(**kw)


# ---------------------------------------------------------------- m1: source

def test_m1_the_1973_table_is_the_one_that_runs():
    """The coefficients in use are the 1973 report's, not the textbook's."""
    # cells the textbook misprints must carry the REPORT value here
    for name, fr, book_val, report_val, _kind in _BOOK_MISPRINTS:
        idx = list(MERCIER_SAVITSKY_FROUDE_BAND)  # noqa: F841 (clarity)
        grid = (1.0, 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 1.9, 2.0)
        col = _COEFFICIENTS[name]
        got = col[grid.index(round(fr, 1))]
        assert got == pytest.approx(report_val, abs=1e-5), (
            f"{name} @ Fr {fr}: expected the 1973 report value "
            f"{report_val}, got {got} (the textbook prints {book_val})")


def test_m1_all_seven_textbook_misprints_are_recorded():
    """Seven cells, each a literal printing error — recorded, never used."""
    assert len(_BOOK_MISPRINTS) == 7
    kinds = {k for *_r, k in _BOOK_MISPRINTS}
    assert any("transposed" in k for k in kinds)
    assert any("leading zero" in k for k in kinds)
    assert any("0. printed as 1." in k for k in kinds)
    assert any("sign flipped" in k for k in kinds)


def test_m1_standard_displacement_is_the_report_condition():
    """100 000 lb = 45.36 t, not the textbook's rounded 45.45 t."""
    assert MERCIER_SAVITSKY_STANDARD_DISPLACEMENT_T == pytest.approx(
        45.3592, abs=1e-4)


def test_m1_coefficients_interpolate_linearly_and_exactly_at_nodes():
    """At a printed station the interpolation is exact; halfway it averages."""
    c_17 = _interp_coefficients(1.7)
    assert c_17.a8 == pytest.approx(_COEFFICIENTS["A8"][7], abs=1e-12)
    c_mid = _interp_coefficients(1.65)
    expect = 0.5 * (_COEFFICIENTS["A8"][6] + _COEFFICIENTS["A8"][7])
    assert c_mid.a8 == pytest.approx(expect, rel=1e-12)


# ----------------------------------------------------- m2: internal sanity

def test_m2_the_girder_is_smooth_across_the_whole_band():
    """Second difference of R_t/Delta across Fr_vol 1.0..2.0 must be small.

    Measured: the 1973 table gives max|d2| = 0.0036, where the textbook's
    misprinted table gives 0.1033 — a factor ~29.  This is the anchor
    that decided which table to ship.
    """
    grid = np.arange(1.0, 2.01, 0.1)
    vals = np.array([_npl_point(fr).rt_over_delta for fr in grid])
    d2 = np.max(np.abs(np.diff(vals, 2)))
    assert d2 < 0.01, f"max|d2| = {d2:.4f} — the table is not smooth"
    assert np.all(vals > 0.0)
    assert np.all(np.diff(vals) > 0.0), "must rise monotonically 1.0 -> 2.0"


def test_m2_builds_no_negative_resistance_and_reports_kn():
    """Every tabulated station yields a positive resistance in kN."""
    for fr in np.arange(1.0, 2.01, 0.1):
        r = _npl_point(fr)
        assert r.resistance_kn > 0.0
        assert r.to_dict()["resistance_kn"] == r.resistance_kn


def test_m2_wet_area_routes_agree_in_magnitude():
    """Eq.(9-8a) and the Marwood-Silverleaf Eq.(9-8b) land within a factor
    of two of each other for an NPL-shaped hull (they are different
    regressions of the same quantity, not identical forms)."""
    a = _npl_point(1.5)
    b = _npl_point(1.5, cb=0.40)
    ratio = b.wet_area_m2 / a.wet_area_m2
    assert 0.5 < ratio < 2.0, ratio


# --------------------------------------------- m3: the figure-9-9 referee

# Pixel-read figure 9-9 (book p.338, NPL L/B=5.41) at M = 6.5.
# The figure plots R_r/Delta in kN/t; the values below are R_t/Delta after
# adding the friction term back (R_f/Delta = Cf*0.5*(S/nab^(2/3))*Fr^2).
_FIG_95_AT_M65 = {
    1.1: 0.0351,
    1.2: 0.0443,
    1.3: 0.0537,
    1.5: 0.0642,
    1.7: 0.0713,
}


def test_m3_agrees_with_the_npl_residual_resistance_figure():
    """Same abscissa on both sides (M = 6.5), tolerance +-10 %.

    Measured spread on the 1973 coefficients: -3.3 % .. +1.6 %.  The
    loose tolerance is honest — the figure is a scanned hand-drawn family
    read by pixel, and the transom area ratio A_t/A_m is not printed on
    it (taken as 0.40 here).
    """
    for fr, expect in _FIG_95_AT_M65.items():
        got = _npl_point(fr).rt_over_delta
        rel = (got - expect) / expect
        assert abs(rel) < 0.10, (
            f"Fr {fr}: {got:.4f} vs figure {expect:.4f} = {rel:+.1%}")


def test_m3_the_magnitude_sits_in_the_figure_band():
    """Sanity on the order: R_t/Delta stays in the 0.02..0.10 band the
    figure shows for a transitional hull over Fr_vol 1.0..2.0."""
    for fr in (1.0, 1.5, 2.0):
        v = _npl_point(fr).rt_over_delta
        assert 0.02 <= v <= 0.10, v


# ------------------------------------------------------- refusals (section 6)

def test_m3_refuses_true_planing_froude():
    """Fr_vol > 2 is outside the tabulated band: refused, not extrapolated."""
    with pytest.raises(SpecValidationError) as exc:
        _npl_point(2.5)
    assert exc.value.field == "froude_volumetric"


def test_m3_refuses_an_overly_slender_hull():
    """L/nab^(1/3) above 9 is outside the 118-model basis."""
    with pytest.raises(SpecValidationError) as exc:
        mercier_savitsky_resistance(
            lpp_m=120.0, beam_m=4.0, draft_m=1.3,
            displacement_m3=50.0, speed_ms=8.0,
            half_entry_angle_deg=10.0, transom_area_m2=2.0,
            midship_section_area_m2=4.0)
    assert exc.value.field == "slenderness_m"


def test_m3_refuses_a_transom_larger_than_the_max_section():
    """W = A_t/A_m above 1 is geometrically impossible."""
    with pytest.raises(SpecValidationError) as exc:
        _npl_point(1.5, transom_area_m2=2.0 * _AM)
    assert exc.value.field == "transom_area_m2"


def test_m3_refuses_non_positive_geometry():
    for field, over in (
            ("lpp_m", {"lpp_m": 0.0}),
            ("beam_m", {"beam_m": -1.0}),
            ("draft_m", {"draft_m": 0.0}),
            ("displacement_m3", {"displacement_m3": -5.0}),
            ("speed_ms", {"speed_ms": 0.0})):
        with pytest.raises(SpecValidationError) as exc:
            _npl_point(1.5, **over)
        assert exc.value.field == field


def test_m3_refuses_a_bad_half_entry_angle():
    with pytest.raises(SpecValidationError) as exc:
        _npl_point(1.5, half_entry_angle_deg=95.0)
    assert exc.value.field == "half_entry_angle_deg"


def test_m3_the_registry_lists_the_method():
    from openhull.resistance import RESISTANCE_ALGORITHMS, resistance_algorithms

    info = RESISTANCE_ALGORITHMS["mercier_savitsky"]
    assert info.implemented is True
    assert "SIT-DL-73-1667" in info.citation
    assert "mercier_savitsky" in resistance_algorithms()
