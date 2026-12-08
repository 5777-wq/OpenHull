"""Inclining experiment: initial GM and the centre of gravity from shifts.

Source: Sheng Zhenbang & Liu Yingzhong, *Ship Theory*, vol. 1, 2nd ed.,
section 4-11 (book pp.80-82, formulas visually verified against the
scanned original, 2026-12-09; AGENTS.md section 5):

    tan(phi) = p * l / (Delta * GM)                          (4-49)
    zG = (zB + BM) - GM                                      (4-50)
    xG = xB + (zG - zB) * tan(theta)                         (4-51)
    GM = (1/Delta) * sum(M_i * tan(phi_i)) / sum(tan^2(phi_i))

with M_i = p_i * l_i the transverse heeling moment of shift i.  The
least-squares form is the book's own practical reduction of repeated
shifts (it weights every reading by tan^2, so a larger heel carries
more evidence).

Inputs are measured trial data: the displacement at the trial
waterline (from the observed fore/aft/mid drafts) and each shift's
weight, transverse distance and observed heel.  zB, BM and xB come from
the hydrostatics of that waterline.  Nothing is assumed about the hull:
the module is a reduction of the trial, not a prediction.

Scope: a still-water, freely floating trial.  Wind, mooring restraint,
free surfaces and the pendulums' own reading error are the surveyor's
concerns; the module reports the scatter of its own least-squares fit
so a bad trial is visible, and refuses degenerate data.
"""

from __future__ import annotations

import math

from .spec import SpecValidationError

__all__ = ["inclining_experiment"]


def _positive(value: object, field: str) -> float:
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        raise SpecValidationError(
            field, value, "a finite number > 0",
            f"the inclining reduction reads {field} as a physical "
            "quantity; a non-numeric value has no reading.",
        ) from None
    if not math.isfinite(number) or number <= 0.0:
        raise SpecValidationError(
            field, value, "finite > 0",
            f"{field} must be positive for the trial reduction.",
        )
    return number


def _normalise_shift(raw) -> tuple[float, float, float]:
    """Accept a mapping or a 3-tuple: (weight_t, distance_m, heel_deg)."""
    if isinstance(raw, dict):
        weight = raw.get("weight_t", raw.get("p_t"))
        distance = raw.get("distance_m", raw.get("l_m"))
        heel = raw.get("heel_deg", raw.get("angle_deg"))
    else:
        try:
            weight, distance, heel = raw
        except (TypeError, ValueError):
            raise SpecValidationError(
                "shift", raw, "a (weight_t, distance_m, heel_deg) triple "
                "or a mapping with those keys",
                "each inclining shift needs a moved weight, a transverse "
                "distance and the observed heel.",
            ) from None
    return (float(weight), float(distance), float(heel))


def inclining_experiment(
    *,
    displacement_t: float,
    shifts,
    km_m: float | None = None,
    zb_m: float | None = None,
    bm_m: float | None = None,
    trim_angle_deg: float | None = None,
    xb_m: float | None = None,
) -> dict:
    """Reduce an inclining trial to GM, zG (and xG when the data allow).

    Args:
        displacement_t: trial displacement, t.
        shifts: sequence of (weight_t, distance_m, heel_deg) triples or
            mappings with ``weight_t``/``distance_m``/``heel_deg``.
        km_m: KM = zB + BM at the trial waterline, m.  Either ``km_m``
            or both ``zb_m`` and ``bm_m``.
        zb_m / bm_m: the hydrostatic pair behind KM, m.
        trim_angle_deg: observed trim angle, deg (for xG); optional.
        xb_m: buoyancy centre at the trial waterline, m (for xG).

    Returns:
        ``gm_m``, ``zg_m``, optional ``xg_m``, the per-shift table and
        the least-squares scatter.
    """
    delta = _positive(displacement_t, "displacement_t")
    if km_m is None and (zb_m is None or bm_m is None):
        raise SpecValidationError(
            "km_m", None,
            "KM, or both zB and BM, at the trial waterline",
            "GM is measured, but the vertical centre of gravity is "
            "KM - GM; without KM the trial yields no zG.",
        )
    if km_m is not None:
        km = _positive(km_m, "km_m")
        if zb_m is not None:
            zb = _positive(zb_m, "zb_m")
        else:
            zb = None
        if bm_m is not None:
            bm = _positive(bm_m, "bm_m")
        else:
            bm = None
    else:
        zb = _positive(zb_m, "zb_m")
        bm = _positive(bm_m, "bm_m")
        km = zb + bm

    try:
        raw_shifts = list(shifts)
    except TypeError:
        raise SpecValidationError(
            "shifts", shifts, "a sequence of shifts",
            "the trial needs at least one weight shift.",
        ) from None
    if not raw_shifts:
        raise SpecValidationError(
            "shifts", [], "at least one (weight_t, distance_m, heel_deg) "
            "reading",
            "an inclining experiment with no shift measures nothing.",
        )

    rows = []
    m_tan = 0.0
    tan_sq = 0.0
    for index, raw in enumerate(raw_shifts):
        weight, distance, heel = _normalise_shift(raw)
        weight = _positive(weight, f"shifts[{index}].weight_t")
        if not math.isfinite(distance) or abs(distance) < 1e-12:
            raise SpecValidationError(
                f"shifts[{index}].distance_m", distance,
                "a finite non-zero transverse distance, m",
                "a shift with no transverse distance produces no "
                "heeling moment.",
            )
        if not math.isfinite(heel) or abs(heel) >= 89.0:
            raise SpecValidationError(
                f"shifts[{index}].heel_deg", heel,
                "a finite angle with |heel| < 89 deg",
                "the tangent form is unusable at 90 degrees.",
            )
        tan_phi = math.tan(math.radians(heel))
        moment = weight * distance
        rows.append({
            "weight_t": float(weight),
            "distance_m": float(distance),
            "heel_deg": float(heel),
            "moment_t_m": float(moment),
            "tan_heel": float(tan_phi),
            "gm_per_shift_m": float(moment / (delta * tan_phi))
            if abs(tan_phi) > 1e-12 else None,
        })
        m_tan += moment * tan_phi
        tan_sq += tan_phi * tan_phi

    if tan_sq < 1e-18:
        raise SpecValidationError(
            "shifts[*].heel_deg", [row["heel_deg"] for row in rows],
            "at least one shift with a measurable heel",
            "every observed heel is zero; GM cannot be formed from "
            "0/0.",
        )
    gm = m_tan / (delta * tan_sq)
    if not math.isfinite(gm) or gm == 0.0:
        raise SpecValidationError(
            "gm_m", gm, "a finite non-zero GM",
            "the trial moments and heels produce a degenerate GM.",
        )

    residuals = []
    for row in rows:
        if row["gm_per_shift_m"] is None:
            continue
        residuals.append(row["gm_per_shift_m"] - gm)
    rms = (math.sqrt(sum(r * r for r in residuals) / len(residuals))
           if residuals else 0.0)

    zg = km - gm
    doc: dict = {
        "ok": True,
        "method": "least squares on tan(heel) (Ship Theory 4-11)",
        "displacement_t": float(delta),
        "n_shifts": len(rows),
        "gm_m": float(gm),
        "km_m": float(km),
        "zb_m": float(zb) if zb is not None else None,
        "bm_m": float(bm) if bm is not None else None,
        "zg_m": float(zg),
        "gm_rms_residual_m": float(rms),
        "per_shift": rows,
        "formula": {
            "gm": "GM = sum(M_i*tan(phi_i)) / (Delta*sum(tan^2(phi_i)))",
            "zg": "zG = KM - GM",
            "xg": "xG = xB + (zG - zB)*tan(theta)",
        },
    }
    if trim_angle_deg is not None and xb_m is not None and zb is not None:
        trim = math.radians(float(trim_angle_deg))
        doc["trim_angle_deg"] = float(trim_angle_deg)
        doc["xb_m"] = float(xb_m)
        doc["xg_m"] = float(float(xb_m) + (zg - float(zb)) * math.tan(trim))
    else:
        doc["xg_m"] = None
        doc["xg_note"] = ("xG needs the observed trim, xB and zB at the "
                          "trial waterline; omitted")
    return doc
