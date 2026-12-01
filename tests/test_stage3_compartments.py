"""Stage 3.3 - true 3D compartments and sounding tables.

A task-book compartment (name / kind / box) intersects the hull's
tabulated geometry; the report is the NET capacity a loading computer
reads: volume, centroid, sounding table.  Anchors:

* c1  closed-form volumes - flat-plate barge: full-beam box, wing
  slice (P&S mirroring) and the whole-hull box are EXACT, the
  whole-hull box equal to the even-keel hydrostatic volume;
* c2  centroid identity - every closed-form centroid lands exactly,
  and the wing slice reports its starboard y;
* c3  sounding - floor row 0, per-level closed form, strictly
  monotone, top row == the compartment volume EXACTLY (same
  integrator, identity by construction);
* c4  task-book extension + refusals - optional y0/y1 fields ride the
  SAME entry schema (2D names untouched), and out-of-envelope bounds,
  empty spans, a depth that shears a compartment, degenerate levels,
  and a box that misses the hull each refuse with the four elements;
* c5  real ship - the default bulk-carrier scheme on the Series 60
  parent: every two-path cross-check inside the declared gate, sane
  fill ratios (midbody holds ~1.0, peak tanks slivers);
* c6  CLI hull-compartments subprocess contract (JSON + CSV artifact;
  a bad depth refuses with exit 2).

Constitution: geometry on the whitelisted section machinery - no
section 5 entry.
"""

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from openhull import (
    OffsetsTable,
    SpecValidationError,
    hydrostatics_at,
    load_parent_offsets,
)
from openhull.arrangement import (
    Arrangement,
    Compartment,
    arrangement_from_compartments_block,
    arrangement_from_taskbook,
    default_bulk_carrier_arrangement,
)
from openhull.compartments import compartment_volumes

HERE = Path(__file__).resolve().parent.parent
CLI = [sys.executable, "-X", "utf8", "-m", "openhull.cli"]

GATE = 5e-3


@pytest.fixture(scope="module")
def barge() -> OffsetsTable:
    """Flat-plate barge 100 x 8 x 10 (breadth 4 at EVERY row)."""
    stations = np.linspace(0.0, 100.0, 21)
    waterlines = np.linspace(0.0, 10.0, 11)
    y = np.full((21, 11), 4.0)
    return OffsetsTable(lpp=100.0, beam=8.0, stations=stations,
                        waterlines=waterlines, half_breadths=y)


@pytest.fixture(scope="module")
def s60() -> OffsetsTable:
    return load_parent_offsets()


def _arr(comps, lpp=100.0, depth=10.0, beam=8.0) -> Arrangement:
    return Arrangement(compartments=tuple(comps), lpp_m=lpp,
                       depth_m=depth, beam_m=beam,
                       double_bottom_top_m=1.0, source="test scheme")


def test_c1_closed_form_volumes(barge):
    """Full-beam box, wing slice and whole-hull box are exact; the
    whole-hull box equals the even-keel hydrostatic volume."""
    arr = _arr([
        Compartment("Box", "hold", 20.0, 80.0, 2.0, 6.0),
        Compartment("Wing", "tank", 20.0, 80.0, 2.0, 6.0, 1.0, 3.0),
        Compartment("All", "hold", 0.0, 100.0, 0.0, 10.0),
    ])
    rep = compartment_volumes(barge, arr, sounding_levels=5,
                              crosscheck_columns=8)
    box, wing, whole = rep.compartments
    assert box.volume_m3 == pytest.approx(2 * 60 * 4 * 4, abs=1e-9)
    assert wing.volume_m3 == pytest.approx(2 * 60 * 2 * 4, abs=1e-9)
    assert whole.volume_m3 == pytest.approx(
        hydrostatics_at(barge, 10.0).displacement_volume, rel=1e-9)
    # every path-B cross-check lands at machine level on the barge
    for comp in rep.compartments:
        assert comp.cross_check_rel_diff < 1e-9
        assert comp.fill_ratio == pytest.approx(1.0, abs=1e-9)


def test_c2_centroid_identity(barge):
    """Closed-form centroids: the full slice centres on (50, 2, 4),
    the wing slice reports its starboard y = 2."""
    arr = _arr([
        Compartment("Box", "hold", 20.0, 80.0, 2.0, 6.0),
        Compartment("Wing", "tank", 20.0, 80.0, 2.0, 6.0, 1.0, 3.0),
    ])
    rep = compartment_volumes(barge, arr, sounding_levels=5,
                              crosscheck_columns=8)
    box, wing = rep.compartments
    assert box.centroid_m == {"x": pytest.approx(50.0, abs=1e-9),
                              "y_slice": pytest.approx(2.0, abs=1e-9),
                              "z": pytest.approx(4.0, abs=1e-9)}
    assert wing.centroid_m["y_slice"] == pytest.approx(2.0, abs=1e-9)
    assert wing.centroid_m["x"] == pytest.approx(50.0, abs=1e-9)
    assert wing.centroid_m["z"] == pytest.approx(4.0, abs=1e-9)


def test_c3_sounding_rows_closed_form_monotone_identity(barge):
    """Per-level closed form, strict monotonicity, floor row zero and
    the top row EXACTLY the compartment volume."""
    arr = _arr([Compartment("Box", "hold", 20.0, 80.0, 2.0, 6.0)])
    rep = compartment_volumes(barge, arr, sounding_levels=9,
                              crosscheck_columns=8)
    comp = rep.compartments[0]
    levels = np.linspace(2.0, 6.0, 9)
    for row, level in zip(comp.sounding, levels):
        assert row.level_m == pytest.approx(level)
        assert row.volume_m3 == pytest.approx(
            2 * 60 * 4 * (level - 2.0), abs=1e-9)
    series = [r.volume_m3 for r in comp.sounding]
    assert series[0] == 0.0                     # the floor row
    assert all(later > earlier for earlier, later
               in zip(series, series[1:]))      # strict monotonicity
    assert series[-1] == pytest.approx(comp.volume_m3, abs=1e-9)


def test_c4_extension_and_refusals(barge):
    """Optional y fields ride the SAME entry schema; every refusal
    carries its four elements."""
    # task-book entries read optional y0/y1 (fields untouched)
    arr = arrangement_from_taskbook(
        {"arrangement": {"compartments": [
            {"name": "W", "kind": "tank", "x0_m": 20.0, "x1_m": 80.0,
             "z0_m": 2.0, "z1_m": 6.0, "y0_m": 1.0, "y1_m": 3.0},
            {"name": "F", "kind": "hold", "x0_m": 20.0, "x1_m": 80.0,
             "z0_m": 2.0, "z1_m": 6.0}]}},
        lpp_m=100.0, depth_m=10.0, beam_m=8.0)
    assert (arr.compartments[0].y0_m, arr.compartments[0].y1_m) == (1.0, 3.0)
    assert (arr.compartments[1].y0_m, arr.compartments[1].y1_m) \
        == (None, None)
    # the light compartment file reads the same fields
    light = arrangement_from_compartments_block(
        {"compartments": [dict(arr.compartments[0].to_dict())]},
        lpp_m=100.0, depth_m=10.0, beam_m=8.0)
    assert light.compartments[0].y1_m == 3.0
    # 2D alignment: same names, y defaults None (schematic unchanged)
    names = tuple(c.name for c in
                  default_bulk_carrier_arrangement(100.0, 10.0, 8.0)
                  .compartments)
    assert names == ("Aft Peak Tank", "Engine Room", "Cargo Hold 1",
                     "Cargo Hold 2", "Cargo Hold 3", "Cargo Hold 4",
                     "Cargo Hold 5", "Fore Peak Tank")
    assert Compartment("x", "hold", 0.0, 1.0, 0.0, 1.0).y0_m is None
    # an arrangement with no compartments refuses
    with pytest.raises(SpecValidationError) as excinfo:
        compartment_volumes(barge, _arr([]))
    assert "at least one declared compartment" in str(excinfo.value)
    # bounds outside the moulded envelope refuse
    with pytest.raises(SpecValidationError) as excinfo:
        compartment_volumes(barge, _arr(
            [Compartment("Big", "hold", 20.0, 120.0, 2.0, 6.0)]))
    assert "moulded envelope" in str(excinfo.value)
    with pytest.raises(SpecValidationError) as excinfo:
        compartment_volumes(barge, _arr(
            [Compartment("Wing", "tank", 20.0, 80.0, 2.0, 6.0, 3.0, 1.0)]))
    assert "empty transverse span" in str(excinfo.value)
    # a depth that shears a compartment top refuses (above the top
    # tabulated waterline, below the box top - the box reaches for the
    # deck side wall the declared closure height does not cover)
    with pytest.raises(SpecValidationError) as excinfo:
        compartment_volumes(barge, _arr(
            [Compartment("Box", "hold", 20.0, 80.0, 2.0, 12.0)]),
            depth_m=11.0)
    assert "highest compartment top" in str(excinfo.value)
    # depth below the top tabulated waterline refuses
    with pytest.raises(SpecValidationError) as excinfo:
        compartment_volumes(barge, _arr(
            [Compartment("Box", "hold", 20.0, 80.0, 2.0, 4.0)]),
            depth_m=0.5)
    assert "deepest tabulated waterline" in str(excinfo.value)
    # degenerate sounding grid refuses
    with pytest.raises(SpecValidationError) as excinfo:
        compartment_volumes(barge, _arr(
            [Compartment("Box", "hold", 20.0, 80.0, 2.0, 6.0)]),
            sounding_levels=1)
    assert "integer >= 2" in str(excinfo.value)
    # a box that misses the hull entirely refuses
    taper = np.full((21, 11), 4.0)
    taper[18:, :] = 0.8                       # stern tip narrows away
    hull = OffsetsTable(lpp=100.0, beam=8.0,
                        stations=np.linspace(0.0, 100.0, 21),
                        waterlines=np.linspace(0.0, 10.0, 11),
                        half_breadths=taper)
    with pytest.raises(SpecValidationError) as excinfo:
        compartment_volumes(hull, _arr(
            [Compartment("Ghost", "void", 90.0, 100.0, 2.0, 6.0,
                         1.5, 2.5)]),
            crosscheck_columns=6)
    assert "misses the hull entirely" in str(excinfo.value)


def test_c5_real_ship_default_scheme(s60):
    """The default bulk-carrier scheme on the Series 60 parent: every
    cross-check inside the declared gate, fills sane (midbody holds
    near 1.0, peak tanks slivers), sounding tables sane."""
    top = float(np.max(s60.waterlines))
    arr = default_bulk_carrier_arrangement(
        float(s60.lpp), top, float(s60.beam))
    rep = compartment_volumes(s60, arr, depth_m=top,
                              sounding_levels=7, crosscheck_columns=16)
    by_name = {c.name: c for c in rep.compartments}
    for comp in rep.compartments:
        assert comp.cross_check_rel_diff <= GATE
        assert 0.0 < comp.fill_ratio <= 1.0
    # midbody holds sit in the full section; peak tanks are slivers
    assert by_name["Cargo Hold 3"].fill_ratio > 0.95
    assert by_name["Cargo Hold 2"].fill_ratio > 0.95
    assert by_name["Aft Peak Tank"].fill_ratio < 0.2
    # hold 3's centroid sits inside its own box
    hold = by_name["Cargo Hold 3"]
    b = hold.bounds_m
    assert b["x0_m"] < hold.centroid_m["x"] < b["x1_m"]
    assert 0.0 < hold.centroid_m["y_slice"] < b["y1_m"]
    assert b["z0_m"] < hold.centroid_m["z"] < b["z1_m"]
    # hold 3's sounding: monotone, top row = full volume
    series = [r.volume_m3 for r in hold.sounding]
    assert all(later > earlier for earlier, later
               in zip(series, series[1:]))
    assert series[-1] == pytest.approx(hold.volume_m3, abs=1e-9)
    # the arithmetic total is a fraction of the moulded block
    block = float(s60.lpp) * float(s60.beam) * top
    assert 0.3 * block < rep.total_volume_m3 < 0.9 * block


def test_c6_cli_hull_compartments_contract(tmp_path):
    """Subprocess contract (the CLI stdout lesson): hull-register then
    hull-compartments with a light compartment file; JSON parses, the
    CSV lands, and a bad depth refuses with exit 2."""
    from openhull import Workspace

    ws = tmp_path / "ws.json"
    ws0 = Workspace()
    ws0.register_hull(load_parent_offsets(), "s60")
    ws0.save(ws)
    comps = tmp_path / "comps.yaml"
    comps.write_text(
        "compartments:\n"
        "  - name: Midship Box\n"
        "    kind: hold\n"
        "    x0_m: 120.0\n"
        "    x1_m: 160.0\n"
        "    z0_m: 4.0\n"
        "    z1_m: 18.0\n"
        "  - name: Wing Pair\n"
        "    kind: tank\n"
        "    x0_m: 120.0\n"
        "    x1_m: 160.0\n"
        "    y0_m: 12.0\n"
        "    y1_m: 20.0\n"
        "    z0_m: 4.0\n"
        "    z1_m: 18.0\n",
        encoding="utf-8")
    out = tmp_path / "sounding.csv"
    proc = subprocess.run(
        CLI + ["hull-compartments", "s60", "--compartments", str(comps),
               "--columns", "8", "--csv", str(out),
               "--workspace", str(ws)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        cwd=str(HERE), timeout=600)
    assert proc.returncode == 0, proc.stderr
    doc = json.loads(proc.stdout)
    assert doc["ok"]
    assert doc["arrangement_source"] == "task-book arrangement block"
    assert [c["name"] for c in doc["compartments"]] \
        == ["Midship Box", "Wing Pair"]
    wing = doc["compartments"][1]
    assert wing["bounds_m"]["y0_m"] == 12.0
    assert wing["centroid_m"]["y_slice"] > 12.0
    assert Path(doc["csv"]) == out and out.is_file()
    header = out.read_text(encoding="utf-8-sig").splitlines()[0]
    assert header == ("compartment,level_m,volume_m3,cx_m,"
                      "cy_slice_m,cz_m")
    # a depth that shears the boxes refuses with the four elements
    # (above the 16.5 m top tabulated waterline, below the 18 m tops)
    bad = subprocess.run(
        CLI + ["hull-compartments", "s60", "--compartments", str(comps),
               "--depth", "17", "--workspace", str(ws)],
        capture_output=True, text=True, encoding="utf-8",
        errors="replace", cwd=str(HERE), timeout=600)
    assert bad.returncode == 2
    assert "highest compartment top" in bad.stderr
