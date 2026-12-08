"""Inclining-trial anchors: Ship Theory vol.1 section 4-11."""

from __future__ import annotations

import math

import pytest

from openhull.inclining import inclining_experiment
from openhull.spec import SpecValidationError

_GM = 1.0
_DELTA = 10000.0
_HEEL = math.degrees(math.atan(0.1))     # tan = 0.1 at GM 1.0


def _shift(weight, distance, heel):
    return (weight, distance, heel)


def test_least_squares_recovers_the_exact_gm():
    doc = inclining_experiment(
        displacement_t=_DELTA,
        km_m=8.0,
        shifts=[
            _shift(100.0, 10.0, _HEEL),
            _shift(100.0, -10.0, -_HEEL),
            _shift(200.0, 5.0, _HEEL),
        ],
    )
    assert doc["gm_m"] == pytest.approx(_GM, abs=1e-9)
    assert doc["zg_m"] == pytest.approx(7.0, abs=1e-9)
    assert doc["gm_rms_residual_m"] == pytest.approx(0.0, abs=1e-9)
    # every individual reduction returns the same GM
    for row in doc["per_shift"]:
        assert row["gm_per_shift_m"] == pytest.approx(_GM, abs=1e-9)


def test_least_squares_absorbs_reading_noise():
    noisy = [
        _shift(100.0, 10.0, _HEEL + 0.15),
        _shift(100.0, -10.0, -_HEEL + 0.10),
        _shift(200.0, 5.0, _HEEL - 0.12),
        _shift(150.0, 8.0, math.degrees(math.atan(150.0 * 8.0 / _DELTA)) + 0.05),
    ]
    doc = inclining_experiment(displacement_t=_DELTA, km_m=8.0, shifts=noisy)
    assert doc["gm_m"] == pytest.approx(_GM, rel=0.01)
    assert 0.0 < doc["gm_rms_residual_m"] < 0.05


def test_zg_uses_km_and_xg_uses_trim():
    doc = inclining_experiment(
        displacement_t=_DELTA, zb_m=4.0, bm_m=4.0,
        shifts=[_shift(100.0, 10.0, _HEEL)],
        trim_angle_deg=2.0, xb_m=1.0,
    )
    assert doc["km_m"] == pytest.approx(8.0)
    assert doc["zg_m"] == pytest.approx(7.0, abs=1e-9)
    expect_xg = 1.0 + (7.0 - 4.0) * math.tan(math.radians(2.0))
    assert doc["xg_m"] == pytest.approx(expect_xg, abs=1e-9)


def test_mapping_shifts_are_accepted():
    doc = inclining_experiment(
        displacement_t=_DELTA, km_m=8.0,
        shifts=[{"weight_t": 100.0, "distance_m": 10.0,
                 "heel_deg": _HEEL}],
    )
    assert doc["gm_m"] == pytest.approx(_GM, abs=1e-9)


def test_refuses_an_empty_trial():
    with pytest.raises(SpecValidationError) as exc:
        inclining_experiment(displacement_t=_DELTA, km_m=8.0, shifts=[])
    assert exc.value.field == "shifts"


def test_refuses_missing_km():
    with pytest.raises(SpecValidationError) as exc:
        inclining_experiment(displacement_t=_DELTA, shifts=[
            _shift(100.0, 10.0, _HEEL)])
    assert exc.value.field == "km_m"


def test_refuses_all_zero_heels():
    with pytest.raises(SpecValidationError) as exc:
        inclining_experiment(displacement_t=_DELTA, km_m=8.0, shifts=[
            _shift(100.0, 10.0, 0.0)])
    assert exc.value.field == "shifts[*].heel_deg"


def test_refuses_unphysical_shift_values():
    cases = [
        ({"weight_t": 0.0}, "shifts[0].weight_t"),
        ({"distance_m": 0.0}, "shifts[0].distance_m"),
        ({"heel_deg": 89.0}, "shifts[0].heel_deg"),
    ]
    for over, field in cases:
        raw = {"weight_t": 100.0, "distance_m": 10.0, "heel_deg": _HEEL}
        raw.update(over)
        with pytest.raises(SpecValidationError) as exc:
            inclining_experiment(displacement_t=_DELTA, km_m=8.0,
                                 shifts=[raw])
        assert exc.value.field == field


def test_refuses_non_positive_displacement():
    with pytest.raises(SpecValidationError) as exc:
        inclining_experiment(displacement_t=0.0, km_m=8.0,
                             shifts=[_shift(100.0, 10.0, _HEEL)])
    assert exc.value.field == "displacement_t"


def test_inclining_cli_round_trip(capsys):
    import json

    from openhull.cli import main as cli_main

    heel = f"{_HEEL:.9f}"
    assert cli_main([
        "inclining", "--displacement", "10000", "--km", "8",
        "--shift", f"100,10,{heel}",
        "--shift", f"100,-10,-{heel}",
    ]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["gm_m"] == pytest.approx(_GM, abs=1e-6)
    assert doc["zg_m"] == pytest.approx(7.0, abs=1e-6)


def test_inclining_cli_refuses_a_malformed_shift(capsys):
    from openhull.cli import main as cli_main

    assert cli_main(["inclining", "--displacement", "10000", "--km", "8",
                     "--shift", "100,10"]) == 2
    err = capsys.readouterr().err
    assert "P,L,HEEL" in err
