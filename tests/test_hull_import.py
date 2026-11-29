"""C1 importers + C2 least-squares fitting (Stage 2 increment 2.2).

Anchors of the Stage 2 plan (owner-approved 2026-11-28; contracts in
ARCHITECTURE.md section 3.1): external hull data reaches the data
model — generic NON-uniform offsets grid CSV, feature-curve polylines,
multi-patch IGES — and the reduced-control least-squares skin carries a
DECLARED deviation report.  The C2 fitter is in-package (Piegl & Tiller
A9.7 + Eqs. 9.63-9.69): geomdl 5.4's approximate_surface was probed and
found defective on exactly-representable linear data (see the module
docstring), so nothing here rides on it.  Geometry only — no §5 entry.
"""

import json
import os
from pathlib import Path

import numpy as np
import pytest

from openhull import (
    HullModel,
    OffsetsTable,
    SpecValidationError,
    fit_surface_least_squares,
    load_feature_curve_csv,
    load_offsets_grid_csv,
    load_parent_offsets,
)
from openhull.hydrostatics import hydrostatics_at
from openhull.surface import dense_offsets_table


def _write(tmp_path: Path, text: str, name: str = "grid.csv") -> str:
    target = tmp_path / name
    target.write_text(text, encoding="utf-8")
    return str(target)


# a NON-uniform grid of a rectangular barge: irregular station spacing,
# uneven waterline heights - the resampling must preserve the box exactly
BOX_GRID = (
    "# station_m + waterline half-breadths, all metres\n"
    "station_m,wl_0.0,wl_3.7,wl_8.0,wl_12.5\n"
    "0.0,10.0,10.0,10.0,10.0\n"
    "1.3,10.0,10.0,10.0,10.0\n"
    "17.0,10.0,10.0,10.0,10.0\n"
    "44.5,10.0,10.0,10.0,10.0\n"
    "100.0,10.0,10.0,10.0,10.0\n"
)


# ------------------------------------------------------------- C1: grid

def test_c1_nonuniform_box_imports_exact(tmp_path):
    path = _write(tmp_path, BOX_GRID)
    table = load_offsets_grid_csv(path)
    assert isinstance(table, OffsetsTable)
    assert (table.lpp, table.beam) == (100.0, 20.0)
    assert table.stations.size % 2 == 1      # Simpson parity preserved
    assert table.waterlines.size % 2 == 1
    hs = hydrostatics_at(table, 12.5)
    assert hs.displacement_volume == pytest.approx(100.0 * 20.0 * 12.5,
                                                   rel=1e-9)
    assert hs.cb == pytest.approx(1.0, rel=1e-9)


def test_c1_declared_scales_are_validated(tmp_path):
    path = _write(tmp_path, BOX_GRID)
    with pytest.raises(SpecValidationError) as ei:
        load_offsets_grid_csv(path, lpp=120.0)
    assert ei.value.field == "lpp"
    with pytest.raises(SpecValidationError) as ei:
        load_offsets_grid_csv(path, beam=30.0)
    assert ei.value.field == "beam"


def test_c1_refuses_bad_grids(tmp_path):
    bad_header = _write(tmp_path, "x_m,wl_0.0\n0.0,1.0\n", "a.csv")
    with pytest.raises(SpecValidationError) as ei:
        load_offsets_grid_csv(bad_header)
    assert ei.value.field == "offsets CSV header"

    duplicate_heights = _write(
        tmp_path,
        "station_m,wl_2.5,wl_5.0,wl_2.5,wl_7.5\n"
        "0.0,1.0,1.0,1.0,1.0\n100.0,1.0,1.0,1.0,1.0\n", "b.csv")
    with pytest.raises(SpecValidationError) as ei:
        load_offsets_grid_csv(duplicate_heights)
    assert ei.value.field == "waterline heights"

    no_keel = _write(
        tmp_path,
        "station_m,wl_1.0,wl_2.0,wl_3.0,wl_4.0\n"
        "0.0,1.0,1.0,1.0,1.0\n100.0,1.0,1.0,1.0,1.0\n", "c.csv")
    with pytest.raises(SpecValidationError) as ei:
        load_offsets_grid_csv(no_keel)
    assert ei.value.field == "first waterline height"

    negative = _write(
        tmp_path,
        "station_m,wl_0.0,wl_2.5,wl_5.0,wl_7.5\n"
        "0.0,-1.0,1.0,1.0,1.0\n"
        "17.0,1.0,1.0,1.0,1.0\n"
        "44.5,1.0,1.0,1.0,1.0\n"
        "100.0,1.0,1.0,1.0,1.0\n", "d.csv")
    with pytest.raises(SpecValidationError) as ei:
        load_offsets_grid_csv(negative)
    assert ei.value.field == "half-breadths"

    non_numeric = _write(
        tmp_path,
        "station_m,wl_0.0,wl_2.5,wl_5.0,wl_7.5\n"
        "0.0,abc,1.0,1.0,1.0\n100.0,1.0,1.0,1.0,1.0\n", "e.csv")
    with pytest.raises(SpecValidationError) as ei:
        load_offsets_grid_csv(non_numeric)
    assert "offsets CSV line" in ei.value.field


def test_c1_peak_station_survives_resampling(tmp_path):
    """The review round's P1-2a: when the linear resample skips the
    widest tabulated station, the loader refuses (the returned beam
    used to silently shrink to the resampled peak - measured 20.0 m
    declared -> 18.4 m returned).  A dense grid that lands on the
    peak keeps the declared beam."""
    peaked = _write(
        tmp_path,
        "station_m,wl_0.0,wl_2.5,wl_5.0,wl_7.5\n"
        "0.0,2.0,2.0,2.0,2.0\n"
        "10.0,2.0,2.0,2.0,2.0\n"
        "20.0,10.0,10.0,10.0,10.0\n"
        "30.0,2.0,2.0,2.0,2.0\n",
        "peaked.csv")
    with pytest.raises(SpecValidationError) as ei:
        load_offsets_grid_csv(peaked, lpp=30.0, beam=20.0, n_stations=11)
    assert ei.value.field == "resampled peak half-breadth"
    dense = load_offsets_grid_csv(peaked, lpp=30.0, beam=20.0,
                                  n_stations=31)
    assert dense.beam == pytest.approx(20.0)
    assert float(dense.half_breadths.max()) == pytest.approx(10.0)


# --------------------------------------------------- C1: feature curves

def test_c1_feature_curve_csv(tmp_path):
    path = _write(
        tmp_path,
        "x_m,y_m,z_m\n0.0,0.05,0.0\n40.0,0.12,1.1\n100.0,0.0,2.4\n",
        "chine.csv")
    curve = load_feature_curve_csv(path, role="chine", name="deck_chine")
    assert curve.role == "chine"
    assert curve.continuity == "C0"
    assert curve.name == "deck_chine"
    assert len(curve.points) == 3
    assert curve.points[1] == (40.0, 0.12, 1.1)


def test_c1_feature_curve_refuses_bad_files(tmp_path):
    bad_header = _write(tmp_path, "a,b,c\n0.0,0.0,0.0\n", "f.csv")
    with pytest.raises(SpecValidationError) as ei:
        load_feature_curve_csv(bad_header, role="chine")
    assert ei.value.field == "feature CSV header"
    one_point = _write(tmp_path, "x_m,y_m,z_m\n0.0,0.0,0.0\n", "g.csv")
    with pytest.raises(SpecValidationError) as ei:
        load_feature_curve_csv(one_point, role="chine")
    assert ei.value.field == "feature points"


# ------------------------------------------------------------- C2: fit

@pytest.fixture(scope="module")
def s60_table():
    return load_parent_offsets()


def test_f1_lsq_fit_declares_deviation(s60_table):
    """The 10x13 probe measured on the Series 60 grid: knot deviation
    0.3095 m (DECLARED, not refused) and the hydrostatics of the dense
    re-cut agree with the original chain to 0.002 % - the reduced
    model is the same ship within the declared tolerance."""
    skin = fit_surface_least_squares(s60_table, n_ctrl_u=10, n_ctrl_v=13)
    assert skin.knot_max_abs_err == pytest.approx(0.3095, abs=5e-3)
    dense = dense_offsets_table(skin)
    hs0 = hydrostatics_at(s60_table, 10.86)
    hs1 = hydrostatics_at(dense, 10.86)
    deviation = abs(hs1.displacement_volume
                    - hs0.displacement_volume) / hs0.displacement_volume
    assert deviation <= 1e-4          # 0.002 % measured


def test_f1_lsq_more_controls_fit_better(s60_table):
    """Monotonicity inside the healthy regime: 10x13 fits better than
    9x13 (the near-interpolating regime outside this guard is the
    1064 m overshoot documented in the review round)."""
    err_best = fit_surface_least_squares(s60_table, n_ctrl_u=10,
                                         n_ctrl_v=13).knot_max_abs_err
    err_fewer = fit_surface_least_squares(s60_table, n_ctrl_u=9,
                                          n_ctrl_v=13).knot_max_abs_err
    assert err_best < err_fewer


def test_f1_lsq_linear_data_is_exact(tmp_path):
    """Decisiveness probe made permanent: a bilinear table MUST be
    reproduced exactly at any control count (geomdl 5.4's
    approximate_surface fails this probe - ours does not)."""
    stations = np.linspace(0.0, 100.0, 21)
    waterlines = np.linspace(0.0, 12.0, 15)
    y = 0.3 * stations[:, None] + 0.05 * waterlines[None, :]
    table = OffsetsTable(lpp=100.0, beam=2.0 * float(y.max()),
                         stations=stations, waterlines=waterlines,
                         half_breadths=y)
    for n_ctrl_u, n_ctrl_v in ((10, 7), (8, 6)):
        skin = fit_surface_least_squares(table, n_ctrl_u=n_ctrl_u,
                                         n_ctrl_v=n_ctrl_v)
        assert skin.knot_max_abs_err <= 1e-10


def test_f1_lsq_guard_refuses_near_interpolating_regime(s60_table):
    """19x25 (fewer than 2 data points per control point) measured
    1064 m overshoot - the guard refuses with the four elements (the
    u-direction check fires first at 19 > 21 // 2)."""
    with pytest.raises(SpecValidationError) as ei:
        fit_surface_least_squares(s60_table, n_ctrl_u=19, n_ctrl_v=25)
    assert ei.value.field == "control points u (stations)"
    assert "2 data points" in str(ei.value)
    with pytest.raises(SpecValidationError) as ei:
        fit_surface_least_squares(s60_table, n_ctrl_u=10, n_ctrl_v=25)
    assert ei.value.field == "control points v (waterlines)"
    # the boundary: 13 = 27 // 2 is the last legal v count
    skin = fit_surface_least_squares(s60_table, n_ctrl_u=10, n_ctrl_v=13)
    assert skin.knot_max_abs_err > 0.0


# ----------------------------------------------------- IGES multi-patch

@pytest.mark.skipif(
    not os.environ.get("OPENHULL_JBC_IGES_ARCHIVE"),
    reason="OPENHULL_JBC_IGES_ARCHIVE not set (or file missing) - "
           "the archived JBC IGES lives outside the repo")
def test_f3_iges_multi_patch_loads_into_the_model():
    archive = Path(os.environ["OPENHULL_JBC_IGES_ARCHIVE"])
    model = HullModel.from_iges(str(archive), name="jbc_iges")
    patches = model.patches()
    assert len(patches) >= 40               # the Rhino file carries 45
    assert all(p.kind == "iges" for p in patches)
    assert model.symmetry.mode == "none"  # taken as modelled
    doc = json.loads(model.to_json())
    assert len(doc["patches"]) == len(patches)
    # a TRUE multi-patch model refuses meshing until 2.3 generalises it
    with pytest.raises(SpecValidationError) as ei:
        model.to_skin_mesh()
    assert ei.value.field == "hull model"


def test_f3_iges_missing_file_refuses(tmp_path):
    with pytest.raises(SpecValidationError) as ei:
        HullModel.from_iges(str(tmp_path / "absent.igs"))
    assert ei.value.field == "iges file"
