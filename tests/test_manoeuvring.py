"""Stage 3 last item (manoeuvrability half): the Nomoto K/T response.

Three layers:
  q1  algebra — Eq.(2-14) evaluated on a hand-checkable derivative set,
      and the four identities the response functions must satisfy
      (T*r_dot + r = K*delta; dpsi/dt = r; Eq.(2-41) = psi/delta at
      delta = 1; D = 2Vc/(K delta));
  q2  inverse chain — measured K/T -> K'/T', Eq.(2-36), and the
      Table 2-2 plausibility referee;
  q3  refusals — the module must NOT invent K/T from dimensions, and
      every degenerate input must be named.

The hand-checkable set is the interesting anchor: with m = Izz = u1 = 1
and unit-magnitude derivatives, every Eq.(2-14) expression collapses to
arithmetic that can be done on paper, so a mis-wired numerator or a
swapped term cannot hide behind a plausible-looking decimal.
"""

from __future__ import annotations

import math

import pytest

from openhull.manoeuvring import (
    MANOEUVRING_KT_BANDS,
    ManoeuvringDerivatives,
    heading_after_step,
    kt_from_dimensions,
    kt_from_measured,
    kt_plausibility,
    rg_from_derivatives,
    step_response_rate,
    turning_diameter_m,
    unit_rudder_heading_response,
)
from openhull.spec import SpecValidationError


def _unit_derivatives() -> ManoeuvringDerivatives:
    """The hand-checkable set: every value is +-1 or 0."""
    return ManoeuvringDerivatives(
        m_kg=1.0, izz_kg_m2=1.0, u1_ms=1.0,
        yv=-1.0, yv_dot=-1.0, yr=0.0, yr_dot=0.0,
        nv=0.0, nv_dot=0.0, nr=-1.0, nr_dot=-1.0,
        y_delta=-1.0, n_delta=1.0, lpp_m=1.0,
    )


# ------------------------------------------------------------ q1: algebra

def test_q1_eq_2_14_on_a_hand_checkable_set():
    """Eq.(2-14) by hand: den1 = 1, T1T2 = 4, T1+T2 = 4, T3 = 2, K = 1,
    hence T = T1+T2-T3 = 2.  A swapped numerator or a dropped term cannot
    survive this."""
    r = rg_from_derivatives(_unit_derivatives())
    assert r.t1_t2_s2 == pytest.approx(4.0, abs=1e-12)
    assert r.t1_plus_t2_s == pytest.approx(4.0, abs=1e-12)
    assert r.t3 == pytest.approx(2.0, abs=1e-12)
    assert r.k_per_s_per_rad == pytest.approx(1.0, abs=1e-12)
    assert r.t_s == pytest.approx(2.0, abs=1e-12)


def test_q1_eq_2_33_solves_the_first_order_ode():
    """T*r_dot + r = K*delta must hold at every instant (Eq. 2-15)."""
    k, t_s, dlt = 0.05, 30.0, math.radians(10.0)
    for t in (0.5, 5.0, 20.0, 60.0):
        h = 1e-4
        r_lo = step_response_rate(k_per_s_per_rad=k, t_s=t_s,
                                  rudder_rad=dlt, time_s=t - h)
        r_hi = step_response_rate(k_per_s_per_rad=k, t_s=t_s,
                                  rudder_rad=dlt, time_s=t + h)
        r = step_response_rate(k_per_s_per_rad=k, t_s=t_s,
                               rudder_rad=dlt, time_s=t)
        r_dot = (r_hi - r_lo) / (2 * h)
        assert t_s * r_dot + r == pytest.approx(k * dlt, abs=1e-9)


def test_q1_eq_2_38_heading_is_the_integral_of_the_rate():
    """dpsi/dt = r must hold (Eq. 2-38 against Eq. 2-33)."""
    k, t_s, dlt = 0.05, 30.0, math.radians(10.0)
    for t in (2.0, 15.0, 45.0):
        h = 1e-4
        p_lo = heading_after_step(k_per_s_per_rad=k, t_s=t_s,
                                  rudder_rad=dlt, time_s=t - h)
        p_hi = heading_after_step(k_per_s_per_rad=k, t_s=t_s,
                                  rudder_rad=dlt, time_s=t + h)
        r = step_response_rate(k_per_s_per_rad=k, t_s=t_s,
                               rudder_rad=dlt, time_s=t)
        assert (p_hi - p_lo) / (2 * h) == pytest.approx(r, rel=1e-8)


def test_q1_eq_2_41_is_the_unit_rudder_heading():
    """psi/delta at delta = 1 rad must equal Eq.(2-41)."""
    k, t_s = 0.05, 30.0
    for t in (0.0, 10.0, 40.0):
        a = heading_after_step(k_per_s_per_rad=k, t_s=t_s,
                               rudder_rad=1.0, time_s=t)
        b = unit_rudder_heading_response(k_per_s_per_rad=k, t_s=t_s,
                                         time_s=t)
        assert a == pytest.approx(b, abs=1e-12)


def test_q1_eq_2_34_and_2_35_steady_turn():
    """rc = K*delta and D = 2*Vc/rc."""
    k, dlt, vc = 0.05, math.radians(10.0), 10.0
    rc = k * dlt
    d = turning_diameter_m(k_per_s_per_rad=k, rudder_rad=dlt,
                           steady_speed_ms=vc)
    assert d == pytest.approx(2.0 * vc / rc, rel=1e-12)


def test_q1_the_response_settles_to_the_steady_rate():
    """Long after the step, Eq.(2-33) approaches rc = K*delta (Eq. 2-34)."""
    k, t_s, dlt = 0.05, 30.0, math.radians(10.0)
    late = step_response_rate(k_per_s_per_rad=k, t_s=t_s,
                              rudder_rad=dlt, time_s=20 * t_s)
    assert late == pytest.approx(k * dlt, rel=1e-8)


def test_q1_heading_lag_is_T_seconds():
    """Eq.(2-40): after the transient psi = K delta (t - T); the heading
    lags the straight-line extrapolation by exactly T."""
    k, t_s, dlt = 0.05, 30.0, math.radians(10.0)
    t = 20 * t_s
    psi = heading_after_step(k_per_s_per_rad=k, t_s=t_s,
                             rudder_rad=dlt, time_s=t)
    straight = k * dlt * t
    assert (straight - psi) / (k * dlt) == pytest.approx(t_s, rel=1e-6)


# ------------------------------------------------------ q2: inverse chain

def test_q2_eq_2_36_non_dimensional_indices():
    """K' = K L / V0 and T' = T V0 / L."""
    r = kt_from_measured(k_per_s_per_rad=0.05, t_s=30.0,
                         lpp_m=150.0, v0_ms=10.0)
    assert r.k_prime == pytest.approx(0.05 * 150.0 / 10.0, rel=1e-12)
    assert r.t_prime == pytest.approx(30.0 * 10.0 / 150.0, rel=1e-12)
    assert r.k_prime == pytest.approx(0.75, abs=1e-12)
    assert r.t_prime == pytest.approx(2.0, abs=1e-12)


def test_q2_table_2_2_bands_are_transcribed():
    """The four published bands, book p.293."""
    b = MANOEUVRING_KT_BANDS
    assert b["full_load_cargo"] == (100.0, 160.0, 1.2, 2.0, 1.5, 2.5)
    assert b["full_load_tanker"] == (150.0, 250.0, 1.7, 3.0, 3.0, 6.0)
    # the two single-ship point readings are centred on the printed value
    assert b["whale_catcher"][2] < 1.30 < b["whale_catcher"][3]
    assert b["patrol_boat"][2] < 1.70 < b["patrol_boat"][3]


def test_q2_plausibility_says_in_band_for_a_typical_cargo_ship():
    """K' 1.6, T' 2.0 at L 150 m sits inside the full-load-cargo band."""
    v = kt_plausibility(k_prime=1.6, t_prime=2.0, lpp_m=150.0)
    assert v["verdict"] == "in_band"
    assert any(b["band"] == "full_load_cargo" for b in v["bands"])


def test_q2_plausibility_flags_out_of_band():
    """A yaw response far too slow for the length is reported, not hidden."""
    v = kt_plausibility(k_prime=0.05, t_prime=40.0, lpp_m=150.0)
    assert v["verdict"] == "out_of_band"


def test_q2_plausibility_reports_no_band_for_an_uncovered_length():
    """A 40 m craft is outside every Table 2-2 length window: say so."""
    v = kt_plausibility(k_prime=1.5, t_prime=2.0, lpp_m=40.0)
    assert v["verdict"] == "no_reference_band"


def test_q2_plausibility_names_an_unknown_ship_type():
    v = kt_plausibility(k_prime=1.5, t_prime=2.0, lpp_m=150.0,
                        ship_type="submarine")
    assert v["verdict"] == "unknown_ship_type"
    assert "full_load_cargo" in v["known"]


# ---------------------------------------------------------- q3: refusals

def test_q3_kt_from_dimensions_is_refused():
    """The whole point: K/T is NOT predictable from L, B, T here."""
    with pytest.raises(SpecValidationError) as exc:
        kt_from_dimensions(lpp_m=150.0, beam_m=25.0, draft_m=8.0)
    assert exc.value.field == "hydrodynamic_derivatives"
    assert "MEASURED" in exc.value.reason.upper()
    assert "Kijima" in exc.value.reason


def test_q3_vanishing_denominator_is_refused():
    """A derivative set that cannot eliminate the v/r pair is refused."""
    bad = ManoeuvringDerivatives(
        m_kg=1.0, izz_kg_m2=1.0, u1_ms=1.0,
        yv=0.0, yv_dot=-1.0, yr=0.0, yr_dot=0.0,
        nv=0.0, nv_dot=-1.0, nr=0.0, nr_dot=-1.0,
        y_delta=-1.0, n_delta=1.0, lpp_m=1.0)
    with pytest.raises(SpecValidationError) as exc:
        rg_from_derivatives(bad)
    assert exc.value.field == "denominator"


def test_q3_non_positive_t_is_refused():
    """T <= 0 is a divergent response the first-order model cannot hold."""
    bad = ManoeuvringDerivatives(
        m_kg=1.0, izz_kg_m2=1.0, u1_ms=1.0,
        yv=-1.0, yv_dot=-0.1, yr=0.0, yr_dot=0.0,
        nv=0.0, nv_dot=0.0, nr=-1.0, nr_dot=-1.0,
        y_delta=-1.0, n_delta=1.0, lpp_m=1.0)
    with pytest.raises(SpecValidationError) as exc:
        rg_from_derivatives(bad)
    assert exc.value.field == "t_s"


def test_q3_zero_rudder_has_no_turning_circle():
    with pytest.raises(SpecValidationError) as exc:
        turning_diameter_m(k_per_s_per_rad=0.05, rudder_rad=0.0,
                            steady_speed_ms=10.0)
    assert exc.value.field == "rudder_rad"


def test_q3_measured_chain_rejects_non_positive_inputs():
    for field, kw in (
            ("k_per_s_per_rad", {"k_per_s_per_rad": 0.0}),
            ("t_s", {"t_s": -1.0}),
            ("lpp_m", {"lpp_m": 0.0}),
            ("v0_ms", {"v0_ms": 0.0})):
        base = dict(k_per_s_per_rad=0.05, t_s=30.0, lpp_m=150.0, v0_ms=10.0)
        base.update(kw)
        with pytest.raises(SpecValidationError) as exc:
            kt_from_measured(**base)
        assert exc.value.field == field


def test_q3_negative_time_is_refused():
    with pytest.raises(SpecValidationError) as exc:
        step_response_rate(k_per_s_per_rad=0.05, t_s=30.0,
                           rudder_rad=0.1, time_s=-1.0)
    assert exc.value.field == "time_s"
