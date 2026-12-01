"""Stage 3.4 - standard loading conditions.

A loading condition = the DECLARED lightship (weight + centre, from
the task book or the condition file) + a list of load items, each
referencing a declared compartment with a fill ratio and a content
density.  The module assembles the condition (weighted conservation
of weight and centre), feeds the total to the Stage 3.1 B2 balance
for the floating attitude, and summarizes the initial stability with
the free-surface correction.

The chain rides the whitelisted machinery end to end:

- the fill level comes from the Stage 3.3 capacity machinery (the
  sounding table): fill_ratio -> target volume -> level by inverting
  the monotone capacity grid -> the EXACT volume/centroid of the
  liquid at that level (piecewise-exact on prismatic compartments);
- the free-surface inertia is the EXACT transverse second moment of
  the liquid surface (Simpson over the loft sub-stations of
  b^3/12 + b*(y_c - y_bar)^2, mirrored), fed into the whitelisted
  Eq. (4-38) correction sum(w1*i_x)/Delta via the existing Tank - no
  new stability formula, the moment just comes from real geometry;
- the attitude comes from b2_balance (draft + trim + heel);
  the initial-stability summary reads the even-keel hydrostatics at
  the balanced mid draft - the small-heel convention of loading
  computers, DECLARED (the attitude itself is reported from B2).

Declared v1 scope: load items are centreline-symmetric (the 3.3
mirroring convention - a wing box loads the P+S pair), so items carry
no TCG; an asymmetric load enters through the lightship's declared
TCG.  A full compartment has no free surface; an empty item is a
no-op (zero weight, no surface).

Constitution provenance: geometry and assembly on the whitelisted
chains - no empirical coefficients, no AGENTS.md section 5 entry.
Refusals carry the four elements per section 6.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np

from .arrangement import Arrangement, Compartment
from .b2 import B2Position, b2_balance
from .compartments import (
    _EMPTY_VOLUME_M3,
    _loft_layers,
    _resolved_bounds,
    _slice_integral,
    _slice_volume,
)
from .geometry import OffsetsTable
from .hydrostatics import hydrostatics_at
from .spec import SpecValidationError
from .stability import InitialStability, Tank, initial_stability

__all__ = [
    "LoadItem",
    "ConditionSpec",
    "LoadItemResult",
    "LoadingResult",
    "condition_from_dict",
    "load_condition",
]

#: content density default (seawater ballast), t/m^3
_DEFAULT_ITEM_DENSITY = 1.025
#: capacity-grid rows per compartment for the fill -> level inversion
_DEFAULT_TABLE_LEVELS = 21
#: read-back gate: the B2 balance must return exactly the assembled
#: weight (its declared volume tolerance is 1e-4 relative)
_READBACK_REL_DIFF = 1e-3


@dataclass(frozen=True)
class LoadItem:
    """One declared load: a compartment reference + fill + density."""

    compartment: str
    fill_ratio: float
    density_t_m3: float = _DEFAULT_ITEM_DENSITY


@dataclass(frozen=True)
class ConditionSpec:
    """The declared condition: lightship + load items.

    Lightship coordinates: LCG/VCG from the AP / keel, TCG positive
    to starboard (defaults 0 - an even-keel lightship)."""

    name: str
    lightship_weight_t: float
    lightship_lcg_m: float
    lightship_vcg_m: float
    lightship_tcg_m: float = 0.0
    items: tuple[LoadItem, ...] = ()


@dataclass(frozen=True)
class LoadItemResult:
    """One loaded item as computed: level, liquid weight and centre,
    and the free-surface inertia of its surface (0 when full/empty)."""

    compartment: str
    fill_ratio: float
    density_t_m3: float
    level_m: float
    volume_m3: float
    weight_t: float
    lcg_m: float
    vcg_m: float
    free_surface_ix_m4: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "compartment": self.compartment,
            "fill_ratio": float(self.fill_ratio),
            "density_t_m3": float(self.density_t_m3),
            "level_m": float(self.level_m),
            "volume_m3": float(self.volume_m3),
            "weight_t": float(self.weight_t),
            "lcg_m": float(self.lcg_m),
            "vcg_m": float(self.vcg_m),
            "free_surface_ix_m4": float(self.free_surface_ix_m4),
        }


@dataclass(frozen=True)
class LoadingResult:
    """The assembled condition, its B2 attitude and stability summary."""

    condition: ConditionSpec
    items: tuple[LoadItemResult, ...]
    displacement_t: float
    lcg_m: float
    tcg_m: float
    vcg_m: float
    attitude: B2Position
    stability: InitialStability
    readback_rel_diff: float
    lightship_share_t: float
    cargo_share_t: float

    def to_dict(self) -> dict[str, Any]:
        attitude = self.attitude.to_dict()
        attitude.pop("steps", None)     # the audit trail stays in-process
        return {
            "condition": {
                "name": self.condition.name,
                "lightship_weight_t": float(self.condition.lightship_weight_t),
                "lightship_lcg_m": float(self.condition.lightship_lcg_m),
                "lightship_vcg_m": float(self.condition.lightship_vcg_m),
                "lightship_tcg_m": float(self.condition.lightship_tcg_m),
            },
            "items": [i.to_dict() for i in self.items],
            "assembly": {
                "displacement_t": float(self.displacement_t),
                "lcg_m": float(self.lcg_m),
                "tcg_m": float(self.tcg_m),
                "vcg_m": float(self.vcg_m),
                "lightship_share_t": float(self.lightship_share_t),
                "cargo_share_t": float(self.cargo_share_t),
            },
            "attitude": attitude,
            "stability": self.stability.to_dict(),
            "readback_rel_diff": float(self.readback_rel_diff),
        }


def condition_from_dict(data: dict) -> ConditionSpec:
    """Read the light condition file: ``{condition: {name, lightship:
    {weight_t, lcg_m, vcg_m, [tcg_m]}, items: [{compartment,
    fill_ratio, [density_t_m3]}]}}`` - every key audited, nothing
    silently dropped."""
    block = data.get("condition")
    if not isinstance(block, dict):
        raise SpecValidationError(
            "condition", block,
            "a ``condition`` mapping (name, lightship, items)",
            "the condition file declares one loading condition under a "
            "``condition`` key; nothing was found there.")
    unknown = [k for k in block
               if k not in ("name", "lightship", "items")]
    if unknown:
        raise SpecValidationError(
            "condition keys", "; ".join(str(k) for k in unknown[:6]),
            "name / lightship / items",
            "the condition block carries only the name, the lightship "
            "declaration and the load items.")
    light = block.get("lightship")
    if not isinstance(light, dict):
        raise SpecValidationError(
            "lightship", light,
            "a mapping with weight_t, lcg_m, vcg_m",
            "the lightship is DECLARED input (weight + centre); the "
            "condition cannot assemble without it.")
    unknown = [k for k in light
               if k not in ("weight_t", "lcg_m", "vcg_m", "tcg_m")]
    if unknown:
        raise SpecValidationError(
            "lightship keys", "; ".join(str(k) for k in unknown[:6]),
            "weight_t / lcg_m / vcg_m / [tcg_m]",
            "the lightship declaration carries weight and centre "
            "only; deadweight items belong to ``items``.")
    for field_name in ("weight_t", "lcg_m", "vcg_m"):
        if light.get(field_name) is None:
            raise SpecValidationError(
                f"lightship.{field_name}", light.get(field_name),
                "a declared number",
                "the lightship needs its weight and centre declared "
                "explicitly - the chain never invents ship weight.")
    raw_items = block.get("items") or []
    if not isinstance(raw_items, list):
        raise SpecValidationError(
            "items", raw_items, "a list of load items",
            "load items are a list of {compartment, fill_ratio, "
            "[density_t_m3]} entries; omit the key for a bare "
            "lightship condition.")
    items = []
    for entry in raw_items:
        if not isinstance(entry, dict):
            raise SpecValidationError(
                "item", entry, "a mapping with compartment / fill_ratio",
                "each load item references a compartment by name with "
                "a fill ratio.")
        unknown = [k for k in entry
                   if k not in ("compartment", "fill_ratio",
                                "density_t_m3")]
        if unknown:
            raise SpecValidationError(
                "item keys", "; ".join(str(k) for k in unknown[:6]),
                "compartment / fill_ratio / [density_t_m3]",
                "an item names its compartment, fills it to a ratio "
                "and may declare the content density; nothing else.")
        name = entry.get("compartment")
        if not isinstance(name, str) or not name.strip():
            raise SpecValidationError(
                "item.compartment", name, "a non-empty compartment name",
                "the item must address one declared compartment by "
                "its exact name.")
        fill = entry.get("fill_ratio")
        if fill is None:
            raise SpecValidationError(
                "item.fill_ratio", fill, "0 <= fill <= 1",
                "the fill ratio states how much of the compartment's "
                "net volume the liquid occupies.")
        density = entry.get("density_t_m3")
        items.append(LoadItem(
            compartment=name,
            fill_ratio=float(fill),
            density_t_m3=(_DEFAULT_ITEM_DENSITY if density is None
                          else float(density)),
        ))
    return ConditionSpec(
        name=str(block.get("name") or "condition"),
        lightship_weight_t=float(light["weight_t"]),
        lightship_lcg_m=float(light["lcg_m"]),
        lightship_vcg_m=float(light["vcg_m"]),
        lightship_tcg_m=float(light.get("tcg_m") or 0.0),
        items=tuple(items),
    )


def _surface_chord(
    ring: np.ndarray, y0: float, y1: float, level: float,
) -> tuple[float, float]:
    """(width, centroid) of the liquid surface chord at ``level``
    within the y-band at one sub-station (0 when the section does not
    reach the band there).

    The wall-sided ring crosses the level once per side; the chord
    runs from the band floor y0 out to the section boundary (capped
    by y1) - the band edge itself is part of the free surface.
    """
    ys = []
    n = ring.shape[0]
    for k in range(n):
        py, pz = float(ring[k, 0]), float(ring[k, 1])
        qy, qz = float(ring[(k + 1) % n, 0]), float(ring[(k + 1) % n, 1])
        if (pz - level) * (qz - level) < 0.0:
            r = (level - pz) / (qz - pz)
            ys.append(py + (qy - py) * r)
        elif pz == level:
            # the level EXACTLY on a ring node (common: the capacity
            # grid rides the tabulated rows on prismatic fills) - the
            # node itself is the crossing; duplicates are harmless,
            # the chord reads only the outermost crossing
            ys.append(py)
    y_s = max(ys, default=0.0)          # the starboard boundary
    if y_s <= y0:
        return 0.0, 0.0
    width = min(y1, y_s) - y0
    return width, 0.5 * (y0 + min(y1, y_s))


def _free_surface_ix(
    sub_rings: list, sub_x: np.ndarray, x0: float, x1: float,
    y0: float, y1: float, level: float,
) -> float:
    """Exact transverse free-surface inertia i_x of the mirrored
    liquid surface, m^4: 2 * Simpson-exact integral of
    b^3/12 + b*y_c^2 along the loft sub-stations (b = the starboard
    chord width, y_c = its centroid FROM THE CENTRELINE).

    The factor 2 mirrors the slice; the combined surface's centroid
    sits ON the centreline by that very symmetry, so the classical
    centroidal-axis inertia IS the integral about y = 0 - no further
    parallel-axis shift.  Feeds the whitelisted Eq. (4-38) correction
    via a Tank.
    """
    n = sub_x.size
    inertia = np.empty(n)
    for i, ring in enumerate(sub_rings):
        b, y_c = _surface_chord(ring, y0, y1, level)
        inertia[i] = b**3 / 12.0 + b * y_c * y_c
    i_slice = _slice_integral(sub_x, {"i": inertia}, x0, x1)["i"]
    return 2.0 * i_slice


def _invert_level(
    levels: np.ndarray, volumes: np.ndarray, target: float,
    z0: float, z1: float,
) -> float:
    """Piecewise-linear inversion of the monotone capacity grid."""
    if target <= volumes[0]:
        return z0
    if target >= volumes[-1]:
        return z1
    k = int(np.searchsorted(volumes, target, side="left"))
    if volumes[k] == target:
        return float(levels[k])
    v_lo, v_hi = volumes[k - 1], volumes[k]
    frac = (target - v_lo) / (v_hi - v_lo)
    return float(levels[k - 1] + frac * (levels[k] - levels[k - 1]))


def load_condition(
    table: OffsetsTable,
    arrangement: Arrangement,
    condition: ConditionSpec,
    *,
    depth_m: float | None = None,
    sea_density: float = 1.025,
    sounding_levels: int = _DEFAULT_TABLE_LEVELS,
    subdivisions: int = 8,
    crosscheck_columns: int = 24,
    heel_band_deg: float = 30.0,
    max_iterations: int = 40,
) -> LoadingResult:
    """Assemble a loading condition, balance it with B2 and summarize
    the initial stability (Stage 3.4).

    Args:
        table: offsets grid of the registered hull.
        arrangement: the declared compartment layout (the items
            address its compartments by name).
        condition: the declared lightship + load items.
        depth_m: wall-sided closure height (3.3's rule: defaults to
            the deepest compartment top; an explicit depth must cover
            the top tabulated waterline and every compartment top).
        sea_density: water density the ship displaces, t/m^3.
        sounding_levels: capacity-grid rows per compartment for the
            fill -> level inversion.
        subdivisions / crosscheck_columns: 3.3's path parameters.
        heel_band_deg / max_iterations: passed to b2_balance.

    Returns:
        :class:`LoadingResult` - per item the level/weight/centre and
        free-surface inertia, the assembled totals, the B2 attitude,
        the corrected initial-stability summary and the read-back.

    Raises:
        SpecValidationError: any declared input out of range, an item
            naming an unknown compartment or repeating one, the
            balanced draft outside the tabulated hydrostatic range,
            or the B2 read-back beyond the declared gate.
        RuntimeError: the B2 balance fails to converge.
    """
    lpp = float(table.stations[-1])
    beam = float(table.beam)
    top_wl = float(np.max(table.waterlines))
    light_w = condition.lightship_weight_t
    if not math.isfinite(light_w) or light_w <= 0:
        raise SpecValidationError(
            "lightship.weight_t", light_w, "finite weight > 0",
            "the lightship is what the ship weighs EMPTY; a "
            "non-positive declaration cannot assemble a condition.")
    if not math.isfinite(condition.lightship_lcg_m) \
            or not 0.0 < condition.lightship_lcg_m < lpp:
        raise SpecValidationError(
            "lightship.lcg_m", condition.lightship_lcg_m,
            f"0 < LCG < Lpp ({lpp} m)",
            "the lightship centre sits on or outside the "
            "perpendiculars; no floatable attitude puts the buoyancy "
            "centre there.")
    if not math.isfinite(condition.lightship_vcg_m) \
            or condition.lightship_vcg_m <= 0:
        raise SpecValidationError(
            "lightship.vcg_m", condition.lightship_vcg_m,
            "finite KG > 0",
            "the lightship centre of gravity height is a positive "
            "coordinate above the keel; the initial-stability "
            "summary needs it.")
    if not math.isfinite(condition.lightship_tcg_m) \
            or abs(condition.lightship_tcg_m) >= beam / 2.0:
        raise SpecValidationError(
            "lightship.tcg_m", condition.lightship_tcg_m,
            f"|TCG| < B/2 ({beam / 2:.3f} m)",
            "the declared transverse centre sits outside the moulded "
            "beam; the ship cannot heel far enough to put the "
            "buoyancy centre under it.")
    if not math.isfinite(sea_density) or sea_density <= 0:
        raise SpecValidationError(
            "sea_density", sea_density, "finite density > 0",
            "the water density converts the buoyancy volume to the "
            "displaced mass.")
    by_name = {c.name: c for c in arrangement.compartments}
    seen: dict[str, Compartment] = {}
    for item in condition.items:
        if not math.isfinite(item.fill_ratio) \
                or not 0.0 <= item.fill_ratio <= 1.0:
            raise SpecValidationError(
                f"item '{item.compartment}'.fill_ratio", item.fill_ratio,
                "0 <= fill_ratio <= 1",
                "a fill above the net volume overfills the "
                "compartment; a negative fill is unphysical.")
        if not math.isfinite(item.density_t_m3) \
                or item.density_t_m3 <= 0:
            raise SpecValidationError(
                f"item '{item.compartment}'.density_t_m3",
                item.density_t_m3, "finite density > 0",
                "the content density converts the loaded volume to "
                "weight; non-positive densities carry no cargo.")
        comp = by_name.get(item.compartment)
        if comp is None:
            declared = ", ".join(by_name) or "(none declared)"
            raise SpecValidationError(
                "item.compartment", item.compartment,
                f"one of the declared compartments ({declared})",
                f"no compartment is declared under '{item.compartment}'; "
                "a load item can only fill a compartment the "
                "arrangement declares.")
        if item.compartment in seen:
            raise SpecValidationError(
                "items", item.compartment,
                "each compartment loaded by ONE item",
                f"'{item.compartment}' appears twice in the item "
                "list; split fills belong in the single item's fill "
                "ratio.")
        seen[item.compartment] = comp
    if not isinstance(sounding_levels, int) or sounding_levels < 2:
        raise SpecValidationError(
            "sounding_levels", sounding_levels, "integer >= 2",
            "the fill -> level inversion needs at least the floor "
            "and the top row of the capacity grid.")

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
                "off - refusing beats under-reporting capacity.")

    tri, sub_rings, sub_x = _loft_layers(table, depth, subdivisions)
    # the loading chain rides path A (3.3's ray-column path has
    # already cross-checked this same loft); tri is unpacked only to
    # keep the layer layout audited

    results: list[LoadItemResult] = []
    tanks: list[Tank] = []
    w_items = lcg_mom = vcg_mom = 0.0
    for item in condition.items:
        comp = seen[item.compartment]
        b = _resolved_bounds(comp, lpp, beam, depth)
        x0, x1 = b["x0_m"], b["x1_m"]
        y0, y1 = b["y0_m"], b["y1_m"]
        z0, z1 = b["z0_m"], b["z1_m"]
        volume_full = _slice_volume(
            sub_rings, sub_x, x0, x1, y0, y1, z0, z1)[0]
        if volume_full <= _EMPTY_VOLUME_M3:
            raise SpecValidationError(
                f"compartment '{comp.name}'", (x0, x1, y0, y1, z0, z1),
                "a box that intersects the hull interior",
                "the declared box misses the hull entirely; a load "
                "item cannot fill a compartment the hull does not "
                "have.")
        levels = np.linspace(z0, z1, sounding_levels)
        volumes = np.array([
            _slice_volume(sub_rings, sub_x, x0, x1, y0, y1, z0,
                          float(level))[0]
            for level in levels])
        level = _invert_level(levels, volumes,
                              item.fill_ratio * volume_full, z0, z1)
        volume, cx, _cy_slice, cz = _slice_volume(
            sub_rings, sub_x, x0, x1, y0, y1, z0, level)
        weight = item.density_t_m3 * volume
        i_x = 0.0
        if 0.0 < item.fill_ratio < 1.0 and volume > _EMPTY_VOLUME_M3:
            i_x = _free_surface_ix(sub_rings, sub_x, x0, x1,
                                   y0, y1, level)
            tanks.append(Tank(name=comp.name, i_x=i_x,
                              liquid_density=item.density_t_m3))
        if volume > _EMPTY_VOLUME_M3:
            w_items += weight
            lcg_mom += weight * cx
            vcg_mom += weight * cz
        results.append(LoadItemResult(
            compartment=comp.name,
            fill_ratio=float(item.fill_ratio),
            density_t_m3=float(item.density_t_m3),
            level_m=float(level),
            volume_m3=float(volume),
            weight_t=float(weight),
            lcg_m=float(cx),
            vcg_m=float(cz),
            free_surface_ix_m4=float(i_x),
        ))

    w_total = light_w + w_items
    lcg_total = (light_w * condition.lightship_lcg_m
                 + lcg_mom) / w_total
    # items are centreline-symmetric (the 3.3 mirroring convention):
    # they contribute no TCG; asymmetry enters via the lightship's
    # declared TCG
    tcg_total = condition.lightship_tcg_m
    vcg_total = (light_w * condition.lightship_vcg_m
                 + vcg_mom) / w_total

    attitude = b2_balance(
        table, displacement_t=w_total, lcg_m=lcg_total, tcg_m=tcg_total,
        kg_m=vcg_total, depth_m=depth, density=sea_density,
        heel_band_deg=heel_band_deg, max_iterations=max_iterations)
    if attitude.draft_mid_m > top_wl:
        raise SpecValidationError(
            "balanced draft", attitude.draft_mid_m,
            f"<= the deepest tabulated waterline ({top_wl:.3f} m)",
            "the condition floats deeper than the hydrostatic table "
            "carries; the initial-stability summary would silently "
            "extrapolate the even-keel curves - lighten the "
            "condition or extend the table.")
    readback = abs(attitude.volume_m3 * sea_density - w_total) / w_total
    if readback > _READBACK_REL_DIFF:
        raise SpecValidationError(
            "B2 read-back", readback,
            f"relative difference <= {_READBACK_REL_DIFF}",
            f"the balance returned {attitude.volume_m3:.6f} m^3 "
            f"(= {attitude.volume_m3 * sea_density:.3f} t in "
            f"{sea_density:.3f} t/m^3) but the condition assembles "
            f"{w_total:.3f} t - the displaced weight must equal the "
            "assembled weight by construction.")
    hydro = hydrostatics_at(table, attitude.draft_mid_m, sea_density)
    stability = initial_stability(hydro, kg=vcg_total, tanks=tuple(tanks))

    return LoadingResult(
        condition=condition,
        items=tuple(results),
        displacement_t=float(w_total),
        lcg_m=float(lcg_total),
        tcg_m=float(tcg_total),
        vcg_m=float(vcg_total),
        attitude=attitude,
        stability=stability,
        readback_rel_diff=float(readback),
        lightship_share_t=float(light_w),
        cargo_share_t=float(w_items),
    )
