"""Convert the digitised 116.6 m offsets table into the self-describing
grid CSV the Stage 2 C1 loader eats (wiring round, 2026-11-29).

Source: ``offsets_table.json`` — the R7-era digitisation of the owner's
DXF lines plan (stations 0-20 at 5.4 m spacing = Lpp 108.0 m; moulded
half-breadths in MILLIMETRES keyed by Chinese row names).  The grid
format is station_m + wl_<height> columns with half-breadths in metres.

Declared (cross-agent review round, 2026-11-29): the JSON's 船底线 row
is the hull BOTTOM HEIGHT at the centreline for that station (the
deadrise/rise-of-floor read off the drawing) — NOT a half-breadth at
the baseline.  The evidence is internal to the table: station 0
carries 船底线 5.853 m together with a 1000 纵剖线 (height at 1 m off
the centreline) of 6.053 m — with a risen bottom there is NO hull at
station 0 below ~5.9 m, so the first converter version's "breadth
5.853 m at z = 0" invented a phantom fin (43.7 m^2 of section area at
the AP where the real stern overhang has 4.6 m^2).  The conversion
below therefore treats every waterline BELOW the station's bottom
height as zero breadth (no hull there — station 0's "missing"
1000-5000 WL rows were never missing) and the baseline row as zero
everywhere (the digitisation carries no breadth at z = 0; the
flat-bottom tangent breadth is not in the drawing's table).

Usage: python make_grid_csv.py [OUT_CSV]   (default: alongside the
JSON, as real_ship_116_grid.csv)
"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "offsets_table.json"

#: waterline rows in the JSON -> grid heights (m).  船底线 is the
#: station's bottom height (see the module docstring) — it feeds the
#: below-bottom zeroing, not the grid's breadth columns.
WL_ROWS = (("1000WL", 1.0), ("2000WL", 2.0), ("3000WL", 3.0),
           ("4000WL", 4.0), ("5000WL", 5.0), ("6000WL", 6.0),
           ("7000WL", 7.0), ("8000WL", 8.0))
BOTTOM_ROW = "船底线"

STATION_SPACING_M = 5.4          # principals.json station_spacing_m


def build_grid() -> dict:
    """The conversion proper.

    Returns the station abscissas, the grid heights (0, 1, ..., 8 m -
    the baseline row is DECLARED zero: no breadth is digitised there)
    and the half-breadth matrix in metres.
    """
    table = json.loads(SOURCE.read_text(encoding="utf-8"))
    stations = sorted(table.values(), key=lambda row: row["站号"])
    grid: list[list[float]] = []
    x_values: list[float] = []
    for row in stations:
        x_values.append(float(row["站号"]) * STATION_SPACING_M)
        bottom_height = float(row.get(BOTTOM_ROW, 0.0)) / 1000.0
        column: list[float] = [0.0]   # z = 0: the declared-zero baseline
        for name, height in WL_ROWS:
            breadth = row.get(name)
            if breadth is None:
                # no digitised row at this height: the drawing shows
                # no hull section there, i.e. the height lies BELOW
                # the station's bottom (or above the deck edge)
                column.append(0.0)
            elif height < bottom_height:
                column.append(0.0)   # below the bottom: no hull
            else:
                column.append(float(breadth) / 1000.0)   # mm -> m
        grid.append(column)
    heights = [0.0] + [h for _, h in WL_ROWS]
    return {"stations_m": x_values, "heights_m": heights,
            "half_breadths_m": grid}


def write_csv(path: Path) -> Path:
    data = build_grid()
    lines = ["station_m," + ",".join(f"wl_{h:.1f}"
                                     for h in data["heights_m"])]
    for x, row in zip(data["stations_m"], data["half_breadths_m"]):
        lines.append(f"{x:.1f}," + ",".join(f"{v:.4f}" for v in row))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else \
        HERE / "real_ship_116_grid.csv"
    print(f"grid CSV -> {write_csv(out)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
