"""Stage 3.2 - KN cross-curve table for a registered hull.

KN is the KG-independent shape ordinate (perpendicular from the
keel-centreline origin to the buoyancy line of action), so that
GZ = KN - KG*sin(phi) for ANY centre of gravity — the table feeding
loading computers.  Anchors:

* k1/k2  construction identities: the even-keel slice DELEGATES to
  gz_curve(KG=0) and reads its shape arms, so KN == the proven chain
  EXACTLY, and gz_at(KG) == gz_curve(KG) EXACTLY;
* k3  barge closed form - KN of the flat barge at the heeled
  equilibrium equals the projection of B(y, z) from the B2 solve;
* k4  interpolation - exact on the grid nodes, bracketed between them;
* k5  refusals - zero/negative displacement, angle 0 and > 80, single
  or duplicated angles, depth below the top row (four elements each);
* k6  CLI hull-kn subprocess contract (JSON + CSV artifact).

Constitution: shape geometry on the whitelisted gz chain — no
section 5 entry.
"""

import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from openhull import SpecValidationError, load_parent_offsets
from openhull.b2 import kn_table
from openhull.geometry import OffsetsTable
from openhull.stability import gz_curve

HERE = Path(__file__).resolve().parent.parent
CLI = [sys.executable, "-X", "utf8", "-m", "openhull.cli"]

ANGLES = tuple(range(10, 81, 10))
DELTAS = (137000.0, 150000.0)


@pytest.fixture(scope="module")
def s60() -> OffsetsTable:
    return load_parent_offsets()


DENSITY_W = 1.025 * 2400.0


@pytest.fixture(scope="module")
def barge() -> OffsetsTable:
    stations = np.linspace(0.0, 100.0, 21)
    waterlines = np.linspace(0.0, 10.0, 11)
    y = np.full((21, 11), 4.0)     # flat-plate barge (breadth 4 at keel)
    return OffsetsTable(lpp=100.0, beam=8.0, stations=stations,
                        waterlines=waterlines, half_breadths=y)


def test_k1_identity_with_the_proven_gz_chain(s60):
    """The even-keel slice delegates to gz_curve(KG=0): KN must equal
    the shape arms EXACTLY — identity by construction, the anchor that
    keeps the new table on the audited stability chain."""
    kn = kn_table(s60, displacements_t=DELTAS, angles_deg=ANGLES,
                  depth_m=18.0)
    ref = gz_curve(s60, DELTAS[0], kg_m=0.0, depth_m=18.0,
                   density=1.025, angles_deg=ANGLES, allow_zero_kg=True)
    for j, point in enumerate(ref.points):
        assert kn.kn_m[0][j] == point.shape_arm_m


def test_k2_gz_at_identity(s60):
    """gz_at(KG) must reproduce gz_curve(KG) EXACTLY (the assembly is
    the same KN - KG*sin(phi) the chain applies)."""
    kn = kn_table(s60, displacements_t=DELTAS, angles_deg=ANGLES,
                  depth_m=18.0)
    ref = gz_curve(s60, DELTAS[0], kg_m=12.0, depth_m=18.0,
                   density=1.025, angles_deg=ANGLES)
    for j, angle in enumerate(ANGLES):
        assert kn.gz_at(DELTAS[0], 12.0, angle) == ref.points[j].gz_m


def test_k3_barge_closed_form_matches_the_b2_solve(barge):
    """KN of the flat barge at the heeled equilibrium equals the
    projection of B(y, z) through the heeled vertical — B(y, z) taken
    from the Stage 3.1 solve at the same condition (the two modules
    meet on the same numbers)."""
    from openhull.b2 import b2_balance

    # the tcg that makes t = 0.35 the Eq.(3-4) equilibrium at KG 2.5
    # (the same inversion b1 uses; under the old y_B = TCG convention
    # that tcg put the equilibrium at 30.1 deg - outside the band)
    t = 0.35
    y_b = t * (128.0 / 3.0) / 24.0
    z_b = 0.5 * (8.0 * 9.0 + (128.0 / 3.0) * t * t) / 24.0
    tcg = y_b - (2.5 - z_b) * t
    res = b2_balance(barge, displacement_t=DENSITY_W, lcg_m=50.0,
                     tcg_m=tcg, kg_m=2.5, depth_m=10.0, pin_trim=True,
                     max_iterations=25)
    angle = res.heel_deg
    cos_p, sin_p = (math.cos(math.radians(angle)),
                    math.sin(math.radians(angle)))
    expected = res.yb_m * cos_p + res.zb_m * sin_p
    kn = kn_table(barge, displacements_t=(DENSITY_W,),
                  angles_deg=(angle, 30.0), depth_m=10.0)
    assert kn.kn_at(DENSITY_W, angle) == pytest.approx(expected,
                                                       abs=5e-3)


def test_k4_interpolation_exact_on_nodes_bracketed_between(barge):
    kn = kn_table(barge, displacements_t=(2000.0, 4000.0),
                  angles_deg=(20.0, 40.0), depth_m=10.0)
    # exact on the nodes
    for i, d in enumerate((2000.0, 4000.0)):
        for j, a in enumerate((20.0, 40.0)):
            assert kn.kn_at(d, a) == kn.kn_m[i][j]
    # bracketed between: the bilinear value lies inside the node range
    mid = kn.kn_at(3000.0, 30.0)
    lo = min(kn.kn_m[0][0], kn.kn_m[0][1], kn.kn_m[1][0], kn.kn_m[1][1])
    hi = max(kn.kn_m[0][0], kn.kn_m[0][1], kn.kn_m[1][0], kn.kn_m[1][1])
    assert lo <= mid <= hi
    # outside the grid refuses (no extrapolation)
    with pytest.raises(SpecValidationError):
        kn.kn_at(2000.0, 5.0)
    with pytest.raises(SpecValidationError):
        kn.kn_at(1000.0, 30.0)


def test_k5_grid_and_domain_refusals(s60):
    for kwargs, needle in (
            (dict(displacements_t=(0.0,), angles_deg=ANGLES,
                  depth_m=18.0), "finite displacement > 0"),
            (dict(displacements_t=DELTAS, angles_deg=(0.0, 30.0),
                  depth_m=18.0),
             "at phi = 0 the equal-volume waterline IS the even keel"),
            (dict(displacements_t=DELTAS, angles_deg=(90.0, 30.0),
                  depth_m=18.0), "0 < angle <= 80 deg"),
            (dict(displacements_t=DELTAS, angles_deg=(20.0,),
                  depth_m=18.0), "at least two DISTINCT angles"),
            (dict(displacements_t=DELTAS, angles_deg=(20.0, 20.0),
                  depth_m=18.0), "at least two DISTINCT angles"),
            (dict(displacements_t=DELTAS, angles_deg=ANGLES,
                  depth_m=5.0), "deepest tabulated waterline")):
        with pytest.raises(SpecValidationError) as excinfo:
            kn_table(s60, **kwargs)
        assert needle in str(excinfo.value)


def test_k6_cli_hull_kn_contract(tmp_path):
    """Subprocess contract (the CLI stdout lesson): hull-register then
    hull-kn on the s60 packaged parent; JSON parses, CSV lands."""
    from openhull import Workspace

    ws = tmp_path / "ws.json"
    ws0 = Workspace()
    ws0.register_hull(load_parent_offsets(), "s60")
    ws0.save(ws)
    out = tmp_path / "kn.csv"
    proc = subprocess.run(
        CLI + ["hull-kn", "s60", "--displacements", "137000,150000",
               "--depth", "18", "--csv", str(out), "--workspace",
               str(ws)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        cwd=str(HERE), timeout=300)
    assert proc.returncode == 0, proc.stderr
    doc = json.loads(proc.stdout)
    assert doc["ok"] and doc["assembly"].startswith("GZ = KN")
    assert len(doc["kn_m"]) == 2
    assert Path(doc["csv"]) == out and out.is_file()
    header = out.read_text(encoding="utf-8-sig").splitlines()[0]
    assert header.startswith("displacement_t,KN_deg_10")
    # a wrong depth refuses with the four elements, exit 2
    bad = subprocess.run(
        CLI + ["hull-kn", "s60", "--displacements", "137000",
               "--depth", "3", "--workspace", str(ws)],
        capture_output=True, text=True, encoding="utf-8",
        errors="replace", cwd=str(HERE), timeout=300)
    assert bad.returncode == 2
    assert "deepest tabulated waterline" in bad.stderr


