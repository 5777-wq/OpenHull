"""Design-chain entry points shared by the CLI and the calc book.

``run_taskbook`` and the task-book loading / hydrostatics / propeller
helpers it needs were extracted from ``cli.py`` so that
``calcbook.py`` can depend on the chain without importing the command
surface (the calc book used to import ``openhull.cli.run_taskbook``
lazily, a module-level cycle waiting to happen once the CLI splits into
a package).  Behaviour is unchanged: ``cli`` re-exports the same names,
and every function body is verbatim.

The moved code reads only the public spec helpers plus ``Path`` and
``math``; anything heavier (weight balance, resistance, stability,
arrangement, charts) is imported lazily inside the function that uses
it, exactly as before.
"""

from __future__ import annotations

import contextvars
import difflib
import math
from pathlib import Path
from typing import TYPE_CHECKING

from .spec import ShipSpec, SpecValidationError, knots_to_ms, within_band

if TYPE_CHECKING:
    from .geometry import ParentHullSpec


_CWD_VAR: contextvars.ContextVar[Path | None] = contextvars.ContextVar(
    "_openhull_cli_cwd", default=None)


def _path(raw: str | Path) -> Path:
    path = Path(raw)
    cwd = _CWD_VAR.get()
    if cwd is not None and not path.is_absolute():
        return cwd / path
    return path


def _energy_summary(data, spec) -> dict | None:
    """Optional ``energy:`` block -> EEDI / EEXI / CII summary (2026-12-05).

    The block is absent by default; when absent this returns None and the
    rest of the chain is byte-identical to before.  An INCOMPLETE block is
    an input error (refused with the missing field named): a task book
    that opens an energy section but omits the MCR is a configuration
    mistake, not a domain edge, and silently dropping the section would
    hide a whole regulatory verdict.  A DOMAIN refusal (ship type with no
    transcribed Reg 24/25 row, GT-capacity type, year past 2026) is
    reported per section as ``{"skipped": True, "reason": ...}``.
    """
    from .energy_efficiency import cii, eedi, eexi, marpol_ship_type

    block = data.get("energy")
    if not isinstance(block, dict) or not block:
        return None

    mcr = _number("energy.engine_mcr_kw", block.get("engine_mcr_kw"),
                  "energy.engine_mcr_kw")
    sfc = _number("energy.engine_sfc_g_per_kwh",
                  block.get("engine_sfc_g_per_kwh"),
                  "energy.engine_sfc_g_per_kwh")
    fuel_raw = block.get("fuel")
    if not fuel_raw:
        raise SpecValidationError(
            "energy.fuel", None, "a fuel name",
            "the energy block needs the fuel type: the CO2 conversion "
            "factor C_F is a property of the fuel (MEPC.364(79) §2.2.1 "
            "table), so neither EEDI nor CII can be formed without it.")
    deadweight = spec.deadweight
    if deadweight is None:
        raise SpecValidationError(
            "requirements.deadweight_t", None, "a declared deadweight",
            "the energy indices use Capacity = deadweight (MARPOL Annex "
            "VI); the task book's deadweight is required for them.")
    service_kn = (data.get("requirements") or {}).get("service_speed_kn")
    v_ref = _number(
        "energy.reference_speed_kn",
        block.get("reference_speed_kn", service_kn),
        "energy.reference_speed_kn")
    aux_raw = block.get("auxiliary_kw")
    aux = 0.0 if aux_raw is None else _number(
        "energy.auxiliary_kw", aux_raw, "energy.auxiliary_kw")
    sfc_aux_raw = block.get("auxiliary_sfc_g_per_kwh")
    sfc_aux = None if sfc_aux_raw is None else _number(
        "energy.auxiliary_sfc_g_per_kwh", sfc_aux_raw,
        "energy.auxiliary_sfc_g_per_kwh")
    mcr_lim_raw = block.get("mcr_lim_kw")
    mcr_lim = None if mcr_lim_raw is None else _number(
        "energy.mcr_lim_kw", mcr_lim_raw, "energy.mcr_lim_kw")
    phase_raw = block.get("phase")
    if phase_raw is None:
        phase = 3
    else:
        phase_value = _number("energy.phase", phase_raw, "energy.phase")
        if phase_value != float(int(phase_value)):
            raise SpecValidationError(
                "energy.phase", phase_value, "an integer 2 or 3",
                "the EEDI phase is a discrete regulation phase; a "
                "fractional phase would silently truncate to a different "
                "reduction factor.")
        phase = int(phase_value)

    common = dict(
        ship_type=spec.ship_type,
        capacity_t=float(deadweight),
        v_ref_kn=float(v_ref),
        mcr_kw=float(mcr),
        sfc_g_per_kwh=float(sfc),
        fuel=str(fuel_raw),
        auxiliary_kw=aux,
        sfc_auxiliary_g_per_kwh=sfc_aux,
    )

    def _attempt(fn, **kwargs):
        try:
            return fn(**kwargs).to_dict()
        except SpecValidationError as refused:
            return {"skipped": True, "reason": str(refused)}

    # A ship type outside MARPOL Annex VI has no reference line; that is
    # a domain edge, not a task-book mistake, so the whole energy section
    # is declared as skipped instead of blocking the design chain.
    try:
        family = marpol_ship_type(spec.ship_type)
    except SpecValidationError as refused:
        return {"skipped": True, "reason": str(refused)}

    summary: dict = {
        "ship_type_family": family,
        "capacity_t": float(deadweight),
        "v_ref_kn": float(v_ref),
        "eedi": _attempt(eedi, phase=phase, **common),
        "eexi": _attempt(eexi, mcr_lim_kw=mcr_lim, **common),
    }

    fuel_t = block.get("annual_fuel_t")
    distance = block.get("annual_distance_nm")
    if fuel_t is not None and distance is not None:
        year_value = _number("energy.cii_year",
                             block.get("cii_year", 2025),
                             "energy.cii_year")
        if year_value != float(int(year_value)):
            raise SpecValidationError(
                "energy.cii_year", year_value, "an integer year",
                "the CII reduction factor Z is set per calendar year; a "
                "fractional year has no Z factor and would silently "
                "truncate to a neighbouring year.")
        year = int(year_value)
        summary["cii"] = _attempt(
            cii,
            ship_type=spec.ship_type,
            capacity_t=float(deadweight),
            annual_fuel_t=_number("energy.annual_fuel_t", fuel_t,
                                  "energy.annual_fuel_t"),
            fuel=str(fuel_raw),
            annual_distance_nm=_number("energy.annual_distance_nm",
                                       distance,
                                       "energy.annual_distance_nm"),
            year=year,
        )
    elif fuel_t is not None or distance is not None:
        raise SpecValidationError(
            "energy.annual_fuel_t / energy.annual_distance_nm", None,
            "both annual values, or neither",
            "attained CII = M/W needs the annual CO2 mass (from the "
            "annual fuel mass) AND the annual distance travelled; one "
            "without the other cannot form a carbon intensity, and "
            "inventing the missing half would fabricate the rating.")
    return summary


def _design_propeller_at_service(data, balance, hydro_design):
    """Preliminary propeller design at the task book's service speed.

    The effective power comes from the registry-selected resistance
    method (`performance.resistance_method`, v1.9.0; default ayre).
    Returns a summary dict, or a dict with skipped=True and the reason
    when the selected method refuses the operating point (e.g. the
    Ayre speed-length band does not reach this ship's service speed,
    or a holtrop_mennen run above its registered Fr ceiling).
    """
    from .propeller import (
        SIGMA_VERIFIED_BAND,
        b_series_open_water,
        check_cavitation,
        design_propeller_with_diameter_retry,
    )
    from .resistance import (
        AYRE_V_SQRT_L_MAX,
        AYRE_V_SQRT_L_MIN,
        C0_FAMILY_BAND,
        admiralty_corridor,
        chain_effective_power,
    )
    propeller_block = data.get("propeller") or {}
    if propeller_block.get("rpm") is None:
        return None
    rpm = _number("propeller.rpm", propeller_block["rpm"],
                  "propeller.rpm")
    n_rps = rpm / 60.0
    z_raw = _number("propeller.blades_z",
                    propeller_block.get("blades_z", 5),
                    "propeller.blades_z")
    if z_raw != int(z_raw):
        raise SpecValidationError(
            "propeller.blades_z", z_raw, "an integer 2-7",
            "the blade count is an integer; a fractional blade is not "
            "a physical propeller.")
    z = int(z_raw)
    aear = _number("propeller.expanded_area_ratio",
                   propeller_block.get("expanded_area_ratio", 0.50),
                   "propeller.expanded_area_ratio")
    eta_r = _efficiency(propeller_block, "relative_rotative_eff")
    service_kn = float(
        (data.get("requirements") or {}).get("service_speed_kn"))
    v_ms = knots_to_ms(service_kn)
    series = b_series_open_water(z, aear)
    # stage 1: the whitelisted resistance method (registry-selected,
    # `performance.resistance_method`, default ayre) must reach this
    # operating point at all — a refusal here is reported with the
    # method id as the stage
    # ONE waterline length for the run: the task book's declared value
    # (constraints.stability.weather_criterion.length_waterline_m) when
    # present, otherwise Ayre's own standard 1.025*Lpp.  Both the
    # effective-power call and the propeller factors below use it, so
    # the PE and the propeller describe the same ship — and the same
    # discipline now covers BOTH registry methods (v1.9.0).
    _weather_block = (
        ((data.get("constraints") or {}).get("stability") or {})
        .get("weather_criterion"))
    declared_lwl = (
        _weather_block.get("length_waterline_m")
        if isinstance(_weather_block, dict) else None)
    run_lwl = (float(declared_lwl) if declared_lwl is not None
               else 1.025 * balance.lpp)
    method, _method_info = _resistance_selection(data)
    try:
        power = chain_effective_power(
            method_id=method,
            displacement_t=balance.displacement_t, speed_kn=service_kn,
            lpp_m=balance.lpp, beam_m=balance.beam,
            draft_m=balance.draft, cb=hydro_design.cb,
            lcb_pct_fwd=hydro_design.lcb, lwl_m=run_lwl, screw="single",
            cm=hydro_design.cm, cwp=hydro_design.cw, cp=hydro_design.cp)
    except SpecValidationError as refuse:
        skipped = {"skipped": True, "stage": method, "reason": str(refuse)}
        # P1-2 first half (review 2026-09-25): the refusal names the
        # violated band; a one-shot back-solve under a DECLARED rule
        # gives the nearest feasible value, so the reader does not start
        # from a blind guess.  Same discipline as the draft hint: the
        # rule travels with the number, the weight re-balance moves the
        # exact boundary, `optimize` locates it precisely.
        ratio_now = balance.lpp / balance.displacement_t ** (1.0 / 3.0)
        declared_cb = float(
            (data.get("constraints") or {}).get("block_coefficient_design")
            or hydro_design.cb)
        if refuse.field == "length_ratio":
            lo, hi = C0_FAMILY_BAND
            if ratio_now < lo:
                skipped["feasibility_hint"] = {
                    "field": "block_coefficient_design",
                    "direction": "lower",
                    "bound": round(declared_cb * (ratio_now / lo) ** 3, 3),
                    "band": list(C0_FAMILY_BAND),
                    "rule": ("hold displacement and the L/B, B/T ratios "
                             "(one-shot, before the weight re-balance)"),
                }
            elif ratio_now > hi:
                skipped["feasibility_hint"] = {
                    "field": "block_coefficient_design",
                    "direction": "higher",
                    "bound": round(declared_cb * (ratio_now / hi) ** 3, 3),
                    "band": list(C0_FAMILY_BAND),
                    "rule": ("hold displacement and the L/B, B/T ratios "
                             "(one-shot, before the weight re-balance)"),
                }
        elif refuse.field == "speed":
            lo, hi = AYRE_V_SQRT_L_MIN, AYRE_V_SQRT_L_MAX
            l_ft = balance.lpp / 0.3048
            skipped["feasibility_hint"] = {
                "field": "service_speed_kn",
                "reachable_kn": [round(lo * math.sqrt(l_ft), 2),
                                 round(hi * math.sqrt(l_ft), 2)],
                "declared_kn": round(service_kn, 2),
                "rule": "the Ayre speed-length band on the solved Lpp",
            }
        return skipped
    pe_kw = power.pe_bare_kw
    # P0-1 diagnostic (display only): where the operating point sits in
    # the digitised C0 family, and the Admiralty-coefficient corridor
    # around the design speed — Ayre-specific diagnostics; the
    # holtrop_mennen path declares the skip instead of pretending.
    if method == "ayre":
        resistance_sensitivity = {
            "in_c0_peak_zone": power.detail["in_c0_peak_zone"],
            "c0_family_peak_v_sqrt_l":
                power.detail["c0_family_peak_v_sqrt_l"],
            "c0_local_slope_pct_per_0p05":
                power.detail["c0_local_slope_pct_per_0p05"],
            "v_sqrt_l": power.detail["v_sqrt_l"],
            "admiralty_corridor": admiralty_corridor(
                displacement_t=balance.displacement_t,
                speed_kn=service_kn,
                lpp_m=balance.lpp, beam_m=balance.beam,
                draft_m=balance.draft,
                cb=hydro_design.cb, xc_pct_fwd=hydro_design.lcb,
                lwl_m=run_lwl),
        }
    else:
        resistance_sensitivity = {
            "note": ("C0-family diagnostics and the Admiralty corridor "
                     "are Ayre-specific; not computed for "
                     "holtrop_mennen"),
        }
    # stage 2: thrust-led propeller design (efficiency-independent
    # thrust, no eta_o fixed point — same route as the scan); the
    # diameter-retry loop is the shared engine (round 9)
    try:
        factors, prop = design_propeller_with_diameter_retry(
            pe_kw=pe_kw, v_ms=v_ms, n_rps=n_rps, series=series,
            eta_r=eta_r,
            lpp_m=balance.lpp,
            # ONE waterline for the run: the declared value when
            # the task book carries one, else Ayre's standard
            # 1.025*Lpp - the same value the effective-power
            # call above used (Ayre's own default).  Before
            # v1.0.5 this stage took Lpp while the PE took the
            # standard, i.e. two slightly different ships.
            lwl_m=run_lwl,
            beam_m=balance.beam,
            draft_m=balance.draft,
            cb=hydro_design.cb, cp=hydro_design.cp,
            cm=hydro_design.cm, cwp=hydro_design.cw,
            lcb_pct_fwd=hydro_design.lcb,
            d_bounds_m=(0.35 * balance.draft, 0.75 * balance.draft),
            max_attempts=4)
    except SpecValidationError as refuse:
        return {"skipped": True, "stage": "propeller",
                "reason": str(refuse)}
    eta_sanity = (0.40, 0.85)
    if not within_band(prop.eta_o, *eta_sanity):
        return {"skipped": True, "stage": "propeller",
                "reason": (
                    f"eta_o {prop.eta_o:.3f} outside the sanity band "
                    f"{eta_sanity}")}
    if prop.diameter_m > 0.75 * balance.draft:
        return {"skipped": True, "stage": "propeller",
                "reason": (
                    f"diameter {prop.diameter_m:.2f} m exceeds "
                    f"0.75 x draft {balance.draft:.2f} m")}
    shaft_power_kw = prop.delivered_power_kw / (
        _efficiency(propeller_block, "shaft_efficiency") * eta_r)
    cav = None
    cav_note = None
    cav_unchecked = None
    cav_skipped = None
    hs_m = propeller_block.get("shaft_immersion_m")
    if hs_m is None:
        # round-7 OH-05: a missing immersion used to silence the whole
        # cavitation section - the un-checked state is DECLARED, per the
        # same "unchecked is not passed" contract as the band refusal
        cav_skipped = {
            "reason": "propeller.shaft_immersion_m is not declared - "
                      "the Burrill check needs the shaft immersion to "
                      "form sigma; declare it to enable the check",
        }
    else:
        try:
            cav = check_cavitation(
                thrust_n=prop.thrust_n, va_ms=prop.va_ms, n_rps=n_rps,
                diameter_m=prop.diameter_m,
                pitch_ratio=prop.pitch_ratio, aeao_available=aear,
                hs_m=_number("propeller.shaft_immersion_m", hs_m,
                             "propeller.shaft_immersion_m"))
        except SpecValidationError as cav_refuse:
            # sigma outside the verified Burrill band: the check is
            # UNAVAILABLE here, not passed (review 2026-09-25, P0-2).
            # Carry the side: below the band is the HIGHER cavitation
            # risk direction and the one that most needs human review.
            cav = None
            cav_note = str(cav_refuse)
            sigma = float(cav_refuse.value)
            lo, hi = SIGMA_VERIFIED_BAND
            cav_unchecked = {
                "sigma_0_7r": round(sigma, 4),
                "band": [round(lo, 4), round(hi, 4)],
                "side": "low" if sigma < lo else "high",
            }
    result = {
        "series": prop.series_name,
        "provenance": prop.provenance,
        "service_speed_kn": service_kn,
        "rpm": rpm,
        "blades_z": z,
        "diameter_m": round(prop.diameter_m, 3),
        "pitch_ratio": round(prop.pitch_ratio, 4),
        "advance_coefficient": round(prop.j, 4),
        "eta_open_water": round(prop.eta_o, 4),
        "eta_hull": round(factors.eta_h, 4),
        "wake_fraction": round(factors.w, 4),
        "thrust_deduction": round(factors.t, 4),
        "thrust_n": round(prop.thrust_n, 1),
        "delivered_power_kw": round(prop.delivered_power_kw, 1),
        "shaft_power_kw": round(shaft_power_kw, 1),
        "cavitation": None,
        "cavitation_note": cav_note,
        "cavitation_unchecked": cav_unchecked,
        "cavitation_skipped": cav_skipped,
        "resistance": {
            "method": power.method_id,
            "citation": power.citation,
            "applicability": power.applicability,
            "defaults_applied": list(power.defaults_applied),
            "pe_bare_kw": round(power.pe_bare_kw, 2),
            "detail": dict(power.detail),
        },
        "resistance_sensitivity": resistance_sensitivity,
    }
    if cav is not None:
        result["cavitation"] = {
            "sigma_0_7r": round(cav.sigma_0_7r, 4),
            "tau_c_limit": round(cav.tau_c_limit, 4),
            "aeao_required": round(cav.aeao_required, 3),
            "aeao_available": cav.aeao_available,
            "ok": cav.ok,
            "verdict": cav.verdict,
        }
    return result


_HYDRO_COLUMNS = [
    ("draft", "draft_m"),
    ("displacement_volume", "displacement_volume_m3"),
    ("displacement", "displacement_t"),
    ("aw", "waterplane_area_m2"),
    ("lcf", "lcf_pct_lpp"),
    ("lcb", "lcb_pct_lpp"),
    ("cb", "cb"),
    ("cm", "cm"),
    ("cp", "cp"),
    ("cw", "cw"),
    ("kb", "kb_m"),
    ("bmt", "bmt_m"),
    ("bml", "bml_m"),
    ("km_attr", "km_m"),
    ("tpc", "tpc_t_per_cm"),
    ("mtc", "mtc_tm_per_cm"),
]


_TASKBOOK_SCHEMA = {
    "schema_version": None, "taskbook_id": None, "title": None,
    "status": None, "ship_type": None,
    "hull_form": {"parent": None,
                  "midship_coefficient_design": None,
                  "lcb_percent_lpp_design": None},
    "performance": {"resistance_method": None},
    "units": {"length": None, "volume": None, "mass": None,
              "speed": None, "power": None, "angle": None},
    "requirements": {
        "deadweight_t": None, "service_speed_kn": None, "kg_m": None,
        "trading_area": None,
        "drafts": {"design_draft_m": None, "scantling_draft_m": None,
                   "draft_is_hard": None,
                   "ballast_condition": {"draft_aft_m": None,
                                         "draft_mid_m": None,
                                         "draft_fore_m": None,
                                         "service_speed_kn": None}},
    },
    "constraints": {
        "block_coefficient_design": None,
        "freeboard": {"actual_m": None, "rule": None},
        "stability": {"rule": None, "gm_reference_m": None,
                      "flooding_angle_deg": None,
                      "weather_criterion": {
                          "windage_area_m2": None,
                          "windage_lever_z_m": None,
                          "bilge_keel_area_m2": None,
                          "length_waterline_m": None}},
    },
    "propeller": {"blades_z": None, "expanded_area_ratio": None,
                  "rpm": None, "shaft_immersion_m": None,
                  "shaft_efficiency": None,
                  "relative_rotative_eff": None},
    "energy": {"engine_mcr_kw": None, "engine_sfc_g_per_kwh": None,
               "auxiliary_kw": None, "auxiliary_sfc_g_per_kwh": None,
               "mcr_lim_kw": None, "fuel": None,
               "reference_speed_kn": None, "phase": None,
               "cii_year": None, "annual_fuel_t": None,
               "annual_distance_nm": None},
    "seakeeping": {"wave_periods": None,
                   "speed_loss": {"beaufort": None, "direction": None,
                                  "ship_type": None, "loading": None}},
    "arrangement": {"double_bottom_top_m": None, "n_holds": None,
                    "compartments": {"name": None, "kind": None,
                                     "x0_m": None, "x1_m": None,
                                     "z0_m": None, "z1_m": None}},
    "validation_anchors": {
        "lpp_m": None, "beam_m": None, "depth_m": None,
        "displacement_volume_design_m3": None,
        "block_coefficient_design": None,
        "midship_coefficient_design": None,
        "lcb_percent_lpp_design": None, "froude_number_design": None,
        "displacement_volume_ballast_m3": None},
    "derived": None,     # free-form derivation notes
    "references": None,  # free-form link list
}


def _strict_yaml_load(text: str) -> dict:
    """yaml.safe_load plus duplicate-key refusal (round-7 OH-15): plain
    YAML lets the last value silently win, and a stale leftover line has
    already changed a design's power by double-digit percentages."""
    import yaml

    class StrictLoader(yaml.SafeLoader):
        pass

    def construct_mapping(loader, node, deep=False):
        seen = set()
        for key_node, _value_node in node.value:
            try:
                key = loader.construct_object(key_node, deep=True)
            except Exception:
                key = str(key_node.value)
            if not isinstance(key, (str, int, float, bool)):
                key = str(key)
            if key in seen:
                raise SpecValidationError(
                    "taskbook (YAML)", str(key), "each key appears once",
                    f"duplicate key {key!r} at line "
                    f"{key_node.start_mark.line + 1}: in plain YAML the "
                    "last value silently wins, which has already changed "
                    "a whole design - delete or fix the duplicated line.")
            seen.add(key)
        return yaml.SafeLoader.construct_mapping(loader, node, deep)

    StrictLoader.add_constructor(
        yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, construct_mapping)
    return yaml.load(text, Loader=StrictLoader)


def _reject_unknown_keys(data: dict) -> None:
    """Round-7 OH-03: an unknown or misspelled key is REFUSED with a
    spelling suggestion - a silently ignored key drops its whole
    section from the report without a trace, which is worse than an
    error.  The schema is the union of every key the chain consumes
    (the full form is examples/taskbook_bulk_carrier.yaml)."""
    unknowns: list[str] = []

    def walk(node, schema, where):
        if not isinstance(schema, dict):
            return  # free-form subtree (derived, references, ...)
        if isinstance(node, dict):
            for key, value in node.items():
                skey = str(key)
                if skey not in schema:
                    # casefold: a shift-key slip (KG_m vs kg_m) is the
                    # single most common misspelling and difflib is
                    # case-sensitive by default
                    folded = {k.casefold(): k for k in schema}
                    hint = (folded.get(skey.casefold())
                            or next(iter(difflib.get_close_matches(
                                skey.casefold(), list(folded), n=1)),
                            None))
                    unknowns.append(
                        f"{where}.{skey}"
                        + (f" (did you mean '{hint}'?)" if hint
                           else " (not a known task-book key)"))
                elif isinstance(value, (dict, list)):
                    walk(value, schema[skey], f"{where}.{skey}")
        elif isinstance(node, list):
            for i, item in enumerate(node):
                walk(item, schema, f"{where}[{i}]")

    walk(data, _TASKBOOK_SCHEMA, "taskbook")
    if unknowns:
        raise SpecValidationError(
            "taskbook keys", "; ".join(unknowns[:6]),
            "only the documented task-book keys",
            "unknown keys are refused rather than silently ignored - "
            "a misspelled optional key would otherwise remove its "
            "whole section from the report with no trace. Fix the "
            "key names; the full form with every key is "
            "examples/taskbook_bulk_carrier.yaml.")


def _number(where: str, value, field: str) -> float:
    """Round-7 OH-02: every task-book number goes through here, so a
    string like 'thirteen' becomes a declared input error instead of a
    bare ValueError traceback."""
    try:
        return float(value)
    except (TypeError, ValueError) as error:
        raise SpecValidationError(
            field, value, "a number",
            f"{field} must be a number (got {value!r} in {where})."
        ) from error


def _efficiency(block: dict, key: str) -> float:
    """Round-7 OH-04: `block.get(key) or 1.0` used to replace a declared
    0 with 1.0 - the MOST optimistic value - and under-report shaft
    power by design-critical percentages.  Explicit None handling plus
    a physical range."""
    value = block.get(key)
    if value is None:
        return 1.0
    number = _number(f"propeller.{key}", value, f"propeller.{key}")
    if not (0.0 < number <= 1.2):
        raise SpecValidationError(
            f"propeller.{key}", number, "0 < eta <= 1.2",
            f"{key} = 0 is physically meaningless and used to be "
            "silently replaced by 1.0 (the most optimistic value), "
            "under-reporting shaft power - refusing instead. "
            "Typical shaft efficiency is 0.98-0.99; relative "
            "rotative efficiency 0.98-1.05.")
    return number


def _load_yaml_mapping(
    path: Path,
    field: str,
    *,
    missing_why: str,
    mapping_why: str,
    utf8_hint: str = "re-save as UTF-8.",
    yaml_hint: str = "",
) -> dict:
    """Read, strict-parse (duplicate-key refusal), and type-check a YAML mapping."""
    import yaml
    if not path.exists():
        raise SpecValidationError(field, str(path), "an existing YAML file", missing_why)
    if not path.is_file():
        raise SpecValidationError(
            field, str(path), "an existing YAML file",
            f"the path exists but is a directory; give the path to the {field} YAML file itself.")
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as error:
        raise SpecValidationError(
            field, str(path), "a UTF-8 encoded YAML file",
            f"the file is not valid UTF-8 ({error.reason} near byte {error.start}); {utf8_hint}",
        ) from error
    try:
        data = _strict_yaml_load(text)
    except yaml.YAMLError as error:
        mark = getattr(error, "problem_mark", None)
        where = f" at line {mark.line + 1}" if mark else ""
        problem = getattr(error, "problem", None) or str(error)
        raise SpecValidationError(
            field, str(path), "well-formed YAML",
            f"the file could not be parsed as YAML{where}: {problem}{yaml_hint}."
        ) from error
    if not isinstance(data, dict):
        raise SpecValidationError(
            field, str(path), "a YAML mapping",
            f"{mapping_why}; the file parsed to {type(data).__name__}.")
    return data


def _load_taskbook(path) -> dict:
    data = _load_yaml_mapping(
        _path(path), "taskbook",
        missing_why="the task book is the input contract of the whole chain; "
                    "without it there is nothing to run.",
        mapping_why="the task book must be a YAML mapping of sections "
                    "(requirements, constraints, ...)",
        utf8_hint="re-save the task book as UTF-8 - on Chinese Windows do NOT "
                  "save with the default ANSI/GBK code page (VS Code: Save with Encoding > UTF-8).",
        yaml_hint=" - check indentation (two spaces per level, no tabs) and "
                  "that every key line ends with a colon",
    )
    _reject_unknown_keys(data)
    return data


def _draft_is_hard(data: dict) -> bool:
    return bool((((data.get("requirements") or {})
                  .get("drafts") or {}).get("draft_is_hard", False)))


def _ship_spec_from_taskbook(data: dict) -> tuple[ShipSpec, float]:
    """Extract the validated ShipSpec and design draft from a task book."""
    requirements = data.get("requirements") or {}
    constraints = data.get("constraints") or {}
    drafts = requirements.get("drafts") or {}

    ship_type = str(data.get("ship_type", "bulk_carrier"))
    # Round-7 OH-14: ship_type took no part in any computation, so a
    # tanker task book silently produced a bulk-carrier design under a
    # wrong label.  Refuse until per-type statistics are calibrated.
    if ship_type != "bulk_carrier":
        raise SpecValidationError(
            "ship_type", ship_type, "bulk_carrier (the only calibrated type)",
            "the statistical parent (Series 60 hull + component-cubic "
            "weights) is calibrated on bulk carriers; any other type "
            "would return a bulk-carrier design under a wrong label - "
            "refusing instead of mislabelling. Per-type dispatch is "
            "future work (proposal via the formula-source issue "
            "template).")

    values = {
        "requirements.deadweight_t": requirements.get("deadweight_t"),
        "requirements.service_speed_kn": requirements.get("service_speed_kn"),
        "requirements.drafts.design_draft_m": drafts.get("design_draft_m"),
        "constraints.block_coefficient_design": constraints.get(
            "block_coefficient_design"
        ),
    }
    missing = [key for key, value in values.items() if value is None]
    if missing:
        raise SpecValidationError(
            "taskbook", data.get("taskbook_id", "<unnamed taskbook>"),
            "required keys present: " + ", ".join(missing),
            "the stage-1 chain needs the deadweight, the service speed, "
            "the design draft and a pinned block coefficient; fill them "
            "in the task book (see examples/taskbook_bulk_carrier.yaml).",
        )
    spec = ShipSpec(
        ship_type=ship_type,
        deadweight=_number(
            "requirements.deadweight_t",
            values["requirements.deadweight_t"],
            "requirements.deadweight_t"),
        service_speed=knots_to_ms(_number(
            "requirements.service_speed_kn",
            values["requirements.service_speed_kn"],
            "requirements.service_speed_kn")),
        cb=_number(
            "constraints.block_coefficient_design",
            values["constraints.block_coefficient_design"],
            "constraints.block_coefficient_design"),
        draft=_number(
            "requirements.drafts.design_draft_m",
            values["requirements.drafts.design_draft_m"],
            "requirements.drafts.design_draft_m"),
    )
    return spec, float(values["requirements.drafts.design_draft_m"])


def _parent_hull_selection(
    data: dict,
) -> tuple[str, dict, ParentHullSpec, list[str]]:
    """Resolve the `hull_form` block -> (id, builder kwargs, meta, notes).

    The analytic parent's form targets come from the task book when
    pinned (``hull_form.midship_coefficient_design`` /
    ``hull_form.lcb_percent_lpp_design``); absent keys take the JBC
    anchor defaults, which ``parent_hull_defaults_applied`` surfaces for
    the run summary — declared, never silent.  The KM target is the
    task book's OWN numbers when both ``requirements.kg_m`` and
    ``constraints.stability.gm_reference_m`` are present (KM = KG + GM,
    the NMRI reference reading); otherwise None (wall-sided base form).
    """
    from .geometry import PARENT_HULL_ALGORITHMS, parent_hull_defaults_applied

    block = data.get("hull_form") or {}
    algorithm = str(block.get("parent", "series60_digitised"))
    if algorithm not in PARENT_HULL_ALGORITHMS:
        known = ", ".join(sorted(PARENT_HULL_ALGORITHMS))
        raise SpecValidationError(
            "hull_form.parent", algorithm, f"one of: {known}",
            "unknown parent-hull id; the registry lists every "
            "selectable mother hull with its provenance.")
    cm_raw = block.get("midship_coefficient_design")
    lcb_raw = block.get("lcb_percent_lpp_design")
    cm = (None if cm_raw is None else _number(
        "hull_form.midship_coefficient_design", cm_raw,
        "hull_form.midship_coefficient_design"))
    lcb = (None if lcb_raw is None else _number(
        "hull_form.lcb_percent_lpp_design", lcb_raw,
        "hull_form.lcb_percent_lpp_design"))
    kg_raw = (data.get("requirements") or {}).get("kg_m")
    gm_raw = (((data.get("constraints") or {}).get("stability") or {})
              .get("gm_reference_m"))
    km: float | None = None
    if kg_raw is not None and gm_raw is not None:
        km = (_number("requirements.kg_m", kg_raw, "requirements.kg_m")
              + _number("constraints.stability.gm_reference_m", gm_raw,
                        "constraints.stability.gm_reference_m"))
    kwargs = {"cm": cm, "lcb_fwd_pct": lcb, "km_target": km}
    defaults = parent_hull_defaults_applied(algorithm, **kwargs)
    meta = PARENT_HULL_ALGORITHMS[algorithm]
    return algorithm, kwargs, meta, defaults


def _resistance_selection(data: dict):
    """Resolve the `performance` block -> (method_id, registry info).

    Default `ayre` — the pre-v1.9 chain, byte-identical (pinned by the
    rest of the suite).  Unknown ids are refused naming the registry:
    the same contract as the parent hull's `hull_form.parent` (v1.8.0).
    """
    from .resistance import RESISTANCE_ALGORITHMS

    block = data.get("performance") or {}
    method = str(block.get("resistance_method", "ayre"))
    if method not in RESISTANCE_ALGORITHMS:
        raise SpecValidationError(
            "performance.resistance_method", method,
            f"one of: {', '.join(sorted(RESISTANCE_ALGORITHMS))}",
            "unknown resistance-method id; the registry lists every "
            "selectable method with its provenance.")
    return method, RESISTANCE_ALGORITHMS[method]


def _table_fractions(step: float) -> tuple[float, ...]:
    """Draft fractions of the hydrostatics table for a requested step.

    P2-2 (review 2026-09-25): the exported table matches the chart's
    granularity - the default step is 0.1 (10 rows); 0.25 restores the
    historical 4.  The last fraction is always exactly 1.0 (the design
    waterline), and the step is clamped into [0.02, 1.0].
    """
    if not (0.02 <= step <= 1.0):
        raise SpecValidationError(
            "csv_step", step, "0.02 <= step <= 1.0",
            "the step is a fraction of the design draft; below 0.02 the "
            "table exceeds 50 rows for no reading benefit.")
    n = max(1, round(1.0 / step))
    return tuple(round(i / n, 6) for i in range(1, n + 1))


def _hydrostatics_rows(hydro_table) -> list[dict]:
    """The hydrostatics table as plain dicts (JSON/CSV ready)."""
    return [
        {
            label: getattr(entry, "km" if attr == "km_attr" else attr)
            for attr, label in _HYDRO_COLUMNS
        }
        for entry in hydro_table.entries
    ]


def run_taskbook(taskbook_path: str,
                 hydro_curve_chart: str | None = None,
                 report_path: str | None = None,
                 arrangement_dxf_path: str | None = None,
                 arrangement_chart_path: str | None = None,
                 lines_pdf_path: str | None = None,
                 lines_dxf_path: str | None = None,
                 hydro_step: float = 0.1) -> dict:
    """Run the design chain for one task book; returns the summary dict.

    Pure computation and stdout formatting live apart: this function
    only computes and returns; the caller decides how to render.
    With hydro_curve_chart set, also renders the task 4.1 hydrostatic
    curves chart (a finer draft table than the summary CSV, same
    task 1.4 computation).  With report_path / arrangement_dxf_path
    set, writes the task 4.3 Markdown design report and the task 4.2
    layered DXF arrangement schematic.
    """
    from .freeboard import minimum_freeboard
    from .hydrostatics import hydrostatic_draft_rows, hydrostatics_table
    from .linesplan import parent_to_taskbook
    from .main_dimensions import (
        B_OVER_T_BAND,
        GRAVITY,
        required_b_over_t_at_draft,
    )
    from .seakeeping import estimate_seakeeping, kwon_speed_loss_percent
    from .stability import gz_curve, intact_stability_criteria, weather_criterion
    from .weight_balance import (
        solve_weight_balance,
        solve_weight_balance_for_draft,
    )

    data = _load_taskbook(_path(taskbook_path))
    if hydro_curve_chart:
        hydro_curve_chart = str(_path(hydro_curve_chart))
    if report_path:
        report_path = str(_path(report_path))
    if arrangement_dxf_path:
        arrangement_dxf_path = str(_path(arrangement_dxf_path))
    if arrangement_chart_path:
        arrangement_chart_path = str(_path(arrangement_chart_path))
    spec, design_draft_declared = _ship_spec_from_taskbook(data)
    parent_algorithm, parent_kwargs, parent_meta, parent_defaults = (
        _parent_hull_selection(data))
    draft_is_hard = _draft_is_hard(data)

    # TWO contract modes for the declared draft (R2-A, owner-approved
    # 2026-09-25).  Default: the weight-balance draft is authoritative
    # and a mismatch beyond 5 cm is REPORTED, never silently mixed.
    # `draft_is_hard: true`: the declared draft is the constraint —
    # B/T is bisected on the converged balance (L/B and Cb held) so the
    # ship IS designed to the declared waterline; an unreachable draft
    # is refused with the band endpoints.
    balance = solve_weight_balance_for_draft(
        spec, design_draft_declared) if draft_is_hard \
        else solve_weight_balance(spec)

    design_draft = balance.draft
    draft_mismatch_m = design_draft_declared - design_draft

    # Plan-0 hint (owner-approved 2026-09-24): a declared draft the
    # balance cannot honour is reported WITH the back-solved B/T the
    # declaration would need, so the reader gets an actionable number
    # instead of "adjust something".  The statistics and the guards are
    # untouched - this only states one explicit rule's consequence.
    draft_hint = None
    if abs(draft_mismatch_m) > 0.05:
        current_b_over_t = balance.beam / balance.draft
        lo, hi = B_OVER_T_BAND
        # judge the value the reader would type into a task book, so a
        # boundary value shown as in-band is one the guard accepts
        required_b_over_t = round(required_b_over_t_at_draft(
            b_over_t=current_b_over_t,
            draft_m=balance.draft,
            target_draft_m=design_draft_declared,
        ), 3)
        draft_hint = {
            "rule": (
                "hold displacement volume, Cb and L/B (L and B both "
                "scale): B/T = B/T_now * (T_now / T_declared)^1.5"
            ),
            "current_b_over_t": round(current_b_over_t, 3),
            "required_b_over_t": required_b_over_t,
            "b_over_t_band": [lo, hi],
            "within_band": lo <= required_b_over_t <= hi,
            # the ratio is an algorithm statistic, not a task-book
            # field - say so, or an agent will invent a YAML key
            "action_note": (
                "B/T is a statistic of the dimension algorithm; the "
                "task book has no field for it.  To act on this: adjust "
                "the declared draft, deadweight or Cb and re-run, or "
                "run the Python API with RatioParameters(b_over_t=...)."
            ),
            # and say how good the number is: the back-solve holds the
            # CURRENT displacement volume, the weight balance does not
            "one_shot_note": (
                "one-shot estimate: the weight balance re-iterates on "
                "the new dimensions, so re-solving with this ratio lands "
                "short of the declared draft in the direction of the "
                "current balance draft - residual of the same order as "
                "the declaration offset (0.3-1.3 % measured on the "
                "45,000 t probe, e.g. declared 12.5 m -> 12.409 m)."
            ),
        }

    # stage-2 chain (task 2.6): REAL offsets — the selected parent hull
    # (registry; default = packaged digitised Series 60, affine-scaled
    # onto the balanced dimensions and Lackenby-transformed onto the
    # task-book block coefficient
    hull, transform = parent_to_taskbook(
        lpp=balance.lpp,
        beam=balance.beam,
        draft=balance.draft,
        target_cb=spec.cb,
        parent_hull=parent_algorithm,
        **parent_kwargs,
    )
    drafts = hydrostatic_draft_rows(hull, design_draft,
                                    _table_fractions(hydro_step))
    hydro_table = hydrostatics_table(hull, drafts)
    hydro_design = hydro_table.at(drafts[-1])

    # large-angle stability (plan tasks 3.4/3.5): runs when the task
    # book carries the loading KG; the deck closes the sections at the
    # moulded depth (wall-sided above the top tabulated waterline) and
    # the IS Code 2.2 criteria are evaluated on the curve
    gz_summary = None
    criteria_summary = None
    weather_summary = None
    weather_assumed = None
    kg_value = (data.get("requirements") or {}).get("kg_m")
    kg_number = None if kg_value is None else _number(
        "requirements.kg_m", kg_value, "requirements.kg_m")
    if kg_number is not None:
        gz = gz_curve(
            hull,
            balance.displacement_t,
            kg_number,
            depth_m=balance.depth,
        )
        gz_summary = gz.to_dict()
        flooding = (
            ((data.get("constraints") or {}).get("stability") or {})
            .get("flooding_angle_deg")
        )
        criteria = intact_stability_criteria(
            hull,
            balance.displacement_t,
            kg_number,
            depth_m=balance.depth,
            flooding_angle_deg=None if flooding is None else _number(
                "constraints.stability.flooding_angle_deg",
                flooding, "constraints.stability.flooding_angle_deg"),
        )
        criteria_summary = criteria.to_dict()
        weather_block = (
            ((data.get("constraints") or {}).get("stability") or {})
            .get("weather_criterion")
        )
        if isinstance(weather_block, str) and weather_block.strip() == "default":
            # P1-5 (review 2026-09-25): a conservative-ASSUMPTION default
            # so the first run answers the wind criterion instead of
            # leaving section 4 empty.  Every line is an [ASSUMED]
            # geometric derivation, the same pattern the JBC task book
            # declares by hand:
            #   windage area   = Lpp x freeboard (aft deckhouse neglected
            #                    - the UNCONSERVATIVE direction, stated);
            #   windage lever  = depth/2 (centre of A at T + F/2 above
            #                    keel, minus the IS Code half-draft point);
            #   bilge keels    = 0 (round bilge, k = 1.0);
            #   waterline      = Ayre's standard 1.025 x Lpp.
            freeboard = balance.depth - balance.draft
            weather_block = {
                "windage_area_m2": balance.lpp * freeboard,
                "windage_lever_z_m": balance.depth / 2.0,
                "bilge_keel_area_m2": 0.0,
                "length_waterline_m": 1.025 * balance.lpp,
            }
            weather_assumed = {
                "windage_area_m2": round(balance.lpp * freeboard, 1),
                "windage_lever_z_m": round(balance.depth / 2.0, 2),
                "freeboard_m": round(freeboard, 2),
            }
        if isinstance(weather_block, dict) and weather_block.get(
            "windage_area_m2"
        ) is not None:
            # round-7 OH-02: a partial weather mapping (area without the
            # lever) used to die with a bare KeyError - require the pair
            if weather_block.get("windage_lever_z_m") is None:
                raise SpecValidationError(
                    "constraints.stability.weather_criterion",
                    "{windage_area_m2: ...} without windage_lever_z_m",
                    "both windage_area_m2 and windage_lever_z_m",
                    "the weather criterion needs the windage area AND "
                    "its vertical lever; or use the string 'default' "
                    "for the [ASSUMED] geometric derivation.")
            weather = weather_criterion(
                hull,
                balance.displacement_t,
                kg_number,
                depth_m=balance.depth,
                windage_area_m2=_number(
                    "weather_criterion.windage_area_m2",
                    weather_block["windage_area_m2"],
                    "weather_criterion.windage_area_m2"),
                windage_lever_z_m=_number(
                    "weather_criterion.windage_lever_z_m",
                    weather_block["windage_lever_z_m"],
                    "weather_criterion.windage_lever_z_m"),
                bilge_keel_area_m2=(
                    0.0 if weather_block.get("bilge_keel_area_m2") is None
                    else _number(
                        "weather_criterion.bilge_keel_area_m2",
                        weather_block["bilge_keel_area_m2"],
                        "weather_criterion.bilge_keel_area_m2")),
                length_waterline_m=(
                    None if weather_block.get("length_waterline_m") is None
                    else _number(
                        "weather_criterion.length_waterline_m",
                        weather_block["length_waterline_m"],
                        "weather_criterion.length_waterline_m")
                ),
                flooding_angle_deg=(
                    None if flooding is None else _number(
                        "constraints.stability.flooding_angle_deg",
                        flooding,
                        "constraints.stability.flooding_angle_deg")
                ),
            )
            weather_summary = weather.to_dict()
            if weather_assumed is not None:
                weather_summary["assumed_inputs"] = weather_assumed

    propeller_summary = _design_propeller_at_service(data, balance, hydro_design)
    energy_summary = _energy_summary(data, spec)

    # task 3.8 stage-1 seakeeping estimate: natural periods and the
    # roll resonance verdicts against the two reference sea bands.
    # Roll uses the GM WITHOUT free-surface correction (regulation
    # usage, Ship Theory vol. 2 p.391); requires the task-book KG.
    seakeeping_summary = None
    seakeeping_block = (data.get("seakeeping") or {})
    if kg_number is not None:
        wave_periods = seakeeping_block.get("wave_periods")
        if wave_periods:
            seas = tuple(
                (_number("seakeeping.wave_periods", t,
                         "seakeeping.wave_periods"),
                 f"task-book sea (T {float(t):g} s)")
                for t in wave_periods)
        else:
            seas = None  # the standard reference seas
        try:
            seakeep = estimate_seakeeping(
                beam_m=balance.beam,
                draft_m=balance.draft,
                zg_m=kg_number,
                gm_m=criteria.gm0_m + criteria.free_surface_correction_m,
                cb=spec.cb,
                cwp=hydro_design.cw,
                speed_ms=spec.service_speed or 0.0,
                **({"reference_seas": seas} if seas else {}),
            )
            seakeeping_summary = seakeep.to_dict()
        except SpecValidationError:
            seakeeping_summary = None
        # P1-1b (review 2026-09-25): wire the whitelisted Kwon speed-loss
        # method into the chain - the library has had it since 2026-09-23
        loss_block = seakeeping_block.get("speed_loss")
        if seakeeping_summary is not None and isinstance(loss_block, dict):
            # numbers are coerced BEFORE the domain try: a type error is
            # an input-contract refusal (exit 2), not a domain skip
            bn = _number("seakeeping.speed_loss.beaufort",
                         loss_block.get("beaufort", 0),
                         "seakeeping.speed_loss.beaufort")
            try:
                percent, ratio = kwon_speed_loss_percent(
                    cb=spec.cb,
                    fr=(spec.service_speed
                        / math.sqrt(GRAVITY * balance.lpp)),
                    bn=bn,
                    nabla_m3=balance.displacement_t / 1.025,
                    direction=str(loss_block.get("direction", "head")),
                    ship_type=str(loss_block.get("ship_type", "general")),
                    loading=str(loss_block.get("loading", "loaded")),
                )
                seakeeping_summary["speed_loss"] = {
                    "method": "Kwon (JMSE 2025 transcription; Kwon 1981)",
                    "beaufort": float(loss_block.get("beaufort", 0)),
                    "direction": str(loss_block.get("direction", "head")),
                    "delta_v_percent": round(percent, 2),
                    "speed_ratio_v2_v1": round(ratio, 4),
                    "speed_loss_kn": round(
                        (spec.service_speed or 0.0) / 0.514444
                        * percent / 100.0, 2),
                }
            except SpecValidationError as refused:
                seakeeping_summary["speed_loss"] = {
                    "skipped": True, "reason": str(refused)}

    # task 1.6 wired into the chain (round 9): the load-line freeboard
    # check has been library-complete and validated since v0.1.0 — the
    # run now surfaces it.  Bulk carriers are B-type ships; the module's
    # plain type-B minimum is the conservative side of the verdict.
    freeboard_summary: dict | None = None
    try:
        freeboard_summary = minimum_freeboard(
            lpp=balance.lpp,
            ship_type="B",
            depth_s=balance.depth,
            cb_at_085d=hydro_design.cb,
            actual_freeboard_mm=(balance.depth - balance.draft) * 1000.0,
        ).to_dict()
    except SpecValidationError as refuse:
        # declared skip, per the unchecked-is-not-passed contract
        freeboard_summary = {"skipped": True, "reason": str(refuse)}

    hydro_curve_chart_path = None
    chart_notes: list[str] = []
    if hydro_curve_chart:
        from .hydrostatics_chart import write_hydrostatic_curves_chart
        chart_fractions = [0.2 + 0.1 * i for i in range(9)]  # 0.2T..1.0T
        chart_drafts = hydrostatic_draft_rows(
            hull, design_draft, chart_fractions)
        chart_table = hydrostatics_table(hull, chart_drafts)
        hydro_curve_chart_path, note = _write_optional_chart(
            lambda: write_hydrostatic_curves_chart(
                chart_table, hydro_curve_chart,
                title=str(data.get("taskbook_id") or "")),
            hydro_curve_chart, "hydrostatic curves chart")
        if note:
            chart_notes.append(note)

    from .arrangement import (
        arrangement_from_taskbook,
        export_arrangement_dxf,
        write_arrangement_chart,
    )
    arrangement = arrangement_from_taskbook(
        data, lpp_m=balance.lpp, depth_m=balance.depth,
        beam_m=balance.beam)
    arrangement_dxf_written = None
    if arrangement_dxf_path:
        Path(arrangement_dxf_path).parent.mkdir(
            parents=True, exist_ok=True)
        arrangement_dxf_written = str(
            export_arrangement_dxf(arrangement, arrangement_dxf_path))
    arrangement_chart_written = None
    if arrangement_chart_path:
        arrangement_chart_written, note = _write_optional_chart(
            lambda: write_arrangement_chart(
                arrangement, arrangement_chart_path,
                title=str(data.get("taskbook_id") or "")),
            arrangement_chart_path, "arrangement chart")
        if note:
            chart_notes.append(note)

    summary = {
        "taskbook_id": data.get("taskbook_id", ""),
        "ship_type": spec.ship_type,
        "hull_source": (
            f"{parent_meta.algorithm} ({parent_meta.kind}) + Lackenby: "
            f"{parent_meta.citation}"
        ),
        "parent_hull": {
            "algorithm": parent_meta.algorithm,
            "kind": parent_meta.kind,
            "citation": parent_meta.citation,
            "applicability": parent_meta.applicability,
            "defaults_applied": parent_defaults,
        },
        "transform_passes": transform.iterations,
        "cb_target": spec.cb,
        "cb_achieved": round(transform.achieved.get("cb", float("nan")), 4),
        "deadweight_t": balance.deadweight_t,
        "algorithm_id": balance.algorithm_id,
        "displacement_t": round(balance.displacement_t, 3),
        "lightship_t": round(balance.lightship_t, 3),
        "norman_coefficient": balance.norman_coefficient,
        "iterations": balance.iterations,
        "lpp_m": round(balance.lpp, 3),
        "beam_m": round(balance.beam, 3),
        "depth_m": round(balance.depth, 3),
        "draft_m": round(balance.draft, 3),
        "draft_declared_m": round(design_draft_declared, 3),
        "draft_is_hard": draft_is_hard,
        "hard_draft_b_over_t": balance.solved_b_over_t,
        "hard_draft_iterations": balance.hard_draft_iterations,
        "draft_mismatch_m": (
            round(draft_mismatch_m, 3)
            if abs(draft_mismatch_m) > 0.05 else None),
        "draft_mismatch_hint": draft_hint,
        "deadweight_ratio_achieved": round(
            balance.deadweight_ratio_achieved, 4
        ),
        "citation": balance.citation,
        "hydrostatics": _hydrostatics_rows(hydro_table),
        "gz_curve": gz_summary,
        "stability_criteria": criteria_summary,
        "weather_criterion": weather_summary,
        "propeller_design": propeller_summary,
        "seakeeping": seakeeping_summary,
        "freeboard": freeboard_summary,
        # only present when the task book carries an energy: block, so a
        # book without it produces the exact pre-2026-12-05 payload
        **({"energy": energy_summary} if energy_summary else {}),
        "hydrostatic_curve_chart": hydro_curve_chart_path,
        "arrangement": arrangement.to_dict(),
        **({"chart_notes": chart_notes} if chart_notes else {}),
    }

    if report_path:
        from .report import write_report_md
        Path(report_path).parent.mkdir(parents=True, exist_ok=True)
        written = write_report_md(
            summary, report_path, chart_path=hydro_curve_chart_path,
            arrangement_summary=arrangement.to_dict())
        summary["report_path"] = str(written)
    if arrangement_dxf_written:
        summary["arrangement_dxf"] = arrangement_dxf_written
    if arrangement_chart_written:
        summary["arrangement_chart"] = arrangement_chart_written
    if lines_pdf_path or lines_dxf_path:
        from .cad_layout import (
            save_engineering_lines_dxf,
            save_engineering_lines_pdf,
        )

        lines_title = f"{data.get('taskbook_id') or 'OPENHULL'} LINES PLAN"
        lines_principals = {
            "lpp_m": float(balance.lpp),
            "beam_m": float(balance.beam),
            "draft_m": float(balance.draft),
            "cb": float(hydro_design.cb),
            "displacement_m3": float(hydro_design.displacement_volume),
        }
        if lines_pdf_path:
            pdf_target = _path(lines_pdf_path)
            pdf_spec = save_engineering_lines_pdf(
                hull, pdf_target, sheet="A2", title=lines_title,
                principals=lines_principals,
            )
            summary["lines_plan_pdf"] = pdf_spec.path
        if lines_dxf_path:
            dxf_target = _path(lines_dxf_path)
            dxf_spec = save_engineering_lines_dxf(
                hull, dxf_target, sheet="A2", title=lines_title,
                principals=lines_principals,
            )
            summary["lines_plan_dxf"] = dxf_spec.path
    return summary


def _write_optional_chart(write_fn, path, label: str) -> tuple[str | None,
                                                               str | None]:
    """Round-5/6/7 reviews: an OPTIONAL chart must never abort the chain
    nor bare-trace a third-party stack - the report and every data
    product survive a broken plotting stack.  Returns (written, note):
    exactly one is non-None (the written path, or the declared note).
    The note names the ACTUAL cause: a dependency gap, an unwritable
    path, or an unexpected failure - one fixed "reinstall" message for
    every exception was itself a silent misdiagnosis (round-7 OH-06)."""
    path = Path(path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        written = write_fn()
    except (ModuleNotFoundError, ImportError) as exc:
        return None, (f"{label} unavailable - plotting dependency "
                      f"incomplete ({type(exc).__name__}: {exc}); data "
                      f"products unaffected. remedy: reinstall the tool "
                      f"(uninstall, purge %APPDATA%\\uv\\tools\\openhull, "
                      f"reinstall - SKILL install notes)")
    except OSError as exc:
        return None, (f"{label} not written - {exc}; data products "
                      "unaffected")
    except Exception as exc:
        return None, (f"{label} not written - unexpected "
                      f"{type(exc).__name__}: {exc}; data products "
                      "unaffected (please file an issue)")
    return (str(written) if written is not None else str(path)), None
