"""Energy efficiency (EEDI / EEXI / CII) tests — 2026-12-05.

Anchors:
  A1 analytic — the 45,000 dwt bulk-carrier hand chain, term by term;
  A2 MEPC.364(79) Appendix 4 dual-fuel example, DECOMPOSED: the module's
     single-fuel LNG core plus the hand-computed pilot-fuel increment
     reproduces the printed 2.78 gCO2/(t·nm).  The dual-fuel formula
     itself is out of scope (declared in the module), so the anchor is
     the decomposition, not a direct rerun;
  A3 MEPC.354(78) G4 worked example (required 10, attained 9 -> B);
  A4 refusals — unknown type, GT-capacity CII, year past 2026,
     undersized bulk carrier, unknown fuel;
  A5 run-payload compatibility — a task book without an energy: block
     yields no energy key (the pre-2026-12-05 payload).
"""

from __future__ import annotations

import pytest

from openhull.energy_efficiency import (
    CF_TABLE,
    CII_REDUCTION_FACTORS,
    attained_cii,
    cii,
    cii_rating,
    cii_required,
    eedi,
    eexi,
    fuel_cf,
    marpol_ship_type,
    required_eedi,
)
from openhull.spec import ShipSpec, SpecValidationError


# ---------------------------------------------------------------------------
# A1 analytic anchors
# ---------------------------------------------------------------------------


def test_a1_eedi_hand_chain() -> None:
    r = eedi(
        ship_type="bulk_carrier", capacity_t=45000.0, v_ref_kn=14.0,
        mcr_kw=9000.0, sfc_g_per_kwh=175.0, fuel="hfo",
        auxiliary_kw=0.0,
    )
    # numerator 0.75*9000*175*3.114 g/h over 45000*14 t·nm/h
    assert r.attained_g_per_t_nm == pytest.approx(5.83875, rel=1e-12)
    ref = 961.79 * 45000.0 ** (-0.477)
    assert r.reference_line_g_per_t_nm == pytest.approx(ref, rel=1e-12)
    assert r.reduction_percent == 30.0  # bulk >=20,000 DWT, phase 3
    assert r.required_g_per_t_nm == pytest.approx(0.70 * ref, rel=1e-12)
    assert r.compliant is False
    assert r.terms["main_term_g_per_h"] == pytest.approx(
        6750.0 * 175.0 * 3.114, rel=1e-12)


def test_a1_eexi_y_factor() -> None:
    e = eexi(
        ship_type="bulk_carrier", capacity_t=45000.0, v_ref_kn=14.0,
        mcr_kw=9000.0, sfc_g_per_kwh=175.0, fuel="hfo",
        auxiliary_kw=0.0,
    )
    ref = 961.79 * 45000.0 ** (-0.477)
    assert e.reduction_percent == 20.0  # bulk 20,000-200,000 DWT
    assert e.required_g_per_t_nm == pytest.approx(0.80 * ref, rel=1e-12)
    assert e.label == "EEXI"


def test_a1_eeix_power_limitation_rule() -> None:
    e = eexi(
        ship_type="bulk_carrier", capacity_t=45000.0, v_ref_kn=14.0,
        mcr_kw=9000.0, mcr_lim_kw=7000.0, sfc_g_per_kwh=175.0,
        fuel="hfo", auxiliary_kw=0.0,
    )
    # min(0.83*7000, 0.75*9000) = min(5810, 6750) = 5810
    assert e.terms["main_term_g_per_h"] == pytest.approx(
        5810.0 * 175.0 * 3.114, rel=1e-12)
    assert "overridable" in e.declarations["p_me_rule"]


def test_a1_phase2_and_auxiliary() -> None:
    r = eedi(
        ship_type="bulk_carrier", capacity_t=15000.0, v_ref_kn=12.0,
        mcr_kw=4000.0, sfc_g_per_kwh=180.0, fuel="mdo",
        auxiliary_kw=200.0, phase=2,
    )
    # 10,000-20,000 DWT interpolates 0->20 at 15,000: X = 10
    assert r.reduction_percent == pytest.approx(10.0)
    ref = 961.79 * 15000.0 ** (-0.477)
    assert r.required_g_per_t_nm == pytest.approx(0.90 * ref, rel=1e-12)
    assert r.terms["aux_term_g_per_h"] == pytest.approx(
        200.0 * 180.0 * 3.206, rel=1e-12)


# ---------------------------------------------------------------------------
# A2 MEPC.364(79) Appendix 4, decomposed
# ---------------------------------------------------------------------------


def test_a2_appendix4_single_fuel_core_plus_pilot() -> None:
    """Appendix 4 prints 2.78 for a dual-fuel ME/AE.

    The module computes the single-fuel LNG part; adding the hand-built
    pilot-fuel increment (SFC 6/7 g/kWh x C_F 3.206) must land on the
    printed 2.78 within its printed resolution (3 significant figures).
    """
    r = eedi(
        ship_type="bulk_carrier", capacity_t=81200.0, v_ref_kn=14.0,
        mcr_kw=9930.0, sfc_g_per_kwh=136.0, fuel="lng",
        auxiliary_kw=496.5, sfc_auxiliary_g_per_kwh=160.0,
    )
    core = r.terms["total_g_per_t_nm"]
    hand_core = (
        0.75 * 9930.0 * 136.0 * 2.75 + 496.5 * 160.0 * 2.75
    ) / (81200.0 * 14.0)
    assert core == pytest.approx(hand_core, rel=1e-12)
    pilot_increment = (
        0.75 * 9930.0 * 6.0 * 3.206 + 496.5 * 7.0 * 3.206
    ) / (81200.0 * 14.0)
    assert core + pilot_increment == pytest.approx(2.78, abs=0.005)


def test_a2_fdfgas_ratio_from_appendix4() -> None:
    """The printed f_DFgas = 0.5068 must follow from the tank data.

    Vector 25 of the example: the gas share by energy content,
    P_gasfuel-weighted.  This test only re-derives the printed value
    from the printed inputs — it does not wire dual-fuel into the
    module (dual fuel stays out of scope, declared).
    """
    v_lng, rho_lng, lcv_lng, k_lng = 3100.0, 450.0, 48000.0, 0.95
    v_hfo, rho_hfo, lcv_hfo, k_hfo = 1200.0, 991.0, 40200.0, 0.98
    v_mdo, rho_mdo, lcv_mdo, k_mdo = 400.0, 900.0, 42700.0, 0.98
    p_me, p_ae, p_total = 9930.0 * 0.75, 496.5, 9930.0 * 0.75 + 496.5

    gas_energy = v_lng * rho_lng * lcv_lng * k_lng
    liquid_energy = (
        v_hfo * rho_hfo * lcv_hfo * k_hfo
        + v_mdo * rho_mdo * lcv_mdo * k_mdo
        + gas_energy
    )
    # power weights: the gas-fuelled ME plus AE over the total power
    ratio = (p_me + p_ae) / p_total * gas_energy / liquid_energy
    assert ratio == pytest.approx(0.5068, abs=5e-4)
    assert ratio <= 1.0


# ---------------------------------------------------------------------------
# A3 CII anchors
# ---------------------------------------------------------------------------


def test_a3_g4_worked_example_is_b() -> None:
    g = cii_rating(attained=9.0, required=10.0,
                   ship_type="bulk_carrier", capacity_t=45000.0)
    assert g["rating"] == "B"
    b = g["boundaries"]
    assert b["superior"] == pytest.approx(8.6)
    assert b["lower"] == pytest.approx(9.4)
    assert b["upper"] == pytest.approx(10.6)
    assert b["inferior"] == pytest.approx(11.8)


def test_a3_cii_hand_chain() -> None:
    r = cii(
        ship_type="bulk_carrier", capacity_t=45000.0,
        annual_fuel_t=5000.0, fuel="hfo", annual_distance_nm=60000.0,
        year=2025,
    )
    assert r.attained_g_per_dwt_nm == pytest.approx(
        5000.0 * 3.114 * 1e6 / (45000.0 * 60000.0), rel=1e-12)
    ref = 4745.0 * 45000.0 ** (-0.622)
    assert r.reference_line_g_per_dwt_nm == pytest.approx(ref, rel=1e-12)
    assert r.z_percent == 9.0
    assert r.required_g_per_dwt_nm == pytest.approx(0.91 * ref, rel=1e-12)
    assert r.rating == "C"


def test_a3_z_factor_table() -> None:
    assert CII_REDUCTION_FACTORS == {2023: 5.0, 2024: 7.0, 2025: 9.0,
                                     2026: 11.0}
    for year, z in CII_REDUCTION_FACTORS.items():
        assert cii_required(ship_type="bulk_carrier",
                            capacity_t=45000.0, year=year)["z_percent"] == z


def test_a3_cii_bulk_capacity_upper_clamp() -> None:
    r = cii_required(ship_type="bulk_carrier", capacity_t=300000.0,
                     year=2025)
    assert r["reference_line"] == pytest.approx(
        4745.0 * 279000.0 ** (-0.622), rel=1e-12)


def test_a3_cii_lng_lower_clamp() -> None:
    r = cii_required(ship_type="lng_carrier", capacity_t=60000.0,
                     year=2025)
    assert r["reference_line"] == pytest.approx(
        14779e10 * 65000.0 ** (-2.673), rel=1e-12)


def test_a3_cf_table_values() -> None:
    assert CF_TABLE["hfo"][1] == 3.114
    assert CF_TABLE["diesel_gas_oil"][1] == 3.206
    assert CF_TABLE["lng"][1] == 2.750
    assert CF_TABLE["methanol"][1] == 1.375
    assert fuel_cf("mgo") == ("diesel_gas_oil", 3.206)


# ---------------------------------------------------------------------------
# A4 refusals (declarative, with the missing thing named)
# ---------------------------------------------------------------------------


def test_a4_unknown_ship_type_refused() -> None:
    with pytest.raises(SpecValidationError) as excinfo:
        marpol_ship_type("tug_harbour")
    assert "MARPOL" in str(excinfo.value)


def test_a4_gt_capacity_cii_refused() -> None:
    with pytest.raises(SpecValidationError) as excinfo:
        cii_required(
            ship_type="cruise_passenger_non_conventional",
            capacity_t=100000.0, year=2025)
    assert "GT" in str(excinfo.value)


def test_a4_year_past_2026_refused() -> None:
    with pytest.raises(SpecValidationError) as excinfo:
        cii_required(ship_type="bulk_carrier", capacity_t=45000.0,
                     year=2027)
    assert "2023" in str(excinfo.value)


def test_a4_undersized_bulk_refused() -> None:
    with pytest.raises(SpecValidationError):
        required_eedi(ship_type="bulk_carrier", capacity_t=8000.0,
                      phase=3)


def test_a4_untranscribed_type_required_refused() -> None:
    # the reference line exists for tankers, the X rows do not (declared)
    assert marpol_ship_type("panamax_tanker") == "tanker"
    with pytest.raises(SpecValidationError) as excinfo:
        required_eedi(ship_type="tanker", capacity_t=80000.0, phase=3)
    assert "transcribed" in str(excinfo.value)


def test_a4_unknown_fuel_refused() -> None:
    with pytest.raises(SpecValidationError) as excinfo:
        fuel_cf("hydrogen")
    assert "C_F" in str(excinfo.value)


def test_a4_phase_refused() -> None:
    with pytest.raises(SpecValidationError):
        required_eedi(ship_type="bulk_carrier", capacity_t=45000.0,
                      phase=1)


# ---------------------------------------------------------------------------
# A5 run-payload compatibility
# ---------------------------------------------------------------------------


def test_a5_no_energy_block_means_no_section() -> None:
    from openhull.chains import _energy_summary

    spec = ShipSpec(ship_type="bulk_carrier", deadweight=45000.0)
    data = {"requirements": {"deadweight_t": 45000.0,
                             "service_speed_kn": 14.0}}
    assert _energy_summary(data, spec) is None


def test_a5_energy_block_payload_shape() -> None:
    from openhull.chains import _energy_summary

    spec = ShipSpec(ship_type="bulk_carrier", deadweight=45000.0)
    data = {
        "requirements": {"deadweight_t": 45000.0,
                         "service_speed_kn": 14.0},
        "energy": {
            "engine_mcr_kw": 9000.0,
            "engine_sfc_g_per_kwh": 175.0,
            "fuel": "hfo",
            "auxiliary_kw": 250.0,
            "annual_fuel_t": 5000.0,
            "annual_distance_nm": 60000.0,
            "cii_year": 2025,
        },
    }
    summary = _energy_summary(data, spec)
    assert summary is not None
    assert summary["ship_type_family"] == "bulk_carrier"
    assert summary["eedi"]["compliant"] is False
    assert summary["eexi"]["reduction_percent"] == 20.0
    assert summary["cii"]["rating"] == "C"


def test_a5_incomplete_energy_block_refused() -> None:
    from openhull.chains import _energy_summary

    spec = ShipSpec(ship_type="bulk_carrier", deadweight=45000.0)
    data = {
        "requirements": {"deadweight_t": 45000.0,
                         "service_speed_kn": 14.0},
        "energy": {"engine_mcr_kw": 9000.0,
                   "engine_sfc_g_per_kwh": 175.0,
                   "fuel": "hfo"},
    }
    # annual fuel without distance -> refused, not half-computed
    bad = dict(data)
    bad["energy"] = dict(data["energy"], annual_fuel_t=5000.0)
    with pytest.raises(SpecValidationError) as excinfo:
        _energy_summary(bad, spec)
    assert "annual_distance" in str(excinfo.value)


def test_a5_attained_cii_matches_g1_formula() -> None:
    a = attained_cii(annual_fuel_t=1000.0, fuel="lng",
                     capacity_t=80000.0, annual_distance_nm=50000.0)
    assert a["co2_g"] == pytest.approx(1000.0 * 2.750 * 1e6)
    assert a["transport_work_t_nm"] == pytest.approx(80000.0 * 50000.0)
    assert a["attained_g_per_dwt_nm"] == pytest.approx(
        1000.0 * 2.750 * 1e6 / (80000.0 * 50000.0))


def test_a5_non_marpol_type_declares_skip() -> None:
    from openhull.chains import _energy_summary

    spec = ShipSpec(ship_type="tug_harbour", deadweight=3000.0)
    data = {
        "requirements": {"deadweight_t": 3000.0,
                         "service_speed_kn": 12.0},
        "energy": {"engine_mcr_kw": 4000.0,
                   "engine_sfc_g_per_kwh": 190.0,
                   "fuel": "mdo"},
    }
    summary = _energy_summary(data, spec)
    assert summary is not None
    assert summary["skipped"] is True
    assert "MARPOL" in summary["reason"]
