"""Convert the digitised 116.6 m offsets table into the self-describing
grid CSV the Stage 2 C1 loader eats (wiring round, 2026-11-29).

Source: ``offsets_table.json`` — the R7-era digitisation of the owner's
DXF lines plan (stations 0-20 at 5.4 m spacing = Lpp 108.0 m; moulded
half-breadths in MILLIMETRES keyed by Chinese row names).  The grid
format is station_m + wl_<height> columns with half-breadths in metres.

Declared: station 0 (the AP) carries no 1000-5000 WL rows in the
drawing (transom/counter profile) — the five missing cells are
linearly interpolated in HEIGHT within that station column, between
the digitised keel row and the 6000 WL row.  Everything else is the
digitised value verbatim.

Usage: python make_grid_csv.py [OUT_CSV]   (default: alongside the
JSON, as real_ship_116_grid.csv)
"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "offsets_table.json"

#: waterline rows in the JSON -> grid heights (m); 船底线 is the keel
WL_ROWS = (("船底线", 0.0), ("1000WL", 1.0), ("2000WL", 2.0),
           ("3000WL", 3.0), ("4000WL", 4.0), ("5000WL", 5.0),
           ("6000WL", 6.0), ("7000WL", 7.0), ("8000WL", 8.0))

STATION_SPACING_M = 5.4          # principals.json station_spacing_m


def build_grid() -> dict:
    """The conversion proper: {(station_m, height_m): half_breadth_m}."""
    table = json.loads(SOURCE.read_text(encoding="utf-8"))
    stations = sorted(table.values(), key=lambda row: row["站号"])
    grid: list[list[float]] = []
    x_values: list[float] = []
    for row in stations:
        x_values.append(float(row["站号"]) * STATION_SPACING_M)
        column: list[float | None] = []
        for name, height in WL_ROWS:
            value = row.get(name)
            column.append(None if value is None
                          else float(value) / 1000.0)   # mm -> m
        # declared gap fill: linear in HEIGHT between digitised ends
        known = [(height, v) for (name, height), v in zip(WL_ROWS, column)
                 if v is not None]
        for i, (name, height) in enumerate(WL_ROWS):
            if column[i] is not None:
                continue
            below = max((h, v) for h, v in known if h < height)
            above = min((h, v) for h, v in known if h > height)
            t = (height - below[0]) / (above[0] - below[0])
            column[i] = below[1] + t * (above[1] - below[1])
        grid.append([float(v) for v in column])
    return {"stations_m": x_values, "heights_m": [h for _, h in WL_ROWS],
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
