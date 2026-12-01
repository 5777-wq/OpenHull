"""Stage 3.3 - true 3D compartments and sounding tables.

The 2D :mod:`arrangement` module declares compartment BOXES (name /
kind / x- and z-bounds, optional y-bounds) — a schematic, carrying no
hull shape.  This module intersects each declared box with the hull's
tabulated geometry (compartment = box ∩ hull interior) and reports the
NET capacity: volume, centroid, and the sounding table (liquid level
above keel -> volume, the capacity table a loading computer reads).

Two independent quadratures over ONE declared geometry (declared
discipline, adapted from 3.1): the table alone cannot arbitrate the
between-station shape - on a short, high-curve compartment the bare
station-area (parabolic) reading vs the Catmull-Rom loft disagreed by
~11 % (Series 60 aft peak, measured), while the whole-hull volume
averages the same ambiguity to ~0.4 %.  Capacity numbers must match
the hull the user SEES, so both paths read the lofted geometry the
mesh machinery already declares, and keep independent quadratures:

- path A (reported): the loft's sub-station rings sectioned and
  clipped against the compartment's y-band and z-band; the
  area/moment curves ride the piecewise-quadratic through the
  sub-station values and are integrated ANALYTICALLY (exact partial
  spans - no quadrature error on top of the rings).
- path B (verification): the same loft tessellated as a closed mesh,
  probed by a uniform grid of transverse ray columns - each column's
  hull-interior y-extent is EXACT for the tessellated mesh (ray
  parity walk), the x-z quadrature is midpoint.  A relative volume
  difference beyond the gate refuses with BOTH numbers.

Reporting convention (declared): a compartment covers its y-band by
MIRRORING - the reported ``volume_m3`` is twice the starboard slice
(for a full-beam box that is the whole compartment; for a wing box
y0 > 0 it is the P+S pair, matching how capacity tables list "wing
tanks (P&S)" as one entry).  The slice centroid's ȳ is reported as
``y_slice``; the mirrored entry's centroid sits on the centerline
trivially.  Sounding levels assume the ship UPRIGHT - trim/heel
corrections are out of the declared v1 scope (the standard capacity-
table convention).  ``total_volume_m3`` is the arithmetic sum of the
entries, NOT a hull volume (compartments need not tile the hull).

Constitution provenance: pure computational geometry on the already-
whitelisted section/integration machinery — no empirical
coefficients, no AGENTS.md section 5 entry.  Refusals carry the four
elements per section 6.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np

from .arrangement import Arrangement, Compartment
from .b2 import _lofted_table_mesh, _refined_rings
from .geometry import OffsetsTable
from .spec import SpecValidationError
from .stability import _area_centroid

__all__ = [
    "SoundingRow",
    "CompartmentVolume",
    "CompartmentReport",
    "compartment_volumes",
]

#: path-B volume cross-check gate (relative).  DECLARED: both paths
#: read the SAME loft geometry, so the residual is quadrature error
#: only (the station-vs-loft interpretation ambiguity that b2 measured
#: at ~0.4 % on the whole hull concentrates to ~11 % on a short
#: high-curve compartment - which is why path A section-reads the
#: loft itself); independent quadratures disagree by <= ~1e-3 here,
#: while implementation bugs (missing caps, wrong parity, flipped
#: winding) show order-1 discrepancies.
_CROSSCHECK_REL_DIFF = 5e-3
#: default sounding levels per compartment (floor row included)
_DEFAULT_LEVELS = 11
#: a computed volume below this means the box misses the hull
_EMPTY_VOLUME_M3 = 1e-9
#: path-B columns per axis (midpoint grid; a declared budget)
_DEFAULT_COLUMNS = 24


@dataclass(frozen=True)
class SoundingRow:
    """One row of the capacity table: liquid surface at ``level_m``
    above keel (ship upright), the volume below it, and the liquid
    centroid.  ``volume_m3`` is the mirrored (full-entry) volume."""

    level_m: float
    volume_m3: float
    cx_m: float
    cy_slice_m: float
    cz_m: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "level_m": float(self.level_m),
            "volume_m3": float(self.volume_m3),
            "cx_m": float(self.cx_m),
            "cy_slice_m": float(self.cy_slice_m),
            "cz_m": float(self.cz_m),
        }


@dataclass(frozen=True)
class CompartmentVolume:
    """Net capacity of one declared compartment box ∩ hull."""

    name: str
    kind: str
    bounds_m: dict[str, float]
    volume_m3: float                  # mirrored (full entry)
    box_volume_m3: float              # 2 * declared box (the ceiling)
    fill_ratio: float                 # net / box (the hull-shape factor)
    centroid_m: dict[str, float]      # x of the entry, y of the slice, z
    cross_check_volume_m3: float
    cross_check_rel_diff: float
    sounding: tuple[SoundingRow, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "kind": self.kind,
            "bounds_m": dict(self.bounds_m),
            "volume_m3": float(self.volume_m3),
            "box_volume_m3": float(self.box_volume_m3),
            "fill_ratio": float(self.fill_ratio),
            "centroid_m": dict(self.centroid_m),
            "cross_check_volume_m3": float(self.cross_check_volume_m3),
            "cross_check_rel_diff": float(self.cross_check_rel_diff),
            "sounding": [s.to_dict() for s in self.sounding],
        }


@dataclass(frozen=True)
class CompartmentReport:
    """Capacity report for every declared compartment of one hull."""

    depth_m: float
    arrangement_source: str
    citation: str
    compartments: tuple[CompartmentVolume, ...]
    total_volume_m3: float
    path_a: str
    path_b: str
    crosscheck_gate: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "depth_m": float(self.depth_m),
            "arrangement_source": self.arrangement_source,
            "citation": self.citation,
            "compartments": [c.to_dict() for c in self.compartments],
            "total_volume_m3": float(self.total_volume_m3),
            "path_a": self.path_a,
            "path_b": self.path_b,
            "crosscheck_gate": float(self.crosscheck_gate),
        }


# ---------------------------------------------------------------------------
# path A: section clips + exact piecewise-quadratic Bonjean integration
# ---------------------------------------------------------------------------


def _clip_halfplane(
    ring: list[tuple[float, float]], a: float, b: float, c: float,
) -> list[tuple[float, float]]:
    """Sutherland-Hodgman clip keeping a*y + b*z + c >= 0."""
    out: list[tuple[float, float]] = []
    n = len(ring)
    for k in range(n):
        py, pz = ring[k]
        qy, qz = ring[(k + 1) % n]
        fp = a * py + b * pz + c
        fq = a * qy + b * qz + c
        if fp >= 0.0:
            out.append((py, pz))
            if fq < 0.0:
                r = fp / (fp - fq)
                out.append((py + (qy - py) * r, pz + (qz - pz) * r))
        elif fq >= 0.0:
            r = fp / (fp - fq)
            out.append((py + (qy - py) * r, pz + (qz - pz) * r))
    return out


def _clip_box(
    ring: list[tuple[float, float]], y0: float, y1: float,
    z0: float, z1: float,
) -> list[tuple[float, float]]:
    """The section ring clipped to the rectangle [y0, y1] x [z0, z1].

    The y >= 0 pass runs FIRST: the full ring covers both sides, and a
    wing band y0 > 0 would otherwise cut TWO disjoint slices out of
    one polygon (a degenerate bridge whose area is right but whose
    centroid is not).  After the half-space pass the remainder is one
    connected starboard piece, so the further half-plane passes are
    safe.
    """
    ring = _clip_halfplane(ring, 1.0, 0.0, 0.0)        # y >= 0
    ring = _clip_halfplane(ring, 1.0, 0.0, -y0)        # y >= y0
    ring = _clip_halfplane(ring, -1.0, 0.0, y1)        # y <= y1
    ring = _clip_halfplane(ring, 0.0, 1.0, -z0)        # z >= z0
    ring = _clip_halfplane(ring, 0.0, -1.0, z1)        # z <= z1
    return ring


def _slice_integral(
    stations: np.ndarray, curves: dict[str, np.ndarray],
    x0: float, x1: float,
) -> dict[str, float]:
    """Exact integral of each piecewise-quadratic curve over [x0, x1].

    Between consecutive ``stations`` every curve is the parabola
    through three consecutive nodes (nearest triple, ends clamped) -
    here the nodes are the loft's sub-station rings, dense enough
    that the parabola IS the loft's local shape.  Each node span
    contributes the ANALYTIC antiderivative of its own parabola over
    the span's intersection with [x0, x1]; non-uniform node spacing
    is carried explicitly, so the total is the exact integral of the
    declared interpolation - no extra quadrature error.
    """
    out = {key: 0.0 for key in curves}
    i_lo = int(np.clip(
        np.searchsorted(stations, x0, side="right") - 1,
        0, stations.size - 2))
    i_hi = int(np.clip(
        np.searchsorted(stations, x1, side="left") - 1,
        0, stations.size - 2))
    for i in range(i_lo, i_hi + 1):
        span_lo = max(x0, float(stations[i]))
        span_hi = min(x1, float(stations[i + 1]))
        if not span_hi > span_lo:
            continue
        j = int(min(max(i - 1, 0), stations.size - 3))
        x_a, x_b, x_c = (float(stations[j]), float(stations[j + 2]),
                         float(stations[j + 1]))
        t1, t3 = x_a - x_c, x_b - x_c
        t_lo, t_hi = span_lo - x_c, span_hi - x_c
        for key, vals in curves.items():
            v1, v2, v3 = (float(vals[j]), float(vals[j + 1]),
                          float(vals[j + 2]))
            gamma = ((v3 - v2) / t3 - (v1 - v2) / t1) / (t3 - t1)
            beta = ((v3 - v2) - gamma * t3 * t3) / t3
            out[key] += (v2 * (t_hi - t_lo)
                         + beta * (t_hi * t_hi - t_lo * t_lo) / 2.0
                         + gamma * (t_hi**3 - t_lo**3) / 3.0)
    return out


def _slice_volume(
    rings: list, stations: np.ndarray, x0: float, x1: float,
    y0: float, y1: float, z0: float, z1: float,
) -> tuple[float, float, float, float]:
    """Mirrored volume and centroid of the box slice (path A).

    ``rings`` are the loft's sub-station sections at x = ``stations``.
    Returns (2*V, cx, cy_slice, cz); an empty slice returns zeros."""
    n = stations.size
    xs = stations
    curves = {"a": np.empty(n), "mx": np.empty(n), "my": np.empty(n),
              "mz": np.empty(n)}
    for i, ring in enumerate(rings):
        area, cy, cz = _area_centroid(_clip_box(ring, y0, y1, z0, z1))
        curves["a"][i] = area
        curves["mx"][i] = area * float(xs[i])
        curves["my"][i] = area * cy
        curves["mz"][i] = area * cz
    volume_half = _slice_integral(stations, {"a": curves["a"]}, x0, x1)["a"]
    if volume_half <= _EMPTY_VOLUME_M3:
        return 0.0, 0.0, 0.0, 0.0
    moments = _slice_integral(
        stations, {k: curves[k] for k in ("mx", "my", "mz")}, x0, x1)
    return (2.0 * volume_half,
            moments["mx"] / volume_half,
            moments["my"] / volume_half,
            moments["mz"] / volume_half)


# ---------------------------------------------------------------------------
# path B: transverse ray columns against the lofted-table mesh
# ---------------------------------------------------------------------------


def _path_b_volume(
    tri: np.ndarray, beam_m: float, x0: float, x1: float,
    y0: float, y1: float, z0: float, z1: float,
    columns: int,
) -> float:
    """Volume of (box ∩ hull interior) by ray columns (path B).

    A uniform midpoint grid on the box's x-z footprint; each column
    fires a transverse ray from outboard (y = -beam, surely outside)
    to +beam and reads the hull-interior y-intervals by crossing
    parity - EXACT for the tessellated mesh.  A grazing tangency that
    breaks the pairing drops into the pairs walk (declared).  Volume =
    Σ interval-lengths * dx * dz.
    """
    tx = tri[:, :, 0]
    keep = ((tx.max(axis=1) >= x0) & (tx.min(axis=1) <= x1))
    t = tri[keep]
    if t.shape[0] == 0:
        return 0.0
    v0, e1, e2 = t[:, 0], t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]
    # ray direction d = (0, 1, 0): h = d x e2 = (e2z, 0, -e2x)
    h = np.stack([e2[:, 2], np.zeros(t.shape[0]), -e2[:, 0]], axis=1)
    a = np.einsum("ij,ij->i", e1, h)
    live = np.abs(a) > 1e-12
    y_start, y_end = -beam_m, beam_m
    n_intervals = max(int(columns), 2)
    xs_mid = np.linspace(x0, x1, n_intervals + 1)
    xs_mid = 0.5 * (xs_mid[:-1] + xs_mid[1:])
    zs_mid = np.linspace(z0, z1, n_intervals + 1)
    zs_mid = 0.5 * (zs_mid[:-1] + zs_mid[1:])
    dx = (x1 - x0) / n_intervals
    dz = (z1 - z0) / n_intervals
    eps = 1e-9 * max(1.0, beam_m)
    tol = 1e-6 * max(1.0, beam_m)      # shared-edge merge tolerance
    total = 0.0
    for x in xs_mid:
        for z in zs_mid:
            s = np.array([x, y_start, z]) - v0
            u = np.where(live, np.einsum("ij,ij->i", s, h)
                         / np.where(live, a, 1.0), -1.0)
            q = np.cross(s, e1)
            tq = np.einsum("ij,ij->i", e2, q)
            vq = q[:, 1]                      # d . q = q_y for d = +y
            with np.errstate(divide="ignore", invalid="ignore"):
                tt = np.where(live, tq / np.where(live, a, 1.0), -1.0)
                vv = np.where(live, vq / np.where(live, a, 1.0), -1.0)
            hit = (live & (u >= 0.0) & (vv >= 0.0) & (u + vv <= 1.0)
                   & (tt > eps) & (tt < (y_end - y_start) - eps))
            # MT's t is the ray PARAMETER: absolute y = y_start + t
            crossings = np.sort(y_start + tt[hit])
            # a ray crossing a SHARED mesh edge (quad diagonal, ring
            # border) is reported by BOTH adjacent triangles; merging
            # crossings inside the tolerance restores the parity walk
            merged: list[float] = []
            for c in crossings:
                if not merged or c - merged[-1] > tol:
                    merged.append(float(c))
            for k in range(len(merged) // 2):
                enter = max(merged[2 * k], y0)
                exit_ = min(merged[2 * k + 1], y1)
                if exit_ > enter:
                    total += exit_ - enter
    return total * dx * dz


# ---------------------------------------------------------------------------
# the assembly
# ---------------------------------------------------------------------------


def _resolved_bounds(
    comp: Compartment, lpp: float, beam: float, depth: float,
) -> dict[str, float]:
    """Validated metre bounds of one compartment (y defaults full)."""
    where = f"compartment '{comp.name}'"
    y0 = 0.0 if comp.y0_m is None else float(comp.y0_m)
    y1 = beam / 2.0 if comp.y1_m is None else float(comp.y1_m)
    for field, value, lo, hi in (
            ("x0_m", comp.x0_m, 0.0, lpp), ("x1_m", comp.x1_m, 0.0, lpp),
            ("y0_m", y0, 0.0, beam / 2.0), ("y1_m", y1, 0.0, beam / 2.0),
            ("z0_m", comp.z0_m, 0.0, depth), ("z1_m", comp.z1_m, 0.0, depth)):
        if not math.isfinite(value) or not lo <= value <= hi:
            raise SpecValidationError(
                f"{where} {field}", value,
                f"{lo:g} <= {field} <= {hi:g}",
                "the compartment box must sit inside the moulded "
                "envelope of the registered hull (x from the AP, y "
                "from the centerline to half beam, z above keel); a "
                "bound outside it declares a compartment the hull "
                "does not have.")
    if not comp.x1_m > comp.x0_m:
        raise SpecValidationError(
            f"{where} x span", (comp.x0_m, comp.x1_m), "x0 < x1",
            "an empty longitudinal span covers no compartment.")
    if not y1 > y0:
        raise SpecValidationError(
            f"{where} y span", (y0, y1), "y0 < y1 (starboard slice)",
            "an empty transverse span covers no compartment; y runs "
            "from the centerline (0) to half beam.")
    if not comp.z1_m > comp.z0_m:
        raise SpecValidationError(
            f"{where} z span", (comp.z0_m, comp.z1_m), "z0 < z1",
            "an empty vertical span covers no compartment.")
    return {"x0_m": float(comp.x0_m), "x1_m": float(comp.x1_m),
            "y0_m": y0, "y1_m": y1,
            "z0_m": float(comp.z0_m), "z1_m": float(comp.z1_m)}


def _loft_layers(
    table: OffsetsTable, depth: float, subdivisions: int,
) -> tuple[np.ndarray, list, np.ndarray]:
    """The declared loft, three ways at once (shared by the capacity
    and loading paths): the closed mesh for the ray-column path, the
    whole ring layers for section reading, and each layer's x."""
    rings = _refined_rings(table, depth)
    stations = np.asarray(table.stations, dtype=float)
    verts, faces = _lofted_table_mesh(rings, stations, subdivisions)
    tri = verts[np.asarray(faces, dtype=int)]
    n_layers = (stations.size - 1) * subdivisions + 1
    m_pts = verts.shape[0] - 2
    if m_pts % n_layers:
        raise SpecValidationError(
            "loft mesh", verts.shape[0],
            "whole ring layers plus the two cap centres",
            "the lofted mesh layout does not match its own ring "
            "count - refusing beats sectioning a scrambled mesh.")
    m_pts //= n_layers
    sub_x = verts[::m_pts][:n_layers, 0].copy()
    sub_rings = [verts[s * m_pts:(s + 1) * m_pts, 1:]
                 for s in range(n_layers)]
    return tri, sub_rings, sub_x


def compartment_volumes(
    table: OffsetsTable,
    arrangement: Arrangement,
    *,
    depth_m: float | None = None,
    sounding_levels: int = _DEFAULT_LEVELS,
    subdivisions: int = 8,
    crosscheck_columns: int = _DEFAULT_COLUMNS,
) -> CompartmentReport:
    """Net capacity (volume / centroid / sounding table) of every
    declared compartment intersected with the hull (Stage 3.3).

    Args:
        table: offsets grid of the registered hull.
        arrangement: the declared compartment layout (task book or
            the default bulk-carrier scheme - the SAME compartment
            names the 2D schematic draws).
        depth_m: wall-sided closure height of the section rings;
            defaults to the deepest height any compartment reaches
            (declared: the rings extend wall-sided above the top
            tabulated waterline, the same approximation gz_curve and
            b2 make).  An EXPLICIT depth must cover the top row and
            every compartment top.
        sounding_levels: capacity-table rows per compartment, from
            the floor to the top of the box (>= 2).
        subdivisions: loft refinements for the path-B mesh (b2's
            declared value).
        crosscheck_columns: path-B midpoint columns per axis.

    Returns:
        :class:`CompartmentReport` - per compartment the mirrored net
        volume, centroid, fill ratio, the path-B cross-check figures,
        and the sounding table.

    Raises:
        SpecValidationError: bounds outside the moulded envelope,
            empty spans, a box that misses the hull entirely, levels
            below 2, an explicit depth below the geometry it must
            cover, or the path-B cross-check beyond the gate.
    """
    stations = np.asarray(table.stations, dtype=float)
    if stations.size < 2:
        raise SpecValidationError(
            "stations", stations.size, "at least 2 tabulated stations",
            "a single-station table has no longitudinal extent; no "
            "compartment volume can be integrated along it.")
    lpp = float(stations[-1])
    beam = float(table.beam)
    top_wl = float(np.max(table.waterlines))
    if not arrangement.compartments:
        raise SpecValidationError(
            "arrangement", arrangement.source,
            "at least one declared compartment",
            "a capacity report of zero compartments is an empty "
            "shell - refusing beats returning nothing.")
    if not isinstance(sounding_levels, int) or sounding_levels < 2:
        raise SpecValidationError(
            "sounding_levels", sounding_levels, "integer >= 2",
            "a capacity table needs at least the floor and the top "
            "row; fewer cannot show the level trend.")
    if not isinstance(crosscheck_columns, int) or crosscheck_columns < 2:
        raise SpecValidationError(
            "crosscheck_columns", crosscheck_columns, "integer >= 2",
            "the path-B midpoint grid needs at least one interval "
            "per axis; fewer cannot form columns.")
    if not isinstance(subdivisions, int) or subdivisions < 1:
        raise SpecValidationError(
            "subdivisions", subdivisions, "integer >= 1",
            "the loft needs at least one segment between tabulated "
            "stations; zero collapses the mesh.")
    z_top = max(float(c.z1_m) for c in arrangement.compartments)
    if depth_m is None:
        depth = max(top_wl, z_top)
    else:
        depth = float(depth_m)
        if not math.isfinite(depth) or depth < top_wl:
            raise SpecValidationError(
                "depth_m", depth_m,
                f">= the deepest tabulated waterline ({top_wl:.3f} m)",
                "the section rings run from the keel to the closure "
                "height; a depth below the top row would truncate the "
                "geometry the offsets carry.")
        if depth < z_top:
            raise SpecValidationError(
                "depth_m", depth_m, f">= the highest compartment top "
                f"({z_top:.3f} m)",
                "a compartment box reaching above the declared "
                "closure height would have its top silently shorn "
                "off - refusing beats under-reporting capacity.")

    tri, sub_rings, sub_x = _loft_layers(table, depth, subdivisions)

    built: list[CompartmentVolume] = []
    for comp in arrangement.compartments:
        b = _resolved_bounds(comp, lpp, beam, depth)
        x0, x1 = b["x0_m"], b["x1_m"]
        y0, y1 = b["y0_m"], b["y1_m"]
        z0, z1 = b["z0_m"], b["z1_m"]
        volume, cx, cy_slice, cz = _slice_volume(
            sub_rings, sub_x, x0, x1, y0, y1, z0, z1)
        if volume <= _EMPTY_VOLUME_M3:
            raise SpecValidationError(
                f"compartment '{comp.name}'", (x0, x1, y0, y1, z0, z1),
                "a box that intersects the hull interior",
                "the declared box misses the hull entirely (empty "
                "section slices at every station it spans); the hull "
                "has no such compartment.")
        volume_b = 2.0 * _path_b_volume(
            tri, beam, x0, x1, y0, y1, z0, z1, crosscheck_columns)
        rel = abs(volume - volume_b) / max(volume, 1e-12)
        if rel > _CROSSCHECK_REL_DIFF:
            raise SpecValidationError(
                "compartment two-path volume cross-check", rel,
                f"relative difference <= {_CROSSCHECK_REL_DIFF}",
                f"'{comp.name}': the section-Simpson path gives "
                f"{volume:.6f} m^3 and the lofted-mesh ray-column "
                f"path gives {volume_b:.6f} m^3 - they disagree "
                "beyond the gate; refusing rather than handing over "
                "an untrustworthy capacity.")
        box = 2.0 * (x1 - x0) * (y1 - y0) * (z1 - z0)
        levels = np.linspace(z0, z1, sounding_levels)
        sounding = []
        for level in levels:
            lv, lcx, lcy, lcz = _slice_volume(
                sub_rings, sub_x, x0, x1, y0, y1, z0, float(level))
            sounding.append(SoundingRow(
                level_m=float(level), volume_m3=lv, cx_m=lcx,
                cy_slice_m=lcy, cz_m=lcz))
        built.append(CompartmentVolume(
            name=comp.name, kind=comp.kind, bounds_m=b,
            volume_m3=float(volume), box_volume_m3=float(box),
            fill_ratio=float(volume / box),
            centroid_m={"x": float(cx), "y_slice": float(cy_slice),
                        "z": float(cz)},
            cross_check_volume_m3=float(volume_b),
            cross_check_rel_diff=float(rel),
            sounding=tuple(sounding)))
    total = sum(c.volume_m3 for c in built)
    return CompartmentReport(
        depth_m=float(depth),
        arrangement_source=arrangement.source,
        citation=arrangement.citation,
        compartments=tuple(built),
        total_volume_m3=float(total),
        path_a=("section rings clipped to the compartment box, "
                "piecewise-quadratic Bonjean curves integrated "
                "exactly along x"),
        path_b=("lofted-table mesh probed by transverse ray columns "
                "(midpoint x-z grid, exact y intervals)"),
        crosscheck_gate=float(_CROSSCHECK_REL_DIFF),
    )
