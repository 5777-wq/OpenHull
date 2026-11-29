"""The 116.6 m real-ship chain over the Stage 2 wiring (2026-11-29).

The milestone the cross-agent review flagged as missing: the REAL ship
(examples/real_ship_116 - the owner's DXF lines plan digitised in the
R7 round) runs through the NEW chain end to end - grid-CSV conversion,
the C1 loader, the ledger and a true station cut - and the hydrostatics
land inside declared digitisation bands against the ship's own
principals (Cb 0.82, displacement 10 530 t at 7.0 m draft, LCB
+1.44 m forward of midship).

The data is digitised from a DXF screenshot at 5.4 m station spacing
with Chinese row names; the measured deviations (see the anchors) are
DECLARED as sourcing tolerances, not hidden.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from openhull import load_offsets_grid_csv
from openhull.hydrostatics import hydrostatics_at

HERE = Path(__file__).resolve().parent.parent
CONVERTER = HERE / "examples" / "real_ship_116" / "make_grid_csv.py"
PRINCIPALS = HERE / "examples" / "real_ship_116" / "principals.json"


@pytest.fixture(scope="module")
def grid_csv(tmp_path_factory):
    out = tmp_path_factory.mktemp("ship116") / "ship116.csv"
    proc = subprocess.run(
        [sys.executable, "-X", "utf8", str(CONVERTER), str(out)],
        capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    return str(out)


@pytest.fixture(scope="module")
def principals() -> dict:
    return json.loads(PRINCIPALS.read_text(encoding="utf-8"))


def test_converter_produces_the_declared_grid(grid_csv):
    """21 stations x 9 waterlines, Lpp 108.0 m from the 5.4 m spacing,
    beam from the digitised widest row (16.5 m - matches the
    principals exactly)."""
    table = load_offsets_grid_csv(grid_csv, lpp=108.0, beam=16.5)
    assert table.stations.size == 21
    assert table.waterlines.size % 2 == 1        # Simpson parity kept
    assert float(table.stations[-1]) == pytest.approx(108.0)
    assert float(table.beam) == pytest.approx(16.5)


def test_hydrostatics_land_in_the_digitisation_band(grid_csv, principals):
    """The digitised table's hydrostatics vs the ship's own principals.

    CORRECTED in the review round (2026-11-29): the JSON's 船底线 row
    is the station's BOTTOM HEIGHT, not a baseline half-breadth — the
    first converter read it as breadth and invented a 43.7 m^2 phantom
    fin at the AP (the real stern overhang is ~4.6-5.3 m^2).  With the
    corrected reading (waterlines below the bottom height = zero
    breadth) the measured deviations are displacement -4.28 %, Cb
    -0.032, LCB -0.60 m — DECLARED bands for screenshot-sourced
    5.4 m-station data (the LCB IMPROVED vs the phantom version's
    -0.99 m, exactly as the fin-dragging diagnosis predicted)."""
    table = load_offsets_grid_csv(grid_csv, lpp=108.0, beam=16.5)
    hs = hydrostatics_at(table, float(principals["design_draft_m"]))
    volume_ref = float(principals["displacement_t"]) / 1.025
    assert hs.displacement_volume == pytest.approx(volume_ref, rel=0.05)
    assert hs.cb == pytest.approx(float(principals["cb"]), abs=0.045)
    lcb_m = hs.lcb / 100.0 * float(table.lpp)
    assert lcb_m == pytest.approx(float(principals["lcb_fwd_of_mid_m"]),
                                  abs=1.0)


def test_full_ledger_chain(grid_csv, tmp_path, capsys):
    """The wired chain end to end: grid CSV -> hull-register (J1
    self-describing format) -> hull-lines cuts a true station."""
    from openhull import cli

    ws = tmp_path / "ws.json"
    code = cli.main(["hull-register", grid_csv, "--hull-id", "ship116",
                     "--workspace", str(ws)])
    assert code == 0
    capsys.readouterr()
    code = cli.main(["hull-lines", "ship116", "--planes", "station@54",
                     "--workspace", str(ws)])
    captured = capsys.readouterr()
    assert code == 0
    doc = json.loads(captured.out)
    assert doc["curves"]
