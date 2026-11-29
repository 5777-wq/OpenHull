"""Tests for the IGES skin export (lines-plan quick win, increment 2).

Anchors: (a) round-trip — the reader parses the writer's file and the
rebuilt surface reproduces the offsets table exactly; (b) structure —
fixed-column IGES discipline (80-column lines, S/G/D/P/T order,
terminate counts); (c) the official NMRI JBC IGES file parses with
every entity 128 rebuildable (skip when the archived file is absent,
e.g. on CI) — the same reader must handle Rhino's short header (the
JBC file omits the last flag) and non-unit weights.
"""

import os
from pathlib import Path

import numpy as np
import pytest

from openhull.geometry import load_offsets_csv
from openhull.iges import (
    iges_float,
    read_bspline_surfaces,
    save_skin_iges,
)
from openhull.surface import fit_offsets_surface

CSV = Path(__file__).resolve().parents[1] / "examples" / "data" / \
    "parent_hull_offsets.csv"
#: the archived official NMRI JBC IGES file lives OUTSIDE this repo
#: (private library); point OPENHULL_JBC_IGES_ARCHIVE at it to enable
#: the anchor-(c) tests - unset, they skip (repo discipline: no
#: private paths in the public tree)
JBC = Path(os.environ.get("OPENHULL_JBC_IGES_ARCHIVE",
                          "_jbc_archive_not_set.igs"))
LPP, BEAM, DRAFT = 280.0, 45.0, 16.5


@pytest.fixture(scope="module")
def table():
    return load_offsets_csv(str(CSV), lpp=LPP, beam=BEAM, draft=DRAFT)


@pytest.fixture(scope="module")
def skin(table):
    return fit_offsets_surface(table)


@pytest.fixture(scope="module")
def iges_path(skin, tmp_path_factory):
    out = tmp_path_factory.mktemp("iges") / "skin.igs"
    save_skin_iges(skin, str(out))
    return out


# ------------------------------------------------------------ unit bits


def test_iges_float_uses_d_exponents():
    assert iges_float(0.5) == "0.5"
    assert iges_float(1e-13).startswith("1.0D-13") or \
        iges_float(1e-13).startswith("1D-13")
    assert "E" not in iges_float(-5.906386491005833e-13)


# -------------------------------------------------- anchor (a): round-trip


def test_round_trip_reproduces_the_offsets_table(skin, table, iges_path):
    entity = read_bspline_surfaces(str(iges_path))[0]
    assert entity.degrees == (3, 3)
    rebuilt = entity.to_geomdl()
    worst = 0.0
    for i, station in enumerate(table.stations):
        for j, waterline in enumerate(table.waterlines):
            point = rebuilt.evaluate_list(
                [(float(skin.u_nodes[i]), float(skin.v_nodes[j]))])[0]
            worst = max(
                worst,
                abs(point[0] - station),                    # X
                abs(point[1] - table.half_breadths[i, j]),  # Y
                abs(point[2] - waterline))                  # Z
    # the file must hand over the SAME skin: metre-scale geometry to
    # 1e-9 m is float-text round-trip, not interpolation error
    assert worst <= 1e-9


def test_round_trip_weights_are_unit_and_ctrl_in_ship_axes(
        iges_path, table):
    entity = read_bspline_surfaces(str(iges_path))[0]
    assert np.allclose(entity.weights, 1.0)
    x, y, z = entity.ctrlpts[..., 0], entity.ctrlpts[..., 1], \
        entity.ctrlpts[..., 2]
    # control NETS may legitimately overshoot the data hull slightly;
    # what is pinned is the axis assignment (length/width/height)
    assert -LPP * 0.01 <= x.min() and x.max() <= LPP * 1.01
    assert -BEAM * 0.01 <= y.min() and y.max() <= BEAM * 0.55
    assert -0.5 <= z.min() and z.max() <= float(table.waterlines[-1]) * 1.2


# ------------------------------------------------- anchor (b): structure


def test_file_structure_is_fixed_column(iges_path):
    lines = Path(iges_path).read_text(encoding="ascii").splitlines()
    assert all(len(line) == 80 for line in lines)
    sections = "".join(dict.fromkeys(line[72] for line in lines))
    assert sections == "SGDPT"
    tline = lines[-1]
    s = int(tline[1:8])
    g = int(tline[9:16])
    d = int(tline[17:24])
    p = int(tline[25:32])
    assert len(lines) == s + g + d + p + 1
    assert lines[-1][72] == "T"


# --------------------------- anchor (c): the official NMRI JBC IGES file


@pytest.mark.skipif(
    not JBC.is_file(),
    reason="OPENHULL_JBC_IGES_ARCHIVE not set (or file missing) - "
           "the archived JBC IGES lives outside the repo")
def test_official_jbc_file_parses_and_rebuilds():
    entities = read_bspline_surfaces(str(JBC))
    assert len(entities) >= 40            # the Rhino file carries 45
    rebuilt = 0
    for entity in entities:
        entity.to_geomdl()                # raises on any bad knot net
        rebuilt += 1
    assert rebuilt == len(entities)


@pytest.mark.skipif(
    not JBC.is_file(),
    reason="OPENHULL_JBC_IGES_ARCHIVE not set (or file missing) - "
           "the archived JBC IGES lives outside the repo")
def test_official_jbc_first_surface_header():
    # hand-decoded from the file (2026-10-12): Rhino writes a short
    # header (the last flag omitted) and N1/N2 = 0 for the reader to
    # derive - the reader must land exactly on these values
    entity = read_bspline_surfaces(str(JBC))[0]
    assert entity.degrees == (2, 3)
    assert entity.ctrlpts.shape[:2] == (15, 11)
    assert len(entity.knots_u) == 18      # N1 + 2*M1 + 1 = 13 + 4 + 1
    assert len(entity.knots_v) == 15      # N2 + 2*M2 + 1 = 8 + 6 + 1
    # clamped knot vectors (Rhino's near-zero first knots included)
    assert np.all(np.diff(entity.knots_u) >= -1e-12)
    assert np.all(np.diff(entity.knots_v) >= -1e-12)
