"""C1 importers: external hull data into the OpenHull data model
(Stage 2 increment 2.2; blueprint 2026-11-27).

Two self-describing text formats, both validated hard on the way in
(section 6 discipline: bad data refuses with the four elements, it is
never silently "fixed"):

1. :func:`load_offsets_grid_csv` — a generic offsets grid CSV whose
   first column is ``station_m`` (station positions from AP, metres)
   and whose remaining columns are ``wl_<height>`` (waterline heights
   above keel, metres) with moulded half-breadths in metres as the
   cells.  Stations and waterlines may be NON-UNIFORM (real ship
   tables are); the loader resamples onto Simpson-compatible uniform
   grids by linear interpolation per the existing DTMB-loader pattern.
2. :func:`load_feature_curve_csv` — an ``x_m, y_m, z_m`` polyline CSV
   that becomes a :class:`FeatureCurve` (C0 crease by default — an
   imported chine/stem line is a measured break until proven smooth).

Constitution provenance: format parsing + linear resampling only — no
empirical coefficients, no §5 entry.  The resampled ``OffsetsTable``
feeds the whitelisted chains unchanged (hydrostatics identity anchors
pin that the resampling does not bend the ship).
"""

from __future__ import annotations

import csv
import math

import numpy as np

from .geometry import OffsetsTable
from .hull_model import FeatureCurve
from .spec import SpecValidationError

__all__ = [
    "load_feature_curve_csv",
    "load_offsets_grid_csv",
]

_GRID_HEADER = "station_m"


def _read_grid_rows(path: str) -> tuple[list[str], list[list[float]]]:
    """Parse the CSV into (header, numeric rows), skipping blanks/#."""
    rows: list[list[str]] = []
    try:
        with open(path, encoding="utf-8-sig", newline="") as handle:
            for raw in csv.reader(handle):
                if not raw or (raw and raw[0].strip().startswith("#")):
                    continue
                rows.append([cell.strip() for cell in raw])
    except OSError as error:
        raise SpecValidationError(
            "offsets CSV", path, "a readable file",
            f"the grid file cannot be opened ({error}); there is no "
            f"hull to import without it.") from error
    if len(rows) < 2:
        raise SpecValidationError(
            "offsets CSV", path,
            "a header row (station_m + wl_<height> columns) and at "
            "least one data row",
            "the file holds no importable grid.")
    header = rows[0]
    body: list[list[float]] = []
    for line_no, raw in enumerate(rows[1:], start=2):
        try:
            body.append([float(cell) for cell in raw])
        except ValueError as error:
            raise SpecValidationError(
                f"offsets CSV line {line_no}", raw,
                "numeric half-breadth cells",
                f"a non-numeric cell cannot be a moulded offset "
                f"({error}).") from error
    return header, body


#: the linear resample may clip a PEAK half-breadth whose station falls
#: between uniform grid rows; a relative beam loss beyond this declared
#: tolerance is refused (a smooth hull loses < 0.1 %, a skipped peak
#: loses whole percents)
_PEAK_LOSS_TOL = 0.01


def _uniform_resample(tab_stations: np.ndarray, tab_heights: np.ndarray,
                      tab_y: np.ndarray, *, n_stations: int,
                      n_waterlines: int, beam: float) -> OffsetsTable:
    """Linear resample onto Simpson-compatible uniform grids (the
    DTMB-loader pattern: vertical per station, then longitudinal per
    waterline).  ``beam`` is the SOURCE table's own widest offset
    (twice the tabulated maximum) and stays the returned table's beam;
    when the resample's linear interpolation skips the widest station
    and clips the peak by more than :data:`_PEAK_LOSS_TOL`, the loader
    refuses — a silently narrower ship is NOT the file's ship."""
    stations_q = np.linspace(float(tab_stations[0]),
                             float(tab_stations[-1]), n_stations)
    heights_q = np.linspace(float(tab_heights[0]),
                            float(tab_heights[-1]), n_waterlines)
    vert = np.array([np.interp(heights_q, tab_heights, row)
                     for row in tab_y])
    grid = np.column_stack([
        np.interp(stations_q, tab_stations, vert[:, j])
        for j in range(n_waterlines)
    ])
    lpp = float(tab_stations[-1])
    resampled_beam = 2.0 * float(np.max(grid))
    if resampled_beam < beam * (1.0 - _PEAK_LOSS_TOL):
        raise SpecValidationError(
            "resampled peak half-breadth", round(resampled_beam, 4),
            f"within {1.0 - _PEAK_LOSS_TOL:.0%} of the tabulated beam "
            f"({beam:.3f} m)",
            "the linear resample onto the uniform grid skipped the "
            "widest tabulated station, so the imported grid's widest "
            "half-breadth falls visibly short of the file's own peak - "
            "returning it would ship a silently NARROWER hull than the "
            "data describes; re-export with a station at the peak or "
            "raise n_stations so a grid row lands on it.")
    return OffsetsTable(lpp=lpp, beam=float(beam), stations=stations_q,
                        waterlines=heights_q, half_breadths=grid)


def load_offsets_grid_csv(path: str, *, lpp: float | None = None,
                          beam: float | None = None, n_stations: int = 21,
                          n_waterlines: int = 27) -> OffsetsTable:
    """Import a generic (possibly NON-uniform) offsets grid CSV.

    Header contract: ``station_m`` first column, then one ``wl_<height>``
    column per waterline (heights above keel, metres, ``wl_0.0`` = keel
    row).  Cells are moulded half-breadths, metres.  With ``lpp`` /
    ``beam`` given they are VALIDATED against the data (a mismatch is a
    different ship - refuse); without them they are derived from the
    table extent.  The imported grid is linearly resampled onto
    Simpson-compatible uniform grids of ``n_stations`` x
    ``n_waterlines``.
    """
    if n_stations < 4 or n_waterlines < 4:
        raise SpecValidationError(
            "resample grid", (n_stations, n_waterlines),
            ">= 4 rows in each direction",
            "the whitelisted skin needs more than the degree-3 B-spline "
            "order in each direction; resampling below that cannot "
            "build a surface.")
    header, body = _read_grid_rows(path)

    if not header or header[0].strip() != _GRID_HEADER:
        raise SpecValidationError(
            "offsets CSV header", header[:1] if header else "(empty)",
            f"first column named {_GRID_HEADER!r}",
            "the loader's contract is a self-describing grid: "
            "station_m + wl_<height> columns; a different layout is a "
            "different format and is refused.")
    wl_cols: list[tuple[float, int]] = []
    for idx, name in enumerate(header[1:], start=1):
        if not name.startswith("wl_"):
            raise SpecValidationError(
                f"offsets CSV column {idx}", name,
                "wl_<height> column names (heights above keel, m)",
                "every column after station_m must declare its "
                "waterline height; an undeclared column has no z.")
        try:
            wl_cols.append((float(name[len("wl_"):]), idx))
        except ValueError as error:
            raise SpecValidationError(
                f"offsets CSV column {idx}", name,
                "wl_<height> with a numeric height",
                f"the waterline height is not a number ({error}).") \
                from error
    if len(wl_cols) < 4:
        raise SpecValidationError(
            "waterline columns", len(wl_cols), ">= 4 wl_ columns",
            "a degree-3 surface needs more than the order in each "
            "direction; this grid is too sparse.")
    wl_cols.sort(key=lambda pair: pair[0])
    heights = np.array([h for h, _ in wl_cols], dtype=float)
    if not (np.all(np.diff(heights) > 0)):
        raise SpecValidationError(
            "waterline heights", heights.tolist(),
            "strictly increasing wl_ heights",
            "the waterline columns repeat or reverse; a hull grid "
            "cannot have two waterlines at one height.")
    if not abs(heights[0]) <= 1e-9:
        raise SpecValidationError(
            "first waterline height", float(heights[0]),
            "wl_0.0 (the keel row)",
            "the grid must start at the baseline; without the keel row "
            "the hull bottom is open and volumes would be guessed.")

    tab_stations = np.array([row[0] for row in body], dtype=float)
    if tab_stations.size < 4:
        raise SpecValidationError(
            "station rows", int(tab_stations.size), ">= 4 station rows",
            "a degree-3 surface needs more than the order in each "
            "direction.")
    if not np.all(np.diff(tab_stations) > 0):
        raise SpecValidationError(
            "station positions", tab_stations.tolist(),
            "strictly increasing station positions",
            "stations repeat or reverse; the hull grid cannot fold "
            "back on itself.")
    if not np.all(np.isfinite(tab_stations)) or tab_stations[0] < 0:
        raise SpecValidationError(
            "station positions", float(tab_stations[0]),
            "finite positions starting at AP (x >= 0)",
            "the first station is the aft perpendicular; a negative or "
            "non-finite position is outside the ship.")

    tab_y = np.array([[row[c] for _, c in wl_cols] for row in body],
                     dtype=float)
    if not np.all(np.isfinite(tab_y)) or np.any(tab_y < 0):
        negative = tab_y[tab_y < 0]
        raise SpecValidationError(
            "half-breadths", negative.tolist()[:3],
            "finite moulded half-breadths >= 0",
            "a negative half-breadth is on the wrong side of the "
            "centreline; moulded offsets are magnitudes.")

    lpp_data = float(tab_stations[-1])
    if lpp is not None:
        if not abs(lpp_data - float(lpp)) <= 1e-6 * float(lpp):
            raise SpecValidationError(
                "lpp", float(lpp), f"the table's own extent "
                f"({lpp_data:.3f} m)",
                "the declared Lpp disagrees with the furthest tabulated "
                "station; forcing the scale would silently stretch the "
                "ship - check the units or the table.")
    else:
        lpp = lpp_data
    beam_data = 2.0 * float(np.max(tab_y))
    if beam is not None:
        if not abs(beam_data - float(beam)) <= 1e-6 * float(beam):
            raise SpecValidationError(
                "beam", float(beam), f"twice the widest half-breadth "
                f"({beam_data:.3f} m)",
                "the declared beam disagrees with the widest tabulated "
                "half-breadth; forcing the scale would silently widen "
                "the ship - check the units or the table.")
    else:
        beam = beam_data
    if not (math.isfinite(lpp) and lpp > 0 and math.isfinite(beam)
            and beam > 0):
        raise SpecValidationError(
            "hull scales", (lpp, beam), "finite Lpp > 0 and beam > 0",
            "the table describes no ship without positive, finite "
            "scales.")

    return _uniform_resample(tab_stations, heights, tab_y,
                             n_stations=n_stations,
                             n_waterlines=n_waterlines, beam=float(beam))


def load_feature_curve_csv(path: str, *, role: str,
                           continuity: str = "C0",
                           name: str = "") -> FeatureCurve:
    """Import an ``x_m, y_m, z_m`` polyline as a feature curve.

    Imported breaks (chines, stem profiles) are C0 creases by default:
    a measured line is a break until proven smooth.  Rows after the
    header are the polyline vertices in ship coordinates (AGENTS.md
    section 1 units); order along the line is preserved.
    """
    rows: list[list[str]] = []
    try:
        with open(path, encoding="utf-8-sig", newline="") as handle:
            for raw in csv.reader(handle):
                if not raw or (raw and raw[0].strip().startswith("#")):
                    continue
                rows.append([cell.strip() for cell in raw])
    except OSError as error:
        raise SpecValidationError(
            "feature CSV", path, "a readable file",
            f"the feature file cannot be opened ({error}).") from error
    if not rows:
        raise SpecValidationError(
            "feature CSV", path, "a header row (x_m, y_m, z_m) + points",
            "the file holds no polyline.")
    header = [cell.lower() for cell in rows[0]]
    if header[:3] != ["x_m", "y_m", "z_m"]:
        raise SpecValidationError(
            "feature CSV header", rows[0][:3],
            "x_m, y_m, z_m columns (ship coordinates, m)",
            "the loader's contract is a three-column ship-coordinate "
            "polyline; a different layout is a different format.")
    points: list[tuple[float, float, float]] = []
    for line_no, raw in enumerate(rows[1:], start=2):
        if len(raw) < 3:
            raise SpecValidationError(
                f"feature CSV line {line_no}", raw,
                "three numeric columns x/y/z",
                "an incomplete vertex row cannot sit on a hull break.")
        try:
            x, y, z = (float(cell) for cell in raw[:3])
        except ValueError as error:
            raise SpecValidationError(
                f"feature CSV line {line_no}", raw,
                "numeric coordinates",
                f"a non-numeric vertex ({error}).") from error
        if not all(math.isfinite(v) for v in (x, y, z)):
            raise SpecValidationError(
                f"feature CSV line {line_no}", raw,
                "finite coordinates",
                "a non-finite vertex cannot sit on a hull break.")
        points.append((x, y, z))
    return FeatureCurve(role=role, continuity=continuity,
                        points=tuple(points), name=name)
