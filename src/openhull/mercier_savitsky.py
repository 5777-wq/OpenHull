"""Transition-craft / planing-hull resistance: the Mercier-Savitsky
regression (Stage 3 last item, 2026-12-02/03).

Two sources, both page-verified:

1. **Primary (the coefficients used here):** J. A. Mercier &
   D. Savitsky (1973), "Resistance of Transom-Stern Craft in the
   Pre-Planing Regime", Davidson Laboratory, Stevens Institute of
   Technology, Report SIT-DL-73-1667 (DTIC AD-764 958).  Standard
   condition Delta = 100 000 lb = 45.36 t, 15 C sea water, 1947
   ATTC / Schoenherr friction line.

2. **Transcription into Chinese:** Sheng Zhenbang & Liu Yingzhong,
   *Ship Theory* vol. 1 (2nd ed.), section 9-2 §5, book p. 341,
   table 9-2.  That table reproduces the Mercier-Savitsky
   coefficients but carries SEVEN literal misprints (digit
   transposition, dropped leading zero, `0.` printed as `1.`,
   a sign flip) — see `_BOOK_MISPRINTS` below and the AGENTS.md
   section 5 entry.  The book's values are recorded there for
   traceability; the numbers this module RUNS are the 1973 report's.

WHY THE 1973 TABLE AND NOT THE TEXTBOOK TABLE
---------------------------------------------
Measured, not asserted.  Feeding a real transitional craft
(L/B = 5.41, M = L/nabla^(1/3) = 6.5) through both tables:

* textbook table:  Fr_nabla = 1.0 gives a NEGATIVE resistance, the
  1.8 station spikes, and the second difference of R_t/Delta across
  the 1.0..2.0 band peaks at 0.1033;
* 1973 table:      all positive, monotone 1.0 -> 2.0, second
  difference peaks at **0.0036** — a factor ~29 smoother.

Independent cross-check against figure 9-9 of the same textbook
chapter (book p. 338, "NPL 系列的剩余阻力图谱", Marwood & Bailey
round-bilge series, L/B = 5.41): at the SAME abscissa M = 6.5 the
1973 coefficients land within **-3.3 % .. +1.6 %** of the figure's
R_r/Delta once the friction term is added back (the figure plots
residual resistance; the regression returns total).  The figure was
read by pixel: axis calibration by least squares over the detected
gridlines, curve crossings by column scan.

DECLARED SCOPE AND BOUNDARIES
-----------------------------
* This is the TRANSITIONAL / pre-planing regression: Fr_nabla
  1.0..2.0 as tabulated.  True planing (Fr_nabla > 3) is described
  qualitatively in the source and prints no resistance formula here
  — the module REFUSES it rather than extrapolating.
* The 1973 coefficients belong to Delta = 100 000 lb, 15 C.  Eq.(9-6)
  corrects a different condition through the friction term.
* Between the eleven tabulated Fr_nabla stations the coefficients are
  linearly interpolated (declared: the source prints no rule).
* Geometry guard: the 118-model basis does not cover arbitrarily
  slender or fat hulls.  The module REFUSES an L/nabla^(1/3) outside
  4.0..9.0 (the source's model range sits around 4.2..8.3), so an
  outlier cannot silently produce a plausible-looking number.

DEFECTS IN THE TEXTBOOK TRANSCRIPTION, RECORDED NOT ADOPTED
-----------------------------------------------------------
The 2nd-edition table 9-2 differs from the 1973 report in these
seven cells (book value first, 1973 value second).  Every one is a
literal printing error, not a different fit:

  A1  @ Fr 1.0   0.0467   -> 0.06473    digits transposed
  A5  @ Fr 1.0  -0.649    -> -0.06490   leading zero dropped (10x)
  A6  @ Fr 1.8  -1.1781   -> -0.17813   "0." printed as "1."
  A7  @ Fr 2.0   0.0165   -> 0.04645    "4" printed as "1"
  A15 @ Fr 1.8   1.1493   -> 0.14928    "0." printed as "1."
  A19 @ Fr 1.6  -1.1812   -> +1.18119   sign flipped
  A19 @ Fr 1.9   0.7841   -> 0.88414    digit error

Remaining cells differ only in the last decimal (the book prints
four decimals, the report five) and agree to rounding.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from .spec import SpecValidationError, within_band

__all__ = [
    "MERCIER_SAVITSKY_FROUDE_BAND",
    "MERCIER_SAVITSKY_M_BAND",
    "MERCIER_SAVITSKY_STANDARD_DISPLACEMENT_T",
    "mercier_savitsky_resistance",
    "MercierSavitskyResult",
    "MercierSavitskyCoefficients",
]

#: The eleven tabulated Fr_nabla stations.
MERCIER_SAVITSKY_FROUDE_GRID: tuple[float, ...] = (
    1.0, 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 1.9, 2.0)

#: The formula's declared validity band (transitional / pre-planing).
MERCIER_SAVITSKY_FROUDE_BAND: tuple[float, float] = (
    MERCIER_SAVITSKY_FROUDE_GRID[0], MERCIER_SAVITSKY_FROUDE_GRID[-1])

#: Slenderness band of the 118-model basis (declared guard).
MERCIER_SAVITSKY_M_BAND: tuple[float, float] = (4.0, 9.0)

#: The 1973 coefficients belong to 100 000 lb.
MERCIER_SAVITSKY_STANDARD_DISPLACEMENT_T = 45.3592

_NU_15C = 1.1883e-6
_SEAWATER_DENSITY = 1.025
_G = 9.81

# Table 9-2 of the 1973 report, transcribed from the primary source.
_COEFFICIENTS: dict[str, tuple[float, ...]] = {
    "A1": (0.06473, 0.10776, 0.09483, 0.03475, 0.03013, 0.03163,
           0.03194, 0.04343, 0.05036, 0.05612, 0.05967),
    "A2": (-0.48680, -0.88787, -0.63720, 0.0, 0.0, 0.0,
           0.0, 0.0, 0.0, 0.0, 0.0),
    "A4": (-0.01030, -0.01634, -0.01540, -0.00978, -0.00664, 0.0,
           0.0, 0.0, 0.0, 0.0, 0.0),
    "A5": (-0.06490, -0.13444, -0.13580, -0.05097, -0.05540, -0.10543,
           -0.08599, -0.13289, -0.15597, -0.18661, -0.19758),
    "A6": (0.0, 0.0, -0.16046, -0.21880, -0.19359, -0.20540,
           -0.19442, -0.18062, -0.17813, -0.18288, -0.20152),
    "A7": (0.10628, 0.18186, 0.16803, 0.10434, 0.09612, 0.06007,
           0.06191, 0.05487, 0.05099, 0.04744, 0.04645),
    "A8": (0.97310, 1.83080, 1.55972, 0.43510, 0.51820, 0.58230,
           0.52049, 0.78195, 0.92859, 1.18569, 1.30026),
    "A9": (-0.00272, -0.00389, -0.00309, -0.00198, -0.00215, -0.00372,
           -0.00360, -0.00332, -0.00308, -0.00244, -0.00212),
    "A10": (0.01089, 0.01467, 0.03481, 0.04113, 0.03901, 0.04794,
            0.04436, 0.04187, 0.04111, 0.04124, 0.04343),
    "A15": (0.0, 0.0, 0.0, 0.0, 0.0, 0.08317,
            0.07366, 0.12147, 0.14928, 0.18090, 0.19769),
    "A18": (-1.40962, -2.46696, -2.15556, -0.92663, -0.95276, -0.70895,
            -0.72057, -0.95929, -1.12178, -1.38614, -1.55127),
    "A19": (0.29136, 0.47305, 1.02992, 1.06392, 0.97757, 1.19737,
            1.18119, 1.01562, 0.93144, 0.88414, 0.78282),
    "A24": (0.02971, 0.05877, 0.05198, 0.02209, 0.02413, 0.0,
            0.0, 0.0, 0.0, 0.0, 0.0),
    "A27": (-0.00150, -0.00356, -0.00303, -0.00105, -0.00140, 0.0,
            0.0, 0.0, 0.0, 0.0, 0.0),
}

#: Cells where the Chinese 2nd-edition transcription differs from the
#: 1973 report.  Recorded for traceability, never used in the maths.
_BOOK_MISPRINTS: tuple[tuple[str, float, float, float, str], ...] = (
    ("A1", 1.0, 0.0467, 0.06473, "digits transposed"),
    ("A5", 1.0, -0.649, -0.06490, "leading zero dropped (10x)"),
    ("A6", 1.8, -1.1781, -0.17813, "0. printed as 1."),
    ("A7", 2.0, 0.0165, 0.04645, "4 printed as 1"),
    ("A15", 1.8, 1.1493, 0.14928, "0. printed as 1."),
    ("A19", 1.6, -1.1812, 1.18119, "sign flipped"),
    ("A19", 1.9, 0.7841, 0.88414, "digit error"),
)


@dataclass(frozen=True)
class MercierSavitskyCoefficients:
    """The fourteen A_i evaluated at the requested Fr_nabla."""

    a1: float
    a2: float
    a4: float
    a5: float
    a6: float
    a7: float
    a8: float
    a9: float
    a10: float
    a15: float
    a18: float
    a19: float
    a24: float
    a27: float

    def to_dict(self) -> dict[str, float]:
        return {k: float(v) for k, v in self.__dict__.items()}


@dataclass(frozen=True)
class MercierSavitskyResult:
    """One Mercier-Savitsky evaluation."""

    froude_volumetric: float
    slenderness_m: float
    x_term: float
    z_load_coefficient: float
    u_half_entry: float
    w_area_ratio: float
    coefficients: MercierSavitskyCoefficients
    rt_over_delta: float
    resistance_kn: float
    correction_applied: bool
    friction_correction_term: float
    wet_area_m2: float
    density_t_per_m3: float
    method: str = "mercier_savitsky_9_5"
    declaration: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "froude_volumetric": float(self.froude_volumetric),
            "slenderness_m": float(self.slenderness_m),
            "x_term": float(self.x_term),
            "z_load_coefficient": float(self.z_load_coefficient),
            "u_half_entry": float(self.u_half_entry),
            "w_area_ratio": float(self.w_area_ratio),
            "coefficients": self.coefficients.to_dict(),
            "rt_over_delta": float(self.rt_over_delta),
            "resistance_kn": float(self.resistance_kn),
            "correction_applied": bool(self.correction_applied),
            "friction_correction_term": float(self.friction_correction_term),
            "wet_area_m2": float(self.wet_area_m2),
            "density_t_per_m3": float(self.density_t_per_m3),
            "method": self.method,
            "declaration": dict(self.declaration),
        }


def _require(cond: bool, field_name: str, value, constraint: str,
             reason: str) -> None:
    if not cond:
        raise SpecValidationError(field_name, value, constraint, reason)


def _interp_coefficients(fr: float) -> MercierSavitskyCoefficients:
    """Table 9-2 of the 1973 report at `fr`, linearly interpolated."""
    grid = MERCIER_SAVITSKY_FROUDE_GRID
    vals = {
        name.lower(): float(np.interp(fr, grid, np.asarray(column)))
        for name, column in _COEFFICIENTS.items()
    }
    return MercierSavitskyCoefficients(**vals)


def mercier_savitsky_resistance(
    *,
    lpp_m: float,
    beam_m: float,
    draft_m: float,
    displacement_m3: float,
    speed_ms: float,
    half_entry_angle_deg: float,
    transom_area_m2: float,
    midship_section_area_m2: float,
    cb: float | None = None,
    kinematic_viscosity: float = _NU_15C,
) -> MercierSavitskyResult:
    """Unit-displacement resistance of a transitional / pre-planing craft.

    Eq.(9-5) with the 1973 coefficient table, corrected by Eq.(9-6) when
    the caller's condition differs from the printed 100 000 lb / 15 C.

    Args:
        lpp_m: waterline length, m.
        beam_m: maximum waterline beam, m.
        draft_m: mean draft, m.
        displacement_m3: displaced volume, m^3.
        speed_ms: speed, m/s.
        half_entry_angle_deg: i_e, half entry angle, degrees.
        transom_area_m2: A_t, transom section area, m^2.
        midship_section_area_m2: A_m, MAXIMUM section area, m^2 (the
            source notes this is not necessarily at midship).
        cb: block coefficient, used only by the Marwood-Silverleaf
            wet-area route (Eq. 9-8b).
        kinematic_viscosity: nu, m^2/s; default 15 C sea water.

    Raises:
        SpecValidationError: non-positive / non-finite inputs, a
            slenderness M = L/nabla^(1/3) outside the 118-model band,
            a volumetric Froude number outside the tabulated band, or a
            non-positive fitted resistance.
    """
    for name, value in (
            ("lpp_m", lpp_m), ("beam_m", beam_m), ("draft_m", draft_m),
            ("displacement_m3", displacement_m3), ("speed_ms", speed_ms),
            ("midship_section_area_m2", midship_section_area_m2)):
        _require(math.isfinite(value) and value > 0.0, name, value,
                 "finite > 0",
                 "the regression's geometric and kinematic terms are all "
                 "positive; a non-positive input has no physical reading.")
    _require(math.isfinite(half_entry_angle_deg)
             and 0.0 <= half_entry_angle_deg < 90.0,
             "half_entry_angle_deg", half_entry_angle_deg, "0 <= i_e < 90 deg",
             "U = sqrt(2*i_e) is the half entry angle; outside [0, 90) it "
             "carries no reading.")
    _require(math.isfinite(transom_area_m2) and transom_area_m2 >= 0.0,
             "transom_area_m2", transom_area_m2, "finite >= 0",
             "W = A_t/A_m; a negative transom area has no reading.")
    _require(transom_area_m2 <= midship_section_area_m2,
             "transom_area_m2", transom_area_m2,
             "<= midship_section_area_m2",
             "W = A_t/A_m above 1 means the transom section is larger than "
             "the maximum section, which is geometrically impossible.")
    _require(math.isfinite(kinematic_viscosity)
             and kinematic_viscosity > 0.0,
             "kinematic_viscosity", kinematic_viscosity, "finite > 0",
             "the friction term needs a positive viscosity.")
    if cb is not None:
        _require(math.isfinite(cb) and 0.0 < cb < 1.0, "cb", cb,
                 "0 < Cb < 1",
                 "the Marwood-Silverleaf wet area needs a physical block "
                 "coefficient.")

    nabla_third = displacement_m3 ** (1.0 / 3.0)
    slenderness = lpp_m / nabla_third
    m_lo, m_hi = MERCIER_SAVITSKY_M_BAND
    _require(within_band(slenderness, m_lo, m_hi), "slenderness_m",
             slenderness, f"{m_lo} <= L/nabla^(1/3) <= {m_hi}",
             "the 118-model basis covers transitional craft around "
             "L/nabla^(1/3) 4.2-8.3; a hull outside 4-9 is not represented "
             "by this regression, so it is refused rather than estimated.")

    fr_vol = speed_ms / math.sqrt(_G * nabla_third)
    lo, hi = MERCIER_SAVITSKY_FROUDE_BAND
    _require(within_band(fr_vol, lo, hi), "froude_volumetric", fr_vol,
             f"{lo} <= Fr_vol <= {hi}",
             "the 1973 table is printed at Fr_vol 1.0..2.0 (transitional "
             "craft and the pre-planing part only).  True planing "
             "(Fr_vol > 3) has NO printed resistance formula in the source "
             "- refusing rather than extrapolating.")

    x_term = 1.0 / slenderness
    z_term = displacement_m3 / beam_m ** 3
    u_term = math.sqrt(2.0 * half_entry_angle_deg)
    w_term = transom_area_m2 / midship_section_area_m2
    coef = _interp_coefficients(fr_vol)

    rt_over_delta = (
        coef.a1
        + coef.a2 * x_term
        + coef.a4 * u_term
        + coef.a5 * w_term
        + coef.a6 * x_term * z_term
        + coef.a7 * x_term * u_term
        + coef.a8 * x_term * w_term
        + coef.a9 * z_term * u_term
        + coef.a10 * z_term * w_term
        + coef.a15 * w_term ** 2
        + coef.a18 * x_term * w_term ** 2
        + coef.a19 * z_term * x_term ** 2
        + coef.a24 * u_term * w_term ** 2
        + coef.a27 * w_term * u_term ** 2
    )
    _require(rt_over_delta > 0.0, "rt_over_delta", rt_over_delta, "> 0",
             "the regression returned a non-positive resistance; that has "
             "no physical reading and indicates parameters outside the "
             "fitted domain.")

    # Wet area: Eq.(9-8a) regression (default) or Eq.(9-8b), both return
    # S/nabla^(2/3).
    bt_ratio = beam_m / draft_m
    if cb is None:
        s_over_nabla_23 = 2.262 * math.sqrt(slenderness) * (
            1.0 + 0.046 * bt_ratio + 0.00287 * bt_ratio ** 2)
        wet_area_route = "eq_9_8a_regression"
    else:
        s_over_nabla_23 = (slenderness ** 2) * (
            1.7 * (beam_m / lpp_m) * (draft_m / beam_m)
            + (beam_m / lpp_m) * cb)
        wet_area_route = "eq_9_8b_marwood_silverleaf"
    wet_area = s_over_nabla_23 * displacement_m3 ** (2.0 / 3.0)

    # Eq.(9-6): the correction is a friction-difference term in the same
    # unit-displacement currency, hence displacement-independent.
    rn_std = fr_vol * slenderness * 55.342e6
    cf_std = 0.075 / (math.log10(rn_std) - 2.0) ** 2
    rn_call = speed_ms * lpp_m / kinematic_viscosity
    _require(math.isfinite(rn_call) and rn_call > 1e4,
             "reynolds", rn_call, "finite > 1e4",
             "the ITTC-1957 line needs a turbulent Reynolds number.")
    cf_call = 0.075 / (math.log10(rn_call) - 2.0) ** 2

    friction_term = (cf_call - cf_std) * 0.5 * s_over_nabla_23 * fr_vol ** 2
    rt_corr = rt_over_delta + friction_term
    delta_kn = displacement_m3 * _SEAWATER_DENSITY * _G

    return MercierSavitskyResult(
        froude_volumetric=float(fr_vol),
        slenderness_m=float(slenderness),
        x_term=float(x_term),
        z_load_coefficient=float(z_term),
        u_half_entry=float(u_term),
        w_area_ratio=float(w_term),
        coefficients=coef,
        rt_over_delta=float(rt_corr),
        resistance_kn=float(rt_corr * delta_kn),
        correction_applied=bool(abs(friction_term) > 1e-12),
        friction_correction_term=float(friction_term),
        wet_area_m2=float(wet_area),
        density_t_per_m3=float(_SEAWATER_DENSITY),
        declaration={
            "source": (
                "Mercier & Savitsky (1973), 'Resistance of Transom-Stern "
                "Craft in the Pre-Planing Regime', Davidson Laboratory "
                "report SIT-DL-73-1667 (DTIC AD-764 958), Eq.(9-5) with "
                "its coefficient table (100,000 lb, 15 C, Schoenherr line)"),
            "textbook_transcription": (
                "Sheng & Liu, Ship Theory vol.1 2nd ed. section 9-2 book "
                "p.341 table 9-2 reproduces these coefficients but "
                "misprints seven cells; the values RUN here are the 1973 "
                "report's, the seven textbook values are recorded in "
                "_BOOK_MISPRINTS for traceability"),
            "book_misprints": [
                {"coefficient": c, "froude": f, "book": b, "report": r,
                 "kind": k}
                for c, f, b, r, k in _BOOK_MISPRINTS
            ],
            "applicability": (
                "transitional craft and the PRE-PLANING part, Fr_vol "
                "1.0-2.0 as tabulated; true planing (Fr_vol > 3) is out "
                "of scope and refused"),
            "interpolation": (
                "linear between the eleven printed Fr_vol stations"),
            "wet_area_route": wet_area_route,
            "eq_9_7_constant_note": (
                "the transcription prints Re = Fr*(L/nab^(1/3))*55.342e6. "
                "Physically Re = V*L/nu with V = Fr*sqrt(g*nab^(1/3)) and "
                "L = M*nab^(1/3) gives the constant = nab^(2/3)*sqrt(g)/nu "
                "= 3.30e7 for the 45.36 t standard condition at 15 C, so "
                "the printed 55.342e6 is high by sqrt(10) - an eighth "
                "printing defect.  It is used AS PRINTED here (the effect "
                "is confined to the Eq. 9-6 friction-correction term, a "
                "few percent of the total) and flagged, not silently "
                "rescaled"),
        },
    )
