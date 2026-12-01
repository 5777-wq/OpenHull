"""Stage 3.5 - deterministic damage stability (lost buoyancy).

One or more declared compartments breach and FREE-FLOOD to the sea
waterline (the classical third-class compartment); the LOST-BUOYANCY
(fixed displacement) method holds the ship's displacement at the
intact condition's W and re-balances the ATTITUDE against the
effective buoyancy:

    V_eff = V_hull(below plane) - mu * V_flood(box ∩ hull ∩ below plane)
    B_eff = the same weighted difference of buoyancy centres

so the balance residual triple is the b2 triple with the effective
volume and centre.  Both the hull and the flood volumes integrate on
the SAME declared loft sub-station rings the capacity/loading chain
reads (the Stage 3.3 decision: short, high-curve compartments need
the loft, not the bare station areas), the flood integral exact at
each compartment's own x-bounds; path-B cross-checks gate the
converged equilibrium (the tetrahedron clip for the hull - b2's
proven verifier - and vertical ray columns for the flood, exact for
the tessellated mesh).

Deliverables per the Stage 3 plan: the damaged equilibrium, the
damage GZ curve at fixed displacement (trim pinned at the damaged
equilibrium's trim, DECLARED), the upright damaged initial stability
for SYMMETRIC damage (lost-buoyancy GM with the effective
waterplane; asymmetric damage skips it, declared), and the
DETERMINISTIC criteria check (whitelisted, AGENTS.md section 5,
Ship Theory vol. 1 book p.138): GM >= 0.05 m, heel <= 7 deg (one
compartment) / 12 deg (two or more), residual GZ >= 0.10 m with a
>= 15 deg positive range beyond equilibrium, area to the vanishing
angle >= 0.015 m-rad.  The down-flooding angle is not modelled - the
vanishing angle bounds the area (declared); the margin-line
criterion is reported as the residual freeboard to the deck line.

Declared v1 boundaries: DETERMINISTIC method only (the probabilistic
SOLAS 2009 s-factor is out of scope per the Stage 3 plan);
instantaneous flooding to the final equilibrium (the 20 deg
intermediate-stage heel limit applies to the un-balanced transient
and is out); the cargo in a flooded hold stays aboard (fixed W, the
classical convention); permeabilities default to the Table 6-1 kind
values with explicit overrides; the passenger GM formula set is out
(passenger-specific N1/N2/F1).  Damage sides: the arrangement's
mirroring convention makes every declared compartment the P+S pair,
so 'PS' is the default flooded space; 'S' (the declared starboard
slice alone - one wing tank of the pair) is offered for wing boxes
y0 > 0 ONLY and refused for full-beam boxes (a breached full-beam
space floods both sides).

Constitution provenance: computational geometry and balance iteration
on the whitelisted section machinery plus the section 5 damage
entry - no other empirical source.  Refusals carry the four elements
per section 6.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np

from .arrangement import Arrangement
from .attitude import _clip_volume
from .b2 import (
    _JAC_STEP,
    _STEP_CLAMP,
    _buoyancy_heel_trim,
    _lofted_table_mesh,
    _refined_rings,
    loft_ring_at,
)
from .compartments import (
    _EMPTY_VOLUME_M3,
    _loft_layers,
    _resolved_bounds,
    _slice_integral,
)
from .geometry import OffsetsTable
from .hydrostatics import simpson
from .loading import ConditionSpec, LoadingResult, load_condition
from .spec import SpecValidationError
from .stability import _area_centroid, _clip_below_line

__all__ = [
    "DamagedCompartment",
    "DamageAttitude",
    "DamageReport",
    "damage_report",
    "permeability_for_kind",
    "parse_damage_spec",
]

#: Table 6-1 volume permeabilities (AGENTS.md section 5; Ship Theory
#: vol. 1 book p.127): declared kind -> permeability.  The
#: liquid-loading row is "0 or 0.95, whichever is worse" - the
#: checker takes 0.95 (the deeper case) and the caller may override.
_PERMEABILITY_BY_KIND = {
    "hold": 0.60,        # cargo, coal or stores spaces
    "machinery": 0.85,   # machinery spaces
    "peak": 0.95,        # liquid-loading spaces, the worse row
    "tank": 0.95,
    "void": 0.95,        # empty spaces flood like accommodation
}

#: deterministic criteria (AGENTS.md section 5; book p.138)
_GM_MIN_M = 0.05
_HEEL_ONE_COMP_DEG = 7.0
_HEEL_MULTI_DEG = 12.0
_RESIDUAL_GZ_MIN_M = 0.10
_RESIDUAL_RANGE_DEG = 15.0
_RESIDUAL_AREA_MIN_MRAD = 0.015

#: damage GZ curve sample angles, ABSOLUTE heel from upright (deg);
#: the reported curve runs them on the INJURY side (signed).  The
#: criteria windows are measured FROM the damaged equilibrium, so the
#: grid must reach far enough past it.  AMENDED 2026-12-01 (review
#: round): under the Eq.(3-4) balance the equilibrium heel itself can
#: reach 15 deg on a modest TCG, and the statutory window is 15 deg
#: BEYOND that equilibrium - the old 30-deg top made the
#: residual-range criterion a default-value FAIL by construction
#: (measured: equilibrium 15.08 deg -> max measurable 14.92 deg).
#: The default now runs to 45 deg.  DECLARED CAP: beyond this a
#: free-flooding damage's effective waterplane can thin until the
#: fixed displacement cannot float at the pinned trim (V_eff
#: decreasing with draft - the draft solve walks out of the span), so
#: the curve truncates there and reports ``curve_truncated_at_deg``;
#: the caller may pass its own angles.
_DEFAULT_GZ_ANGLES = (2.0, 5.0, 10.0, 15.0, 20.0, 25.0, 30.0, 35.0,
                      40.0, 45.0)
#: path-B cross-check gate (relative) - both paths read the declared
#: loft, so the residual is quadrature only (the 3.3 declaration)
_CROSSCHECK_REL_DIFF = 5e-3


@dataclass(frozen=True)
class DamagedCompartment:
    """One breached compartment: its declared name, an optional
    permeability override (the Table 6-1 kind value by default) and
    the flooded side ('PS' the mirrored pair by default; 'S' the
    declared starboard slice alone, wing boxes y0 > 0 only)."""

    compartment: str
    permeability: float | None = None
    side: str = "PS"


def permeability_for_kind(kind: str) -> float:
    """The Table 6-1 permeability of a declared compartment kind."""
    mu = _PERMEABILITY_BY_KIND.get(kind)
    if mu is None:
        raise SpecValidationError(
            "compartment kind", kind,
            f"one of {sorted(_PERMEABILITY_BY_KIND)}",
            "the Table 6-1 permeability maps the declared kinds; an "
            "unknown kind cannot take a default - declare an explicit "
            "permeability for this damage item.")
    return mu


def parse_damage_spec(spec: str) -> tuple[DamagedCompartment, ...]:
    """The CLI damage grammar: ``Name[=mu][@S]`` comma-separated
    (``@PS`` is the default and may be written)."""
    items: list[DamagedCompartment] = []
    for part in str(spec).split(","):
        token = part.strip()
        if not token:
            continue
        name, mu_raw, side = token, None, "PS"
        if "@" in token:
            name, side = token.rsplit("@", 1)
            side = side.strip().upper()
            if side not in ("S", "PS"):
                raise SpecValidationError(
                    "damage side", side, "S or PS",
                    "the flooded side is the starboard slice alone "
                    "(S, wing boxes only) or the mirrored pair (PS, "
                    "the default).")
        if "=" in name:
            name, mu_raw = name.split("=", 1)
        name = name.strip()
        if not name:
            raise SpecValidationError(
                "damage item", token, "Name[=mu][@S|PS]",
                "every damage item must name a declared compartment.")
        mu = None
        if mu_raw is not None:
            try:
                mu = float(mu_raw)
            except ValueError as error:
                raise SpecValidationError(
                    f"damage '{name}' permeability", mu_raw,
                    "a number in (0, 1]",
                    "the permeability scales the flood volume "
                    "(Table 6-1).") from error
        items.append(DamagedCompartment(
            compartment=name, permeability=mu, side=side))
    if not items:
        raise SpecValidationError(
            "damage", spec, "Name[=mu][@S|PS][,Name...]",
            "name at least one damaged compartment; an empty damage "
            "list is the intact ship, not a damage case.")
    return tuple(items)


@dataclass(frozen=True)
class DamageAttitude:
    """The converged damaged equilibrium (lost buoyancy)."""

    converged: bool
    iterations: int
    draft_mid_m: float
    trim_deg: float
    heel_deg: float
    draft_aft_m: float
    draft_fore_m: float
    volume_eff_m3: float
    xb_m: float
    yb_m: float
    zb_m: float
    flood_volume_m3: tuple[float, ...]
    crosscheck_hull_rel: float
    crosscheck_flood_rel: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "converged": bool(self.converged),
            "iterations": int(self.iterations),
            "draft_mid_m": float(self.draft_mid_m),
            "trim_deg": float(self.trim_deg),
            "heel_deg": float(self.heel_deg),
            "draft_aft_m": float(self.draft_aft_m),
            "draft_fore_m": float(self.draft_fore_m),
            "volume_eff_m3": float(self.volume_eff_m3),
            "xb_m": float(self.xb_m),
            "yb_m": float(self.yb_m),
            "zb_m": float(self.zb_m),
            "flood_volume_m3": [float(v) for v in self.flood_volume_m3],
            "crosscheck_hull_rel": float(self.crosscheck_hull_rel),
            "crosscheck_flood_rel": float(self.crosscheck_flood_rel),
        }


@dataclass(frozen=True)
class DamageReport:
    """The damaged condition: equilibrium, GZ curve, stability, checks."""

    condition_name: str
    fixed_displacement_t: float
    kg_m: float
    intact: LoadingResult
    damaged: DamageAttitude
    damages: tuple[dict[str, Any], ...]
    gz_angles_deg: tuple[float, ...]
    gz_m: tuple[float, ...]
    upright_gm_m: float | None
    upright_km_m: float | None
    residual_gz_max_m: float
    residual_range_deg: float
    residual_area_mrad: float
    checks: dict[str, Any]
    residual_freeboard_m: float
    curve_truncated_at_deg: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "condition": {
                "name": self.condition_name,
                "fixed_displacement_t": float(self.fixed_displacement_t),
                "kg_m": float(self.kg_m),
            },
            "intact_attitude": {
                "draft_mid_m": float(self.intact.attitude.draft_mid_m),
                "trim_deg": float(self.intact.attitude.trim_deg),
                "heel_deg": float(self.intact.attitude.heel_deg),
                "displacement_t": float(self.intact.displacement_t),
            },
            "damaged": self.damaged.to_dict(),
            "damages": [dict(d) for d in self.damages],
            "gz_curve": {
                "angles_deg": [float(a) for a in self.gz_angles_deg],
                "gz_m": [float(g) for g in self.gz_m],
                "trim_pinned_deg": float(self.damaged.trim_deg),
                "note": "fixed displacement, free-flooding "
                        "compartments, trim pinned at the damaged "
                        "equilibrium (declared)",
            },
            "upright_initial_stability": {
                "gm_m": (None if self.upright_gm_m is None
                         else float(self.upright_gm_m)),
                "km_m": (None if self.upright_km_m is None
                         else float(self.upright_km_m)),
                "kg_m": float(self.kg_m),
                "method": "lost buoyancy: effective KB and waterplane "
                          "at the upright damaged waterline",
            },
            "residual": {
                "gz_max_m": float(self.residual_gz_max_m),
                "range_deg": float(self.residual_range_deg),
                "area_mrad": float(self.residual_area_mrad),
                "curve_truncated_at_deg": (
                    None if self.curve_truncated_at_deg is None
                    else float(self.curve_truncated_at_deg)),
            },
            "checks": dict(self.checks),
            "residual_freeboard_m": float(self.residual_freeboard_m),
        }


# ---------------------------------------------------------------------------
# geometry: flood slices, path B, upright waterplane
# ---------------------------------------------------------------------------


def _clip_band(
    ring: list[tuple[float, float]], y_lo: float, y_hi: float,
    z0: float, z1: float,
) -> list[tuple[float, float]]:
    """Sutherland-Hodgman clip of a section ring to the band
    [y_lo, y_hi] x [z0, z1] - the y passes carry the band's own
    bounds, so a PORT band (negative y, the mirror of the declared
    starboard slice) clips as safely as a starboard one (each
    intersection stays one connected piece)."""
    ring = _clip_halfplane_y(ring, y_lo, +1.0)          # y >= y_lo
    ring = _clip_halfplane_y(ring, -y_hi, -1.0)         # y <= y_hi
    ring = _clip_halfplane_y(ring, z0, +1.0, z=True)    # z >= z0
    ring = _clip_halfplane_y(ring, -z1, -1.0, z=True)   # z <= z1
    return ring


def _clip_halfplane_y(
    ring: list[tuple[float, float]], bound: float, sign: float,
    z: bool = False,
) -> list[tuple[float, float]]:
    """One SH pass keeping sign*coord >= bound (coord = y or z)."""
    out: list[tuple[float, float]] = []
    n = len(ring)
    for k in range(n):
        py, pz = ring[k]
        qy, qz = ring[(k + 1) % n]
        if z:
            fp = sign * pz - bound
            fq = sign * qz - bound
        else:
            fp = sign * py - bound
            fq = sign * qy - bound
        if fp >= 0.0:
            out.append((py, pz))
            if fq < 0.0:
                r = fp / (fp - fq)
                out.append((py + (qy - py) * r, pz + (qz - pz) * r))
        elif fq >= 0.0:
            r = fp / (fp - fq)
            out.append((py + (qy - py) * r, pz + (qz - pz) * r))
    return out


def _flood_slice(
    ring: np.ndarray, y_lo: float, y_hi: float, z0: float, z1: float,
    z_line: float, tan_heel: float,
) -> tuple[float, float, float]:
    """(area, area*cy, area*cz) of ring ∩ box ∩ below-plane at one
    section (the plane is z = z_line + y*tan_heel); the box band may
    be the port mirror (negative y)."""
    below = _clip_below_line(
        [(float(y), float(z)) for y, z in ring], z_line, tan_heel)
    area, cy, cz = _area_centroid(
        _clip_band(below, y_lo, y_hi, z0, z1))
    return area, area * cy, area * cz


class _FloodSampler:
    """Per-box flood sampling with EXACT boundary nodes.

    The flood area curve of a compartment jumps at the box's x-bounds
    (full slice inside, zero outside); sampling only the sub-stations
    and interpolating the jump with a parabola smeared it over two
    spans (+0.8 % measured on a Series 60 hold - independent of the
    ray-column density, i.e. systematic).  The cure: sample the
    declared loft's ring function AT the bounds too (``loft_ring_at``,
    the same Catmull-Rom the mesh tessellates), so every span is
    interior-smooth and the piecewise-quadratic integral is honest."""

    def __init__(self, table_rings: list, stations: np.ndarray,
                 sub_rings: list, sub_x: np.ndarray,
                 boxes: list[tuple[float, float, float, float, float,
                                   float]]):
        self.sub_rings = sub_rings
        self.sub_x = sub_x
        self._table_rings = table_rings
        self._stations = stations
        self._samples = []       # per box: (nodes_x, nodes_rings, band)
        for x0, x1, y0, y1, z0, z1 in boxes:
            mask = (sub_x >= x0 - 1e-9) & (sub_x <= x1 + 1e-9)
            idx = np.where(mask)[0]
            nodes_x = [float(v) for v in sub_x[mask]]
            nodes_r = [sub_rings[i] for i in idx]
            if not nodes_x or nodes_x[0] > x0 + 1e-12:
                nodes_x.insert(0, float(x0))
                nodes_r.insert(0, loft_ring_at(table_rings, stations,
                                               float(x0)))
            if nodes_x[-1] < x1 - 1e-12:
                nodes_x.append(float(x1))
                nodes_r.append(loft_ring_at(table_rings, stations,
                                            float(x1)))
            self._samples.append(
                (np.asarray(nodes_x, dtype=float), nodes_r,
                 (y0, y1, z0, z1)))
        self._n = len(boxes)

    def sample(
        self, x_mid: float, t_mid: float, trim_deg: float,
        heel_deg: float, mus: list[float] | None = None,
    ) -> tuple[dict[str, float], list[dict[str, float]]]:
        """Raw flood totals and per-box moments below the plane; when
        ``mus`` is given the TOTALS come back mu-weighted (the per-box
        figures stay raw)."""
        t_trim = math.tan(math.radians(trim_deg))
        t_heel = math.tan(math.radians(heel_deg))
        keys = ("a", "mx", "my", "mz")
        totals = {k: 0.0 for k in keys}
        per: list[dict[str, float]] = []
        for nodes_x, nodes_r, (y0, y1, z0, z1) in self._samples:
            curves = {k: np.zeros(nodes_x.size) for k in keys}
            z_at = t_mid + (nodes_x - x_mid) * t_trim
            for i, ring in enumerate(nodes_r):
                area, my, mz = _flood_slice(
                    ring, y0, y1, z0, z1, float(z_at[i]), t_heel)
                curves["a"][i] = area
                curves["mx"][i] = area * float(nodes_x[i])
                curves["my"][i] = my
                curves["mz"][i] = mz
            iv = _slice_integral(nodes_x, curves, nodes_x[0],
                                 nodes_x[-1])
            per.append(iv)
        for j, iv in enumerate(per):
            w = 1.0 if mus is None else mus[j]
            for k in keys:
                totals[k] += w * iv[k]
        return totals, per


def _ray_intervals_z(
    tri: np.ndarray, x: float, y: float, z_lo: float, z_hi: float,
) -> list[tuple[float, float]]:
    """The hull's interior z-intervals at (x, y): vertical ray parity
    against the tessellated mesh, exact for it.  Shared-edge crossings
    merge inside a tolerance before pairing (the 3.3 lesson)."""
    v0 = tri[:, 0]
    e1 = tri[:, 1] - tri[:, 0]
    e2 = tri[:, 2] - tri[:, 0]
    # d = (0, 0, 1): h = d x e2 = (-e2y, e2x, 0)
    h = np.stack([-e2[:, 1], e2[:, 0], np.zeros(tri.shape[0])], axis=1)
    a = np.einsum("ij,ij->i", e1, h)
    live = np.abs(a) > 1e-12
    s = np.array([x, y, z_lo]) - v0
    q = np.cross(s, e1)
    with np.errstate(divide="ignore", invalid="ignore"):
        denom = np.where(live, a, 1.0)
        u = np.where(live, np.einsum("ij,ij->i", s, h) / denom, -1.0)
        tt = np.where(live, np.einsum("ij,ij->i", e2, q) / denom, -1.0)
        vv = np.where(live, q[:, 2] / denom, -1.0)      # d . q = q_z
    span = z_hi - z_lo
    eps = 1e-9 * max(1.0, span)
    hit = (live & (u >= 0.0) & (vv >= 0.0) & (u + vv <= 1.0)
           & (tt > eps) & (tt < span - eps))
    crossings = np.sort(z_lo + tt[hit])
    merged: list[float] = []
    tol = 1e-6 * max(1.0, span)
    for c in crossings:
        if not merged or c - merged[-1] > tol:
            merged.append(float(c))
    return [(merged[2 * k], merged[2 * k + 1])
            for k in range(len(merged) // 2)]


def _path_b_flood_box(
    tri: np.ndarray, x0: float, x1: float, y0: float, y1: float,
    z0: float, z1: float, x_mid: float, t_mid: float, t_trim: float,
    t_heel: float, columns: int,
) -> float:
    """Path-B flood volume of ONE box: (box ∩ hull ∩ below-plane) by a
    midpoint grid of vertical ray columns - the column at (x, y) is
    flooded from the hull's entry down to min(z1, plane(x, y)), the
    interval lengths EXACT for the tessellated mesh."""
    keep = ((tri[:, :, 0].max(axis=1) >= x0)
            & (tri[:, :, 0].min(axis=1) <= x1)
            & (tri[:, :, 1].max(axis=1) >= y0)
            & (tri[:, :, 1].min(axis=1) <= y1))
    t = tri[keep]
    if t.shape[0] == 0:
        return 0.0
    n = max(int(columns), 2)
    xs = np.linspace(x0, x1, n + 1)
    xs = 0.5 * (xs[:-1] + xs[1:])
    ys = np.linspace(y0, y1, n + 1)
    ys = 0.5 * (ys[:-1] + ys[1:])
    dx, dy = (x1 - x0) / n, (y1 - y0) / n
    # the ray must CLEAR the hull's highest point (the deck): a top
    # bound derived from the waterline alone stops mid-hull on a
    # light, high-freeboard ship - the ray then crosses the shell
    # once (odd parity) and the compartment reads EMPTY
    z_hi = max(float(t[:, :, 2].max()), float(z1)) + 1.0
    z_lo = -1.0
    total = 0.0
    for x in xs:
        for y in ys:
            top = min(z1, t_mid + (float(x) - x_mid) * t_trim
                      + float(y) * t_heel)
            if top <= z0:
                continue
            for enter, exit_ in _ray_intervals_z(t, float(x), float(y),
                                                 z_lo, z_hi):
                lo = max(enter, z0)
                hi = min(exit_, top)
                if hi > lo:
                    total += hi - lo
    return total * dx * dy


def _upright_waterplane_gm(
    sampler: "_FloodSampler", mus: list[float], t_mid: float,
    trim_deg: float, x_mid: float, v_eff: float, kg_m: float,
) -> tuple[float, float]:
    """Lost-buoyancy initial GM at the upright damaged waterline
    (SYMMETRIC 'PS' damage only - the sampler's boxes carry both
    mirrored bands): effective KB from the mu-weighted flood clip,
    effective transverse inertia from the remaining waterplane, BMT =
    I_T,eff / V_eff, GM = KB + BMT - KG.

    Two declared rules on the waterplane loss (the review round's
    measured corrections):
    * a box only removes waterplane where the LOCAL waterline lies
      inside its [z0, z1] - a flooded double bottom BELOW the
      waterline keeps the surface intact (removing it measured a GM
      3x too low);
    * the removed second moment is scaled by the box's mu - cargo
      spaces leave 40 % of the surface open at mu = 0.6 (removing the
      full band measured -17 %), and mu = 0 removes nothing at all.
    The sampler's own nodes carry the box x-bounds, so the span
    limits are exact (the 3.5 boundary-node lesson)."""
    sub_x = sampler.sub_x
    t_trim = math.tan(math.radians(trim_deg))
    z_at = t_mid + (sub_x - x_mid) * t_trim
    dx = float(sub_x[1] - sub_x[0])
    n = sub_x.size
    totals, _per = sampler.sample(x_mid, t_mid, trim_deg, 0.0, mus=mus)
    flood_v = totals["a"]
    flood_moment = totals["mz"]
    areas = np.empty(n)
    mz = np.empty(n)
    for i, ring in enumerate(sampler.sub_rings):
        below = _clip_below_line(
            [(float(y), float(z)) for y, z in ring],
            float(z_at[i]), 0.0)
        area, _cy, cz = _area_centroid(below)
        areas[i] = area
        mz[i] = area * cz
    volume = simpson(areas, dx)
    kb_eff = (simpson(mz, dx) - flood_moment) \
        / max(volume - flood_v, 1e-12)
    # effective waterplane: the starboard second moment of the
    # remaining surface, Simpson over ONE node grid that carries both
    # the sub-stations AND every box x-bound (exact span limits).
    cuts_of = []
    for j, (nodes_x, _nodes_r, (y0, y1, z0, z1)) in enumerate(
            sampler._samples):
        cuts_of.append((float(nodes_x[0]), float(nodes_x[-1]),
                        (y0, y1, z0, z1), mus[j]))
    bounds = {float(v) for v in sub_x}
    for x0, x1, _band, _mu in cuts_of:
        bounds.add(x0)
        bounds.add(x1)
    grid = np.asarray(sorted(bounds), dtype=float)
    m2 = np.zeros(grid.size)
    for i, x in enumerate(grid):
        level = t_mid + (x - x_mid) * t_trim
        ring = loft_ring_at(sampler._table_rings, sampler._stations,
                            float(x))
        rn = ring.shape[0]
        crossings = []
        for k in range(rn):
            py, pz = float(ring[k, 0]), float(ring[k, 1])
            qy, qz = (float(ring[(k + 1) % rn, 0]),
                      float(ring[(k + 1) % rn, 1]))
            if (pz - level) * (qz - level) < 0.0:
                r = (level - pz) / (qz - pz)
                crossings.append(py + (qy - py) * r)
            elif pz == level:
                crossings.append(py)      # the node case (3.4 lesson)
        y_s = max(crossings, default=0.0)
        if y_s <= 0.0:
            continue
        # only boxes whose z-band CONTAINS this local waterline
        # swallow surface here, and only by their mu share
        weighted = []
        for x0, x1, (y0, y1, z0, z1), mu in cuts_of:
            if not x0 - 1e-9 <= x <= x1 + 1e-9:
                continue
            if not z0 - 1e-9 <= level <= z1 + 1e-9:
                continue
            # the waterplane integral runs over the STARBOARD half
            # y in [0, y_s]; a mirrored (port) box removes nothing
            # there - only the boxes intersecting [0, y_s] count
            a = max(min(y0, y_s), 0.0)
            b = min(y1, y_s)
            if b > a:
                weighted.append((a, b, mu))
        # second moment: full band minus the mu-weighted swallowed
        # pieces, plus the open remainder's own share handled by the
        # segment walk below (exact partition)
        full = y_s ** 3 / 3.0
        lost_second = sum(
            mu * (b ** 3 - a ** 3) / 3.0 for a, b, mu in weighted)
        m2[i] = max(full - lost_second, 0.0)
    inertia = 2.0 * _slice_integral(
        grid, {"i": m2}, float(grid[0]), float(grid[-1]))["i"]
    km_eff = kb_eff + inertia / max(v_eff, 1e-12)
    return km_eff - kg_m, km_eff


# ---------------------------------------------------------------------------
# the balance
# ---------------------------------------------------------------------------


def _damage_newton(
    sampler: "_FloodSampler", mus: list[float], x_mid: float,
    displacement_t: float, lcg_m: float, tcg_m: float, kg_m: float,
    density: float, lpp: float, beam: float, depth: float,
    seed: tuple[float, float, float], max_iterations: int,
) -> tuple[DamageAttitude, dict]:
    """Damped Newton on (T_mid, trim, heel) with the effective
    buoyancy (b2's step sizes and clamps).

    The transverse residual is Eq.(3-4) of Ship Theory vol. 1 in full
    (b2 was amended 2026-12-01 for the same reason): at a heeled
    attitude the effective buoyancy centre must satisfy
    ``y_B - y_G = (z_G - z_B) tan(heel)`` with the weight's (y_G, z_G)
    = (TCG, KG), not merely ``y_B = TCG``."""

    def evaluate(u):
        t_mid, trim, heel = float(u[0]), float(u[1]), float(u[2])
        v_hull, xb_h, yb_h, zb_h = _buoyancy_heel_trim(
            sampler.sub_rings, sampler.sub_x, x_mid, t_mid, trim, heel)
        totals, per = sampler.sample(x_mid, t_mid, trim, heel)
        lost = sum(m * p["a"] for m, p in zip(mus, per))
        lost_x = sum(m * p["mx"] for m, p in zip(mus, per))
        lost_y = sum(m * p["my"] for m, p in zip(mus, per))
        lost_z = sum(m * p["mz"] for m, p in zip(mus, per))
        if v_hull <= _EMPTY_VOLUME_M3 or v_hull - lost <= _EMPTY_VOLUME_M3:
            raise SpecValidationError(
                "trial displacement", v_hull - lost,
                "positive effective buoyancy",
                "the trial attitude sinks the effective hull (the "
                "flooded volume equals or exceeds the hull's below "
                "this waterline); the damage is beyond what this "
                "geometry can float.")
        v_eff = v_hull - lost
        x_eff = (v_hull * xb_h - lost_x) / v_eff
        y_eff = (v_hull * yb_h - lost_y) / v_eff
        z_eff = (v_hull * zb_h - lost_z) / v_eff
        rho_v = density * v_eff
        t_heel = math.tan(math.radians(heel))
        return {
            "r": np.array([(rho_v - displacement_t) / displacement_t,
                           (x_eff - lcg_m) / lpp,
                           ((y_eff - tcg_m)
                            - (kg_m - z_eff) * t_heel) / beam]),
            "u": (t_mid, trim, heel), "v_hull": v_hull,
            "v_flood": totals["a"], "v_eff": v_eff,
            "x_eff": x_eff, "y_eff": y_eff, "z_eff": z_eff,
            "per": per,
        }

    u = np.array(seed, dtype=float)
    r = evaluate(u)
    iterations_used = 0
    for step in range(1, max_iterations + 1):
        iterations_used = step
        if np.max(np.abs(r["r"])) <= 1e-4:
            break
        jac_cols = []
        for idx in (0, 1, 2):
            pert = u.copy()
            pert[idx] += _JAC_STEP[idx]
            jac_cols.append(
                (evaluate(pert)["r"] - r["r"]) / _JAC_STEP[idx])
        jac = np.array(jac_cols).T
        try:
            delta_free = np.linalg.lstsq(jac, -r["r"], rcond=None)[0]
        except np.linalg.LinAlgError as error:
            raise SpecValidationError(
                "damage Jacobian", str(error), "a solvable system",
                "the balance iteration hit a singular Jacobian at "
                "this damage; refusing beats wandering.") from error
        delta = np.zeros(3)
        delta[:] = np.clip(delta_free,
                           -np.array(_STEP_CLAMP),
                           np.array(_STEP_CLAMP))
        u = u + delta
        if not 0.0 < float(u[0]) < depth:
            raise SpecValidationError(
                "trial draft", float(u[0]),
                f"0 < T_mid < depth ({depth:.3f} m)",
                "the damage balance walked the trial waterline out of "
                "the wall-sided span; the damage likely sinks the "
                "ship past what this table expresses.")
        r = evaluate(u)
    else:
        raise RuntimeError(
            f"damage balance did not converge within {max_iterations} "
            f"iterations (last residuals {r['r'][0]:.3e}, "
            f"{r['r'][1]:.3e}, {r['r'][2]:.3e}).")
    t_mid, trim, heel = r["u"]
    if abs(heel) > 30.0:
        raise SpecValidationError(
            "converged damage heel", heel,
            "|heel| <= 30 deg (wall-sided band)",
            "the damaged equilibrium heels past the declared band; "
            "beyond it the wall-sided closure stops being the "
            "declared approximation.")
    t_aft = t_mid - math.tan(math.radians(trim)) * x_mid
    t_fore = t_mid + math.tan(math.radians(trim)) * (lpp - x_mid)
    attitude = DamageAttitude(
        converged=True, iterations=iterations_used, draft_mid_m=t_mid,
        trim_deg=trim, heel_deg=heel, draft_aft_m=t_aft,
        draft_fore_m=t_fore, volume_eff_m3=float(r["v_eff"]),
        xb_m=float(r["x_eff"]), yb_m=float(r["y_eff"]),
        zb_m=float(r["z_eff"]),
        flood_volume_m3=tuple(m * p["a"]
                              for m, p in zip(mus, r["per"])),
        crosscheck_hull_rel=0.0, crosscheck_flood_rel=0.0)
    return attitude, r


def _solve_draft(
    sampler: "_FloodSampler", mus: list[float], x_mid: float,
    displacement_t: float, density: float, depth: float,
    t_seed: float, trim_deg: float, heel_deg: float,
    max_iterations: int = 30,
) -> dict:
    """One-DOF draft solve at a pinned trim/heel: find T_mid with
    rho*V_eff(T) = W (the damage GZ curve's per-angle step)."""
    def evaluate(t_mid):
        v_hull, xb_h, yb_h, zb_h = _buoyancy_heel_trim(
            sampler.sub_rings, sampler.sub_x, x_mid, t_mid, trim_deg,
            heel_deg)
        totals, per = sampler.sample(x_mid, t_mid, trim_deg, heel_deg)
        lost = sum(m * p["a"] for m, p in zip(mus, per))
        lost_y = sum(m * p["my"] for m, p in zip(mus, per))
        lost_z = sum(m * p["mz"] for m, p in zip(mus, per))
        v_eff = v_hull - lost
        if v_eff <= _EMPTY_VOLUME_M3:
            raise SpecValidationError(
                "trial displacement", v_eff,
                "positive effective buoyancy",
                "the GZ-curve trial draft sinks the effective hull.")
        return {
            "t": t_mid,
            "r": density * v_eff - displacement_t,
            "v_eff": v_eff,
            "y_eff": (v_hull * yb_h - lost_y) / v_eff,
            "z_eff": (v_hull * zb_h - lost_z) / v_eff,
        }

    t = float(t_seed)
    state = evaluate(t)
    step = 0.05
    for _ in range(max_iterations):
        if abs(state["r"]) <= 1e-4 * displacement_t:
            break
        try:
            forward = evaluate(t + step)
            slope = (forward["r"] - state["r"]) / step      # d(rho V)/dT
        except SpecValidationError:
            # the +probe sank the hull - probe the other way
            back = evaluate(t - step)
            slope = (state["r"] - back["r"]) / step
        if abs(slope) < 1e-9:
            raise SpecValidationError(
                "GZ-curve draft solve", slope,
                "a floating waterline with positive waterplane area",
                "the draft iteration stalled: the effective "
                "waterplane area vanished at this damage.")
        # clamp the step: a big heel can thin the effective waterplane
        # and a bare secant would fling the waterline out of the span
        delta = max(min(-state["r"] / slope, 2.0), -2.0)
        t = t + delta
        if not 0.0 < t < depth:
            raise SpecValidationError(
                "trial draft", t,
                f"0 < T_mid < depth ({depth:.3f} m)",
                "the GZ-curve draft iteration walked the waterline "
                "out of the wall-sided span.")
        state = evaluate(t)
    else:
        raise RuntimeError(
            "damage GZ-curve draft solve did not converge within "
            f"{max_iterations} iterations (residual "
            f"{state['r']:.3e} t).")
    return state


# ---------------------------------------------------------------------------
# the assembly
# ---------------------------------------------------------------------------


def damage_report(
    table: OffsetsTable,
    arrangement: Arrangement,
    condition: ConditionSpec,
    damages: tuple[DamagedCompartment, ...],
    *,
    depth_m: float | None = None,
    sea_density: float = 1.025,
    gz_angles_deg: tuple[float, ...] | list[float] = _DEFAULT_GZ_ANGLES,
    sounding_levels: int = 21,
    subdivisions: int = 8,
    crosscheck_columns: int = 24,
    max_iterations: int = 40,
) -> DamageReport:
    """The deterministic damage case: assemble the intact condition
    (Stage 3.4), breach the declared compartments (lost buoyancy),
    re-balance, run the damage GZ curve and check the whitelisted
    deterministic criteria.

    Raises:
        SpecValidationError: any declared input out of range, an
            unknown or repeated damage name, an 'S' side on a
            full-beam box, a permeability outside (0, 1], a sinking
            trial, or a cross-check beyond the gate.
        RuntimeError: a balance fails to converge.
    """
    if not damages:
        raise SpecValidationError(
            "damage", damages, "at least one damaged compartment",
            "an empty damage list is the intact ship; name the "
            "breached compartments.")
    angles = tuple(float(a) for a in gz_angles_deg)
    if not angles:
        raise SpecValidationError(
            "gz_angles_deg", angles, "at least one angle",
            "the damage GZ curve needs angles to run.")
    for a in angles:
        if not math.isfinite(a) or not 0.0 <= a <= 80.0:
            raise SpecValidationError(
                "gz_angles_deg", a, "0 <= angle <= 80 deg",
                "the damage GZ curve runs inside the wall-sided "
                "domain.")
    angles = tuple(sorted(angles))

    intact = load_condition(
        table, arrangement, condition, depth_m=depth_m,
        sea_density=sea_density, sounding_levels=sounding_levels,
        subdivisions=subdivisions, crosscheck_columns=crosscheck_columns)
    w_t = intact.displacement_t
    lcg = intact.lcg_m
    tcg = intact.tcg_m
    kg = intact.vcg_m

    stations = np.asarray(table.stations, dtype=float)
    lpp = float(stations[-1])
    beam = float(table.beam)
    top_wl = float(np.max(table.waterlines))
    x_mid = 0.5 * lpp
    by_name = {c.name: c for c in arrangement.compartments}

    z_top = max((float(c.z1_m) for c in arrangement.compartments),
                default=0.0)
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
                "depth_m", depth_m,
                f">= the highest compartment top ({z_top:.3f} m)",
                "a compartment box reaching above the declared "
                "closure height would have its top silently shorn "
                "off - refusing beats under-reporting the damage.")

    boxes: list[tuple[float, float, float, float, float, float]] = []
    mus: list[float] = []
    comp_mus: list[float] = []
    box_bounds: list[dict] = []
    names: list[str] = []
    seen: set[str] = set()
    for item in damages:
        comp = by_name.get(item.compartment)
        if comp is None:
            declared = ", ".join(by_name) or "(none declared)"
            raise SpecValidationError(
                "damage.compartment", item.compartment,
                f"one of the declared compartments ({declared})",
                f"no compartment is declared under "
                f"'{item.compartment}'; a damage case can only "
                "breach a compartment the arrangement declares.")
        if item.compartment in seen:
            raise SpecValidationError(
                "damage", item.compartment,
                "each compartment damaged once",
                f"'{item.compartment}' appears twice in the damage "
                "list; a single breach floods it once.")
        seen.add(item.compartment)
        mu = (permeability_for_kind(comp.kind)
              if item.permeability is None else item.permeability)
        if not math.isfinite(mu) or not 0.0 <= mu <= 1.0:
            raise SpecValidationError(
                f"damage '{item.compartment}' permeability", mu,
                "0 <= mu <= 1",
                "the permeability scales the flood volume (Table "
                "6-1); mu = 0 is the already-full liquid space (the "
                "table's liquid row floods nothing), mu = 1 floods "
                "fully; outside [0, 1] is unphysical.")
        b = _resolved_bounds(comp, lpp, beam, depth)
        if item.side == "S" and b["y0_m"] <= 1e-9:
            raise SpecValidationError(
                f"damage '{item.compartment}' side", item.side,
                "PS for a full-beam box",
                "a compartment whose box reaches the centreline "
                "floods BOTH sides when breached; the one-side "
                "damage 'S' is only meaningful for a wing box "
                "(y0 > 0).")
        if item.side == "PS":
            boxes.append((b["x0_m"], b["x1_m"],
                          b["y0_m"], b["y1_m"], b["z0_m"], b["z1_m"]))
            boxes.append((b["x0_m"], b["x1_m"],
                          -b["y1_m"], -b["y0_m"], b["z0_m"], b["z1_m"]))
            mus.extend([mu, mu])     # both mirrored boxes share mu
        else:
            boxes.append((b["x0_m"], b["x1_m"],
                          b["y0_m"], b["y1_m"], b["z0_m"], b["z1_m"]))
            mus.append(mu)
        comp_mus.append(mu)
        names.append(comp.name)
        box_bounds.append(b)

    tri, sub_rings, sub_x = _loft_layers(table, depth, subdivisions)
    table_rings = _refined_rings(table, depth)
    verts, faces = _lofted_table_mesh(table_rings, stations, subdivisions)
    sampler = _FloodSampler(table_rings, stations, sub_rings, sub_x,
                            boxes)

    seed = (intact.attitude.draft_mid_m, intact.attitude.trim_deg,
            intact.attitude.heel_deg)
    attitude, state = _damage_newton(
        sampler, mus, x_mid, w_t, lcg, tcg, kg, sea_density, lpp, beam,
        depth, seed, max_iterations)

    # ---- path-B cross-checks at the converged attitude ----
    t_mid, trim_deg, heel_deg = state["u"]
    t_trim = math.tan(math.radians(trim_deg))
    t_heel = math.tan(math.radians(heel_deg))
    plane = (-t_trim, -t_heel, 1.0, t_trim * x_mid - t_mid)
    v_hull_b, _centre, _audit = _clip_volume(verts, faces, plane)
    rel_hull = abs(state["v_hull"] - v_hull_b) / max(state["v_hull"], 1e-12)
    if rel_hull > _CROSSCHECK_REL_DIFF:
        raise SpecValidationError(
            "damage hull two-path cross-check", rel_hull,
            f"relative difference <= {_CROSSCHECK_REL_DIFF}",
            f"the section path gives {state['v_hull']:.6f} m^3 and "
            f"the lofted-mesh tetrahedron path gives {v_hull_b:.6f} "
            "m^3 below the damaged waterline - refusing an "
            "untrustworthy balance.")
    worst_flood = 0.0
    cursor = 0        # boxes arrive in PS pairs; one check per box
    for item in damages:
        sides = 2 if item.side == "PS" else 1
        for _ in range(sides):
            band = boxes[cursor]
            v_a = state["per"][cursor]["a"]     # pre-mu slice volume
            cursor += 1
            if v_a <= _EMPTY_VOLUME_M3:
                continue
            v_b = _path_b_flood_box(
                tri, band[0], band[1], band[2], band[3],
                band[4], band[5], x_mid, t_mid, t_trim, t_heel,
                crosscheck_columns)
            rel = abs(v_a - v_b) / max(v_a, 1e-12)
            worst_flood = max(worst_flood, rel)
    if worst_flood > _CROSSCHECK_REL_DIFF:
        raise SpecValidationError(
            "damage flood two-path cross-check", worst_flood,
            f"relative difference <= {_CROSSCHECK_REL_DIFF}",
            "the section path and the ray-column path disagree on a "
            "compartment's flood volume beyond the gate - refusing "
            "an untrustworthy balance.")
    attitude = DamageAttitude(
        converged=True, iterations=attitude.iterations,
        draft_mid_m=attitude.draft_mid_m, trim_deg=attitude.trim_deg,
        heel_deg=attitude.heel_deg, draft_aft_m=attitude.draft_aft_m,
        draft_fore_m=attitude.draft_fore_m,
        volume_eff_m3=attitude.volume_eff_m3, xb_m=attitude.xb_m,
        yb_m=attitude.yb_m, zb_m=attitude.zb_m,
        flood_volume_m3=attitude.flood_volume_m3,
        crosscheck_hull_rel=rel_hull, crosscheck_flood_rel=worst_flood)

    if attitude.draft_mid_m > top_wl:
        raise SpecValidationError(
            "damaged draft", attitude.draft_mid_m,
            f"<= the deepest tabulated waterline ({top_wl:.3f} m)",
            "the damaged ship floats deeper than the hydrostatic "
            "table carries - the damage sinks the condition past "
            "what this table expresses.")

    # ---- damage GZ curve at fixed displacement ----
    # DECLARED (review round, amended 2026-12-01): the curve follows
    # the SIDE OF THE INJURY - a port heel (negative) is assessed
    # toward MORE port heel (the capsizing direction), not back toward
    # starboard.  Angles are reported SIGNED (the physical heel they
    # were computed at); the ARMS are reported in the residual-stability
    # convention: positive = restoring arm measured along the injury
    # direction.  The signed Cartesian arm GZ = (y_B - y_G) cos(phi)
    # + (z_B - z_G) sin(phi) is an ODD-like function of the heel on a
    # symmetric ship (GZ(-phi) = -GZ(phi)), so a port-heeled case
    # carries NEGATIVE GZ values at its restoring side; the assessed
    # arm multiplies by heel_sign to put the restoring direction on
    # the positive axis (the review round measured the mirror cases
    # +TCG / -TCG returning opposite PASS/FAIL verdicts without it).
    # NOTE: with the Eq.(3-4) balance above, GZ at the equilibrium is
    # identically zero - the curve now starts ON its own zero.
    heel_sign = 1.0 if attitude.heel_deg >= 0.0 else -1.0
    gz_values = []
    gz_angles: list[float] = []
    curve_truncated_at: float | None = None
    for angle in angles:
        physical = heel_sign * angle
        try:
            st = _solve_draft(
                sampler, mus, x_mid, w_t, sea_density, depth,
                attitude.draft_mid_m, attitude.trim_deg, physical)
        except (SpecValidationError, RuntimeError):
            # DECLARED: past the angle where the effective hull can no
            # longer float the fixed displacement, the waterline does
            # not EXIST - that is the physical vanishing point (the
            # free-flooding hold has eaten the waterplane).  The curve
            # truncates there and reports it, never invents arms.
            curve_truncated_at = physical
            break
        arm_signed = (
            (st["y_eff"] - tcg) * math.cos(math.radians(physical))
            + (st["z_eff"] - kg) * math.sin(math.radians(physical)))
        gz_values.append(heel_sign * arm_signed)
        gz_angles.append(physical)

    # ---- upright initial stability (symmetric damage only) ----
    symmetric = all(item.side != "S" for item in damages)
    if symmetric:
        gm, km = _upright_waterplane_gm(
            sampler, mus, attitude.draft_mid_m,
            attitude.trim_deg, x_mid, attitude.volume_eff_m3, kg)
    else:
        gm = km = None

    # ---- criteria checks (whitelisted book p.138 set) ----
    heel_limit = (_HEEL_ONE_COMP_DEG if len(names) == 1
                  else _HEEL_MULTI_DEG)
    checks: dict[str, Any] = {
        "heel": {
            "limit_deg": heel_limit,
            "measured_deg": abs(attitude.heel_deg),
            "verdict": ("PASS" if abs(attitude.heel_deg) <= heel_limit
                        else "FAIL"),
        },
    }
    if gm is not None:
        checks["gm"] = {
            "limit_m": _GM_MIN_M, "measured_m": float(gm),
            "verdict": "PASS" if gm >= _GM_MIN_M else "FAIL",
        }
    else:
        checks["gm"] = {
            "skipped": True,
            "reason": "asymmetric ('S') damage: the upright "
                      "lost-buoyancy GM is declared symmetric-only "
                      "in v1",
        }
    # the curve now carries SIGNED physical heel (the injury side);
    # every window below reads the ANGLE ALONG THE INJURY - the
    # signed distance from the damaged equilibrium
    def along(a: float) -> float:
        return (a - attitude.heel_deg) * heel_sign

    beyond = sorted((along(a), g) for a, g in zip(gz_angles, gz_values)
                    if along(a) > 0.0)
    residual_max = 0.0
    positive_range = 0.0
    area_mrad = 0.0
    range_truncated = False
    if beyond:
        window = [g for d, g in beyond if d <= _RESIDUAL_RANGE_DEG]
        residual_max = max(window) if window else beyond[0][1]
        # the positive range and the vanishing crossing (linear scan
        # with the equilibrium as the (0, 0) anchor point)
        pd, pg = 0.0, 0.0
        vanishing = None
        for d, g in beyond:
            if g <= 0.0 and pg > 0.0:
                vanishing = pd + (d - pd) * pg / (pg - g)
                break
            pd, pg = d, max(g, 0.0)
        positive_range = vanishing if vanishing is not None else pd
        # HONESTY (2026-12-01 review round): when the curve never
        # vanishes inside the sampled grid, the reported range is the
        # GRID EDGE, not a measured down-flooding point - flag it so a
        # PASS at the edge is not read as a physical result.
        range_truncated = vanishing is None and (
            not beyond or beyond[-1][1] > 0.0)
        # area to the vanishing angle (trapezoid, deg -> rad)
        nodes = [(0.0, 0.0)]
        for d, g in beyond:
            nodes.append((d, max(g, 0.0)))
            if vanishing is not None and d >= vanishing:
                break
        if vanishing is not None:
            nodes.append((vanishing, 0.0))
        nodes = sorted(set(nodes))
        area_mrad = sum(
            0.5 * (g0 + g1) * math.radians(d1 - d0)
            for (d0, g0), (d1, g1) in zip(nodes, nodes[1:]))
    checks["residual_gz"] = {
        "limit_m": _RESIDUAL_GZ_MIN_M, "measured_m": residual_max,
        "verdict": ("PASS" if residual_max >= _RESIDUAL_GZ_MIN_M
                    else "FAIL"),
    }
    checks["residual_range"] = {
        "limit_deg": _RESIDUAL_RANGE_DEG, "measured_deg": positive_range,
        "verdict": ("PASS" if positive_range >= _RESIDUAL_RANGE_DEG
                    else "FAIL"),
        "range_truncated_at_grid_edge": bool(range_truncated),
    }
    checks["residual_area"] = {
        "limit_mrad": _RESIDUAL_AREA_MIN_MRAD, "measured_mrad": area_mrad,
        "verdict": ("PASS" if area_mrad >= _RESIDUAL_AREA_MIN_MRAD
                    else "FAIL"),
    }

    # residual freeboard to the deck line (context figure for the
    # margin-line criterion, declared out as a curve).  DECLARED: the
    # MINIMUM over BOTH deck edges - a heeled ship drowns the LOW
    # side, so measuring the raised (+y) edge alone overstates the
    # margin (the review round measured ~1 m on a 7 deg port heel).
    freeboards = []
    for i, ring in enumerate(sub_rings):
        y_deck = max(abs(float(ring[k, 0]))
                     for k in range(ring.shape[0]))
        z_line = (attitude.draft_mid_m
                  + (float(sub_x[i]) - x_mid) * t_trim)
        freeboards.append(depth - z_line - y_deck * abs(t_heel))

    return DamageReport(
        condition_name=condition.name,
        fixed_displacement_t=float(w_t),
        kg_m=float(kg),
        intact=intact,
        damaged=attitude,
        damages=tuple(
            {"compartment": item.compartment,
             "permeability": float(
                 mu if mu is not None
                 else permeability_for_kind(
                     by_name[item.compartment].kind)),
             "side": item.side,
             "bounds_m": {k: b[k] for k in
                          ("x0_m", "x1_m", "y0_m", "y1_m",
                           "z0_m", "z1_m")}}
            for item, mu, b in zip(damages,
                                   [item.permeability for item in damages],
                                   box_bounds)),
        gz_angles_deg=tuple(gz_angles),
        gz_m=tuple(gz_values),
        upright_gm_m=gm,
        upright_km_m=km,
        residual_gz_max_m=residual_max,
        residual_range_deg=positive_range,
        residual_area_mrad=area_mrad,
        checks=checks,
        residual_freeboard_m=min(freeboards),
        curve_truncated_at_deg=curve_truncated_at,
    )
