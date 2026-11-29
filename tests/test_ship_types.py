"""Multi-ship-type dimension statistics (Stage 2.4) - anchor tests.

Anchors y1-y8: the registry transcribes 林焰《船舶设计原理》(第4版)
Table 4-6/4-3/4-5/4-1 (§4.3, page-verified 2026-11-29 with zero OCR
errors) EXACTLY — the spot pins below are equality checks against the
book's printed numbers, so a transcription slip cannot pass; the
Cb-speed formulas refuse outside their own v/√L bands; the fit report
is advisory (in-band/out-of-band flags, no refusal for atypical
ships); the template wiring attaches the report.
"""

import pytest

from openhull import (
    SpecValidationError,
    block_coefficient_estimate,
    build_template,
    cb_fn_band,
    deadweight_ratio_band,
    ship_type_ids,
    suggest_dimensions_from_dw,
    type_bands,
    type_fit_report,
)


def test_y1_registry_transcribes_the_book_exactly():
    """24 types registered; spot pins are EQUALITY checks against the
    page-verified printed values (a transcription slip cannot pass)."""
    ids = ship_type_ids()
    assert len(ids) == 24
    # Table 4-6 rows (L/B, B/d), book pp. 109-110
    assert type_bands("bulk_carrier_double_hull")["lb"] == (5.6, 6.87)
    assert type_bands("bulk_carrier_double_hull")["bd"] == (2.4, 3.2)
    assert type_bands("ore_carrier")["lb"] == (5.93, 6.96)
    assert type_bands("aframax_tanker")["lb"] == (5.52, 5.63)
    assert type_bands("aframax_tanker")["bd"] == (2.72, 3.50)
    assert type_bands("container_2000_4000teu")["lb"] == (6.60, 8.17)
    assert type_bands("container_4000_8000teu")["lb"] == (6.6, 7.82)
    assert type_bands("general_cargo")["lb"] == (4.5, 6.98)
    assert type_bands("general_cargo")["bd"] == (1.74, 3.65)
    assert type_bands("ro_ro")["bd"] == (2.47, 4.42)
    assert type_bands("floating_crane")["bd"] == (6.00, 9.70)
    # Table 4-3 rows (eta_DW), book p. 103
    assert deadweight_ratio_band("bulk_carrier_double_hull") == \
        (0.78, 0.86)
    assert deadweight_ratio_band("vlcc") == (0.86, 0.89)
    assert deadweight_ratio_band("container_2000_4000teu") == (0.72, 0.77)
    assert deadweight_ratio_band("general_cargo") == (0.51, 0.81)
    # the two types with no book eta row: declared absent, not zero
    assert deadweight_ratio_band("twin_hull_passenger") is None
    assert deadweight_ratio_band("feeder_below_1000teu") is None


def test_y2_unknown_type_refuses():
    with pytest.raises(SpecValidationError) as ei:
        type_bands("megaship")
    assert ei.value.field == "ship type"
    with pytest.raises(SpecValidationError) as ei:
        type_fit_report("bulk", lpp=1, beam=1, draft=1)
    assert ei.value.field == "ship type"


def test_y3_cb_speed_formulas_match_the_book():
    """Table 4-5: the coefficients transcribe exactly and the formula
    evaluates on the book's unit convention (v kn, L ft)."""
    r = block_coefficient_estimate(12.0, 180.0, formula="shanghai_sri")
    # v/sqrt(L_ft): 180 m = 590.55 ft; 12/sqrt(590.55) = 0.4937...
    assert r["v_over_sqrt_l_ft"] == pytest.approx(0.4937, abs=1e-3)
    assert r["cb"] == pytest.approx(0.943 - 0.208 * 0.49374, abs=1e-4)
    # Taylor's own numbers: Cb = 1.08 - 0.50 * v/sqrt(L_ft)
    r2 = block_coefficient_estimate(10.0, 30.48, formula="taylor")
    assert r2["cb"] == pytest.approx(1.08 - 0.50 * (10.0 / 10.0), abs=1e-9)
    # the Alexander fast family carries an A RANGE: the midpoint is
    # used and the range is reported (1.04~1.06 / 0.5)
    r3 = block_coefficient_estimate(18.0, 140.0, formula="alexander_fast")
    assert r3["a_used"] == pytest.approx(1.05)
    assert r3["a_range"] == [1.04, 1.06]


def test_y4_cb_formula_refuses_outside_its_own_band():
    with pytest.raises(SpecValidationError) as ei:
        block_coefficient_estimate(20.0, 100.0, formula="nujide")
    assert ei.value.field == "v/√L band"       # 1.10 > 0.874
    with pytest.raises(SpecValidationError) as ei:
        block_coefficient_estimate(8.0, 200.0, formula="dut_mid")
    assert ei.value.field == "v/√L band"       # 0.31 < 0.50
    with pytest.raises(SpecValidationError) as ei:
        block_coefficient_estimate(12.0, 150.0, formula="no_such_family")
    assert ei.value.field == "cb formula"


def test_y5_cb_fn_pairing_transcribes_and_bands():
    """Table 4-1 (book p. 99): the pairing rows transcribe exactly and
    the lookup bands on Fn >= 0.3 (the table's own domain)."""
    assert cb_fn_band(0.32)["cb_band"] == [0.51, 0.56]
    assert cb_fn_band(0.30)["cb_band"] == [0.55, 0.57]
    assert cb_fn_band(0.40)["cb_band"] == [0.52, 0.52]
    assert cb_fn_band(0.50)["cb_band"] == [0.50, 0.50]   # open-ended row
    with pytest.raises(SpecValidationError) as ei:
        cb_fn_band(0.25)
    assert ei.value.field == "froude number"


def test_y6_fit_report_is_advisory():
    """JBC's dimensions sit inside the double-hull bulk-carrier bands;
    an absurd barge-like ship FLAGS out-of-band without refusing."""
    r = type_fit_report("bulk_carrier_double_hull", lpp=280.0, beam=45.0,
                        draft=16.5, cb=0.858)
    assert r["lb"]["in_band"] is True          # 6.222 in [5.6, 6.87]
    assert r["bd"]["in_band"] is True          # 2.727 in [2.4, 3.2]
    assert r["advisory"] is True
    assert r["eta_dw_band"] == [0.78, 0.86]
    r2 = type_fit_report("bulk_carrier_double_hull", lpp=60.0, beam=30.0,
                         draft=10.0)           # L/B = 2.0, way out
    assert r2["lb"]["in_band"] is False
    assert r2["lb"]["value"] == pytest.approx(2.0)


def test_y7_template_wiring_attaches_the_fit_report():
    build = build_template("series60", lpp=280.0, beam=45.0, draft=16.5,
                           cb_target=0.858,
                           ship_type="bulk_carrier_double_hull")
    fit = build.declaration["template"]["type_fit"]
    assert fit["ship_type"] == "bulk_carrier_double_hull"
    assert fit["lb"]["in_band"] is True
    assert fit["cb"] == pytest.approx(0.858, abs=1e-4)
    with pytest.raises(SpecValidationError) as ei:
        build_template("series60", lpp=100.0, beam=20.0, draft=6.0,
                       ship_type="megaship")
    assert ei.value.field == "ship type"


def test_y8_dimension_suggestions_transcribe_and_guard():
    """Book p. 108 regressions: the bulk-carrier set reproduces the
    book's own coefficients exactly (pinned at a reference DW) and
    refuses outside its deadweight band."""
    r = suggest_dimensions_from_dw("bulk_carrier_1_10wt", 100000.0)
    dims = r["dimensions_m"]
    assert dims["lpp_m"] == pytest.approx(8.545 * 100000.0 ** 0.2918,
                                          abs=1e-2)
    lpp = dims["lpp_m"]
    assert dims["beam_m"] == pytest.approx(0.0734 * lpp ** 1.1371,
                                           abs=1e-2)
    assert dims["draft_m"] == pytest.approx(0.0441 * lpp ** 1.051,
                                            abs=1e-2)
    # sanity: a 100k t bulk carrier comes out Capesize-plausible
    assert 230.0 <= dims["lpp_m"] <= 260.0
    assert 30.0 <= dims["beam_m"] <= 45.0
    with pytest.raises(SpecValidationError) as ei:
        suggest_dimensions_from_dw("bulk_carrier_1_10wt", 50000.0 * 0 + 5
                                   * 1000.0 * 0 + 250000.0)
    assert ei.value.field == "deadweight band"
    with pytest.raises(SpecValidationError) as ei:
        suggest_dimensions_from_dw("tanker_12_22wt", 150000.0)
    assert ei.value.field == "suggestion set"
