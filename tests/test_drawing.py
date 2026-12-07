"""Tests for lines-plan drawing and offsets export (plan task 2.4)."""

import csv
from pathlib import Path

import numpy as np

from openhull.drawing import (_buttock_height, _dense_section,
                              draw_lines_plan, pchip, pchip_curve,
                              save_offsets_csv)
from openhull.geometry import load_offsets_csv, load_raw_offsets

CSV = Path(__file__).resolve().parents[1] / "examples" / "data" / \
    "parent_hull_offsets.csv"


def series60():
    return load_offsets_csv(str(CSV), lpp=280.0, beam=45.0, draft=16.5)


def raw60():
    return load_raw_offsets(str(CSV), lpp=280.0, beam=45.0, draft=16.5)


def test_buttock_height_bulb_section_takes_topmost_crossing():
    # a bulbous section is wider low than at the neck above it: two
    # crossings for the same target; the visible sheer-view buttock is
    # the upper one (regression: np.interp silently misanswers on the
    # non-monotone column)
    heights = np.array([0.0, 1.0, 2.0, 3.0])
    y = np.array([3.0, 2.0, 3.0, 1.0])       # in -> out -> in: two crossings
    z = _buttock_height(y, heights, 2.5)
    assert 2.0 < z <= 3.0          # the upper crossing, not the low bulb
    assert _buttock_height(np.array([4.0, 3.5, 3.2, 3.0]), heights,
                           3.0) == 0.0      # whole section wider: bottom
    assert np.isnan(_buttock_height(y, heights, 99.0))
    # sparse column: two finite entries bracketing the target are usable
    assert _buttock_height(np.array([np.nan, 1.0, np.nan, 2.0]),
                           heights, 1.5) == 2.0
    assert np.isnan(_buttock_height(np.array([np.nan] * 4), heights, 1.0))


def test_dense_section_keeps_parallel_midbody_to_the_top():
    """The parallel midbody used to be truncated where the half-breadth
    first stopped increasing (the single-valued z(y) fairing dropped
    every repeated abscissa): the section must reach the top tabulated
    level at exactly the moulded half-breadth, with a straight vertical
    run in between."""
    raw = raw60()
    x = np.asarray(raw["stations"], dtype=float)
    heights = np.asarray(raw["heights"], dtype=float)
    yw = np.asarray(raw["half_breadths"], dtype=float)
    i = int(np.argmin(np.abs(x - 140.0)))
    y_sec, z_sec = _dense_section(heights, yw[i])
    assert abs(z_sec.max() - heights[-1]) < 1e-9
    assert abs(y_sec.max() - 22.5) < 1e-9          # no overshoot
    vertical = np.abs(y_sec - y_sec.max()) < 1e-9
    assert vertical.sum() >= 8                      # a real vertical run
    assert z_sec[vertical].max() > 20.0             # reaches the top


def test_dense_section_passes_through_every_offset():
    raw = raw60()
    heights = np.asarray(raw["heights"], dtype=float)
    yw = np.asarray(raw["half_breadths"], dtype=float)
    for i in range(1, yw.shape[0] - 1):
        y_sec, z_sec = _dense_section(heights, yw[i])
        for yy, zz in zip(yw[i], heights):
            if yy <= 1e-12:
                continue
            d = np.hypot(y_sec - yy, z_sec - zz).min()
            assert d < 1e-9, (i, yy, zz, d)


def test_pchip_curve_handles_a_multivalued_section():
    """A bulb/overhang visits one half-breadth twice; both branches must
    survive (the old single-valued fairing kept only the first)."""
    z = np.array([0.0, 1.0, 2.0, 3.0, 4.0, 5.0])
    y = np.array([8.0, 4.0, 2.0, 4.0, 6.0, 7.0])
    y_sec, z_sec = _dense_section(z, y)
    assert y_sec.min() >= 2.0 - 1e-12 and y_sec.max() <= 8.0 + 1e-12
    assert z_sec.min() >= 0.0 - 1e-12 and z_sec.max() <= 5.0 + 1e-12
    # points exist on both sides of the narrowest half-breadth
    assert (np.abs(y_sec - 3.0) < 0.5).sum() >= 2
    narrow = z_sec[y_sec < 3.0]
    assert narrow.min() < 2.0 and narrow.max() > 2.0   # both branches kept


def test_pchip_curve_is_sampling_density_independent():
    """The same offsets give the same geometry at factor 4 and 16."""
    pts = np.array([[0.0, 0.0], [1.0, 0.6], [3.0, 1.0], [6.0, 4.0],
                    [7.0, 8.0]])
    coarse = pchip_curve(pts, factor=4)
    fine = pchip_curve(pts, factor=16)
    for p in pts:                       # exact at the offsets
        assert np.hypot(coarse[:, 0] - p[0], coarse[:, 1] - p[1]).min() < 1e-12
        assert np.hypot(fine[:, 0] - p[0], fine[:, 1] - p[1]).min() < 1e-12
    # maximum departure between the two samplings is a chord error
    d = np.hypot(coarse[:, None, 0] - fine[None, :, 0],
                 coarse[:, None, 1] - fine[None, :, 1]).min(axis=1).max()
    assert d < 5e-3


def test_draw_lines_plan_writes_png(tmp_path):
    out = tmp_path / "lines.png"
    written = draw_lines_plan(raw60(), str(out), title="test sheet")
    assert Path(written) == out
    assert out.stat().st_size > 50_000   # a real sheet, not a blank canvas
    with open(out, "rb") as fh:
        assert fh.read(8) == b"\x89PNG\r\n\x1a\n"


def test_raw_loader_keeps_half_stations_and_upper_layers():
    raw = raw60()
    assert raw["stations"].size == 25            # half stations retained
    assert raw["heights"].size == 8              # baseline + 7 WLs
    assert raw["heights"][-1] > raw["heights"][5]  # flare layers above DWL


def test_save_offsets_csv_layout(tmp_path):
    table = series60()
    out = tmp_path / "offsets.csv"
    save_offsets_csv(table, str(out))
    rows = list(csv.reader(out.read_text(encoding="utf-8").splitlines()))
    assert len(rows) == table.stations.size + 1          # header + stations
    assert len(rows[0]) == table.waterlines.size + 1     # station + WLs
    assert rows[0][0] == "station_m"
    body = np.array([[float(v) for v in r] for r in rows[1:]])
    assert np.allclose(body[:, 0], table.stations, atol=1e-3)
    assert np.allclose(body[:, 1:], table.half_breadths, atol=5e-5)


def test_transformed_table_round_trips_through_export(tmp_path):
    from openhull.linesplan import lackenby_transform
    table = series60()
    transformed, _report = lackenby_transform(table, delta_cb=0.02)
    out = tmp_path / "offsets_transformed.csv"
    save_offsets_csv(transformed, str(out))
    rows = list(csv.reader(out.read_text(encoding="utf-8").splitlines()))
    body = np.array([[float(v) for v in r] for r in rows[1:]])
    assert body.shape == (table.stations.size, table.waterlines.size + 1)
    # sections stay inside the moulded beam after the transform
    assert body[:, 1:].max() <= table.beam / 2 + 1e-9


def test_pchip_passes_through_knots_without_overshoot():
    """The faired curve is exact at the offsets and stays in range."""
    u = np.linspace(0.0, 1.0, 21)
    y = 1.0 - u**2
    xq, yq = pchip(u, y, factor=10)
    assert np.all(np.diff(xq) > 0)
    for ui, yi in zip(u, y):
        assert abs(np.interp(ui, xq, yq) - yi) < 1e-12
    assert yq.min() > -1e-12 and yq.max() < 1.0 + 1e-12
    # monotone data stay monotone (no false wiggles between offsets)
    assert np.all(np.diff(yq) <= 1e-12)


def test_buttock_rides_the_baseline_where_the_hull_is_wider():
    """Sections already wider than the target at the base put the
    buttock on the baseline (z = 0), not NaN."""
    raw = raw60()
    half = raw["half_breadths"][:, 5].max() / 2.0
    target = 0.25 * 2.0 * half
    z_at = np.full(raw["stations"].size, np.nan)
    for i in range(raw["stations"].size):
        y_sec = raw["half_breadths"][i]
        if target <= y_sec[0] + 1e-12:
            z_at[i] = 0.0
        elif target <= y_sec[-1]:
            z_at[i] = float(np.interp(target, y_sec, raw["heights"]))
    mid = raw["stations"].size // 2
    assert z_at[mid] == 0.0                       # parallel body: baseline
    # transom AP: the 25 % target breadth is only reached high on the
    # flaring stern section (above the DWL) - a valid height, not NaN
    assert z_at[0] >= raw["heights"][5]
    assert not np.isnan(z_at[-2])                 # fore body: exists
