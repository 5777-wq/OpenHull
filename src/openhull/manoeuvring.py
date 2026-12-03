"""Manoeuvrability: the Nomoto first-order response and the K/T indices
(Stage 3 last item, the manoeuvrability half; 2026-12-03).

Source: Sheng Zhenbang & Liu Yingzhong, *Ship Theory* vol. 2 (2nd ed.),
Part 4 ch. 2 "船舶操纵", book pp. 287-293 — read from the TYPESET PDF
page images, not from the OCR.  AGENTS.md section 5 entry of the same
date.

WHAT THIS MODULE DOES, AND WHAT IT DELIBERATELY REFUSES
-------------------------------------------------------
The book is explicit (p.293) that the response-model parameters are
normally measured: "响应模型中的参数一般通过实船或自航模试验来确定，
而不必通过水动力导数来计算".  It prints NO empirical regression for K
and T on a hull's principal dimensions — and this project will not
invent one without a page-verified source.

So there are two honest directions and one refusal:

  FORWARD  (derivatives -> K/T):  given the ten hydrodynamic
           derivatives Yv_dot, Yv, Yr, Yr_dot, Nv_dot, Nv, Nr, Nr_dot,
           Y_delta, N_delta, Eq.(2-14) gives T1*T2, T1+T2, T3 and K,
           hence T = T1+T2-T3 by Eq.(2-15).  The response curves then
           follow from Eqs.(2-33)/(2-34)/(2-35)/(2-38)/(2-41).

  INVERSE  (measured K/T -> curves):  given K and T from a trial (or
           from a chicken-wire estimate), produce the step response,
           the steady turning rate and diameter, the heading angle,
           the unit-rudder heading response, the non-dimensional
           K'/T', and a Table 2-2 plausibility verdict.

  REFUSAL  (hull dimensions -> K/T):  refused, naming the missing
           derivatives.  Silently deriving K/T from L, B, T would be
           exactly the kind of unanchored guess section 5 exists to
           prevent.

EQUATIONS (all from the rendered pages)
---------------------------------------
  (2-11)  m(u_dot - v r) = X,  m(v_dot + u r) = Y,  Izz r_dot = N
          linearised with derivatives; the second and third are the
          coupled v/r pair this module reduces.
  (2-13)  T1 T2 r_ddot + (T1 + T2) r_dot + r = K T3 delta_dot + K delta
  (2-14)  T1T2   = [(m - Yv_dot)(Izz - Nr_dot) - Yr_dot Nv_dot]
                   / [Yv Nr + Nv (m u1 - Yr)]
          T1+T2  = [-Nr (m - Yv_dot) - (Izz - Nr_dot) Yv
                    - Yr_dot Nv_dot + (m u1 - Yr) Nv_dot]
                   / [Yv Nr + Nv (m u1 - Yr)]
          T3     = [Y_delta Nv_dot + N_delta (m - Yv_dot)]
                   / [Y_delta Nv_dot - N_delta Yv_dot]
          K      = [Y_delta Nv_dot - N_delta Yv_dot]
                   / [Yv Nr + Nv (m u1 - Yr)]
  (2-15)  T r_dot + r = K delta,        T = T1 + T2 - T3
  (2-16/17) I r_dot + N r = M delta,    T = I/N,  K = M/N
  (2-33)  r = K delta (1 - exp(-t/T))
  (2-34)  rc = K delta
  (2-35)  D = 2 Vc / rc
  (2-36)  K' = K L / V0,   T' = T V0 / L
  (2-38)  psi = K delta t + K delta T exp(-t/T) - K delta T
  (2-40)  psi = K delta (t - T)
  (2-41)  psi/delta = K (t + T exp(-t/T) - T)

SIGNS AND UNITS, DECLARED
--------------------------
The derivative symbols above use the book's own partial-derivative
notation: e.g. `Yv` means dY/dv and `Yv_dot` means dY/dv_dot.  The
book's declared signs (p.292): Yv < 0, Nv < 0 (small), Yr of either
sign, Nr << 0, Y_delta < 0, N_delta > 0, |Yv_dot| ~ m, |Nr_dot| ~ Izz.
K and T are in SI: K [1/s per rad of rudder], T [s].
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from .spec import SpecValidationError, within_band

__all__ = [
    "MANOEUVRING_KT_BANDS",
    "rg_from_derivatives",
    "kt_from_measured",
    "kt_from_dimensions",
    "step_response_rate",
    "heading_after_step",
    "unit_rudder_heading_response",
    "turning_diameter_m",
    "kt_plausibility",
    "ManoeuvringDerivatives",
    "ManoeuvringResult",
]

#: Table 2-2 (book p.293) — typical K'/T' bands, the plausibility referee.
#: name -> (length_min_m, length_max_m, k_prime_min, k_prime_max,
#:          t_prime_min, t_prime_max)
MANOEUVRING_KT_BANDS: dict[str, tuple[float, float, float, float,
                                       float, float]] = {
    "full_load_cargo": (100.0, 160.0, 1.2, 2.0, 1.5, 2.5),
    "full_load_tanker": (150.0, 250.0, 1.7, 3.0, 3.0, 6.0),
    # the two point values below are single-ship readings, so their band
    # is a small +-20 % window rather than a published range
    "whale_catcher": (57.0, 57.0, 1.30 * 0.8, 1.30 * 1.2, 0.80 * 0.8, 0.80 * 1.2),
    "patrol_boat": (51.5, 51.5, 1.70 * 0.8, 1.70 * 1.2, 1.60 * 0.8, 1.60 * 1.2),
}


def _require(cond: bool, field_name: str, value, constraint: str,
             reason: str) -> None:
    if not cond:
        raise SpecValidationError(field_name, value, constraint, reason)


@dataclass(frozen=True)
class ManoeuvringDerivatives:
    """The ten hydrodynamic derivatives of the linear model, SI units.

    Naming follows the book's partial-derivative notation: `yv` is dY/dv,
    `yv_dot` is dY/dv_dot, and so on.
    """

    m_kg: float
    izz_kg_m2: float
    u1_ms: float
    yv: float
    yv_dot: float
    yr: float
    yr_dot: float
    nv: float
    nv_dot: float
    nr: float
    nr_dot: float
    y_delta: float
    n_delta: float
    #: length between perpendiculars, m — only used by the Eq.(2-36)
    #: non-dimensionalisation, never by the Eq.(2-14) chain itself.
    lpp_m: float = 1.0


@dataclass(frozen=True)
class ManoeuvringResult:
    """One K/T evaluation plus the response figures derived from it."""

    k_per_s_per_rad: float
    t_s: float
    t1_plus_t2_s: float
    t1_t2_s2: float
    t3: float
    k_prime: float
    t_prime: float
    lpp_m: float
    v0_ms: float
    source: str
    declaration: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "k_per_s_per_rad": float(self.k_per_s_per_rad),
            "t_s": float(self.t_s),
            "t1_plus_t2_s": float(self.t1_plus_t2_s),
            "t1_t2_s2": float(self.t1_t2_s2),
            "t3": float(self.t3),
            "k_prime": float(self.k_prime),
            "t_prime": float(self.t_prime),
            "lpp_m": float(self.lpp_m),
            "v0_ms": float(self.v0_ms),
            "source": self.source,
            "declaration": dict(self.declaration),
        }


def rg_from_derivatives(d: ManoeuvringDerivatives) -> ManoeuvringResult:
    """Eq.(2-14) -> Eq.(2-15): the forward chain from derivatives to K/T.

    Returns K, T and the intermediate T1*T2, T1+T2, T3 so a caller can
    see which term drives the result.

    Raises:
        SpecValidationError: a denominator that vanishes (the response
            model degenerates), or a non-positive T (an unstable or
            non-physical craft under this linearisation).
    """
    for name, value in (
            ("m_kg", d.m_kg), ("izz_kg_m2", d.izz_kg_m2),
            ("u1_ms", d.u1_ms)):
        _require(math.isfinite(value) and value > 0.0, name, value,
                 "finite > 0",
                 "the hull's mass, yaw inertia and forward speed are all "
                 "positive; a non-positive one has no physical reading.")

    den1 = d.yv * d.nr + d.nv * (d.m_kg * d.u1_ms - d.yr)
    _require(abs(den1) > 1e-12, "denominator",
             den1, "|Yv*Nr + Nv*(m*u1 - Yr)| > 0",
             "the response-model denominator vanishes; the v/r pair "
             "cannot be eliminated - the derivatives given do not form a "
             "well-posed craft.")

    t1_t2 = ((d.m_kg - d.yv_dot) * (d.izz_kg_m2 - d.nr_dot)
             - d.yr_dot * d.nv_dot) / den1
    t1_plus_t2 = (
        -d.nr * (d.m_kg - d.yv_dot)
        - (d.izz_kg_m2 - d.nr_dot) * d.yv
        - d.yr_dot * d.nv_dot
        + (d.m_kg * d.u1_ms - d.yr) * d.nv_dot
    ) / den1

    den2 = d.y_delta * d.nv_dot - d.n_delta * d.yv_dot
    _require(abs(den2) > 1e-12, "denominator",
             den2, "|Y_delta*Nv_dot - N_delta*Yv_dot| > 0",
             "T3's denominator vanishes; the rudder has no effect on the "
             "yaw response under these derivatives.")
    t3 = (d.y_delta * d.nv_dot + d.n_delta * (d.m_kg - d.yv_dot)) / den2

    k = (d.y_delta * d.nv_dot - d.n_delta * d.yv_dot) / den1
    t = t1_plus_t2 - t3

    _require(math.isfinite(t) and t > 0.0, "t_s", t, "finite > 0",
             "T = I/N must be positive for a directionally stable craft "
             "under this linearisation; T <= 0 describes a divergent "
             "response that the first-order model cannot represent.")

    return ManoeuvringResult(
        k_per_s_per_rad=float(k),
        t_s=float(t),
        t1_plus_t2_s=float(t1_plus_t2),
        t1_t2_s2=float(t1_t2),
        t3=float(t3),
        k_prime=float(k * d.lpp_m / d.u1_ms),
        t_prime=float(t * d.u1_ms / d.lpp_m),
        lpp_m=float(d.lpp_m),
        v0_ms=float(d.u1_ms),
        source="eq_2_14_forward_from_hydrodynamic_derivatives",
        declaration={
            "source": (
                "Ship Theory vol.2 2nd ed. Part 4 ch.2, Eqs.(2-13)/(2-14)"
                "/(2-15), book pp.292-293"),
            "note": (
                "the book states the response parameters are normally "
                "MEASURED; this forward chain is the declared route for a "
                "caller that already has hydrodynamic derivatives"),
        },
    )


def kt_from_measured(
    *,
    k_per_s_per_rad: float,
    t_s: float,
    lpp_m: float,
    v0_ms: float,
) -> ManoeuvringResult:
    """The inverse chain: measured K and T -> non-dimensional indices.

    This is the route the book says is the normal one (trial or
    self-propelled-model measurement).  It does NOT derive K/T from
    dimensions; it takes them as given and only converts.

    Raises:
        SpecValidationError: non-positive K, T, L or V0.
    """
    for name, value in (("k_per_s_per_rad", k_per_s_per_rad),
                        ("t_s", t_s), ("lpp_m", lpp_m), ("v0_ms", v0_ms)):
        _require(math.isfinite(value) and value > 0.0, name, value,
                 "finite > 0",
                 "a measured K/T, the length and the reference speed are "
                 "all positive by definition.")
    return ManoeuvringResult(
        k_per_s_per_rad=float(k_per_s_per_rad),
        t_s=float(t_s),
        t1_plus_t2_s=float("nan"),
        t1_t2_s2=float("nan"),
        t3=float("nan"),
        k_prime=float(k_per_s_per_rad * lpp_m / v0_ms),
        t_prime=float(t_s * v0_ms / lpp_m),
        lpp_m=float(lpp_m),
        v0_ms=float(v0_ms),
        source="measured_kt_inverse",
        declaration={
            "source": (
                "Ship Theory vol.2 2nd ed. Part 4 ch.2, Eqs.(2-36), "
                "book p.293 - the trial-measurement route the source "
                "itself calls the normal one"),
        },
    )


def kt_from_dimensions(*args: Any, **kwargs: Any) -> None:
    """REFUSED: K/T cannot be predicted from a hull's dimensions alone.

    The source (p.293) states the response-model parameters are normally
    obtained from full-scale or self-propelled-model trials, NOT computed
    from hydrodynamic derivatives and certainly not from L, B, T.  It
    prints no empirical regression for that.  Refusing here is the point:
    a plausible-looking K/T conjured from dimensions would be an
    unanchored guess dressed as an engineering result.
    """
    raise SpecValidationError(
        "hydrodynamic_derivatives", None,
        "the ten derivatives, or measured K and T",
        "K/T is not a function of the hull's principal dimensions in the "
        "whitelisted source: the book says the response parameters are "
        "normally MEASURED (p.293), and it prints no regression on L/B/T. "
        "Supply either the hydrodynamic derivatives (Eq. 2-14 forward "
        "chain) or trial-measured K and T (inverse chain). "
        "A Kijima/Clarke regression is NOT whitelisted - no page-verified "
        "source is on hand.")


# ------------------------------------------------------------ response curves

def step_response_rate(
    *,
    k_per_s_per_rad: float,
    t_s: float,
    rudder_rad: float,
    time_s: float,
) -> float:
    """Eq.(2-33): yaw rate after a step rudder `r = K d (1 - e^(-t/T))`."""
    _require(math.isfinite(time_s) and time_s >= 0.0, "time_s", time_s,
             "finite >= 0", "time runs forward.")
    return k_per_s_per_rad * rudder_rad * (
        1.0 - math.exp(-time_s / t_s))


def heading_after_step(
    *,
    k_per_s_per_rad: float,
    t_s: float,
    rudder_rad: float,
    time_s: float,
) -> float:
    """Eq.(2-38): heading angle after a step, `psi = K d t + K d T e^(-t/T) - K d T`."""
    _require(math.isfinite(time_s) and time_s >= 0.0, "time_s", time_s,
             "finite >= 0", "time runs forward.")
    kd = k_per_s_per_rad * rudder_rad
    return kd * time_s + kd * t_s * math.exp(-time_s / t_s) - kd * t_s


def unit_rudder_heading_response(
    *,
    k_per_s_per_rad: float,
    t_s: float,
    time_s: float,
) -> float:
    """Eq.(2-41): `psi/delta = K (t + T e^(-t/T) - T)` — per radian of rudder."""
    _require(math.isfinite(time_s) and time_s >= 0.0, "time_s", time_s,
             "finite >= 0", "time runs forward.")
    return k_per_s_per_rad * (
        time_s + t_s * math.exp(-time_s / t_s) - t_s)


def turning_diameter_m(
    *,
    k_per_s_per_rad: float,
    rudder_rad: float,
    steady_speed_ms: float,
) -> float:
    """Eq.(2-35): steady turning diameter `D = 2 Vc / (K delta)`.

    Raises:
        SpecValidationError: zero rudder (no steady turn exists).
    """
    _require(math.isfinite(rudder_rad) and abs(rudder_rad) > 1e-12,
             "rudder_rad", rudder_rad, "|delta| > 0",
             "a zero rudder produces no steady turning circle; D is "
             "undefined.")
    rc = k_per_s_per_rad * rudder_rad
    _require(abs(rc) > 1e-12, "steady_turn_rate", rc, "|K*delta| > 0",
             "the steady turning rate vanishes; no circle exists.")
    return 2.0 * steady_speed_ms / abs(rc)


def kt_plausibility(
    *,
    k_prime: float,
    t_prime: float,
    lpp_m: float,
    ship_type: str | None = None,
) -> dict[str, Any]:
    """Judge K'/T' against Table 2-2 (book p.293).

    Reports in-band / out-of-band per index.  When `ship_type` is omitted
    every registered band whose length window contains `lpp_m` is
    consulted; a hull outside every length window gets an honest "no
    reference band" rather than a fabricated verdict.

    This is a PLAUSIBILITY advisory, not a design constraint: the table
    is a survey of typical values.
    """
    candidates = []
    for name, (l0, l1, k0, k1, t0, t1) in MANOEUVRING_KT_BANDS.items():
        if ship_type is not None and name != ship_type:
            continue
        if l0 <= lpp_m <= l1:
            candidates.append((name, k0, k1, t0, t1))

    if ship_type is not None and not candidates:
        return {
            "ship_type": ship_type,
            "verdict": "unknown_ship_type",
            "known": sorted(MANOEUVRING_KT_BANDS),
            "k_prime": k_prime,
            "t_prime": t_prime,
        }

    in_band = [
        {"band": n, "k_prime_in": k0 <= k_prime <= k1,
         "t_prime_in": t0 <= t_prime <= t1,
         "k_range": [k0, k1], "t_range": [t0, t1]}
        for n, k0, k1, t0, t1 in candidates
    ]
    if not in_band:
        return {"verdict": "no_reference_band", "lpp_m": lpp_m,
                "k_prime": k_prime, "t_prime": t_prime,
                "note": "no Table 2-2 band covers this length"}
    return {
        "verdict": ("in_band" if any(b["k_prime_in"] and b["t_prime_in"]
                                     for b in in_band) else "out_of_band"),
        "lpp_m": lpp_m,
        "k_prime": k_prime,
        "t_prime": t_prime,
        "bands": in_band,
    }
