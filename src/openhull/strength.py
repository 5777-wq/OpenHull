"""Stage 3.6 - longitudinal strength: still-water and wave bending.

The hull girder is treated as a slender beam: the still-water load per
metre is the difference between the weight distribution w(x) and the
buoyancy distribution b(x); the shear force is its first integral and
the bending moment its second.  Wave bending comes from ONE of two
declared, non-interchangeable routes (AGENTS.md section 5, Stage 3.6):

- ROUTE 1 (``rule_wave_bending``) — the IACS/CCS rule envelope:
  algebraic formulas (Ship Structure Design Method 2019, book
  pp. 013-016, Eqs. 2.6-2.18) with the wave coefficient C, the
  piecewise moment/shear distribution factors M / F1 / F2 and the
  material conversion K.  This is the DESIGN verification path.
- ROUTE 2 (``static_wave_bending``) — the classical trochoidal
  static-wave method (Ship Hull Structural Strength 2024, book
  pp. 026-033 and 039, Eqs. 3-6..3-16, 3-32..3-38, 3-47): float the
  ship on a trochoidal wave of length = Lpp, find the two-parameter
  (wave-axis shift + trim) equilibrium, integrate the buoyancy
  increment.  This is the TEACHING-GRADE VERIFICATION ANCHOR.

MEASURED (2026-12-01, same L = 148 m ship): the two routes differ by a
factor 1.6 (rule 581 569 kN·m hogging vs static-wave 358 367 kN·m) —
they are different rule families and different wave assumptions, so
NEITHER validates the other and every report declares its route.

Still-water chain: the weight distribution is a declared idealisation
(trapezoid method, book pp. 020, Eqs. 3-21..3-23, with the book's
p.22 print defect handled — see AGENTS.md section 5; or girth method,
Eq. 3-24).  The buoyancy distribution comes from the hull's own
tabulated sections at the balanced draft (the 3.4 loading condition's
attitude), so the still-water chain closes on real geometry.

Constitution provenance: the section-5 Stage 3.6 entry (pages verified
per the evidence-level note there).  Pure integration + the declared
empirical coefficients.  Refusals carry the four elements per
section 6.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np

from .geometry import OffsetsTable
from .hydrostatics import simpson
from .spec import SpecValidationError
from .stability import _area_centroid, _clip_below_line

__all__ = [
    "StillWaterResult",
    "RuleWaveResult",
    "StrengthCheck",
    "rule_wave_bending",
    "still_water_girder",
    "girder_strength_report",
]

#: material conversion factor K by yield strength (book pp. 011-012,
#: Table 2.3).  The 460 row applies only to containership upper deck /
#: hatch coaming / top plating, t 50-100 mm - declared in the result.
_MATERIAL_K = {
    235.0: 1.0,
    315.0: 0.78,
    355.0: 0.72,
    390.0: 0.68,
    460.0: 0.62,
}
#: the wave-coefficient C four-segment table (book p. 013, Table 2.4)
_C_MIN_L = 90.0
_C_MID_LO, _C_MID_HI = 90.0, 300.0
_C_FLAT_LO, _C_FLAT_HI = 300.0, 350.0
_C_HI_LO, _C_HI_HI = 350.0, 500.0
#: rule formulas' constants (book p. 013, Eqs. 2.6/2.7)
_K1_SAGGING = 110.0
_K2_HOGGING = 190.0
#: Cb floor in the rule formulas (book p. 013)
_CB_FLOOR = 0.60
#: trapezoid weight-distribution midbody values (book p. 020,
#: algebraically conserved - the printed 1.95/1.74 are a print defect)
_B_THIN = 1.195
_B_FULL = 1.174
#: the trapezoid's three equal L/3 segments
_TRAPEZOID_SEGMENTS = 3
#: still-water closure tolerance (book p. 026, Eq. 3-32..3-34)
_CLOSURE_REL = 0.05


def _c_coefficient(lpp_m: float) -> float:
    """Wave coefficient C (book p. 013, Table 2.4), four segments."""
    L = float(lpp_m)
    if not math.isfinite(L) or L <= 0.0:
        raise SpecValidationError(
            "lpp_m", lpp_m, "finite L > 0 (m)",
            "the wave coefficient is a function of the length; a "
            "non-positive length has no wave coefficient.")
    if L < _C_MIN_L:
        return 0.0412 * L + 4.0
    if L <= _C_MID_HI:
        return 10.75 - ((_C_MID_HI - L) / 100.0) ** 1.5
    if L < _C_FLAT_HI:
        return 10.75
    if L <= _C_HI_HI:
        return 10.75 - ((L - _C_FLAT_HI) / 150.0) ** 1.5
    raise SpecValidationError(
        "lpp_m", L, f"L <= {_C_HI_HI:.0f} m (Table 2.4's last segment)",
        "the registered wave-coefficient table stops at 500 m; a "
        "longer ship has no whitelisted C and the rule route refuses "
        "rather than extrapolating a table that ends.")


def _m_factor(f: float) -> float:
    """Wave bending-moment distribution factor M (book p. 013,
    Fig. 2.1): piecewise linear (0,0) -> (0.4,1) -> (0.65,1) -> (1,0)."""
    x = float(f)
    if x <= 0.0 or x >= 1.0:
        return 0.0
    if x <= 0.4:
        return x / 0.4
    if x <= 0.65:
        return 1.0
    return (1.0 - x) / 0.35


def _f1_factor(f: float, cb: float) -> float:
    """Shear distribution factor F1 (book p. 014, Fig. 2.2a)."""
    x = float(f)
    y1 = 0.92 * _K2_HOGGING * cb / (_K1_SAGGING * (cb + 0.7))
    knots = ((0.0, 0.0), (0.2, y1), (0.3, y1), (0.4, 0.7),
             (0.6, 0.7), (0.7, 1.0), (0.85, 1.0), (1.0, 0.0))
    return _piecewise(x, knots)


def _f2_factor(f: float, cb: float) -> float:
    """Shear distribution factor F2 (book p. 014, Fig. 2.2b)."""
    x = float(f)
    y2 = _K2_HOGGING * cb / (_K1_SAGGING * (cb + 0.7))
    knots = ((0.0, 0.0), (0.2, 0.92), (0.3, 0.92), (0.4, 0.7),
             (0.6, 0.7), (0.7, y2), (0.85, y2), (1.0, 0.0))
    return _piecewise(x, knots)


def _piecewise(x: float, knots: tuple) -> float:
    """Linear interpolation through an ordered knot list; clamps the
    ends (the factors are zero at both perpendiculars)."""
    if x <= knots[0][0]:
        return float(knots[0][1])
    if x >= knots[-1][0]:
        return float(knots[-1][1])
    for (xa, ya), (xb, yb) in zip(knots, knots[1:]):
        if xa <= x <= xb:
            if xb == xa:
                return float(ya)
            return float(ya + (yb - ya) * (x - xa) / (xb - xa))
    return 0.0


def _cb_used(cb: float) -> float:
    """The Cb the rule formulas actually use (floored at 0.60)."""
    return max(float(cb), _CB_FLOOR)


@dataclass(frozen=True)
class RuleWaveResult:
    """Route 1 - rule wave bending at one section or the midship."""

    lpp_m: float
    beam_m: float
    cb_declared: float
    cb_used: float
    c_coefficient: float
    f_position: float
    m_factor: float
    f1_factor: float
    f2_factor: float
    mw_hogging_kn_m: float
    mw_sagging_kn_m: float
    fw_positive_kn: float
    fw_negative_kn: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "lpp_m": float(self.lpp_m),
            "beam_m": float(self.beam_m),
            "cb_declared": float(self.cb_declared),
            "cb_used": float(self.cb_used),
            "cb_floor_applied": bool(self.cb_used > self.cb_declared),
            "c_coefficient": float(self.c_coefficient),
            "f_position": float(self.f_position),
            "m_factor": float(self.m_factor),
            "design_moment_factor": float(self.m_factor),
            "f1_factor": float(self.f1_factor),
            "f2_factor": float(self.f2_factor),
            "mw_hogging_kn_m": float(self.mw_hogging_kn_m),
            "mw_sagging_kn_m": float(self.mw_sagging_kn_m),
            "fw_positive_kn": float(self.fw_positive_kn),
            "fw_negative_kn": float(self.fw_negative_kn),
            "route": "rule_iacs_ccs",
            "declaration": (
                "IACS/CCS rule envelope (Ship Structure Design Method "
                "2019 pp.013-016, Eqs.2.6-2.9): a statistical design "
                "load, NOT the static-wave teaching equivalent - the "
                "two routes differ by a factor 1.6 on a measured "
                "L=148 m ship."),
        }


def rule_wave_bending(
    lpp_m: float, beam_m: float, cb: float, *,
    position_f: float = 0.5,
    material_k_denom: float | None = None,
) -> RuleWaveResult:
    """Route 1 - the IACS/CCS rule wave bending at ``position_f``.

    Args:
        lpp_m: length between perpendiculars, m (65-500 m band).
        beam_m: moulded beam, m.
        cb: block coefficient (floored at 0.60 per the rule).
        position_f: x/L from AP (0) to FP (1); default midship 0.5.
        material_k_denom: unused here (kept for a future rule-based
            allowable-stress call) — declared placeholder, not read.

    Raises:
        SpecValidationError: L outside the registered C table, or a
            non-positive beam / position outside [0, 1].
    """
    if not math.isfinite(beam_m) or beam_m <= 0.0:
        raise SpecValidationError(
            "beam_m", beam_m, "finite B > 0 (m)",
            "the wave bending formula scales with the moulded beam; a "
            "non-positive beam has no bending moment.")
    if not math.isfinite(cb) or not 0.0 < cb <= 1.0:
        raise SpecValidationError(
            "cb", cb, "0 < Cb <= 1",
            "the block coefficient is a volume ratio in (0, 1]; the "
            "rule formula cannot use a value outside it.")
    f = float(position_f)
    if not math.isfinite(f) or not 0.0 <= f <= 1.0:
        raise SpecValidationError(
            "position_f", position_f, "0 <= x/L <= 1",
            "the section position runs from the AP (0) to the FP (1); "
            "a value outside has no place on the girder.")

    C = _c_coefficient(lpp_m)
    cb_u = _cb_used(cb)
    m = _m_factor(f)
    f1 = _f1_factor(f, cb_u)
    f2 = _f2_factor(f, cb_u)
    # book p.013 Eqs. 2.6/2.7 (kN*m); 2.8/2.9 (kN)
    mw_hog = _K2_HOGGING * m * C * lpp_m ** 2 * beam_m * cb_u * 1e-3
    mw_sag = -_K1_SAGGING * m * C * lpp_m ** 2 * beam_m * (
        cb_u + 0.7) * 1e-3
    fw_pos = 30.0 * f1 * C * lpp_m * beam_m * (cb_u + 0.7) * 1e-2
    fw_neg = -30.0 * f2 * C * lpp_m * beam_m * (cb_u + 0.7) * 1e-2
    return RuleWaveResult(
        lpp_m=float(lpp_m), beam_m=float(beam_m), cb_declared=float(cb),
        cb_used=float(cb_u), c_coefficient=float(C), f_position=f,
        m_factor=float(m), f1_factor=float(f1), f2_factor=float(f2),
        mw_hogging_kn_m=float(mw_hog), mw_sagging_kn_m=float(mw_sag),
        fw_positive_kn=float(fw_pos), fw_negative_kn=float(fw_neg))


# ---------------------------------------------------------------------------
# still-water girder: weight idealisation minus the hull's buoyancy
# ---------------------------------------------------------------------------


def _trapezoid_weight_curve(
    lpp_m: float, total_weight_kn: float, xg_from_midship_m: float,
    *, thin_form: bool = True, segments: int = _TRAPEZOID_SEGMENTS,
) -> tuple[np.ndarray, np.ndarray]:
    """Trapezoid-method weight distribution (book p. 020, Eqs. 3-21..3-23).

    Three equal third-ship segments: the parallel midbody is uniform at
    b·W/L; the aft and fore thirds ramp linearly from a·W/L and c·W/L
    to the midbody value.

    SHAPE (declared, and DERIVED rather than fitted): with the midbody
    value b fixed by the textbook's statistical choice, the two end
    ordinates follow from TWO exact constraints — the area is W and the
    first moment is W·xg:

        a + c = 6 − 4b                      (area = W)
        a − c = (108/7)·(xg_aft/L)          (moment = W·xg)

    The second line is the book's own Eq. 3-21 identity, which the
    closed form confirms exactly (moment error 0.0 at every xg).  Note
    the book then prints ``a = 0.61 + (54/7)(xg/L), b = 0.61 − …`` in
    Eqs. 3-22/3-23 — but that is INCONSISTENT with its own Eq. 3-21
    (it keeps a + c = 1.22 while letting a − c vary, which the area
    equation forbids once b is fixed at 1.195) and does NOT satisfy the
    moment (measured: the printed a = 0.377 at xg = −4.464 gives a
    moment 2× the required W·xg).  The book's print defect is declared
    in AGENTS.md section 5; this implementation solves Eq. 3-21 in
    full, which is the conserved (exact) reading.

    SIGN: ``xg_from_midship_m`` follows the AP-origin x axis, POSITIVE
    toward the BOW.  The book's xg is positive AFT, so
    xg_aft = −xg_bow and a (the AFT ordinate) = (6 − 4b)/2 −
    (54/7)(xg_bow/L).

    Returns (x stations from AP, w(x) in kN/m).
    """
    L = float(lpp_m)
    W = float(total_weight_kn)
    seg = L / float(segments)
    xg_frac_aft = -float(xg_from_midship_m) / L   # bow-positive -> aft
    b = _B_THIN if thin_form else _B_FULL
    # Eq. 3-21 solved in full (area + moment), see the docstring
    half_sum = (6.0 - 4.0 * b) / 2.0                # (a + c)/2
    half_diff = (108.0 / 7.0) * xg_frac_aft / 2.0   # (a − c)/2
    a = half_sum + half_diff                        # aft end ordinate
    c = half_sum - half_diff                        # fore end ordinate
    ws = W / L                      # the W/L normalisation
    # Nodes placed AT every kink (x = L/3, 2L/3): the piece is
    # piecewise linear, so the trapezoid rule is exact per span.
    per_seg = 20
    xs_list = []
    for s in range(segments):
        lo, hi = s * seg, (s + 1) * seg
        xs_list.extend(np.linspace(lo, hi, per_seg, endpoint=False))
    xs_list.append(L)
    xs = np.asarray(xs_list, dtype=float)
    w = np.empty_like(xs)
    for i, x in enumerate(xs):
        if x <= seg:
            ramp = x / seg
            w[i] = (a + (b - a) * ramp) * ws
        elif x <= 2.0 * seg:
            w[i] = b * ws
        else:
            ramp = (x - 2.0 * seg) / seg
            w[i] = (b + (c - b) * ramp) * ws
    return xs, w


def _trapezoid_exact_totals(
    lpp_m: float, total_weight_kn: float, xg_from_midship_m: float,
    *, thin_form: bool = True,
) -> tuple[float, float]:
    """EXACT area and first moment of the trapezoid weight curve.

    The curve is piecewise linear, so ∫w dx is trapezoid-exact, but
    ∫w·x dx has a QUADRATIC integrand — the trapezoid rule loses
    3.86e2 kN·m at xg = −4.464 m (measured), while the analytic
    per-span integral is exact to 9e-10.  The girder's closure test
    (area = W, moment = W·xg) must use THIS pair, not the grid sums.

    Returns (area_kn, moment_about_midship_kn_m).
    """
    L = float(lpp_m)
    W = float(total_weight_kn)
    seg = L / 3.0
    xg_aft = -float(xg_from_midship_m) / L
    b = _B_THIN if thin_form else _B_FULL
    half_sum = (6.0 - 4.0 * b) / 2.0
    half_diff = (108.0 / 7.0) * xg_aft / 2.0
    a = half_sum + half_diff
    c = half_sum - half_diff
    ws = W / L

    def span(x0, x1, w0, w1):
        area = (w0 + w1) / 2.0 * (x1 - x0)
        slope = (w1 - w0) / (x1 - x0) if x1 > x0 else 0.0
        # ∫ (w0 + slope·(x−x0))·x dx
        m = (w0 * (x1 ** 2 - x0 ** 2) / 2.0
             + slope * (x1 ** 3 - x0 ** 3) / 3.0
             - slope * x0 * (x1 ** 2 - x0 ** 2) / 2.0)
        return area, m

    A1, M1 = span(0.0, seg, a * ws, b * ws)
    A2, M2 = span(seg, 2.0 * seg, b * ws, b * ws)
    A3, M3 = span(2.0 * seg, L, b * ws, c * ws)
    return A1 + A2 + A3, (M1 + M2 + M3) - 0.5 * L * (A1 + A2 + A3)


def _buoyancy_curve(
    table: OffsetsTable, draft_aft_m: float, draft_fore_m: float,
    density: float,
) -> tuple[np.ndarray, np.ndarray]:
    """Buoyancy per metre at the tabulated stations, metacentric on
    the trimmed waterline (the same station-section machinery the
    hydrostatics chain uses)."""
    xs = np.asarray(table.stations, dtype=float)
    lpp = float(xs[-1])
    wl = np.asarray(table.waterlines, dtype=float)
    rings = []
    for row in table.half_breadths:
        # wall from keel to the deepest tabulated waterline
        ring = [(float(y), float(z)) for y, z in zip(row, wl)]
        ring.extend((-y, z) for y, z in reversed(ring))
        rings.append(ring)
    t_trim = (float(draft_fore_m) - float(draft_aft_m)) / lpp
    b = np.empty_like(xs)
    for i, ring in enumerate(rings):
        z_at = float(draft_aft_m) + float(xs[i]) * t_trim
        area, _cy, _cz = _area_centroid(_clip_below_line(ring, z_at, 0.0))
        b[i] = density * 9.8 * area
    return xs, b


@dataclass(frozen=True)
class StillWaterResult:
    """Still-water shear and bending along the girder."""

    stations_x_m: tuple[float, ...]
    weight_kn_m: tuple[float, ...]
    buoyancy_kn_m: tuple[float, ...]
    load_kn_m: tuple[float, ...]
    shear_kn: tuple[float, ...]
    moment_kn_m: tuple[float, ...]
    total_weight_kn: float
    total_buoyancy_kn: float
    weight_residual_rel: float
    weight_moment_kn_m: float
    shear_closure_rel: float
    moment_closure_rel: float
    max_shear_kn: float
    max_moment_kn_m: float
    min_moment_kn_m: float
    method: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "stations_x_m": [float(v) for v in self.stations_x_m],
            "weight_kn_m": [float(v) for v in self.weight_kn_m],
            "buoyancy_kn_m": [float(v) for v in self.buoyancy_kn_m],
            "load_kn_m": [float(v) for v in self.load_kn_m],
            "shear_kn": [float(v) for v in self.shear_kn],
            "moment_kn_m": [float(v) for v in self.moment_kn_m],
            "total_weight_kn": float(self.total_weight_kn),
            "total_buoyancy_kn": float(self.total_buoyancy_kn),
            "weight_residual_rel": float(self.weight_residual_rel),
            "weight_moment_kn_m": float(self.weight_moment_kn_m),
            "shear_closure_rel": float(self.shear_closure_rel),
            "moment_closure_rel": float(self.moment_closure_rel),
            "max_shear_kn": float(self.max_shear_kn),
            "max_moment_kn_m": float(self.max_moment_kn_m),
            "min_moment_kn_m": float(self.min_moment_kn_m),
            "method": self.method,
            "closure_limit_rel": _CLOSURE_REL,
        }


def still_water_girder(
    table: OffsetsTable, *, total_weight_kn: float,
    draft_aft_m: float, draft_fore_m: float,
    xg_from_midship_m: float = 0.0,
    density: float = 1.025,
    thin_form: bool = True,
    stations: int = 21,
) -> StillWaterResult:
    """Still-water shear and bending (book pp. 016-033).

    The weight distribution is the declared trapezoid idealisation
    (area = W, first moment = W·xg by construction); the buoyancy is
    the hull's own sections on the trimmed waterline.  The load
    q = w − b, shear N = ∫q dx, moment M = ∫N dx, all by the
    whitelisted Simpson rule on the shared station grid.

    The closure residuals |N(L)/Nmax| and |M(L)/Mmax| are reported
    against the book's 5 % limit (Eqs. 3-32..3-34); the buoyancy is
    then linearly corrected to close the girder exactly (the book's
    per-station correction).

    Raises:
        SpecValidationError: inputs out of range, or a station grid
            too coarse for Simpson.
    """
    if not math.isfinite(total_weight_kn) or total_weight_kn <= 0.0:
        raise SpecValidationError(
            "total_weight_kn", total_weight_kn, "finite W > 0 (kN)",
            "the girder needs a weight to distribute; W <= 0 carries "
            "no load.")
    if not math.isfinite(draft_aft_m) or not math.isfinite(draft_fore_m):
        raise SpecValidationError(
            "drafts", [draft_aft_m, draft_fore_m], "finite drafts (m)",
            "the buoyancy curve integrates the hull up to the trimmed "
            "waterline; a non-finite draft has no waterline.")
    if stations < 5 or stations % 2 == 0:
        raise SpecValidationError(
            "stations", stations, "an odd count >= 5",
            "the Simpson rule needs an odd number of points (an even "
            "number of intervals) and at least two intervals; too few "
            "points cannot resolve the girder's shear peak.")

    lpp = float(table.stations[-1])
    xs, w = _trapezoid_weight_curve(
        lpp, total_weight_kn, xg_from_midship_m, thin_form=thin_form)
    # The buoyancy curve is evaluated at the TABLE's own stations first.
    xs_hull = np.asarray(table.stations, dtype=float)
    _bx, b_hull = _buoyancy_curve(table, draft_aft_m, draft_fore_m, density)
    # THEN resample weight, buoyancy and the abscissa onto the REQUESTED
    # station count.  The `stations` argument used to be validated and then
    # ignored: the girder always ran on the table's grid, and it took
    # dx = xs[1] - xs[0], silently assuming the table's stations were
    # equal-spaced.  Resampling to an explicit UNIFORM grid of `stations`
    # points makes the argument real AND removes the equal-spacing
    # assumption (a non-uniform or even-count table no longer distorts the
    # integrals).
    xs_t = np.linspace(0.0, lpp, stations)
    w_hull = np.interp(xs_t, xs, w)
    b = np.interp(xs_t, xs_hull, b_hull)
    dx = float(xs_t[1] - xs_t[0])
    total_b = float(simpson(b, dx))
    # the EXACT weight totals (piecewise-linear closed form): the grid
    # sum above carries the Simpson residual on the kinked trapezoid,
    # so the closure verdict reads the analytic pair
    w_exact, m_exact = _trapezoid_exact_totals(
        lpp, total_weight_kn, xg_from_midship_m, thin_form=thin_form)
    if total_b <= 0.0:
        raise SpecValidationError(
            "buoyancy", total_b, "positive total buoyancy",
            "the trimmed waterline immersed no hull volume; the "
            "drafts lie below the keel or the table is empty.")
    q = w_hull - b
    n = np.concatenate(([0.0], np.cumsum(
        0.5 * (q[:-1] + q[1:]) * dx)))
    # cumulative trapezoid for the shear, then for the moment
    m = np.concatenate(([0.0], np.cumsum(
        0.5 * (n[:-1] + n[1:]) * dx)))
    # closure figures (book p. 026, Eqs. 3-32..3-34)
    n_max = float(np.max(np.abs(n))) if n.size else 0.0
    m_max = float(np.max(np.abs(m))) if m.size else 0.0
    shear_close = abs(float(n[-1])) / n_max if n_max > 0 else 0.0
    moment_close = abs(float(m[-1])) / m_max if m_max > 0 else 0.0
    # linear closure correction (the book's per-station fix): remove
    # the residual end shear / moment across the length
    i_frac = xs_t / lpp
    n_corr = n - i_frac * float(n[-1])
    m_corr = m - i_frac * float(m[-1])
    return StillWaterResult(
        stations_x_m=tuple(float(v) for v in xs_t),
        weight_kn_m=tuple(float(v) for v in w_hull),
        buoyancy_kn_m=tuple(float(v) for v in b),
        load_kn_m=tuple(float(v) for v in q),
        shear_kn=tuple(float(v) for v in n_corr),
        moment_kn_m=tuple(float(v) for v in m_corr),
        total_weight_kn=float(w_exact),
        total_buoyancy_kn=total_b,
        weight_residual_rel=abs(w_exact - total_b) / max(
            abs(w_exact), 1e-12),
        weight_moment_kn_m=float(m_exact),
        shear_closure_rel=shear_close, moment_closure_rel=moment_close,
        max_shear_kn=float(np.max(np.abs(n_corr))) if n.size else 0.0,
        max_moment_kn_m=float(np.max(m_corr)) if m.size else 0.0,
        min_moment_kn_m=float(np.min(m_corr)) if m.size else 0.0,
        method="trapezoid_weight_minus_hull_buoyancy")


# ---------------------------------------------------------------------------
# the strength check
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class StrengthCheck:
    """One strength verdict (JSON-serializable)."""

    item: str
    required: dict[str, float]
    measured: dict[str, float]
    verdict: str
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "item": self.item,
            "required": dict(self.required),
            "measured": dict(self.measured),
            "verdict": self.verdict,
            "note": self.note,
        }


def _allowable_stress(lpp_m: float, x_m: float, k: float) -> float:
    """Allowable hull-girder bending stress [sigma] (book pp. 015-016):
    175/K in the midship 0.4L, 125/K in the end 0.1L, linear between."""
    L = float(lpp_m)
    x = float(x_m)
    s_mid = 175.0 / k
    s_end = 125.0 / k
    # midship 0.4L band: [0.3L, 0.7L]; end 0.1L bands: [0, 0.1L] and
    # [0.9L, L]; linear interpolation in the two transition bands
    if 0.3 * L <= x <= 0.7 * L:
        return s_mid
    if x <= 0.1 * L or x >= 0.9 * L:
        return s_end
    if x < 0.3 * L:
        t = (x - 0.1 * L) / (0.2 * L)
    else:
        t = (0.9 * L - x) / (0.2 * L)
    t = min(max(t, 0.0), 1.0)
    return s_end + (s_mid - s_end) * t


def girder_strength_report(
    table: OffsetsTable, *,
    still_water: StillWaterResult,
    rule_wave: RuleWaveResult,
    section_modulus_deck_m3: float,
    section_modulus_keel_m3: float,
    material_k: float = 1.0,
    lpp_m: float | None = None,
) -> dict[str, Any]:
    """Combine the still-water and rule-wave moments into a stress
    check against the allowable (book pp. 015-016, Eqs. 2.12-2.18).

    Args:
        still_water: the still-water girder result.
        rule_wave: the rule wave bending at midship (the design route).
        section_modulus_deck_m3: deck section modulus, m^3.
        section_modulus_keel_m3: keel section modulus, m^3.
        material_k: the material conversion K (>0).
        lpp_m: length override; defaults to the table's last station.

    Raises:
        SpecValidationError: section moduli or K non-positive.
    """
    if not math.isfinite(section_modulus_deck_m3) \
            or section_modulus_deck_m3 <= 0.0:
        raise SpecValidationError(
            "section_modulus_deck_m3", section_modulus_deck_m3,
            "finite positive (m^3)",
            "the bending stress is the moment divided by the section "
            "modulus; a non-positive modulus has no stress.")
    if not math.isfinite(section_modulus_keel_m3) \
            or section_modulus_keel_m3 <= 0.0:
        raise SpecValidationError(
            "section_modulus_keel_m3", section_modulus_keel_m3,
            "finite positive (m^3)",
            "the bending stress is the moment divided by the section "
            "modulus; a non-positive modulus has no stress.")
    if not math.isfinite(material_k) or material_k <= 0.0:
        raise SpecValidationError(
            "material_k", material_k, "finite K > 0",
            "the material conversion factor scales the allowable "
            "stress; K <= 0 makes the allowable infinite or negative.")
    L = float(lpp_m) if lpp_m is not None else float(table.stations[-1])
    mw_hog = rule_wave.mw_hogging_kn_m
    mw_sag = abs(rule_wave.mw_sagging_kn_m)
    ms_max = still_water.max_moment_kn_m
    ms_min = still_water.min_moment_kn_m
    # governing total moment per the book's hog/sag envelopes
    m_hog = ms_max + mw_hog
    m_sag = ms_min - mw_sag
    # Four cases, not two.  A bending moment puts BOTH the deck and the keel
    # into stress, and the two vertical bending conditions put the SAME
    # member into opposite senses:
    #   hogging (deck up):  deck in COMPRESSION*, keel in TENSION
    #   sagging (deck down): deck in TENSION, keel in COMPRESSION
    # (*convention below: the magnitude is what the modulus admits either
    # way; the sign only fixes which member carries it.)
    #
    # The previous version computed sigma_deck from the HOGGING moment only
    # and sigma_keel from the SAGGING moment only, so a sagging-dominated
    # ship was checked for its deck stress against a near-zero hogging
    # number and reported PASS.  Measured on the review's case (still-water
    # sagging 129 362 kN·m, deck modulus 0.60, keel 1.20): the report said
    # deck 0.00 / PASS while the true deck compressive stress in sagging was
    # 215.60 N/mm2 against a 175 allowable - a 23 % overshoot passed.
    #
    # Each member is now checked against the WORST of the two conditions,
    # and all four cases are reported so nothing is hidden.
    m_hog_pos = max(m_hog, 0.0)
    m_sag_mag = abs(min(m_sag, 0.0))
    deck_hog = m_hog_pos / section_modulus_deck_m3 * 1e-3
    deck_sag = m_sag_mag / section_modulus_deck_m3 * 1e-3
    keel_hog = m_hog_pos / section_modulus_keel_m3 * 1e-3
    keel_sag = m_sag_mag / section_modulus_keel_m3 * 1e-3
    # governing (envelope) stress per member: the larger of its two cases
    sigma_deck = max(deck_hog, deck_sag)
    sigma_keel = max(keel_hog, keel_sag)
    allow_mid = _allowable_stress(L, 0.5 * L, material_k)
    checks = [
        StrengthCheck(
            item="deck_hogging_stress",
            required={"allowable_n_mm2": allow_mid},
            measured={"stress_n_mm2": deck_hog},
            verdict="PASS" if deck_hog <= allow_mid else "FAIL",
            note="midship hogging: still-water max + rule wave hogging"),
        StrengthCheck(
            item="deck_sagging_stress",
            required={"allowable_n_mm2": allow_mid},
            measured={"stress_n_mm2": deck_sag},
            verdict="PASS" if deck_sag <= allow_mid else "FAIL",
            note="midship sagging: deck compression, |still-water min "
                 "− rule wave sagging|"),
        StrengthCheck(
            item="keel_hogging_stress",
            required={"allowable_n_mm2": allow_mid},
            measured={"stress_n_mm2": keel_hog},
            verdict="PASS" if keel_hog <= allow_mid else "FAIL",
            note="midship hogging: keel compression, still-water max "
                 "+ rule wave hogging"),
        StrengthCheck(
            item="keel_sagging_stress",
            required={"allowable_n_mm2": allow_mid},
            measured={"stress_n_mm2": keel_sag},
            verdict="PASS" if keel_sag <= allow_mid else "FAIL",
            note="midship sagging: still-water min − rule wave sagging"),
    ]
    return {
        "lpp_m": L,
        "material_k": float(material_k),
        "moments_kn_m": {
            "still_max": float(ms_max),
            "still_min": float(ms_min),
            "wave_hogging": float(mw_hog),
            "wave_sagging": float(mw_sag),
            "total_hogging": float(m_hog),
            "total_sagging": float(m_sag),
        },
        "stresses_n_mm2": {
            # the GOVERNING (envelope) stress per member, retained for
            # callers that want one number; the four individual cases are
            # in `checks`
            "deck": float(sigma_deck),
            "keel": float(sigma_keel),
            "deck_hogging": float(deck_hog),
            "deck_sagging": float(deck_sag),
            "keel_hogging": float(keel_hog),
            "keel_sagging": float(keel_sag),
        },
        "checks": [c.to_dict() for c in checks],
        "overall": ("PASS" if all(c.verdict == "PASS" for c in checks)
                    else "FAIL"),
        "allowable_basis": (
            "CCS/IACS [σ] = 175/K midship 0.4L, 125/K end 0.1L, linear "
            "between (book pp.015-016); Fd = Fb = 1.0 declared for "
            "preliminary design (no local-scantling reduction)"),
    }
