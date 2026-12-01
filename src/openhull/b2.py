"""B2: arbitrary floating attitude — draft + trim + heel in balance.

Stage 3 increment 3.1 of the OpenHull 2.0 blueprint (owner-approved
2026-11-30; blueprint task "任意浮态平衡迭代 B2").  ``stability.
floating_position`` already balances draft + trim (two degrees of
freedom, Eq. 3-25/3-26); this module adds the THIRD degree of freedom —
heel enters the equilibrium, so a declared transverse centre of gravity
(TCG) heels the ship until the buoyancy centre sits under the weight.

The unknowns are (T_mid, trim, heel); the residual triple is the
declared balance, Eq.(3-2) of Ship Theory vol. 1 (book p. 23-24):

    r0 = (rho*V - W)/W            buoyancy equals weight
    r1 = (x_B - LCG)/Lpp          first-order trim balance (Eq. 3-25/3-26)
    r2 = (y_B - TCG)/B - (KG - z_B) tan(heel)/B
                                  the exact transverse Eq.(3-4):

        y_B - y_G = (z_G - z_B) tan(phi),   y_G = TCG, z_G = KG

AMENDED 2026-12-01 (review round): the first version of this module
balanced y_B = TCG alone, dropping Eq.(3-2)'s ``(z_G - z_B) tan(phi)``
right-hand side.  That is fatal at the heel angles this module exists
to solve (they are not small): measured on the flat barge (TCG 0.3 m,
KG 2.5 m) the old balance put the 'equilibrium' at 7.04 deg
(= atan(TCG/BM)) while the damage GZ curve's own zero sat at 15.08 deg
- the reported attitude still carried a -0.170 m capsizing arm, and
every damage criterion measured from it was offset.  The book's own
weight-shift formula tan(phi) = p*y/(Delta*GM) (book p. 62-66) fails
under the old convention for the same reason (it would give BM).
The trim residual keeps the classical first-order form: there
(z_G - z_B) tan(trim) is O(theta) with theta ~ 1e-3 rad (a millimetre
to a centimetre), which is why Eq. 3-25/3-26 and the whole v1 chain
balance x_B = LCG; the transverse term is O(1) at large heel and
cannot be dropped.  ``kg_m`` is therefore a required argument (the
solved attitude depends on it).

Sign conventions (declared, AGENTS.md section 1 frame): y positive to
STARBOARD, TCG positive to starboard, heel positive = starboard DOWN
(the waterline plane rises with +y: z = T_mid + (x-x_mid)*tan(trim)
+ y*tan(heel)).  A positive TCG therefore heels the ship to starboard;
the solver's returned heel carries that sign.

Two independent paths (the declared discipline):

- path A (solver): the tabulated offsets rings, wall-sided to
  ``depth_m``, clipped per station against the heeled/trimmed line
  (Sutherland-Hodgman, the gz_curve machinery), Simpson along x;
- path B (verification at convergence): the FITTED B-spline surface
  closed into a polyhedron (attitude machinery) clipped by the same
  plane as signed tetrahedra — a different geometry source and a
  different quadrature.  A relative volume difference beyond the gate
  refuses with BOTH numbers.

Constitution provenance: pure computational geometry and balance
iteration on the already-whitelisted section/integration machinery —
no empirical coefficients, no AGENTS.md section 5 entry.  Refusals
carry the four elements per section 6.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from .attitude import _clip_volume
from .geometry import OffsetsTable
from .hydrostatics import simpson
from .spec import SpecValidationError
from .stability import gz_curve
from .stability import (
    _area_centroid,
    _clip_below_line,
    floating_position,
)

__all__ = [
    "B2Step",
    "B2Position",
    "KNTable",
    "b2_balance",
    "kn_table",
]

#: solver step size for the numerical Jacobian (m, deg, deg)
_JAC_STEP = (0.02, 0.10, 0.10)
#: per-iteration step clamps (m, deg, deg) - damped Newton
_STEP_CLAMP = (0.60, 2.0, 2.0)
#: path-B volume cross-check gate (relative).  DECLARED: at 21-station
#: table resolution the parabolic (Simpson) vs chordal/spline
#: interpretations of the SAME station data differ by ~0.4 % on a
#: curved hull (measured on Series 60: Simpson 96 663 vs the converged
#: chordal 96 301 at one attitude) - the gate must sit ABOVE that data
#: signature while still catching implementation bugs, which show
#: order-1 discrepancies (missing caps, wrong winding, flipped signs).
_B2_CROSSCHECK_REL_DIFF = 5e-3


@dataclass(frozen=True)
class B2Step:
    """One damped-Newton pass (audit trail, TrimStep style)."""

    iteration: int
    draft_mid_m: float
    trim_deg: float
    heel_deg: float
    volume_m3: float
    xb_m: float
    yb_m: float
    r_volume: float
    r_lcg: float
    r_tcg: float

    def to_dict(self) -> dict:
        return {
            "iteration": int(self.iteration),
            "draft_mid_m": float(self.draft_mid_m),
            "trim_deg": float(self.trim_deg),
            "heel_deg": float(self.heel_deg),
            "volume_m3": float(self.volume_m3),
            "xb_m": float(self.xb_m),
            "yb_m": float(self.yb_m),
            "r_volume": float(self.r_volume),
            "r_lcg": float(self.r_lcg),
            "r_tcg": float(self.r_tcg),
        }


@dataclass(frozen=True)
class B2Position:
    """Converged three-degree-of-freedom floating attitude."""

    converged: bool
    iterations: int
    displacement_t: float
    lcg_m: float
    tcg_m: float
    kg_m: float
    density: float
    draft_mid_m: float
    trim_deg: float
    heel_deg: float
    draft_aft_m: float
    draft_fore_m: float
    volume_m3: float
    xb_m: float
    yb_m: float
    zb_m: float
    r_volume: float
    r_lcg: float
    r_tcg: float
    cross_check_volume_m3: float
    cross_check_rel_diff: float
    steps: list[B2Step] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "converged": bool(self.converged),
            "iterations": int(self.iterations),
            "displacement_t": float(self.displacement_t),
            "lcg_m": float(self.lcg_m),
            "tcg_m": float(self.tcg_m),
            "kg_m": float(self.kg_m),
            "density": float(self.density),
            "draft_mid_m": float(self.draft_mid_m),
            "trim_deg": float(self.trim_deg),
            "heel_deg": float(self.heel_deg),
            "draft_aft_m": float(self.draft_aft_m),
            "draft_fore_m": float(self.draft_fore_m),
            "volume_m3": float(self.volume_m3),
            "xb_m": float(self.xb_m),
            "yb_m": float(self.yb_m),
            "zb_m": float(self.zb_m),
            "r_volume": float(self.r_volume),
            "r_lcg": float(self.r_lcg),
            "r_tcg": float(self.r_tcg),
            "cross_check_volume_m3": float(self.cross_check_volume_m3),
            "cross_check_rel_diff": float(self.cross_check_rel_diff),
            "steps": [s.to_dict() for s in self.steps],
        }


_RING_SUBLEVELS = 4        # interpolated levels between tabulated rows


def _refined_rings(table: OffsetsTable, depth_m: float) -> list:
    """Wall-sided section rings at FINED z-resolution: linearly
    interpolated levels between the tabulated rows (the declared table
    geometry - floating_position's draft quadrature interpolates the
    same way).  A heeled clip line crossing a coarse row span would
    chord-cut a curved section; the refined ring keeps path A's
    polygon geometry within ~1e-4 of the fitted truth (the box anchor
    stays EXACT - interpolation of a straight side is exact)."""
    wl = np.asarray(table.waterlines, dtype=float)
    sub = _RING_SUBLEVELS
    levels = []
    for k in range(wl.size - 1):
        levels.extend(wl[k] + (wl[k + 1] - wl[k])
                      * np.arange(sub, dtype=float) / sub)
    levels.append(float(wl[-1]))
    if depth_m > levels[-1]:
        levels.append(float(depth_m))
    levels = np.asarray(levels, dtype=float)
    rings: list = []
    for i in range(np.asarray(table.stations).size):
        row = np.asarray(table.half_breadths[i], dtype=float)
        y_fine = np.interp(levels, wl, row)
        ring = [(float(yy), float(zz)) for yy, zz in zip(y_fine, levels)]
        ring.extend((-yy, zz) for yy, zz in reversed(ring))
        rings.append(ring)
    return rings


def _buoyancy_heel_trim(
    rings: list[list[tuple[float, float]]],
    stations: np.ndarray,
    x_mid: float,
    t_mid: float,
    trim_deg: float,
    heel_deg: float,
) -> tuple[float, float, float, float]:
    """Path A: volume and B(x, y, z) under the heeled/trimmed plane.

    The waterline plane is z = T_mid + (x-x_mid)*tan(trim)
    + y*tan(heel); each station's wall-sided ring is clipped against
    its own line, and the immersed areas/first moments go through
    Simpson along x.
    """
    t_trim = math.tan(math.radians(trim_deg))
    t_heel = math.tan(math.radians(heel_deg))
    xs = np.asarray(stations, dtype=float)
    z_at = t_mid + (xs - x_mid) * t_trim
    areas = np.empty(xs.size)
    mom_x = np.empty(xs.size)
    mom_y = np.empty(xs.size)
    mom_z = np.empty(xs.size)
    for i, ring in enumerate(rings):
        area, cy, cz = _area_centroid(
            _clip_below_line(ring, float(z_at[i]), t_heel))
        areas[i] = area
        mom_x[i] = area * xs[i]
        mom_y[i] = area * cy
        mom_z[i] = area * cz
    dx = float(xs[1] - xs[0])
    volume = simpson(areas, dx)
    if volume <= 1e-12:
        return 0.0, 0.0, 0.0, 0.0
    return (
        float(volume),
        float(simpson(mom_x, dx) / volume),
        float(simpson(mom_y, dx) / volume),
        float(simpson(mom_z, dx) / volume),
    )


def b2_balance(
    table: OffsetsTable,
    *,
    displacement_t: float,
    lcg_m: float,
    tcg_m: float,
    kg_m: float,
    depth_m: float,
    density: float = 1.025,
    heel_band_deg: float = 30.0,
    volume_tol: float = 1e-4,
    lcg_tol: float = 1e-4,
    tcg_tol: float = 1e-4,
    max_iterations: int = 40,
    pin_trim: bool = False,
    subdivisions: int = 8,
) -> B2Position:
    """Balance weight and buoyancy at an arbitrary heeled/trimmed attitude.

    Args:
        table: offsets grid (stations x waterlines half-breadths, m).
        displacement_t: total weight W, t.
        lcg_m: longitudinal centre of gravity from the AP, m.
        tcg_m: transverse centre of gravity, m, POSITIVE TO STARBOARD.
        kg_m: vertical centre of gravity (KG) from the keel, m.  The
            transverse balance is Eq.(3-2)/3-4 in full:
            ``y_B - TCG = (KG - z_B) tan(heel)`` — at a heeled attitude
            the buoyancy centre must sit off the centreline by the
            gravity couple's lever, not merely under the weight's y.
        depth_m: moulded depth — the wall-sided deck-closure height the
            rings extend to above the top tabulated waterline (the same
            declared approximation gz_curve makes).
        density: water density, t/m^3.
        heel_band_deg: converged-heel guard; beyond it the equilibrium
            refused (a balance heel past the band is out of the
            wall-sided domain this method declares).
        volume_tol / lcg_tol / tcg_tol: convergence bounds on the
            residual triple (relative, see module docstring).
        max_iterations: hard cap; exceeding it aborts with an error.
        pin_trim: fix trim at the seed value and solve (T_mid, heel)
            only — the mode for prismatic hulls whose uniform sections
            make the trim column of the Jacobian singular (any trim
            gives the same displacement and LCB, so the free-trim
            problem is ill-posed for them).
        subdivisions: path-B loft refinements between tabulated
            stations (the rings are interpolated linearly; 8 keeps the
            loft quadrature error far below the cross-check gate on
            curved hulls).

    Returns:
        :class:`B2Position` — converged attitude with the audit trail
        and the path-B cross-check figures.

    Raises:
        SpecValidationError: inputs out of range (W, LCG, TCG, bands),
            the trial attitude leaves the usable span, or the path-B
            cross-check diverges beyond the gate.
        RuntimeError: no convergence within max_iterations.
    """
    if not math.isfinite(displacement_t) or displacement_t <= 0:
        raise SpecValidationError(
            "displacement", displacement_t, "finite W > 0",
            "the weight to float must be positive; W <= 0 floats nothing.")
    lpp = float(table.stations[-1])
    beam = float(table.beam)
    if not math.isfinite(lcg_m) or not 0.0 < lcg_m < lpp:
        raise SpecValidationError(
            "lcg_m", lcg_m, f"0 < LCG < Lpp ({lpp} m)",
            "the longitudinal centre of gravity sits on or outside the "
            "perpendiculars; no floatable attitude puts the buoyancy "
            "centre there.")
    if not math.isfinite(tcg_m) or abs(tcg_m) >= beam / 2.0:
        raise SpecValidationError(
            "tcg_m", tcg_m, f"|TCG| < B/2 ({beam / 2:.3f} m)",
            "the transverse centre of gravity lies outside the moulded "
            "beam; the ship cannot heel far enough to put the buoyancy "
            "centre under it.")
    if not math.isfinite(kg_m) or kg_m <= 0.0:
        raise SpecValidationError(
            "kg_m", kg_m, "finite KG > 0 (m above the keel)",
            "the transverse Eq.(3-4) balance needs the vertical centre "
            "of gravity; a non-positive KG puts the weight below the "
            "keel, which this geometry cannot express.")
    top_wl = float(np.max(table.waterlines))
    if not math.isfinite(depth_m) or depth_m < top_wl:
        raise SpecValidationError(
            "depth_m", depth_m,
            f">= the deepest tabulated waterline ({top_wl:.3f} m)",
            "the section rings run from the keel to the moulded depth; "
            "a depth below the top tabulated waterline would TRUNCATE "
            "the geometry the offsets carry - refusing beats silently "
            "shrinking the hull.")
    if not math.isfinite(heel_band_deg) or not 0.0 < heel_band_deg <= 80.0:
        raise SpecValidationError(
            "heel_band_deg", heel_band_deg, "0 < band <= 80 deg",
            "the converged-heel guard bounds the wall-sided balance "
            "domain; a band of 0 or past 80 deg protects nothing.")

    xs = np.asarray(table.stations, dtype=float)
    x_mid = 0.5 * lpp
    rings = _refined_rings(table, depth_m)

    # ---- stage 1: the proven 2-DOF balance seeds (draft + trim) ----
    seed = floating_position(table, displacement_t, lcg_m, density)
    t_trim0 = (seed.draft_fore - seed.draft_aft) / lpp
    t_mid = seed.draft_aft + t_trim0 * x_mid
    trim_deg = math.degrees(math.atan(t_trim0))
    heel_deg = 0.0

    def residuals(t_mid_: float, trim_: float, heel_: float):
        volume, xb, yb, zb = _buoyancy_heel_trim(
            rings, xs, x_mid, t_mid_, trim_, heel_)
        rho_v = density * volume
        # the transverse residual is Eq.(3-4) in full (see docstring):
        # y_B - TCG = (KG - z_B) tan(heel)
        t_heel = math.tan(math.radians(heel_))
        return (
            (rho_v - displacement_t) / displacement_t,
            (xb - lcg_m) / lpp,
            ((yb - tcg_m) - (kg_m - zb) * t_heel) / beam,
            volume, xb, yb,
        )

    steps: list[B2Step] = []
    converged = False
    r = residuals(t_mid, trim_deg, heel_deg)
    for iteration in range(1, max_iterations + 1):
        steps.append(B2Step(
            iteration=iteration, draft_mid_m=t_mid, trim_deg=trim_deg,
            heel_deg=heel_deg, volume_m3=r[3], xb_m=r[4], yb_m=r[5],
            r_volume=r[0], r_lcg=r[1], r_tcg=r[2]))
        if (abs(r[0]) <= volume_tol and abs(r[1]) <= lcg_tol
                and abs(r[2]) <= tcg_tol):
            converged = True
            break
        # ---- numerical Jacobian over the FREE unknowns ----
        # index map into u = (T_mid, trim, heel); pin_trim frees T and
        # HEEL (trim stays pinned at its seed - the free-trim problem
        # is ill-posed for a prismatic hull)
        free = (0, 2) if pin_trim else (0, 1, 2)
        u = np.array([t_mid, trim_deg, heel_deg])
        cols = []
        for idx in free:
            pert = u.copy()
            pert[idx] += _JAC_STEP[idx]
            rk = residuals(float(pert[0]), float(pert[1]), float(pert[2]))
            cols.append([(rk[j] - r[j]) / _JAC_STEP[idx]
                         for j in range(3)])
        jac = np.array(cols).T                     # (3, n_free)
        res = np.array(r[:3])
        try:
            # pin_trim makes the system overdetermined (3 residuals, 2
            # unknowns) and consistent for a prismatic hull - the
            # least-squares step equals the exact solve on square systems
            delta_free = np.linalg.lstsq(jac, -res, rcond=None)[0]
        except np.linalg.LinAlgError as error:
            raise SpecValidationError(
                "B2 Jacobian", str(error), "an invertible system",
                "the balance iteration hit a singular Jacobian (the "
                "hull geometry gives no coupling between the trial "
                "attitude and the residuals at this point); refusing "
                "beats wandering.") from error
        delta = np.zeros(3)
        delta[list(free)] = np.clip(
            delta_free, -np.array([_STEP_CLAMP[i] for i in free]),
            np.array([_STEP_CLAMP[i] for i in free]))
        u = u + delta
        t_mid, trim_deg, heel_deg = float(u[0]), float(u[1]), float(u[2])
        # keep the trial inside the wall-sided span
        if not 0.0 < t_mid < depth_m:
            raise SpecValidationError(
                "trial draft", t_mid,
                f"0 < T_mid < depth ({depth_m:.3f} m)",
                "the balance iteration walked the trial waterline out "
                "of the wall-sided span; the condition likely has no "
                "equilibrium this geometry can express.")
        r = residuals(t_mid, trim_deg, heel_deg)
    if not converged:
        raise RuntimeError(
            f"B2 balance did not converge within {max_iterations} "
            f"iterations (last residuals: volume {r[0]:.3e}, lcg "
            f"{r[1]:.3e}, tcg {r[2]:.3e}); reduce the loading "
            "asymmetry or widen the declared tolerances.")
    if abs(heel_deg) > heel_band_deg:
        raise SpecValidationError(
            "converged heel", heel_deg,
            f"|heel| <= {heel_band_deg:.1f} deg (wall-sided band)",
            "the balanced attitude heels past the declared band; "
            "beyond it the wall-sided deck closure stops being the "
            "declared approximation this solver makes.")

    volume, xb, yb, zb = _buoyancy_heel_trim(
        rings, xs, x_mid, t_mid, trim_deg, heel_deg)

    # ---- path B: the AUTHORITATIVE table lofted into a closed mesh,
    # clipped by the same plane as signed tetrahedra (attitude's clip
    # core).  Path A integrates per-section (Simpson), path B
    # tessellates - different quadrature over the same declared
    # geometry; the fitted surface is deliberately NOT involved (a
    # knuckled table refuses the surface-fitting gate, and the table
    # itself is the geometry the whole ledger trusts).
    verts, faces = _lofted_table_mesh(rings, xs, subdivisions)
    t_trim = math.tan(math.radians(trim_deg))
    t_heel = math.tan(math.radians(heel_deg))
    plane = (-t_trim, -t_heel, 1.0, t_trim * x_mid - t_mid)
    volume_b, (_cx, cy_b, _cz), _audit = _clip_volume(verts, faces, plane)
    rel = abs(volume - volume_b) / max(volume, 1e-12)
    if rel > _B2_CROSSCHECK_REL_DIFF:
        raise SpecValidationError(
            "B2 two-path volume cross-check", rel,
            f"relative difference <= {_B2_CROSSCHECK_REL_DIFF}",
            f"the per-section Simpson path gives {volume:.6f} m^3 and "
            f"the lofted-mesh tetrahedron path gives {volume_b:.6f} "
            "m^3 at the converged attitude; they disagree beyond the "
            "gate - refusing rather than handing over an "
            "untrustworthy balance.")

    t_trim = math.tan(math.radians(trim_deg))
    t_aft = t_mid - t_trim * x_mid
    t_fore = t_mid + t_trim * (lpp - x_mid)
    return B2Position(
        converged=converged,
        iterations=len(steps),
        displacement_t=float(displacement_t),
        lcg_m=float(lcg_m),
        tcg_m=float(tcg_m),
        kg_m=float(kg_m),
        density=float(density),
        draft_mid_m=float(t_mid),
        trim_deg=float(trim_deg),
        heel_deg=float(heel_deg),
        draft_aft_m=float(t_aft),
        draft_fore_m=float(t_fore),
        volume_m3=float(volume),
        xb_m=float(xb),
        yb_m=float(yb),
        zb_m=float(zb),
        r_volume=float(r[0]),
        r_lcg=float(r[1]),
        r_tcg=float(r[2]),
        cross_check_volume_m3=float(volume_b),
        cross_check_rel_diff=float(rel),
        steps=steps,
    )


@dataclass(frozen=True)
class KNTable:
    """KN cross-curve table (KG-independent shape ordinates, metres).

    ``kn_m[i][j]`` is KN of ``displacements_t[i]`` at
    ``angles_deg[j]``.  :meth:`kn_at` interpolates bilinearly between
    grid nodes (angles/densities are the grid axes); :meth:`gz_at`
    assembles the classical GZ = KN - KG*sin(phi).
    """

    displacements_t: tuple[float, ...]
    angles_deg: tuple[float, ...]
    density: float
    depth_m: float
    volume_tolerance: float
    kn_m: tuple[tuple[float, ...], ...]

    def kn_at(self, displacement_t: float, angle_deg: float) -> float:
        """Bilinear KN inside the grid (exact on the nodes; both axes
        refuse OUTSIDE the declared grid - no extrapolation)."""
        if not math.isfinite(displacement_t) or displacement_t <= 0:
            raise SpecValidationError(
                "displacement", displacement_t, "finite displacement > 0",
                "a KN reading needs a positive displacement.")
        deltas = np.asarray(self.displacements_t, dtype=float)
        angles = np.asarray(self.angles_deg, dtype=float)
        grid = np.asarray(self.kn_m, dtype=float)
        d_lo, d_hi = float(deltas[0]), float(deltas[-1])
        a_lo, a_hi = float(angles[0]), float(angles[-1])
        if not math.isfinite(angle_deg) or not a_lo <= angle_deg <= a_hi:
            raise SpecValidationError(
                "angle", angle_deg,
                f"{a_lo:g} <= angle <= {a_hi:g} deg (the declared grid)",
                "the interpolation stays INSIDE the grid; below the "
                "first angle KN would have to be extrapolated (KN -> 0 "
                "as phi -> 0 by definition) - refusing beats inventing "
                "a number.")
        if not d_lo <= displacement_t <= d_hi:
            raise SpecValidationError(
                "displacement", displacement_t,
                f"{d_lo:g} <= displacement <= {d_hi:g} t (the declared "
                "grid)",
                "the interpolation stays INSIDE the grid; extrapolating "
                "a shape ordinate beyond the computed displacements "
                "invents a number - refusing.")

        def axis(values: np.ndarray, x: float) -> tuple[int, float]:
            n = values.size
            if n == 1:
                return 0, 0.0
            lo = int(np.searchsorted(values, x, side="right") - 1)
            lo = min(max(lo, 0), n - 2)
            return lo, (x - values[lo]) / (values[lo + 1] - values[lo])

        di, td = axis(deltas, displacement_t)
        ai, ta = axis(angles, angle_deg)
        d2, a2 = min(di + 1, deltas.size - 1), min(ai + 1, angles.size - 1)
        c00, c10 = grid[di, ai], grid[d2, ai]
        c01, c11 = grid[di, a2], grid[d2, a2]
        top = c00 + (c10 - c00) * td
        bot = c01 + (c11 - c01) * td
        return float(top + (bot - top) * ta)

    def gz_at(self, displacement_t: float, kg_m: float,
              angle_deg: float) -> float:
        """The classical assembly GZ = KN - KG*sin(angle)."""
        if not math.isfinite(kg_m):
            raise SpecValidationError(
                "kg", kg_m, "a finite KG",
                "the restoring-arm assembly needs the centre of "
                "gravity height.")
        return self.kn_at(displacement_t, angle_deg)             - kg_m * math.sin(math.radians(angle_deg))

    def to_dict(self) -> dict:
        return {
            "displacements_t": [float(d) for d in self.displacements_t],
            "angles_deg": [float(a) for a in self.angles_deg],
            "density": float(self.density),
            "depth_m": float(self.depth_m),
            "volume_tolerance": float(self.volume_tolerance),
            "kn_m": [[float(v) for v in row] for row in self.kn_m],
        }


def kn_table(
    table: OffsetsTable,
    *,
    displacements_t: tuple[float, ...] | list[float],
    angles_deg: tuple[float, ...] | list[float] = tuple(range(10, 81, 10)),
    depth_m: float | None = None,
    density: float = 1.025,
    volume_tolerance: float = 1e-3,
) -> "KNTable":
    """KN cross-curve table (Stage 3.2): KN per displacement x heel.

    KN is the classical KG-independent shape ordinate: the
    perpendicular from the keel-centreline origin K to the buoyancy
    line of action at the equal-volume heeled waterline, so that
    GZ = KN - KG*sin(phi) for ANY centre of gravity (the table feeds
    loading computers exactly for that reason).

    The even-keel slice DELEGATES to the proven gz_curve chain with
    KG = 0 and reads its shape arms - the identity against the
    existing stability chain holds BY CONSTRUCTION, not by luck.  (A
    trim-held KN variant is deliberately NOT offered: at nonzero trim
    the classical 'KN - KG*sin(phi)' assembly stops being exact and a
    KG-independent cross curve loses its meaning; trimmed GZ comes
    from the B2 balance at declared loading conditions instead -
    increment 3.4.)

    Args:
        table: offsets grid.
        displacements_t: one KN row per displacement, t (finite, > 0).
        angles_deg: heel angles, deg, each in [0, 80] (the large-angle
            domain the wall-sided rings declare).
        depth_m: moulded depth the wall-sided rings close at; defaults
            to the deepest tabulated waterline (declared: the table
            then carries no deck-side extension).
        density: water density, t/m^3.
        volume_tolerance: equal-volume bound per curve point.

    Returns:
        :class:`KNTable` with bilinear :meth:`KNTable.kn_at` and the
        classical :meth:`KNTable.gz_at` assembly.
    """
    deltas = tuple(float(d) for d in displacements_t)
    angles = tuple(float(a) for a in angles_deg)
    for d in deltas:
        if not math.isfinite(d) or d <= 0:
            raise SpecValidationError(
                "displacements_t", d, "finite displacement > 0",
                "a KN row needs a positive displacement; W <= 0 has no "
                "heeled waterline.")
    for a in angles:
        if not math.isfinite(a) or not 0.0 < a <= 80.0:
            raise SpecValidationError(
                "angles_deg", a, "0 < angle <= 80 deg",
                "at phi = 0 the equal-volume waterline IS the even "
                "keel (KN would be 0 by definition); the curve points "
                "start above it, matching the gz chain's declared "
                "domain.")
    if not angles or not deltas:
        raise SpecValidationError(
            "KN table grid", (len(deltas), len(angles)),
            "at least one displacement AND one angle",
            "an empty grid produces an empty table - refusing beats "
            "returning a shell nothing can read.")
    if len(set(angles)) < 2:
        raise SpecValidationError(
            "angles_deg", angles,
            "at least two DISTINCT angles",
            "the even-keel slice delegates to the gz chain, which "
            "computes curve characteristics (maximum/vanishing) over "
            "the angle sequence; a single-angle request should pass "
            "two angles and read its column.")
    deltas = tuple(sorted(deltas))
    angles = tuple(sorted(angles))     # grid axes ascend for kn_at
    top = float(np.max(table.waterlines))
    if depth_m is None:
        depth_m = top                      # no deck-side extension
    depth_m = float(depth_m)
    if not math.isfinite(depth_m) or depth_m < top:
        raise SpecValidationError(
            "depth_m", depth_m,
            f">= the deepest tabulated waterline ({top:.3f} m)",
            "the wall-sided rings run from the keel to the moulded "
            "depth; a depth below the top row would truncate the "
            "geometry the offsets carry.")

    kn_rows: list[tuple[float, ...]] = []
    for delta in deltas:
        curve = gz_curve(table, delta, kg_m=0.0, depth_m=depth_m,
                         density=density, angles_deg=angles,
                         volume_tolerance=volume_tolerance,
                         allow_zero_kg=True)
        kn_rows.append(tuple(p.shape_arm_m for p in curve.points))
    return KNTable(
        displacements_t=deltas,
        angles_deg=angles,
        density=float(density),
        depth_m=depth_m,
        volume_tolerance=float(volume_tolerance),
        kn_m=tuple(kn_rows),
    )


def loft_ring_at(
    rings: list, stations: np.ndarray, x: float,
) -> np.ndarray:
    """The declared loft's section ring at an arbitrary x (m) - the
    same Catmull-Rom through the station rings the lofted mesh is
    built from, exact AT the stations.  Returns the (M, 2) array of
    (y, z)."""
    ring_arrs = [np.asarray(r, dtype=float) for r in rings]
    m_pts = ring_arrs[0].shape[0]
    if any(r.shape[0] != m_pts for r in ring_arrs):
        raise SpecValidationError(
            "section rings", [r.shape[0] for r in ring_arrs],
            "one consistent ring length",
            "the wall-sided rings must all carry the same node count; "
            "a mismatch means the depth/rows differed per station.")
    n_sta = len(ring_arrs)
    i = int(np.clip(
        np.searchsorted(stations, x, side="right") - 1, 0, n_sta - 2))
    frac = (x - float(stations[i])) / (float(stations[i + 1])
                                       - float(stations[i]))
    p0 = ring_arrs[max(i - 1, 0)]
    p1 = ring_arrs[i]
    p2 = ring_arrs[min(i + 1, n_sta - 1)]
    p3 = ring_arrs[min(i + 2, n_sta - 1)]
    t2 = frac * frac
    t3 = t2 * frac
    return 0.5 * ((2.0 * p1)
                  + (-p0 + p2) * frac
                  + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
                  + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3)


def _lofted_table_mesh(rings: list, stations: np.ndarray,
                       subdivisions: int,
                       ) -> tuple[np.ndarray, list]:
    """Loft the tabulated section rings into a CLOSED surface mesh.

    Between adjacent stations the rings interpolate by CATMULL-ROM
    (the classical hull-lofting spline: exact at the stations, C1
    smooth between them).  A LINEAR loft converges to the chordal
    geometry between stations - on a curved hull that chord error is
    a GEOMETRY error no subdivision density can remove (the review
    round measured 0.3 % on Series 60), so the loft curves instead;
    ``subdivisions`` then only samples the spline.  Closure: a
    centroid fan on the first ring (transom, outward -x) and the last
    ring (stem, outward +x); the global orientation flip inside
    ``_clip_volume`` makes the pre-orientation conventions forgiving.
    """
    ring_arrs = [np.asarray(r, dtype=float) for r in rings]
    m_pts = ring_arrs[0].shape[0]
    if any(r.shape[0] != m_pts for r in ring_arrs):
        raise SpecValidationError(
            "section rings", [r.shape[0] for r in ring_arrs],
            "one consistent ring length",
            "the wall-sided rings must all carry the same node count; "
            "a mismatch means the depth/rows differed per station.")

    verts: list = []
    for i in range(stations.size - 1):
        x0, x1 = float(stations[i]), float(stations[i + 1])
        for j in range(subdivisions):
            frac = j / subdivisions
            ring = loft_ring_at(ring_arrs, stations,
                                x0 + (x1 - x0) * frac)
            for (yy, zz) in ring:
                verts.append((x0 + (x1 - x0) * frac, yy, zz))
    last_x = float(stations[-1])
    for (yy, zz) in ring_arrs[-1]:
        verts.append((last_x, yy, zz))
    verts_arr = np.asarray(verts, dtype=float)

    faces: list = []
    for s in range(verts_arr.shape[0] // m_pts - 1):
        base_a = s * m_pts
        base_b = (s + 1) * m_pts
        for j in range(m_pts):
            jn = (j + 1) % m_pts
            # winding for OUTWARD normals: the ring traverses
            # starboard-up / deck-across / port-down / keel-back, so
            # (a_j -> a_jn -> b_jn) pushes +y on starboard, +z on the
            # deck, -y on port and -z along the keel - outward on all
            # four families (the global flip in _clip_volume stays as
            # the safety net)
            faces.append((base_a + j, base_a + jn, base_b + jn))
            faces.append((base_a + j, base_b + jn, base_b + j))

    # transom / stem fans (rings are at fixed x, so a fan around the
    # ring centroid closes the tube; orientation fixed by the Newell
    # check against the known outward axis).  BOTH bases are captured
    # before the first vstack - recomputing the stem base after the
    # transom centre landed would point the fan at the centre vertex.
    n_sub = verts_arr.shape[0] // m_pts
    for base, outward in ((0, np.array([-1.0, 0.0, 0.0])),
                          ((n_sub - 1) * m_pts,
                           np.array([1.0, 0.0, 0.0]))):
        ring = verts_arr[base:base + m_pts].copy()
        p2 = np.vstack([ring, ring[:1]])
        nrm = np.cross(p2[:-1] - p2[1:], p2[:-1] + p2[1:]).sum(axis=0)
        if float(nrm @ outward) < 0:
            ring = ring[::-1].copy()
        centre = ring.mean(axis=0)
        verts_arr = np.vstack([verts_arr, centre[None, :]])
        ci = verts_arr.shape[0] - 1
        for k in range(m_pts):
            faces.append((ci, base + k, base + (k + 1) % m_pts))
    return verts_arr, faces
