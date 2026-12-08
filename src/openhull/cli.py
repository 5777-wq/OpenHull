"""Command line interface: task book in, design chain out.

    openhull run examples/taskbook_bulk_carrier.yaml
    openhull run examples/taskbook_bulk_carrier.yaml --csv > table.csv
    openhull hull-register examples/data/parent_hull_offsets.csv \
        --hull-id s60 --lpp 280 --beam 45 --draft 16.5
    openhull hull-attitude s60 --draft 8 --trim 1.5 --mode teaching
    openhull --version

The ``run`` command executes the design chain end to end: weight-buoyancy
balance from the task book (task 1.3), principal dimensions, a
hydrostatics table (task 1.4 machinery) on the real-offsets hull (task
2.6), and — when the task book carries ``requirements.kg_m`` — the
large-angle stability curve (task 3.4).  The human summary goes to
stdout; ``--csv`` prints the hydrostatics table as pure CSV instead, so
the shell redirection stores the table (``--csv`` output is UTF-8 with
BOM, ready for Excel).  Results are deterministic: same task book,
same numbers (AGENTS.md section 8).

stdout stays pure for piping: the human summary, ``--csv`` (bare flag)
and ``--json`` (bare flag) stream through stdout, and artefact
confirmations go to stderr.  Deliverable flags WRITE files: the paths
given with ``--report/--json PATH/--csv PATH/--hydro-curve-chart/
--arrangement-chart/--arrangement-dxf`` land on disk (parent
directories are created); ``outputs`` in the JSON lists only files
that really exist.
"""

from __future__ import annotations

import argparse
import contextvars
import csv
import difflib
import io
import json
import math
import sys
from importlib import import_module
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import TYPE_CHECKING

from .spec import ShipSpec, SpecValidationError, knots_to_ms, within_band

if TYPE_CHECKING:
    from .geometry import ParentHullSpec

_STDOUT_VAR: contextvars.ContextVar[io.TextIOBase | None] = contextvars.ContextVar(
    "_openhull_cli_stdout", default=None)
_STDERR_VAR: contextvars.ContextVar[io.TextIOBase | None] = contextvars.ContextVar(
    "_openhull_cli_stderr", default=None)
_CWD_VAR: contextvars.ContextVar[Path | None] = contextvars.ContextVar(
    "_openhull_cli_cwd", default=None)


def _out_stream():
    return _STDOUT_VAR.get() or sys.stdout


def _err_stream():
    return _STDERR_VAR.get() or sys.stderr


def _pout(*args, sep: str = " ", end: str = "\n", flush: bool = False) -> None:
    print(*args, sep=sep, end=end, file=_out_stream(), flush=flush)


def _perr(*args, sep: str = " ", end: str = "\n", flush: bool = False) -> None:
    print(*args, sep=sep, end=end, file=_err_stream(), flush=flush)


def _emit_json(doc: object, *, indent: int = 2) -> None:
    _pout(json.dumps(doc, ensure_ascii=False, indent=indent))


def _path(raw: str | Path) -> Path:
    path = Path(raw)
    cwd = _CWD_VAR.get()
    if cwd is not None and not path.is_absolute():
        return cwd / path
    return path


class _CliParser(argparse.ArgumentParser):
    """Route --version / --help / usage errors through active ContextVar streams."""

    def _print_message(self, message, file=None):
        if not message:
            return
        if file is None or file is sys.stderr:
            target = _err_stream()
        elif file is sys.stdout:
            target = _out_stream()
        else:
            target = file
        target.write(message)


_LAZY_EXPORTS: dict[str, tuple[str, str]] = {
    "write_tradeoff_chart": ("optimize", "write_tradeoff_chart"),
}


def __getattr__(name: str):
    spec = _LAZY_EXPORTS.get(name)
    if spec is not None:
        mod_name, attr = spec
        val = getattr(import_module(f".{mod_name}", __package__), attr)
        globals()[name] = val
        return val
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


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

__all__ = ["main", "run_taskbook", "run_captured"]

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


def _resolve_balance(data: dict, spec, declared_draft: float):
    """Round-7 OH-07: ONE balance resolver for run/check/rao, so a
    draft_is_hard task book designates the SAME ship in every
    subcommand.  optimize refuses hard mode instead (B/T is its scan
    axis - silently scanning a different ship is the one option this
    tool does not take)."""
    from .weight_balance import (
        solve_weight_balance,
        solve_weight_balance_for_draft,
    )

    if _draft_is_hard(data):
        return solve_weight_balance_for_draft(spec, declared_draft), True
    return solve_weight_balance(spec), False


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


def _print_summary(summary: dict) -> None:
    hydro = summary["hydrostatics"]
    design = hydro[-1]
    _pout("=" * 64)
    _pout(f"OpenHull run - {summary['taskbook_id'] or '(task book)'}")
    _pout("=" * 64)
    _pout(f"algorithm           : {summary['algorithm_id']}")
    _pout(f"deadweight          : {summary['deadweight_t']:>12.1f} t")
    _pout(f"displacement        : {summary['displacement_t']:>12.1f} t")
    _pout(f"lightship           : {summary['lightship_t']:>12.1f} t")
    _pout(f"balance iterations  : {summary['iterations']:>12d}")
    if summary["norman_coefficient"] is not None:
        _pout(f"norman coefficient  : {summary['norman_coefficient']:>12.3f}")
    _pout(
        f"Lpp / B / D / T     : "
        f"{summary['lpp_m']:.2f} / {summary['beam_m']:.2f} / "
        f"{summary['depth_m']:.2f} / {summary['draft_m']:.2f} m"
    )
    _pout(f"deadweight ratio    : {summary['deadweight_ratio_achieved']:>12.4f}")
    if summary.get("draft_is_hard"):
        _pout(f"draft hard          : designed to the declared "
              f"{summary['draft_declared_m']:.3f} m "
              f"(B/T solved to {summary['hard_draft_b_over_t']:.4f} in "
              f"{summary['hard_draft_iterations']} balance probes)")
    if summary.get("draft_mismatch_m") is not None:
        _pout(f"draft declared      : {summary['draft_declared_m']:>12.3f} m "
              f"vs balance {summary['draft_m']:.3f} m "
              f"(mismatch {summary['draft_mismatch_m']:+.3f} m; results use "
              f"the balance draft)")
        hint = summary.get("draft_mismatch_hint")
        if hint:
            lo, hi = hint["b_over_t_band"]
            _pout(f"  B/T at declared   : {hint['required_b_over_t']:>12.3f} "
                  f"(current {hint['current_b_over_t']:.3f}; "
                  f"{'inside' if hint['within_band'] else 'OUTSIDE'} "
                  f"guard band {lo:.2f}-{hi:.2f})")
    _pout("-" * 64)
    _pout(f"hydrostatics at {design['draft_m']:.2f} m "
          f"({summary['hull_source']}, {summary['transform_passes']} passes):")
    _pout(f"  cb achieved          {design['cb']:>10.4f} "
          f"(target {summary['cb_target']:.4f})")
    _pout(f"  displacement volume {design['displacement_volume_m3']:>10.1f} m3")
    _pout(
        f"  KM = KB + BMT      {design['km_m']:>10.3f} m "
        f"(KB {design['kb_m']:.3f} + BMT {design['bmt_m']:.3f})"
    )
    _pout(f"  TPC                {design['tpc_t_per_cm']:>10.2f} t/cm")
    _pout(f"  LCB                {design['lcb_pct_lpp']:>+10.4f} %Lpp")
    gz = summary.get("gz_curve")
    if gz is not None:
        _pout("-" * 64)
        _pout(
            f"large-angle stability at KG {gz['kg_m']:.2f} m "
            f"(displacement {gz['displacement_t']:.1f} t, "
            f"equal-volume waterlines <= {gz['volume_tolerance']:.1%}):"
        )
        _pout("   phi    GZ(m)  shape l_s  dynamic arm")
        for point in gz["points"]:
            _pout(
                f"  {point['angle_deg']:4.0f}deg {point['gz_m']:>7.3f} "
                f"{point['shape_arm_m']:>10.3f} "
                f"{point['dynamic_arm_mrad']:>11.4f} m*rad"
            )
        vanishing = gz["angle_vanishing_deg"]
        vanishing_text = (
            f"{vanishing:.1f}deg" if vanishing is not None else "> 80deg"
        )
        _pout(
            f"  max GZ {gz['gz_max_m']:.3f} m at "
            f"{gz['angle_max_deg']:.1f}deg; vanishing angle "
            f"{vanishing_text}"
        )
    criteria = summary.get("stability_criteria")
    if criteria is not None:
        _pout("-" * 64)
        _pout(f"intact stability criteria - {criteria['rule']}:")
        for entry in criteria["criteria"]:
            verdict = "PASS" if entry["passed"] else "FAIL"
            _pout(
                f"  {entry['criterion_id']:18s} "
                f"required {entry['required']:>8.3f} {entry['unit']:6s} "
                f"actual {entry['actual']:>9.4f}  {verdict}"
            )
        _pout(
            f"  GM0 {criteria['gm0_m']:.3f} m (KG "
            f"{criteria['kg_m']:.2f} m); overall: "
            f"{'ALL PASS' if criteria['all_passed'] else 'FAILURES PRESENT'}"
        )
    weather = summary.get("weather_criterion")
    if weather is not None:
        _pout("-" * 64)
        _pout(f"severe wind and rolling - {weather['rule']}:")
        _pout(
            f"  A {weather['windage_area_m2']:.0f} m2 at Z "
            f"{weather['windage_lever_z_m']:.2f} m, P "
            f"{weather['wind_pressure_pa']:.0f} Pa -> "
            f"lw1 {weather['lw1_m'] * 1000:.1f} mm, "
            f"lw2 {weather['lw2_m'] * 1000:.1f} mm"
        )
        _pout(
            f"  roll: T {weather['roll_period_s']:.2f} s, phi_1 "
            f"{weather['phi1_deg']:.2f} deg; steady heel phi_0 "
            f"{weather['phi0_deg']:.3f} deg (deck edge at "
            f"{weather['deck_edge_angle_deg']:.2f} deg)"
        )
        _pout(
            f"  area a {weather['area_a_mrad']:.4f} vs b "
            f"{weather['area_b_mrad']:.4f} m*rad; overall: "
            f"{'ALL PASS' if weather['all_passed'] else 'FAILURES PRESENT'}"
        )
    freeboard = summary.get("freeboard")
    if freeboard is not None:
        _pout("-" * 64)
        if freeboard.get("skipped"):
            _pout(f"load-line freeboard: SKIPPED - {freeboard['reason']}")
        else:
            _pout("load-line freeboard (type B, summer minimum):")
            _pout(
                f"  F0 {freeboard['f0']:,.0f} mm + corrections "
                f"{freeboard['minimum_freeboard_mm'] - freeboard['f0']:,.0f} "
                f"mm = minimum {freeboard['minimum_freeboard_mm']:,.0f} mm; "
                f"actual {freeboard['actual_freeboard_mm']:,.0f} mm -> "
                f"{freeboard['verdict']} "
                f"(margin {freeboard['margin_mm']:,.0f} mm)"
            )
    seakeep = summary.get("seakeeping")
    if seakeep is not None:
        _pout("-" * 64)
        _pout("seakeeping first-level estimate (task 3.8 stage 1):")
        _pout(
            f"  roll natural period   {seakeep['roll_period_s']:>7.2f} s "
            f"(simple form {seakeep['roll_period_simple_s']:.2f} s)"
        )
        _pout(
            f"  pitch / heave periods {seakeep['pitch_period_s']:>7.2f} s / "
            f"{seakeep['heave_period_s']:.2f} s"
        )
        _pout(
            f"  effective wave slope K {seakeep['effective_wave_slope_k']:.3f}; "
            f"resonant roll amplification 1/(2 mu) = "
            f"{seakeep['roll_amplification_resonant']:.1f} at mu "
            f"{seakeep['roll_mu']:.2f}"
        )
        for check in seakeep["resonance_checks"]:
            verdict = (
                "RESONANCE BAND"
                if check["in_resonance_band"] else "outside band"
            )
            _pout(
                f"  {check['motion']:12s} vs T "
                f"{check['wave_period_s']:.0f} s: Lambda "
                f"{check['tuning_factor']:.2f} -> {verdict}"
            )
        loss = seakeep.get("speed_loss")
        if loss and not loss.get("skipped"):
            _pout(f"  speed loss (Kwon)  : BN {loss['beaufort']:.0f} "
                  f"{loss['direction']} -> {loss['delta_v_percent']:.1f}% "
                  f"slower (V2/V1 {loss['speed_ratio_v2_v1']})")
        elif loss and loss.get("skipped"):
            _pout(f"  speed loss (Kwon)  : refused - "
                  f"{' '.join(str(loss['reason']).split())[:90]}")
        _pout("-" * 64)
        # P0-3 (review 2026-09-25): stdout is the agent-facing contract —
    # the chain's terminal product (power, diameter, efficiency) must
    # appear here in ALL its states, not only in the report/JSON.
    prop = summary.get("propeller_design")
    _pout("-" * 64)
    _pout("speed & propeller (task 3.3):")
    if prop is None:
        _pout("  propeller         : not requested (no propeller block "
              "in the task book)")
    elif prop.get("skipped"):
        first = " ".join(str(prop.get("reason", "")).split())[:110]
        _pout(f"  propeller         : REFUSED at {prop.get('stage')} - "
              f"{first}")
        _pout("  details           : see --report (structured refusal) "
              "or --json")
    else:
        _pout(f"  propeller         : {prop.get('series')}, "
              f"D {prop.get('diameter_m')} m, P/D {prop.get('pitch_ratio')}, "
              f"eta_o {prop.get('eta_open_water')}")
        _pout(f"  power             : PD {prop.get('delivered_power_kw'):,.1f} kW"
              f" / PS {prop.get('shaft_power_kw'):,.1f} kW at "
              f"{prop.get('service_speed_kn')} kn")
        cav = prop.get("cavitation")
        unchecked = prop.get("cavitation_unchecked")
        if cav is not None:
            state = "ok" if cav.get("ok") else "NOT ok (area short)"
            _pout(f"  cavitation        : sigma {cav.get('sigma_0_7r')} "
              f"CHECKED {state}")
        elif unchecked is not None:
            side = ("low side = higher cavitation risk"
                    if unchecked.get("side") == "low"
                    else "high side = conservative direction")
            _pout(f"  cavitation        : UNCHECKED - sigma "
                  f"{unchecked.get('sigma_0_7r')} outside the verified band "
                  f"{unchecked.get('band')[0]}-{unchecked.get('band')[1]} "
                  f"({side})")
        else:
            _pout("  cavitation        : not run (no shaft immersion "
                  "declared)")
        sens = prop.get("resistance_sensitivity")
        if sens and sens.get("in_c0_peak_zone"):
            _pout(f"  sensitivity       : C0 PEAK ZONE (family peak "
                  f"{sens.get('c0_family_peak_v_sqrt_l')}, local slope "
                  f"{sens.get('c0_local_slope_pct_per_0p05'):+.1f}%/0.05, "
                  f"Ac corridor {sens.get('admiralty_corridor')}) - "
                  f"single-point power is trend-unreliable here")
    _pout("JSON summary and CSV available via --json / --csv redirection.")


def _print_json(summary: dict) -> None:
    _emit_json(summary)


def _write_json(summary: dict, path: str) -> None:
    """P2-1: --json PATH writes the document instead of stdout."""
    target = _path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(summary, indent=2, ensure_ascii=False))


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


def _missing_chart_deps() -> list[str]:
    """Round-6 review: existence probes only (milliseconds) - importing
    matplotlib here would cost 200-400 ms and break check's promise."""
    import importlib.util
    return [name for name in ("matplotlib", "cycler")
            if importlib.util.find_spec(name) is None]


def _write_csv(summary: dict, path: str) -> None:
    """P2-1: --csv PATH writes the UTF-8-SIG table instead of stdout."""
    target = _path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    labels = [label for _, label in _HYDRO_COLUMNS]
    with open(target, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(labels)
        for row in summary["hydrostatics"]:
            writer.writerow([f"{row[label]:.4f}" for label in labels])


def _print_csv(summary: dict) -> None:
    """Stream the CSV as UTF-8-SIG bytes: redirection on any console
    codepage (GBK included) lands Excel-ready bytes in the file."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    labels = [label for _, label in _HYDRO_COLUMNS]
    writer.writerow(labels)
    for row in summary["hydrostatics"]:
        writer.writerow([f"{row[label]:.4f}" for label in labels])
    stream = _out_stream()
    buf = getattr(stream, "buffer", None)
    if buf is not None:
        buf.write(buffer.getvalue().encode("utf-8-sig"))
        buf.flush()
    else:
        stream.write("\ufeff" + buffer.getvalue())
        stream.flush()


# ---------------------------------------------------------------------------
# Stage 1 (blueprint 2026-11-27): shared workspace ledger + handle-based
# hull tools.  Infrastructure only - the snapshot figures reuse the
# whitelisted hydrostatics chain and every computation reuses whitelisted
# modules, so AGENTS.md section 5 gains nothing.  Contracts:
# ARCHITECTURE.md section 3.2 (handles, compact payloads - raw point
# arrays only ever land in FILES, never in the stdout JSON).
# ---------------------------------------------------------------------------

_WORKSPACE_NOTE = (
    "handles persist only inside --workspace PATH; pass the same path "
    "on every command or the ledger will not carry them across calls")

def _teaching_note(command: str):
    from .teaching import TEACHING_NOTES

    return TEACHING_NOTES[command]


def _resolve_parent(name: str):
    """A packaged parent at its registry-declared anchors.

    The builders own the declared defaults (the Series 60 digitisation
    scales; the JBC Cb 0.8580 / Cm 0.9981 / LCB anchor set) - reading
    them from the builders keeps the coefficients as registry data
    instead of duplicating numbers here."""
    from .geometry import (
        PARENT_HULL_ALGORITHMS,
        jbc_parent_offsets,
        load_parent_offsets,
    )

    builder = {
        "series60_digitised": load_parent_offsets,
        "jbc_analytic": jbc_parent_offsets,
    }.get(name)
    if builder is None:
        raise SpecValidationError(
            "parent", name,
            "one of: " + ", ".join(sorted(PARENT_HULL_ALGORITHMS)),
            "the parent registry resolves whitelisted sources only; "
            "an unknown name cannot build a hull.")
    return builder()


def _is_grid_csv(path: str) -> bool:
    """True when the CSV is the self-describing grid format (Stage 2
    C1: ``station_m`` first column + ``wl_<height>`` columns).  The
    DTMB-format loader keeps its own contract; this sniff only routes.
    """
    try:
        with open(path, encoding="utf-8-sig", newline="") as handle:
            for row in csv.reader(handle):
                if row and row[0].strip().startswith("#"):
                    continue
                return bool(row) and row[0].strip() == "station_m"
    except OSError:
        return False
    return False


def _hull_ctx(args):
    from .workspace import Workspace

    ws = Workspace.load(_path(args.workspace))
    return ws, ws.hull(args.hull_id), ws.table(args.hull_id)


def _run_hull_template(args) -> int:
    """hull-template: build a parametric template (parent ->
    mother-ship scale -> Lackenby) and register it under a handle."""
    from .hull_templates import build_template
    from .workspace import Workspace

    build = build_template(
        args.parent, lpp=args.lpp, beam=args.beam, draft=args.draft,
        cb_target=args.cb, lcb_target_pct=args.lcb_pct,
        ship_type=args.ship_type, name=args.hull_id)
    ws_path = _path(args.workspace)
    ws = Workspace.load(ws_path) if ws_path.is_file() else Workspace()
    snap = ws.register_hull(build.table, args.hull_id, label=args.label)
    target = ws.save(ws_path)
    _emit_json({
        "ok": True,
        "snapshot": snap.to_dict(),
        "declaration": build.declaration,
        "workspace": str(target),
        "hull_ids": list(ws.hull_ids()),
        "mode": "engineering",
        "note": _WORKSPACE_NOTE,
    })
    _perr(f"workspace ledger -> {target}")
    return 0


def _run_hull_model(args) -> int:
    """hull-model: inspect a multi-patch model file (IGES) - patches,
    as-modelled bounds, optional mesh export.  DECLARED: the model is
    NOT registered into the shared ledger (raw IGES carries its own
    units and need not be watertight; the ledger's snapshots are
    metres/offsets-backed)."""
    from .hull_model import HullModel

    file_path = _path(args.file)
    model = HullModel.from_iges(str(file_path), name=file_path.stem)
    mesh = model.to_model_mesh(nu=args.nu, nv=args.nv)
    lo, hi = mesh.bounds()
    doc = {
        "ok": True,
        "file": args.file,
        "name": model.name,
        "patch_count": len(model.patches()),
        "symmetry": model.symmetry.to_dict(),
        "bounds_model_units": {
            "min": [round(float(v), 3) for v in lo],
            "max": [round(float(v), 3) for v in hi],
            "note": "AS-MODELLED units, no conversion (the official "
                    "JBC archive is millimetres at model scale 1:40)",
        },
        "registered": False,
        "note": "inspection only - raw multi-patch models do not "
                "enter the shared workspace ledger",
    }
    if args.mesh:
        out = {
            "schema": "openhull-model-mesh-v1",
            "name": model.name,
            "patch_images": list(mesh.patch_images),
            "grid_shapes": [list(s) for s in mesh.grid_shapes],
            "vertices": [[float(c) for c in v] for v in mesh.vertices],
            "triangles": [[int(a) for a in t] for t in mesh.triangles],
        }
        _path(args.mesh).write_text(json.dumps(out), encoding="utf-8")
        doc["mesh_file"] = args.mesh
        doc["mesh_vertices"] = int(len(mesh.vertices))
        doc["mesh_triangles"] = int(len(mesh.triangles))
    if args.diagnose_seams or args.stitch or args.stl:
        from .hull_stitch import diagnose_mesh_seams, stitch_model_mesh

        if args.stitch:
            stitched_res = stitch_model_mesh(
                mesh,
                weld_tol=args.weld_tol,
                gap_tol=args.gap_tol,
                cap_planar=args.cap_planar,
            )
            mesh = stitched_res.mesh
            doc["stitch"] = stitched_res.summary_dict()
        elif args.diagnose_seams:
            doc["seams"] = diagnose_mesh_seams(
                mesh, weld_tol=args.weld_tol,
            ).to_dict()
        if args.stl:
            from .cfd_export import write_watertight_stl

            rep = write_watertight_stl(
                mesh.vertices,
                mesh.triangles,
                _path(args.stl),
                binary=not args.ascii,
                solid_name=model.name,
                scale_factor=args.scale,
                source_kind="model_mesh",
                stitch_summary=doc.get("stitch"),
            )
            doc["stl"] = rep.to_dict()
            _perr(f"watertight STL -> {rep.path}")
    if args.register:
        # A轮: put the model under a handle in the registry beside the
        # ledger - the workbench then renders it WITHOUT this process
        # (the registry carries the identity, the file stays the truth)
        from .model_registry import register_model, registry_path_for

        lo, hi = mesh.bounds()
        ws_path = _path(args.workspace)
        registry = register_model(
            registry_path_for(ws_path), args.register, {
                "file": str(file_path.resolve()),
                "name": model.name,
                "patch_count": len(model.patches()),
                "symmetry": model.symmetry.to_dict(),
                "bounds_model_units": {
                    "min": [round(float(v), 3) for v in lo],
                    "max": [round(float(v), 3) for v in hi],
                },
            })
        doc["registered_model_id"] = args.register
        doc["registry"] = str(registry_path_for(ws_path))
        doc["registered_models"] = sorted(registry["models"])
    _emit_json(doc)
    return 0


def _run_hull_register(args) -> int:
    """hull-register: put a hull under a handle in the shared ledger."""
    from .geometry import load_offsets_csv
    from .hull_import import load_offsets_grid_csv, load_scattered_offsets
    from .workspace import Workspace

    if args.parent and args.csv:
        raise RuntimeError(
            "--parent and a CSV source are mutually exclusive; pick one")
    if not args.parent and not args.csv:
        raise RuntimeError(
            "give an offsets CSV (with --lpp/--beam/--draft) or "
            "--parent NAME")
    import_audit = None
    if args.csv:
        csv_path = _path(args.csv)
        if getattr(args, "scattered", False):
            table, import_audit = load_scattered_offsets(
                str(csv_path), lpp=args.lpp, beam=args.beam, draft=args.draft,
            )
        elif _is_grid_csv(str(csv_path)):
            # self-describing grid (station_m + wl_<height> columns,
            # Stage 2 C1): the table carries its own scales, so
            # --lpp/--beam are optional VALIDATED declarations here
            table = load_offsets_grid_csv(
                str(csv_path), lpp=args.lpp, beam=args.beam)
            if args.draft is not None:
                # the grid may tabulate ABOVE the design draft (deck-
                # region waterlines); the declaration must sit inside
                # the tabulated range, not coincide with its top
                top = max(float(v) for v in table.waterlines)
                if not 0.0 < args.draft <= top:
                    raise RuntimeError(
                        f"--draft {args.draft} is outside the grid's "
                        f"tabulated range (0, {top:.3f} m]; the "
                        f"snapshot's displacement would be evaluated "
                        f"where the offsets carry no shape.")
        else:
            missing = [k for k, v in (("lpp", args.lpp), ("beam", args.beam),
                                      ("draft", args.draft)) if v is None]
            if missing:
                raise RuntimeError(
                    "a CSV source needs --" + "/--".join(missing) +
                    " (the raw table carries no moulded scales)")
            table = load_offsets_csv(str(csv_path), lpp=args.lpp, beam=args.beam,
                                     draft=args.draft)
    else:
        table = _resolve_parent(args.parent)
    ws_path = _path(args.workspace)
    ws = Workspace.load(ws_path) if ws_path.is_file() else Workspace()
    snap = ws.register_hull(table, args.hull_id, label=args.label,
                            draft=args.draft)
    target = ws.save(ws_path)
    out_doc = {
        "ok": True,
        "snapshot": snap.to_dict(),
        "workspace": str(target),
        "hull_ids": list(ws.hull_ids()),
        "mode": "engineering",
        "note": _WORKSPACE_NOTE,
    }
    if import_audit is not None:
        out_doc["import_audit"] = import_audit
    _emit_json(out_doc)
    _perr(f"workspace ledger -> {target}")
    return 0


def _run_hull_lines(args) -> int:
    """hull-lines: true plane-surface curves for a registered hull."""
    from .drawing import save_lines_plan_dxf
    from .intersections import curves_for_drawing, cut_all, parse_plane_spec, skin_mesh
    from .surface import fit_offsets_surface, raw_offsets_for_drawing

    _ws, snap, table = _hull_ctx(args)
    planes = parse_plane_spec(args.planes, table)
    mesh = skin_mesh(fit_offsets_surface(table))
    curves = cut_all(mesh, planes, mirror=args.mirror)
    counts: dict = {}
    for curve in curves:
        counts[curve.kind] = counts.get(curve.kind, 0) + 1
    doc = {
        "ok": True,
        "hull_id": args.hull_id,
        "hull": {"lpp_m": snap.lpp_m, "beam_m": snap.beam_m},
        "mirror": bool(args.mirror),
        "counts": counts,
        "curves": [{
            "kind": c.kind, "value": float(c.value), "label": c.label,
            "closed": bool(c.closed), "on_bottom": bool(c.on_bottom),
            "n_points": int(c.points.shape[0]),
            "length_m": float(c.length_m),
        } for c in curves],
        "mode": args.mode,
    }
    if args.mode == "teaching":
        doc["teaching"] = _teaching_note("hull-lines")
    if args.out:
        target = _path(args.out)
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = {"schema": "openhull-curves-v1", "hull_id": args.hull_id,
                   "groups": curves_for_drawing(curves)}
        target.write_text(json.dumps(payload, ensure_ascii=False),
                          encoding="utf-8")
        doc["curve_file"] = str(target)
        _perr(f"curve points -> {target}")
    if args.dxf:
        raw = raw_offsets_for_drawing(table, snap.draft_m)
        dxf_path = save_lines_plan_dxf(raw, str(_path(args.dxf)), curves=curves)
        doc["dxf"] = dxf_path
        _perr(f"lines-plan DXF -> {dxf_path}")
    if args.cad_dxf or args.svg or args.pdf or args.dwg:
        from .cad_layout import (
            save_engineering_lines_dwg,
            save_engineering_lines_dxf,
            save_engineering_lines_pdf,
            save_engineering_lines_svg,
        )

        title = args.title or f"{snap.label or args.hull_id} LINES PLAN"
        if args.cad_dxf:
            spec = save_engineering_lines_dxf(
                table,
                _path(args.cad_dxf),
                sheet=args.sheet,
                scale_denom=args.scale_denom,
                title=title,
                curves=curves,
            )
            doc["cad_dxf"] = spec.to_dict()
            _perr(f"engineering DXF ({spec.sheet} {spec.scale_label}) -> {spec.path}")
        if args.svg:
            spec = save_engineering_lines_svg(
                table,
                _path(args.svg),
                sheet=args.sheet,
                scale_denom=args.scale_denom,
                title=title,
                curves=curves,
            )
            doc["svg"] = spec.to_dict()
            _perr(f"engineering SVG ({spec.sheet} {spec.scale_label}) -> {spec.path}")
        if args.pdf:
            spec = save_engineering_lines_pdf(
                table,
                _path(args.pdf),
                sheet=args.sheet,
                scale_denom=args.scale_denom,
                title=title,
                curves=curves,
            )
            doc["pdf"] = spec.to_dict()
            _perr(f"engineering PDF ({spec.sheet} {spec.scale_label}) -> {spec.path}")
        if args.dwg:
            spec = save_engineering_lines_dwg(
                table,
                _path(args.dwg),
                sheet=args.sheet,
                scale_denom=args.scale_denom,
                title=title,
                curves=curves,
            )
            doc["dwg"] = spec.to_dict()
            _perr(f"engineering DWG ({spec.sheet} {spec.scale_label}) -> {spec.path}")
    _emit_json(doc)
    return 0


def _run_hull_attitude(args) -> int:
    """hull-attitude: trimmed waterplane + two-path buoyancy."""
    from .attitude import (
        Attitude,
        buoyancy_at_attitude,
        waterline_at_attitude,
        waterplane_properties,
    )
    from .intersections import skin_mesh
    from .surface import fit_offsets_surface

    _ws, snap, table = _hull_ctx(args)
    att = Attitude(draft_mid_m=args.draft, trim_deg=args.trim)
    x_mid = float(table.lpp) / 2.0
    # 200x80 mesh: the b2 cross-check at this calibre measured a worst
    # dual-path difference of 1.24e-4 (gate 1e-3, VALIDATION Stage 0) -
    # the calibre travels inside the JSON so the number is never mute
    mesh = skin_mesh(fit_offsets_surface(table), nu=200, nv=80)
    buoy = buoyancy_at_attitude(mesh, att, x_mid_m=x_mid)
    loop = waterline_at_attitude(mesh, att, x_mid_m=x_mid)
    waterplane = waterplane_properties(loop)
    doc = {
        "ok": True,
        "hull_id": args.hull_id,
        "hull": {"lpp_m": snap.lpp_m, "beam_m": snap.beam_m},
        "attitude": {"draft_mid_m": float(args.draft),
                     "trim_deg": float(args.trim)},
        "mesh": {"nu": 200, "nv": 80},
        "buoyancy": buoy.to_dict(),
        "waterplane": waterplane.to_dict(),
        "mode": args.mode,
    }
    if args.mode == "teaching":
        doc["teaching"] = _teaching_note("hull-attitude")
    _emit_json(doc)
    return 0


def _run_hull_iges(args) -> int:
    """hull-iges: export the registered hull's fitted skin as IGES."""
    from .iges import save_skin_iges
    from .surface import fit_offsets_surface

    _ws, _snap, table = _hull_ctx(args)
    skin = fit_offsets_surface(table)
    out = _path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    save_skin_iges(skin, str(out))
    _emit_json({
        "ok": True,
        "hull_id": args.hull_id,
        "iges": str(out),
        "bytes": out.stat().st_size,
        "surfaces": 1,
        "mode": "engineering",
    })
    _perr(f"IGES -> {out}")
    return 0


def _float_list(spec: str, name: str) -> list[float]:
    """A comma-separated float list (KN grid axes, Stage 3.2)."""
    out: list[float] = []
    for token in str(spec).split(","):
        token = token.strip()
        if not token:
            continue
        try:
            out.append(float(token))
        except ValueError as error:
            raise SpecValidationError(
                name, spec, "comma-separated numbers (e.g. 20000,30000)",
                f"{name} carries a non-numeric token {token!r}.") from error
    if not out:
        raise SpecValidationError(
            name, spec, "at least one number",
            f"{name} is empty; the KN grid needs values.")
    return out


def _run_hull_kn(args) -> int:
    """hull-kn: the KN cross-curve table for a registered hull."""
    from .b2 import kn_table

    _ws, snap, table = _hull_ctx(args)
    deltas = _float_list(args.displacements, "--displacements")
    angles = (tuple(range(10, 81, 10)) if args.angles is None
              else tuple(_float_list(args.angles, "--angles")))
    kn = kn_table(table, displacements_t=deltas, angles_deg=angles,
                  depth_m=args.depth, volume_tolerance=args.volume_tol)
    doc = {
        "ok": True,
        "hull_id": args.hull_id,
        "hull": {"lpp_m": snap.lpp_m, "beam_m": snap.beam_m,
                 "draft_m": snap.draft_m},
        "displacements_t": list(kn.displacements_t),
        "angles_deg": list(kn.angles_deg),
        "depth_m": kn.depth_m,
        "density": kn.density,
        "volume_tolerance": kn.volume_tolerance,
        "kn_m": [list(row) for row in kn.kn_m],
        "assembly": "GZ = KN - KG*sin(phi) (KG-independent shape table)",
        "mode": "engineering",
        "note": _WORKSPACE_NOTE,
    }
    if args.csv:
        target = _path(args.csv)
        target.parent.mkdir(parents=True, exist_ok=True)
        lines = ["displacement_t,"
                 + ",".join(f"KN_deg_{a:g}" for a in kn.angles_deg)]
        for d, row in zip(kn.displacements_t, kn.kn_m):
            lines.append(f"{d:.1f}," + ",".join(f"{v:.4f}" for v in row))
        target.write_text("\n".join(lines) + "\n", encoding="utf-8-sig")
        doc["csv"] = str(target)
        _perr(f"KN table CSV -> {target}")
    _emit_json(doc)
    return 0


def _load_compartment_yaml(path) -> dict:
    """The light compartment file (Stage 3.3): a mapping with a
    non-empty ``compartments`` list - the same entry fields as the
    task book's arrangement block, without the full task-book schema."""
    data = _load_yaml_mapping(
        _path(path), "compartment file",
        missing_why="the compartment file declares the boxes the capacity "
                    "report intersects with the hull; without it there is "
                    "nothing to report.",
        mapping_why="the compartment file must be a mapping with a ``compartments`` list",
    )
    unknown = [k for k in data
               if k not in ("compartments", "double_bottom_top_m")]
    if unknown:
        raise SpecValidationError(
            "compartment file keys", "; ".join(str(k) for k in unknown[:6]),
            "compartments / double_bottom_top_m",
            "the light compartment file carries only the compartments "
            "list and the optional double_bottom_top_m; a full task "
            "book (requirements, constraints, ...) belongs to "
            "`--taskbook`.")
    if not isinstance(data.get("compartments"), list) \
            or not data["compartments"]:
        raise SpecValidationError(
            "compartments", data.get("compartments"),
            "a non-empty list of compartment entries",
            "the file declares no compartments; nothing to report.")
    return data


def _run_hull_compartments(args) -> int:
    """hull-compartments: net capacity (volume / centroid / sounding
    table) of declared compartments intersected with a registered hull.
    Input: a light compartment file, a full task book's arrangement
    block, or (default) the declared bulk-carrier scheme."""
    from .compartments import compartment_volumes

    _ws, snap, table = _hull_ctx(args)
    arrangement = _resolve_arrangement(args, snap, table)
    rep = compartment_volumes(
        table, arrangement, depth_m=args.depth,
        sounding_levels=args.levels, crosscheck_columns=args.columns)
    doc = {
        "ok": True,
        "hull_id": args.hull_id,
        "hull": {"lpp_m": snap.lpp_m, "beam_m": snap.beam_m,
                 "draft_m": snap.draft_m},
        "depth_m": rep.depth_m,
        "arrangement_source": rep.arrangement_source,
        "path_a": rep.path_a,
        "path_b": rep.path_b,
        "crosscheck_gate": rep.crosscheck_gate,
        "total_volume_m3": rep.total_volume_m3,
        "compartments": [c.to_dict() for c in rep.compartments],
        "mode": "engineering",
        "note": _WORKSPACE_NOTE + "; volumes are the MIRRORED "
                "(full-entry) figures - a wing box y0 > 0 reports the "
                "P+S pair; sounding tables assume the ship upright",
    }
    if args.csv:
        target = _path(args.csv)
        target.parent.mkdir(parents=True, exist_ok=True)
        lines = ["compartment,level_m,volume_m3,cx_m,cy_slice_m,cz_m"]
        for c in rep.compartments:
            for s in c.sounding:
                lines.append(
                    f"\"{c.name}\",{s.level_m:.3f},{s.volume_m3:.3f},"
                    f"{s.cx_m:.3f},{s.cy_slice_m:.3f},{s.cz_m:.3f}")
        target.write_text("\n".join(lines) + "\n", encoding="utf-8-sig")
        doc["csv"] = str(target)
        _perr(f"sounding table CSV -> {target}")
    _emit_json(doc)
    return 0


def _load_condition_yaml(path) -> dict:
    """The light loading-condition file (Stage 3.4): a mapping whose
    ``condition`` block declares the lightship and the load items.
    The block itself is audited by loading.condition_from_dict."""
    data = _load_yaml_mapping(
        _path(path), "condition file",
        missing_why="the condition file declares the lightship and the load "
                    "items; without it there is no condition to load.",
        mapping_why="the condition file must be a mapping with a ``condition`` block",
    )
    unknown = [k for k in data if k != "condition"]
    if unknown:
        raise SpecValidationError(
            "condition file keys", "; ".join(str(k) for k in unknown[:6]),
            "condition",
            "the light condition file carries only the ``condition`` "
            "block; compartment declarations belong to "
            "``--compartments`` and the full task book to "
            "``--taskbook``.")
    return data


def _resolve_arrangement(args, snap, table):
    """The arrangement source shared by hull-compartments and
    hull-loading: a light compartment file, a task book's arrangement
    block, or the default bulk-carrier scheme."""
    import numpy as _np

    from .arrangement import (
        arrangement_from_compartments_block,
        arrangement_from_taskbook,
        default_bulk_carrier_arrangement,
    )

    if args.compartments and args.taskbook:
        raise SpecValidationError(
            "compartment source", "--compartments + --taskbook",
            "one compartment source",
            "give the light compartment file OR the full task book, "
            "not both; the default bulk-carrier scheme applies when "
            "neither is given.")
    top_wl = float(_np.max(table.waterlines))
    depth_hint = args.depth if args.depth is not None else top_wl
    if args.taskbook:
        data = _load_taskbook(args.taskbook)
        return arrangement_from_taskbook(
            data, lpp_m=snap.lpp_m, depth_m=depth_hint,
            beam_m=snap.beam_m)
    if args.compartments:
        data = _load_compartment_yaml(args.compartments)
        return arrangement_from_compartments_block(
            data, lpp_m=snap.lpp_m, depth_m=depth_hint,
            beam_m=snap.beam_m)
    return default_bulk_carrier_arrangement(
        snap.lpp_m, depth_hint, snap.beam_m)


def _run_hull_loading(args) -> int:
    """hull-loading: assemble a standard loading condition (declared
    lightship + compartment fill items), balance it with the Stage
    3.1 B2 chain and summarize the corrected initial stability."""
    from .compartments import compartment_volumes as _cap_gate
    from .loading import condition_from_dict, load_condition

    if not args.condition:
        raise SpecValidationError(
            "--condition", None, "a condition YAML file",
            "hull-loading assembles ONE declared condition; pass the "
            "light condition file (lightship + load items).")
    _ws, snap, table = _hull_ctx(args)
    arrangement = _resolve_arrangement(args, snap, table)
    condition = condition_from_dict(
        _load_condition_yaml(args.condition))
    result = load_condition(
        table, arrangement, condition, depth_m=args.depth,
        sounding_levels=args.levels, crosscheck_columns=args.columns)
    # the capacity report rides along as the compartments' own audit
    # (same declared geometry, its two-path gate already pinned there)
    capacity = _cap_gate(
        table, arrangement, depth_m=args.depth,
        sounding_levels=args.levels, crosscheck_columns=args.columns)
    payload = result.to_dict()
    doc = {
        "ok": True,
        "hull_id": args.hull_id,
        "hull": {"lpp_m": snap.lpp_m, "beam_m": snap.beam_m,
                 "draft_m": snap.draft_m},
        "arrangement_source": capacity.arrangement_source,
        "condition": payload["condition"],
        "items": [i.to_dict() for i in result.items],
        "assembly": payload["assembly"],
        "attitude": payload["attitude"],
        "stability": payload["stability"],
        "readback_rel_diff": result.readback_rel_diff,
        "compartments": [c.to_dict() for c in capacity.compartments],
        "mode": "engineering",
        "note": _WORKSPACE_NOTE + "; load items are centreline-"
                "symmetric (a wing box loads the P+S pair, 3.3's "
                "mirroring convention) - asymmetry enters via the "
                "lightship's declared TCG; the stability summary "
                "reads even-keel hydrostatics at the balanced mid "
                "draft (the small-heel loading-computer convention, "
                "declared)",
    }
    _emit_json(doc)
    return 0


def _run_hull_damage(args) -> int:
    """hull-damage: the deterministic damage case (lost buoyancy) on
    top of a declared loading condition - damaged equilibrium, damage
    GZ curve and the whitelisted criteria checks."""
    from .damage import damage_report, parse_damage_spec
    from .loading import condition_from_dict

    if not args.condition:
        raise SpecValidationError(
            "--condition", None, "a condition YAML file",
            "hull-damage runs on a LOADING condition (the ship as "
            "loaded when she grounds); pass the light condition "
            "file.")
    _ws, snap, table = _hull_ctx(args)
    arrangement = _resolve_arrangement(args, snap, table)
    condition = condition_from_dict(
        _load_condition_yaml(args.condition))
    damages = parse_damage_spec(args.damage)
    extra: dict = {}
    if args.angles:
        extra["gz_angles_deg"] = tuple(
            _float_list(args.angles, "--angles"))
    rep = damage_report(
        table, arrangement, condition, damages, depth_m=args.depth,
        sounding_levels=args.levels, crosscheck_columns=args.columns,
        **extra)
    payload = rep.to_dict()
    payload.update({
        "ok": True,
        "hull_id": args.hull_id,
        "hull": {"lpp_m": snap.lpp_m, "beam_m": snap.beam_m,
                 "draft_m": snap.draft_m},
        "method": "deterministic lost buoyancy (fixed displacement), "
                  "free-flooding compartments",
        "mode": "engineering",
        "note": _WORKSPACE_NOTE + "; probabilistic SOLAS 2009 is out "
                "of scope (Stage 3 plan); the down-flooding angle is "
                "not modelled - the residual area runs to the "
                "vanishing angle; the margin-line criterion is "
                "reported as the residual freeboard to the deck line",
    })
    _emit_json(payload)
    return 0


def _run_hull_strength(args) -> int:
    """hull-strength: the still-water girder (trapezoid weight minus
    the hull's buoyancy) plus the rule wave bending, checked against
    the allowable hull-girder stress (Stage 3.6)."""
    from .strength import (
        girder_strength_report,
        rule_wave_bending,
        still_water_girder,
    )

    _ws, snap, table = _hull_ctx(args)
    lpp = float(table.stations[-1])
    beam = float(table.beam)
    # the girder needs a draft; the even-keel draft is either declared
    # or read from the ledger snapshot
    draft = args.draft if args.draft is not None else snap.draft_m
    cb = args.cb
    still = still_water_girder(
        table, total_weight_kn=args.weight_kn,
        draft_aft_m=draft, draft_fore_m=draft,
        xg_from_midship_m=args.xg, density=args.density,
        thin_form=not args.full_form)
    wave = rule_wave_bending(lpp, beam, cb, position_f=0.5)
    strength = girder_strength_report(
        table, still_water=still, rule_wave=wave,
        section_modulus_deck_m3=args.modulus_deck,
        section_modulus_keel_m3=args.modulus_keel,
        material_k=args.material_k, lpp_m=lpp)
    doc = {
        "ok": True,
        "hull_id": args.hull_id,
        "hull": {"lpp_m": lpp, "beam_m": beam, "draft_m": draft},
        "still_water": still.to_dict(),
        "rule_wave": wave.to_dict(),
        "strength": strength,
        "mode": "engineering",
        "note": _WORKSPACE_NOTE + "; the rule route is the IACS/CCS "
                "design envelope - the static-wave teaching route is "
                "NOT mixed in (the two differ by a factor 1.6, "
                "AGENTS.md section 5)",
    }
    _emit_json(doc)
    return 0


def _parse_span(spec: str, name: str) -> tuple[float, float]:
    """A ``lo:hi`` panel window in metres (A轮 hull-unfold)."""
    parts = str(spec).split(":")
    if len(parts) != 2:
        raise SpecValidationError(
            f"{name} span", spec, "lo:hi  (e.g. 40:60)",
            "the panel window is two colon-separated metre values: the "
            "lower and the upper bound.")
    try:
        lo, hi = float(parts[0]), float(parts[1])
    except ValueError as error:
        raise SpecValidationError(
            f"{name} span", spec, "lo:hi  (e.g. 40:60)",
            "both bounds must be numbers.") from error
    if not hi > lo:
        raise SpecValidationError(
            f"{name} span", spec, "lo < hi",
            f"got lo {lo} / hi {hi}; an empty span covers no panel.")
    return lo, hi


def _run_hull_ffd(args) -> int:
    """hull-ffd: a local breadth bulge/pinch of a registered hull as
    REAL FFD; the deformed table registers under a NEW handle, so the
    variation is a first-class ledger citizen (lines, attitude, IGES,
    GUI all work on it)."""
    from .hull_ffd import bulge_table
    from .hydrostatics import hydrostatics_at

    ws, snap, table = _hull_ctx(args)
    x_frac, amp, length_frac = (float(v) for v in args.bulge)
    new_table, report = bulge_table(
        table, x_frac=x_frac, amp=amp, length_frac=length_frac)
    hydro_after = hydrostatics_at(new_table, snap.draft_m)
    snap_new = ws.register_hull(new_table, args.as_hull_id, label=args.label)
    target = ws.save(_path(args.workspace))
    doc = {
        "ok": True,
        "source": snap.to_dict(),
        "deformed": snap_new.to_dict(),
        "ffd": {
            **report,
            "volume_before_m3": float(snap.volume_m3),
            "volume_after_m3": float(hydro_after.displacement_volume),
            "volume_rel_change": round(
                (hydro_after.displacement_volume - snap.volume_m3)
                / snap.volume_m3, 6),
            "evaluated_at_draft_m": float(snap.draft_m),
        },
        "workspace": str(target),
        "hull_ids": list(ws.hull_ids()),
        "mode": "engineering",
        "note": _WORKSPACE_NOTE + "; the deformed hull is a full "
                "ledger citizen - hull-lines/hull-attitude/hull-iges/"
                "gui all address it by its new handle",
    }
    _emit_json(doc)
    _perr(f"workspace ledger -> {target}")
    return 0


def _run_hull_unfold(args) -> int:
    """hull-unfold: flatten one shell panel of a registered hull and
    optionally write the 1:1 DXF parts drawing.  The developability
    gate runs INSIDE unfold_panel: a doubly-curved panel refuses with
    its measured drift - that refusal IS the answer, not a failure."""
    from .drawing import save_plate_dxf
    from .plate_unfold import table_panel_grid, unfold_panel

    _ws, snap, table = _hull_ctx(args)
    x_lo, x_hi = _parse_span(args.x, "x")
    z_lo, z_hi = _parse_span(args.z, "z")
    points, meta = table_panel_grid(table, (x_lo, x_hi), (z_lo, z_hi))
    report = unfold_panel(points, ruling=args.ruling)
    doc = {
        "ok": True,
        "hull_id": args.hull_id,
        "hull": {"lpp_m": snap.lpp_m, "beam_m": snap.beam_m,
                 "draft_m": snap.draft_m},
        "ruling": args.ruling,
        "panel": meta,
        "area_3d_m2": float(report.area_3d_m2),
        "area_flat_m2": float(report.area_2d_m2),
        "area_rel_diff": float(report.area_rel_diff),
        "max_diag_residual_m": float(report.max_diag_residual_m),
        "grid_shape": list(points.shape[:2]),
        "mode": "engineering",
    }
    if args.dxf:
        title = (f"{args.hull_id} plate x {x_lo:g}-{x_hi:g} m, "
                 f"z {z_lo:g}-{z_hi:g} m")
        dxf_path = save_plate_dxf(report, str(_path(args.dxf)), title=title, meta=meta)
        doc["dxf"] = dxf_path
        _perr(f"plate DXF -> {dxf_path}")
    _emit_json(doc)
    return 0


def _run_gui(args) -> int:
    """gui: the local offline workbench - a thin view over the ledger.

    The server binds loopback only, serves vendored assets (no CDN, no
    external requests - air-gapped shipyards/university labs), and
    watches the ledger file: MCP/CLI mutations refresh the ship on
    screen live (Stage 1, g1/g2 anchors)."""
    import webbrowser

    from .gui_server import GuiServer
    ws_path = str(_path(args.workspace))
    server = GuiServer(workspace=ws_path, port=args.port)
    url = server.url()
    _pout(f"OpenHull 本地工作台 -> {url}")
    _pout(f"工作区台账: {ws_path}"
          f"（AI/命令行改动会实时刷新；Ctrl+C 退出）")
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
    return 0


def main(argv: list[str] | None = None) -> int:
    # The CLI is driven by external harnesses through subprocess pipes.
    # On a non-UTF-8 Windows locale (e.g. cp936) a character such as the
    # em dash would be encoded cp936 while the caller decodes UTF-8, so
    # the stdout JSON contract breaks only on Chinese Windows.  Pin both
    # streams to UTF-8 once at entry; run_captured() already writes
    # through its own UTF-8 wrappers for in-process callers.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError, OSError):
            pass
    parser = _CliParser(
        prog="openhull",
        description="Agent-orchestrated ship preliminary design (stage 1).",
    )
    parser.add_argument(
        "--version", action="version", version=f"openhull {_package_version()}"
    )
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser(
        "run", help="run the design chain for one task book (YAML)"
    )
    run.add_argument("taskbook", help="path to the task book YAML")
    # P2-1 (review 2026-09-25): the two outputs are no longer mutually
    # exclusive and both accept an optional PATH - bare flag keeps the
    # historical stdout behaviour, `--json out.json` / `--csv out.csv`
    # write the file instead
    run.add_argument(
        "--csv", nargs="?", const=True, default=None, metavar="CSV_PATH",
        help="hydrostatics table as CSV: bare flag prints to stdout, "
             "--csv PATH writes the file (UTF-8-SIG, Excel-ready)",
    )
    run.add_argument(
        "--json", nargs="?", const=True, default=None, metavar="JSON_PATH",
        help="full result as JSON: bare flag prints to stdout, "
             "--json PATH writes the file",
    )
    run.add_argument(
        "--csv-step", type=float, default=0.1, metavar="FRACTION",
        help="draft step of the hydrostatics table as a fraction of the "
             "design draft (default 0.1 -> 10 rows, aligned with the "
             "curves chart; 0.25 -> the historical 4 rows); affects the "
             "CSV and JSON table alike",
    )
    run.add_argument(
        "--hydro-curve-chart", default=None, metavar="PATH",
        help="also render the hydrostatic curves chart (task 4.1) to "
             "an image file (e.g. hydrostatic_curves.png)",
    )
    run.add_argument(
        "--report", default=None, metavar="PATH",
        help="also write the Chinese Markdown design report (task 4.3)",
    )
    run.add_argument(
        "--arrangement-dxf", default=None, metavar="PATH",
        help="also export the layered DXF arrangement schematic "
             "(task 4.2)",
    )
    run.add_argument(
        "--arrangement-chart", default=None, metavar="PATH",
        help="also render the arrangement schematic chart (task 4.2)",
    )
    run.add_argument(
        "--lines-pdf", default=None, metavar="PATH",
        help="also export unified-scale ISO A2 vector PDF lines plan",
    )
    run.add_argument(
        "--lines-dxf", default=None, metavar="PATH",
        help="also export unified-scale ISO A2 12-layer CAD DXF lines plan",
    )
    opt = sub.add_parser(
        "optimize",
        help="scan the dimension-ratio space for feasible designs "
             "(plan task 3.6)",
    )
    opt.add_argument("taskbook", help="path to the task book YAML")
    opt.add_argument(
        "--grid-lob", default="5.2:7.0:8",
        help="L/B sweep lo:hi:steps (default 5.2:7.0:8)")
    opt.add_argument(
        "--grid-bt", default="2.5:3.5:6",
        help="B/T sweep lo:hi:steps (default 2.5:3.5:6)")
    opt.add_argument(
        "--grid-cb", default="0.81:0.87:4",
        help="Cb sweep lo:hi:steps (default 0.81:0.87:4).  Adjust for "
             "the task book's speed: the Ayre C0 family band rejects "
             "fat hulls at higher speeds, so fast ships (20 kn class) "
             "usually need the grid shifted DOWN; check with `openhull "
             "check` first")
    opt.add_argument(
        "--out", default="optimize_out",
        help="directory for the CSV/JSON/PNG outputs (default "
             "./optimize_out)")
    opt.add_argument(
        "--json", action="store_true",
        help="print the scan summary as JSON",
    )
    check = sub.add_parser(
        "check",
        help="preflight one task book: main dimensions + guard bands in "
             "seconds (P1-3)",
    )
    check.add_argument("taskbook", help="path to the task book YAML")
    check.add_argument(
        "--json", nargs="?", const=True, default=None, metavar="JSON_PATH",
        help="machine-readable gate list: bare flag prints to stdout, "
             "--json PATH writes the file.  Exit code: 0 all gates "
             "predicted pass, 1 a refusal is predicted.")
    rao = sub.add_parser(
        "rao",
        help="zero-speed rigid-body RAOs via capytaine "
             "(task 3.8 stage 2; needs openhull[seakeeping])",
    )
    rao.add_argument("taskbook", help="path to the task book YAML")
    rao.add_argument(
        "--periods", default="5,6,7,8,10,12,16,20",
        help="comma-separated wave periods in seconds "
             "(default 5,6,7,8,10,12,16,20)")
    rao.add_argument(
        "--json", action="store_true",
        help="print the RAO result as JSON",
    )

    # ---- Stage 1: shared workspace ledger + handle-based hull tools ----
    hull_register = sub.add_parser(
        "hull-register",
        help="register a hull under a hull_id handle in the shared "
             "workspace ledger (Stage 1)",
    )
    hull_register.add_argument(
        "csv", nargs="?", default=None,
        help="offsets CSV - DTMB format (needs --lpp/--beam/--draft) "
             "or self-describing grid format (station_m + wl_<height> "
             "columns, scales derived from the data); or use --parent")
    hull_register.add_argument(
        "--hull-id", required=True,
        help="the handle that MCP/CLI/GUI will address the ship by")
    hull_register.add_argument(
        "--parent", default=None,
        help="register a packaged parent instead of a CSV: one of "
             "jbc_analytic, series60_digitised")
    hull_register.add_argument(
        "--label", default="",
        help="human-readable label (defaults to the handle)")
    hull_register.add_argument("--lpp", type=float, default=None,
                               help="moulded Lpp in m (CSV source)")
    hull_register.add_argument("--beam", type=float, default=None,
                               help="moulded B in m (CSV source)")
    hull_register.add_argument("--draft", type=float, default=None,
                               help="design/top draft in m (CSV source)")
    hull_register.add_argument(
        "--scattered", action="store_true",
        help="accept unordered/whitespace-or-CSV (x, y, z) station points "
             "and cluster/resample cleanly onto an OffsetsTable")
    hull_register.add_argument(
        "--workspace", default=".openhull_workspace.json",
        help="ledger file (default ./.openhull_workspace.json)")

    hull_subdiv = sub.add_parser(
        "hull-subdiv",
        help="DELFTship-style crease-weighted Catmull-Clark subdivision hull "
             "from a control cage or preset -> watertight mesh, lines PDF/DXF/DWG, "
             "CFD STL, and workspace ledger handle",
    )
    hull_subdiv.add_argument(
        "--preset", default=None,
        help="parametric control-cage preset (subdiv_chine | subdiv_bulbous | subdiv_barge)")
    hull_subdiv.add_argument(
        "--net", default=None, metavar="JSON_OR_YAML",
        help="path to an openhull-subdiv-v1 control net (vertices/faces/crease_edges)")
    hull_subdiv.add_argument("--lpp", type=float, default=48.0, help="preset Lpp, m")
    hull_subdiv.add_argument("--beam", type=float, default=9.0, help="preset beam, m")
    hull_subdiv.add_argument("--depth", type=float, default=4.5, help="preset depth, m")
    hull_subdiv.add_argument("--draft", type=float, default=None, help="design draft, m")
    hull_subdiv.add_argument("--levels", type=int, default=3, help="Catmull-Clark levels (0..5)")
    hull_subdiv.add_argument("--as-hull-id", default=None, help="register into workspace under this handle")
    hull_subdiv.add_argument("--label", default="", help="human-readable hull label")
    hull_subdiv.add_argument("--workspace", default=".openhull_workspace.json")
    hull_subdiv.add_argument("--net-out", default=None, metavar="JSON_PATH", help="save control cage JSON")
    hull_subdiv.add_argument("--pdf", default=None, metavar="PDF_PATH", help="export ISO A3/A2/A1 vector PDF")
    hull_subdiv.add_argument("--cad-dxf", default=None, metavar="DXF_PATH", help="export ISO A3/A2/A1 CAD DXF")
    hull_subdiv.add_argument("--svg", default=None, metavar="SVG_PATH", help="export ISO A3/A2/A1 SVG")
    hull_subdiv.add_argument("--dwg", default=None, metavar="DWG_PATH", help="export R2018 DWG (needs external converter)")
    hull_subdiv.add_argument("--stl", default=None, metavar="STL_PATH", help="export watertight CFD STL")
    hull_subdiv.add_argument("--ascii", action="store_true", help="ASCII STL for --stl")
    hull_subdiv.add_argument("--scale", type=float, default=1.0, help="scale factor for --stl")
    hull_subdiv.add_argument("--sheet", choices=("A3", "A2", "A1", "a3", "a2", "a1"), default="A2")
    hull_subdiv.add_argument("--scale-denom", type=int, default=None)
    hull_subdiv.add_argument("--title", default=None)

    hull_cage = sub.add_parser(
        "hull-cage",
        help="reconstruct an editable Catmull-Clark control cage from a "
             "registered hull's offsets table, so the hull can be dragged "
             "and refaired in the local GUI (design loop)",
    )
    hull_cage.add_argument("hull_id", help="handle from hull-register")
    hull_cage.add_argument(
        "--ctrl-u", type=int, default=13,
        help="station-direction control count (default 13; >= 4)")
    hull_cage.add_argument(
        "--ctrl-v", type=int, default=9,
        help="waterline-direction control count (default 9; >= 4)")
    hull_cage.add_argument(
        "--levels", type=int, default=3,
        help="Catmull-Clark levels stored in the cage (0..5)")
    hull_cage.add_argument(
        "--name", default=None, help="control-cage name")
    hull_cage.add_argument(
        "--draft", type=float, default=None,
        help="design draft stored in the cage / used by --report, m")
    hull_cage.add_argument(
        "--workspace", default=".openhull_workspace.json")
    hull_cage.add_argument(
        "--net-out", default=None, metavar="JSON_PATH",
        help="also write the control cage JSON")
    hull_cage.add_argument(
        "--no-register", action="store_true",
        help="write JSON only, do not register the cage in the workspace "
             "subdivision sidecar")
    hull_cage.add_argument(
        "--report", action="store_true",
        help="measure the cage-vs-offsets deviation and indicative "
             "hydrostatics at the design draft")
    hull_cage.add_argument(
        "--mode", choices=("engineering", "teaching"),
        default="engineering")

    fbm_probe = sub.add_parser(
        "fbm-probe",
        help="read a DELFTship .fbm project envelope: JPEG preview, "
             "decompressed stream and metadata (geometry block not decoded)",
    )
    fbm_probe.add_argument("file", help="path to a DELFTship .fbm file")
    fbm_probe.add_argument(
        "--preview", default=None, metavar="JPG_PATH",
        help="write the embedded JPEG preview")
    fbm_probe.add_argument(
        "--stream", default=None, metavar="BIN_PATH",
        help="write the decompressed TFreeFileBuffer stream")

    hull_curvature = sub.add_parser(
        "hull-curvature",
        help="curvature comb of one hull section (table or editable cage); "
             "export JSON and/or an SVG review sheet",
    )
    hull_curvature.add_argument("hull_id", help="handle from hull-register")
    hull_curvature.add_argument(
        "--station", type=float, required=True,
        help="station position from AP, m")
    hull_curvature.add_argument(
        "--workspace", default=".openhull_workspace.json")
    hull_curvature.add_argument(
        "--levels", type=int, default=3,
        help="Catmull-Clark levels when the hull has a control cage")
    hull_curvature.add_argument(
        "--scale-m", type=float, default=None,
        help="comb length per unit curvature, m^2 (default: auto)")
    hull_curvature.add_argument(
        "--max-comb", type=float, default=None, metavar="M",
        help="cap any single comb segment, m")
    hull_curvature.add_argument(
        "--no-smooth", action="store_true",
        help="do not box-smooth the finite-difference curvature")
    hull_curvature.add_argument(
        "--out", default=None, metavar="JSON_PATH",
        help="write the full comb points/normals/segments JSON")
    hull_curvature.add_argument(
        "--svg", default=None, metavar="SVG_PATH",
        help="write an SVG section + comb review sheet")

    tonnage_parser = sub.add_parser(
        "tonnage",
        help="ITC 1969 gross/net tonnage from declared volumes, or from a "
             "registered hull plus its tonnage deck",
    )
    tonnage_parser.add_argument(
        "--hull-id", default=None,
        help="registered hull whose body volume below the tonnage deck is "
             "used for V (otherwise pass --volume)")
    tonnage_parser.add_argument(
        "--workspace", default=".openhull_workspace.json")
    tonnage_parser.add_argument(
        "--volume", type=float, default=None, metavar="M3",
        help="total enclosed moulded volume V after the convention's "
             "exemptions, m3")
    tonnage_parser.add_argument(
        "--cargo-volume", type=float, default=None, metavar="M3",
        help="total cargo-space volume Vc, m3 (required for NT)")
    tonnage_parser.add_argument(
        "--draft", type=float, default=None, metavar="M",
        help="moulded draft T at the assigned load line, m "
             "(default: the registered hull's design draft)")
    tonnage_parser.add_argument(
        "--depth", type=float, default=None, metavar="M",
        help="moulded depth D to the tonnage deck, m")
    tonnage_parser.add_argument(
        "--above-deck", type=float, default=0.0, metavar="M3",
        help="declared enclosed volume above the tonnage deck, m3 "
             "(hull path only)")
    tonnage_parser.add_argument(
        "--n1", type=int, default=0,
        help="passengers in cabins with at most 8 berths (N1)")
    tonnage_parser.add_argument(
        "--n2", type=int, default=0, help="other passengers (N2)")
    tonnage_parser.add_argument(
        "--mode", choices=("engineering", "teaching"),
        default="engineering")

    inclining_parser = sub.add_parser(
        "inclining",
        help="reduce an inclining experiment to GM and zG: least squares "
             "on the weight-shift moments",
    )
    inclining_parser.add_argument(
        "--displacement", type=float, required=True, metavar="T",
        help="trial displacement at the observed waterline, t")
    inclining_parser.add_argument(
        "--km", type=float, default=None, metavar="M",
        help="KM at the trial waterline (or pass --zb and --bm)")
    inclining_parser.add_argument(
        "--zb", type=float, default=None, metavar="M",
        help="buoyancy-centre height zB at the trial waterline")
    inclining_parser.add_argument(
        "--bm", type=float, default=None, metavar="M",
        help="metacentric radius BM at the trial waterline")
    inclining_parser.add_argument(
        "--shift", action="append", default=[], metavar="P,L,HEEL",
        help="one shift: moved weight t, transverse distance m, observed "
             "heel deg; repeat for every shift")
    inclining_parser.add_argument(
        "--trim", type=float, default=None, metavar="DEG",
        help="observed trim angle, deg (for xG)")
    inclining_parser.add_argument(
        "--xb", type=float, default=None, metavar="M",
        help="buoyancy-centre x at the trial waterline (for xG)")
    inclining_parser.add_argument(
        "--mode", choices=("engineering", "teaching"),
        default="engineering")

    floodable_parser = sub.add_parser(
        "floodable-length",
        help="floodable length on the margin line (Ship Theory 6-4): "
             "tangent limit-damage waterlines, lost buoyancy, and the "
             "compartment holding it",
    )
    floodable_parser.add_argument("hull_id", help="handle from hull-register")
    floodable_parser.add_argument(
        "--draft", type=float, required=True, metavar="M",
        help="intact even-keel draft, m")
    floodable_parser.add_argument(
        "--depth", type=float, required=True, metavar="M",
        help="moulded deck-at-side height (the margin line is 76 mm below)")
    floodable_parser.add_argument(
        "--permeability", type=float, default=1.0, metavar="MU",
        help="volume permeability in (0, 1]; the gross compartment volume "
             "is v_i/mu (default 1.0, the book's curve)")
    floodable_parser.add_argument(
        "--subdivision-factor", type=float, default=None, metavar="F",
        help="statutory subdivision factor in (0, 1]; permissible length "
             "= l*F")
    floodable_parser.add_argument(
        "--workspace", default=".openhull_workspace.json")
    floodable_parser.add_argument(
        "--mode", choices=("engineering", "teaching"),
        default="engineering")

    hull_lines = sub.add_parser(
        "hull-lines",
        help="cut true plane-surface lines-plan curves for a registered "
             "hull (Stage 1)",
    )
    hull_lines.add_argument("hull_id", help="handle from hull-register")
    hull_lines.add_argument(
        "--planes", required=True,
        help="comma-separated kind@value tokens: station/waterline/"
             "buttock take one value, diagonal takes "
             "diagonal@height@angle_deg (e.g. 'waterline@8,station@140, "
             "diagonal@2@45')")
    hull_lines.add_argument(
        "--workspace", default=".openhull_workspace.json")
    hull_lines.add_argument(
        "--mirror", action="store_true",
        help="also cut the y->-y side and merge the halves")
    hull_lines.add_argument(
        "--out", default=None, metavar="JSON_PATH",
        help="write the full curve points to a JSON file (the stdout "
             "JSON stays compact - no vertex arrays)")
    hull_lines.add_argument(
        "--dxf", default=None, metavar="DXF_PATH",
        help="also export the layered lines-plan DXF carrying the curves")
    hull_lines.add_argument(
        "--cad-dxf", default=None, metavar="CAD_DXF_PATH",
        help="export unified-scale ISO A3/A2/A1 engineering DXF lines plan")
    hull_lines.add_argument(
        "--svg", default=None, metavar="SVG_PATH",
        help="export unified-scale ISO A3/A2/A1 vector SVG lines plan")
    hull_lines.add_argument(
        "--pdf", default=None, metavar="PDF_PATH",
        help="export unified-scale ISO A3/A2/A1 printable vector PDF lines plan")
    hull_lines.add_argument(
        "--dwg", default=None, metavar="DWG_PATH",
        help="export R2018 binary DWG (requires ODA File Converter or accoreconsole)")
    hull_lines.add_argument(
        "--sheet", choices=("A3", "A2", "A1", "a3", "a2", "a1"),
        default="A2",
        help="ISO sheet size for --cad-dxf / --svg / --pdf / --dwg (default A2)")
    hull_lines.add_argument(
        "--scale-denom", type=int, default=None, metavar="N",
        help="explicit drafting scale denominator 1:N for --cad-dxf/--svg "
             "(auto-selected from standard naval scales by default)")
    hull_lines.add_argument(
        "--title", default=None,
        help="drawing title for --cad-dxf / --svg title block")
    hull_lines.add_argument(
        "--mode", choices=("engineering", "teaching"),
        default="engineering",
        help="teaching attaches plain-language notes and sources to the "
             "JSON; engineering (default) keeps the compact contract")

    hull_attitude = sub.add_parser(
        "hull-attitude",
        help="trimmed-waterplane waterplane particulars and two-path "
             "buoyancy for a registered hull (Stage 1)",
    )
    hull_attitude.add_argument("hull_id", help="handle from hull-register")
    hull_attitude.add_argument(
        "--draft", type=float, required=True,
        help="midship draft T in m (within the tabulated span)")
    hull_attitude.add_argument(
        "--trim", type=float, default=0.0,
        help="trim in deg, >0 = bow down, |trim| <= 3 (default 0)")
    hull_attitude.add_argument(
        "--workspace", default=".openhull_workspace.json")
    hull_attitude.add_argument(
        "--mode", choices=("engineering", "teaching"),
        default="engineering",
        help="teaching attaches plain-language notes and sources")

    hull_iges = sub.add_parser(
        "hull-iges",
        help="export a registered hull's fitted skin as IGES entity 128 "
             "(Stage 1)",
    )
    hull_iges.add_argument("hull_id", help="handle from hull-register")
    hull_iges.add_argument("--out", required=True, metavar="IGES_PATH")
    hull_iges.add_argument(
        "--workspace", default=".openhull_workspace.json")

    hull_template = sub.add_parser(
        "hull-template",
        help="build a parametric template (registered parent -> "
             "mother-ship scale -> Lackenby) and register it "
             "(Stage 2.5)",
    )
    hull_template.add_argument(
        "--parent", required=True,
        help="registered template parent: series60 | jbc")
    hull_template.add_argument("--lpp", type=float, required=True,
                               help="moulded Lpp of the new ship, m")
    hull_template.add_argument("--beam", type=float, required=True,
                               help="moulded B of the new ship, m")
    hull_template.add_argument(
        "--draft", type=float, required=True,
        help="design (top) draft of the new ship, m")
    hull_template.add_argument(
        "--cb", type=float, default=None,
        help="target block coefficient (Lackenby transform)")
    hull_template.add_argument(
        "--lcb-pct", type=float, default=None,
        help="target LCB, %% Lpp, forward of midship positive")
    hull_template.add_argument(
        "--ship-type", default=None,
        help="registered ship type id for the ADVISORY statistical "
             "fit report (e.g. bulk_carrier_double_hull)")
    hull_template.add_argument(
        "--hull-id", required=True,
        help="the handle that MCP/CLI/GUI will address the ship by")
    hull_template.add_argument(
        "--label", default="",
        help="human-readable label (defaults to the handle)")
    hull_template.add_argument(
        "--workspace", default=".openhull_workspace.json")

    hull_model = sub.add_parser(
        "hull-model",
        help="inspect a multi-patch model file (IGES): patch count, "
             "as-modelled bounds, optional mesh export (Stage 2)",
    )
    hull_model.add_argument("file", help="IGES file with entity-128 "
                                         "B-spline surfaces")
    hull_model.add_argument(
        "--mesh", default=None, metavar="JSON_PATH",
        help="also export the assembled full-hull mesh as JSON")
    hull_model.add_argument(
        "--register", default=None, metavar="MODEL_ID",
        help="also register the model under this handle in the model "
             "registry beside the workspace ledger, so the local GUI "
             "can render it (A轮)")
    hull_model.add_argument(
        "--workspace", default=".openhull_workspace.json",
        help="ledger file the model registry sits beside (default "
             "./.openhull_workspace.json)")
    hull_model.add_argument(
        "--nu", type=int, default=24,
        help="mesh cells along each patch's first parameter (default 24)")
    hull_model.add_argument(
        "--nv", type=int, default=24,
        help="mesh cells along each patch's second parameter (default 24)")
    hull_model.add_argument(
        "--diagnose-seams", action="store_true",
        help="report open boundary edges, loops, and cross-seam gaps")
    hull_model.add_argument(
        "--stitch", action="store_true",
        help="stitch adjacent seams (weld -> T-junctions -> narrow gaps)")
    hull_model.add_argument(
        "--weld-tol", type=float, default=1e-5,
        help="spatial vertex-welding tolerance in model units (default 1e-5)")
    hull_model.add_argument(
        "--gap-tol", type=float, default=0.0,
        help="narrow slit gap-zipping tolerance in model units (default 0)")
    hull_model.add_argument(
        "--cap-planar", action="store_true",
        help="triangulate remaining flat closed boundary loops when stitching")
    hull_model.add_argument(
        "--stl", default=None, metavar="STL_PATH",
        help="export watertight CFD STL (refuses if open edges remain)")
    hull_model.add_argument(
        "--scale", type=float, default=1.0,
        help="uniform coordinate scale applied to --stl (default 1.0)")
    hull_model.add_argument(
        "--ascii", action="store_true",
        help="write ASCII STL instead of binary STL when --stl is passed")

    hull_stl = sub.add_parser(
        "hull-stl",
        help="export watertight CFD STL or parametric CFD variant batch "
             "(Stage 3 CFD bridge)",
    )
    hull_stl.add_argument("hull_id", help="handle from hull-register")
    hull_stl.add_argument(
        "--out", default=None, metavar="STL_PATH",
        help="output path for a single watertight STL")
    hull_stl.add_argument(
        "--ascii", action="store_true",
        help="write ASCII STL instead of binary STL")
    hull_stl.add_argument(
        "--scale", type=float, default=1.0,
        help="uniform coordinate scale factor (e.g. 0.025 for 1:40 model)")
    hull_stl.add_argument(
        "--nu", type=int, default=120,
        help="longitudinal skin resolution (default 120)")
    hull_stl.add_argument(
        "--nv", type=int, default=48,
        help="vertical skin resolution (default 48)")
    hull_stl.add_argument(
        "--solid-name", default=None,
        help="STL solid name (defaults to hull_id)")
    hull_stl.add_argument(
        "--batch-dir", default=None, metavar="DIR_PATH",
        help="write parametric variants + manifest into this directory")
    hull_stl.add_argument(
        "--batch-cb", default=None, metavar="CB1,CB2,...",
        help="comma-separated target Cb values for parametric batch")
    hull_stl.add_argument(
        "--batch-lcb", default=None, metavar="LCB1,LCB2,...",
        help="comma-separated target LCB (%%Lpp) values for parametric batch")
    hull_stl.add_argument(
        "--with-iges", action="store_true",
        help="also write an IGES-128 surface per batch variant")
    hull_stl.add_argument("--workspace", default=".openhull_workspace.json")

    ms_cmd = sub.add_parser(
        "mercier-savitsky",
        help="transition/pre-planing transom-stern craft resistance "
             "(Mercier-Savitsky 1973, Fr_nabla in [1, 2], M in [4, 9])",
    )
    ms_cmd.add_argument("--lpp", type=float, required=True, help="Lwl/Lpp, m")
    ms_cmd.add_argument("--beam", type=float, required=True, help="beam, m")
    ms_cmd.add_argument("--draft", type=float, required=True, help="draft, m")
    ms_cmd.add_argument(
        "--displacement-m3", type=float, required=True,
        help="moulded displacement volume, m^3")
    ms_cmd.add_argument("--speed", type=float, required=True, help="speed, m/s")
    ms_cmd.add_argument(
        "--half-entry", type=float, required=True,
        help="half angle of entrance i_E, deg")
    ms_cmd.add_argument(
        "--transom-area", type=float, required=True,
        help="immersed transom area AT, m^2")
    ms_cmd.add_argument(
        "--midship-area", type=float, required=True,
        help="maximum section area AX, m^2")
    ms_cmd.add_argument("--cb", type=float, default=None, help="optional Cb")
    ms_cmd.add_argument("--out", default=None, metavar="JSON_PATH")

    mn_cmd = sub.add_parser(
        "manoeuvring",
        help="Nomoto first-order K/T indices from trials or 10 derivatives "
             "(refuses predicting K/T from principal dimensions alone)",
    )
    mn_cmd.add_argument("--k", type=float, default=None, help="measured K, s^-1")
    mn_cmd.add_argument("--t", type=float, default=None, help="measured T, s")
    mn_cmd.add_argument("--lpp", type=float, required=True, help="Lpp, m")
    mn_cmd.add_argument("--speed", type=float, default=None, help="speed V0, m/s")
    mn_cmd.add_argument("--beam", type=float, default=None, help="optional beam, m")
    mn_cmd.add_argument("--draft", type=float, default=None, help="optional draft, m")
    mn_cmd.add_argument(
        "--derivatives", default=None, metavar="YAML_OR_JSON",
        help="file defining the ten linear hydrodynamic derivatives")
    mn_cmd.add_argument(
        "--ship-type", default=None,
        help="Table 2-2 band id (full_load_cargo | full_load_tanker | "
             "patrol_boat | whale_catcher)")
    mn_cmd.add_argument(
        "--rudder-deg", type=float, default=15.0,
        help="step rudder angle for steady turning diameter (default 15 deg)")
    mn_cmd.add_argument("--out", default=None, metavar="JSON_PATH")

    en_cmd = sub.add_parser(
        "energy-efficiency",
        help="IMO EEDI/EEXI attained vs required, and annual CII rating "
             "(MEPC.364(79)/350(78)/352-354(78)/338(76) + Reg 24/25/28)",
    )
    en_cmd.add_argument(
        "--ship-type", required=True,
        help="MARPOL Annex VI family or a task-book type mapping onto one")
    en_cmd.add_argument(
        "--capacity-dwt", type=float, required=True,
        help="Capacity = deadweight, t (GT-capacity types refused)")
    en_cmd.add_argument(
        "--v-ref-kn", type=float, required=True, help="reference speed, kn")
    en_cmd.add_argument(
        "--mcr-kw", type=float, required=True, help="main-engine MCR, kW")
    en_cmd.add_argument(
        "--sfc-g-per-kwh", type=float, required=True,
        help="certified main-engine SFC, g/kWh")
    en_cmd.add_argument(
        "--fuel", required=True,
        help="fuel key (hfo | lfo | mdo/mgo | diesel_gas_oil | lng | "
             "methanol | ethanol | lpg_propane | lpg_butane | ethane)")
    en_cmd.add_argument(
        "--auxiliary-kw", type=float, default=0.0,
        help="auxiliary-engine power P_AE, kW (default 0, declared)")
    en_cmd.add_argument(
        "--auxiliary-sfc-g-per-kwh", type=float, default=None,
        help="auxiliary SFC, g/kWh (default: the main-engine value)")
    en_cmd.add_argument(
        "--mcr-lim-kw", type=float, default=None,
        help="limited installed power MCR_lim, kW (EEXI with a power "
             "limitation; P_ME = min(83%% MCR_lim, 75%% MCR))")
    en_cmd.add_argument(
        "--phase", type=int, default=3, choices=[2, 3],
        help="EEDI phase for the required value (default 3)")
    en_cmd.add_argument(
        "--annual-fuel-t", type=float, default=None,
        help="annual fuel mass, t (CII; needs --annual-distance-nm too)")
    en_cmd.add_argument(
        "--annual-distance-nm", type=float, default=None,
        help="annual distance travelled, nm (CII; needs --annual-fuel-t)")
    en_cmd.add_argument(
        "--cii-year", type=int, default=2025,
        help="CII rating year 2023-2026 (default 2025)")
    en_cmd.add_argument("--out", default=None, metavar="JSON_PATH")

    hull_ffd = sub.add_parser(
        "hull-ffd",
        help="deform a registered hull with a real FFD breadth bulge "
             "and register the result under a NEW handle (A轮)",
    )
    hull_ffd.add_argument("hull_id", help="handle from hull-register")
    hull_ffd.add_argument(
        "--bulge", nargs=3, type=float, metavar=("X_FRAC", "AMP",
                                                 "LEN_FRAC"),
        required=True,
        help="window centre as a share of Lpp, bump size as a share of "
             "the widest half-breadth (negative = pinch), window length "
             "as a share of Lpp (e.g. --bulge 0.85 0.06 0.15)")
    hull_ffd.add_argument(
        "--as-hull-id", required=True,
        help="the NEW handle the deformed hull registers under "
             "(the source snapshot stays immutable)")
    hull_ffd.add_argument(
        "--label", default="",
        help="human-readable label (defaults to the handle)")
    hull_ffd.add_argument(
        "--workspace", default=".openhull_workspace.json")

    hull_kn = sub.add_parser(
        "hull-kn",
        help="KN cross-curve table for a registered hull "
             "(KG-independent shape ordinates, Stage 3.2)",
    )
    hull_kn.add_argument("hull_id", help="handle from hull-register")
    hull_kn.add_argument(
        "--displacements", required=True, metavar="T1,T2,...",
        help="comma-separated displacements in t (one KN row each)")
    hull_kn.add_argument(
        "--angles", default=None, metavar="A1,A2,...",
        help="comma-separated heel angles in deg (default 10,20,...,80)")
    hull_kn.add_argument(
        "--depth", type=float, required=True, metavar="MOULDED_DEPTH_M",
        help="moulded depth in m - the height the wall-sided rings "
             "close at (the drawing's 型深)")
    hull_kn.add_argument(
        "--volume-tol", type=float, default=1e-3,
        help="equal-volume bound per curve point (default 1e-3)")
    hull_kn.add_argument(
        "--csv", default=None, metavar="CSV_PATH",
        help="also write the KN table as a CSV (UTF-8-SIG)")
    hull_kn.add_argument(
        "--workspace", default=".openhull_workspace.json")

    hull_unfold = sub.add_parser(
        "hull-unfold",
        help="flatten one shell panel of a registered hull "
             "(developability-gated) and optionally write the 1:1 "
             "plate DXF (A轮)",
    )
    hull_unfold.add_argument("hull_id", help="handle from hull-register")
    hull_unfold.add_argument(
        "--x", required=True, metavar="LO:HI",
        help="longitudinal window in metres from AP (snapped to the "
             "tabulated stations inside)")
    hull_unfold.add_argument(
        "--z", required=True, metavar="LO:HI",
        help="vertical window in metres above keel (snapped to the "
             "tabulated waterlines inside)")
    hull_unfold.add_argument(
        "--ruling", choices=("u", "v"), default="u",
        help="axis the rulings run on: u = along the ship (default), "
             "v = girth direction")
    hull_unfold.add_argument(
        "--dxf", default=None, metavar="DXF_PATH",
        help="also write the 1:1 plate DXF (outline + ruling grid + "
             "area annotation)")
    hull_unfold.add_argument(
        "--workspace", default=".openhull_workspace.json")

    hull_compartments = sub.add_parser(
        "hull-compartments",
        help="net capacity (volume / centroid / sounding table) of "
             "declared compartments intersected with a registered hull "
             "(Stage 3.3)",
    )
    hull_compartments.add_argument("hull_id", help="handle from hull-register")
    hull_compartments.add_argument(
        "--compartments", default=None, metavar="YAML_PATH",
        help="light compartment file: {compartments: [{name, kind, "
             "x0_m, x1_m, [y0_m, y1_m], z0_m, z1_m}, ...]} - the same "
             "entry fields as the task book arrangement block; "
             "omitted -> the default bulk-carrier scheme")
    hull_compartments.add_argument(
        "--taskbook", default=None, metavar="YAML_PATH",
        help="full task book: its optional arrangement block declares "
             "the compartments instead")
    hull_compartments.add_argument(
        "--depth", type=float, default=None, metavar="MOULDED_DEPTH_M",
        help="wall-sided closure height in m (default: the deepest "
             "height any compartment reaches)")
    hull_compartments.add_argument(
        "--levels", type=int, default=11,
        help="sounding-table rows per compartment (default 11)")
    hull_compartments.add_argument(
        "--columns", type=int, default=24,
        help="cross-check ray columns per axis (default 24)")
    hull_compartments.add_argument(
        "--csv", default=None, metavar="CSV_PATH",
        help="also write the sounding tables as one long-format CSV "
             "(UTF-8-SIG)")
    hull_compartments.add_argument(
        "--workspace", default=".openhull_workspace.json")

    hull_loading = sub.add_parser(
        "hull-loading",
        help="assemble a standard loading condition (declared "
             "lightship + compartment fill items), balance it with "
             "the 3-DOF attitude chain and summarize the corrected "
             "initial stability (Stage 3.4)",
    )
    hull_loading.add_argument("hull_id", help="handle from hull-register")
    hull_loading.add_argument(
        "--condition", required=True, metavar="YAML_PATH",
        help="light condition file: {condition: {name, lightship: "
             "{weight_t, lcg_m, vcg_m, [tcg_m]}, items: "
             "[{compartment, fill_ratio, [density_t_m3]}]}}")
    hull_loading.add_argument(
        "--compartments", default=None, metavar="YAML_PATH",
        help="light compartment file declaring the compartments the "
             "items address (same fields as the task book arrangement "
             "block); omitted -> the default bulk-carrier scheme")
    hull_loading.add_argument(
        "--taskbook", default=None, metavar="YAML_PATH",
        help="full task book: its optional arrangement block declares "
             "the compartments instead")
    hull_loading.add_argument(
        "--depth", type=float, default=None, metavar="MOULDED_DEPTH_M",
        help="wall-sided closure height in m (default: the deepest "
             "height any compartment reaches)")
    hull_loading.add_argument(
        "--levels", type=int, default=21,
        help="capacity-grid rows per compartment for the fill -> "
             "level inversion (default 21)")
    hull_loading.add_argument(
        "--columns", type=int, default=24,
        help="cross-check ray columns per axis for the compartment "
             "audit riding along (default 24)")
    hull_loading.add_argument(
        "--workspace", default=".openhull_workspace.json")

    hull_damage = sub.add_parser(
        "hull-damage",
        help="deterministic damage stability (lost buoyancy) on a "
             "declared loading condition: damaged equilibrium, "
             "damage GZ curve and the criteria checks (Stage 3.5)",
    )
    hull_damage.add_argument("hull_id", help="handle from hull-register")
    hull_damage.add_argument(
        "--condition", required=True, metavar="YAML_PATH",
        help="light condition file (the loading the ship is in when "
             "she grounds; same form as hull-loading's)")
    hull_damage.add_argument(
        "--damage", required=True, metavar="NAME[=mu][@S],...",
        help="comma-separated damaged compartments: Name, Name=mu "
             "(Table 6-1 kind value by default), @S = the starboard "
             "slice alone (wing boxes y0>0 only; default @PS the "
             "mirrored pair)")
    hull_damage.add_argument(
        "--compartments", default=None, metavar="YAML_PATH",
        help="light compartment file declaring the compartments "
             "(same fields as the task book arrangement block); "
             "omitted -> the default bulk-carrier scheme")
    hull_damage.add_argument(
        "--taskbook", default=None, metavar="YAML_PATH",
        help="full task book: its optional arrangement block declares "
             "the compartments instead")
    hull_damage.add_argument(
        "--angles", default=None, metavar="A1,A2,...",
        help="damage GZ curve angles in deg, ABSOLUTE heel from "
             "upright (default 2,5,10,15,20,25,30,35,40,45 - the 45 "
             "deg wall-sided cap; the criteria windows are measured "
             "FROM the damaged equilibrium, so the grid must reach "
             "15 deg past it)")
    hull_damage.add_argument(
        "--depth", type=float, default=None, metavar="MOULDED_DEPTH_M",
        help="wall-sided closure height in m (default: the deepest "
             "height any compartment reaches)")
    hull_damage.add_argument(
        "--levels", type=int, default=21,
        help="capacity-grid rows for the intact condition's fill -> "
             "level inversion (default 21)")
    hull_damage.add_argument(
        "--columns", type=int, default=24,
        help="cross-check ray columns per axis (default 24)")
    hull_damage.add_argument(
        "--workspace", default=".openhull_workspace.json")

    hull_strength = sub.add_parser(
        "hull-strength",
        help="longitudinal strength: still-water girder + IACS/CCS "
             "rule wave bending vs the allowable hull-girder stress "
             "(Stage 3.6)",
    )
    hull_strength.add_argument(
        "hull_id", help="handle from hull-register")
    hull_strength.add_argument(
        "--weight", dest="weight_kn", required=True, type=float,
        metavar="W_KN",
        help="total weight to distribute along the girder, kN")
    hull_strength.add_argument(
        "--draft", type=float, default=None, metavar="T_M",
        help="even-keel draft in m (default: the ledger snapshot's "
             "design draft)")
    hull_strength.add_argument(
        "--cb", required=True, type=float, metavar="CB",
        help="block coefficient used by the rule formulas (floored "
             "at 0.60 per the rule)")
    hull_strength.add_argument(
        "--xg", type=float, default=0.0, metavar="XG_M",
        help="LCG offset from midship in m, POSITIVE toward the BOW "
             "(default 0 = even distribution)")
    hull_strength.add_argument(
        "--full-form", action="store_true",
        help="use the full-form trapezoid midbody b = 1.174 "
             "(default thin-form b = 1.195)")
    hull_strength.add_argument(
        "--modulus-deck", required=True, type=float,
        metavar="W_DECK_M3", help="deck section modulus, m^3")
    hull_strength.add_argument(
        "--modulus-keel", required=True, type=float,
        metavar="W_KEEL_M3", help="keel section modulus, m^3")
    hull_strength.add_argument(
        "--material-k", type=float, default=1.0, metavar="K",
        help="material conversion factor (1.0 mild steel, 0.78 at "
             "315 N/mm2, 0.72 at 355, 0.68 at 390; default 1.0)")
    hull_strength.add_argument(
        "--density", type=float, default=1.025,
        help="water density, t/m^3 (default 1.025)")
    hull_strength.add_argument(
        "--workspace", default=".openhull_workspace.json")

    gui = sub.add_parser(
        "gui",
        help="launch the local offline 3D workbench (Stage 1; "
             "loopback only, no external requests)")
    gui.add_argument(
        "--workspace", default=".openhull_workspace.json",
        help="ledger file to watch and serve (same file the MCP/CLI "
             "tools write - changes refresh the view live)")
    gui.add_argument(
        "--port", type=int, default=8760,
        help="loopback port (default 8760)")
    gui.add_argument(
        "--no-browser", action="store_true",
        help="do not auto-open the browser")

    calcbook = sub.add_parser(
        "calcbook",
        help="generate a textbook-traceable calculation book with "
             "AuditTrace (Markdown / offline HTML / LaTeX / JSON, Stage 4)",
    )
    calcbook.add_argument("taskbook", help="path to the task book YAML")
    calcbook.add_argument(
        "--format", choices=("md", "html", "tex"), default="md",
        help="calculation book format: md (default), html (offline), tex",
    )
    calcbook.add_argument(
        "--out", default=None, metavar="PATH",
        help="write calculation book file to PATH (prints to stdout if omitted)",
    )
    calcbook.add_argument(
        "--json", action="store_true",
        help="print the structured openhull-calcbook-v1 AuditTrace JSON",
    )
    calcbook.add_argument(
        "--mode", choices=("teaching", "engineering"), default="teaching",
        help="teaching (with physical intuition notes, default) or engineering",
    )
    calcbook.add_argument(
        "--csv-step", type=float, default=0.1, metavar="FRACTION",
        help="hydrostatics draft step fraction (default 0.1)",
    )

    args = parser.parse_args(argv)

    try:
        handler = _COMMAND_HANDLERS[args.command]
        rc = handler(args)
        return 0 if rc is None else int(rc)
    except SpecValidationError as error:
        _perr(f"error: {error}")
        return 2
    except RuntimeError as error:
        _perr(f"error: {error}")
        return 3
    except Exception as error:
        # round-7 OH-02 last resort: nothing user-facing may surface as
        # a bare traceback (and exit 1 stays exclusive to `check`'s
        # predicted-refusal verdict).  Set OPENHULL_DEBUG=1 to re-raise.
        import os
        if os.environ.get("OPENHULL_DEBUG"):
            raise
        _perr(f"error: unexpected {type(error).__name__}: {error}")
        _perr("hint: this should not happen - please file an issue "
              "(https://github.com/5777-wq/OpenHull/issues) with the "
              "task book and this message.")
        return 2


def _run_run(args) -> int:
    summary = run_taskbook(
        args.taskbook,
        hydro_curve_chart=args.hydro_curve_chart,
        report_path=args.report,
        arrangement_dxf_path=args.arrangement_dxf,
        arrangement_chart_path=args.arrangement_chart,
        lines_pdf_path=args.lines_pdf,
        lines_dxf_path=args.lines_dxf,
        hydro_step=args.csv_step,
    )
    # P2-1: the file forms combine freely; stdout can serve
    # only one stream, so two bare flags are an argument error
    if args.json is True and args.csv is True:
        raise RuntimeError(
            "--json and --csv cannot both stream to stdout; "
            "give at least one of them a PATH")
    if args.csv and args.csv is not True:
        _write_csv(summary, args.csv)
    elif args.csv:
        _print_csv(summary)
    if args.json and args.json is not True:
        _write_json(summary, args.json)
    elif args.json:
        _print_json(summary)
    if not args.json and not args.csv:
        _print_summary(summary)
    # artefact confirmations go to stderr: stdout must stay a
    # pure JSON document (--json) or a pure CSV stream (--csv)
    # so both remain pipeable (review 2026-09-24, N4)
    for note in summary.get("chart_notes") or ():
        _perr(f"note: {note}")
    for label, key in (
            ("hydrostatic curves chart", "hydrostatic_curve_chart"),
            ("design report", "report_path"),
            ("arrangement DXF", "arrangement_dxf"),
            ("arrangement chart", "arrangement_chart"),
            ("engineering lines PDF", "lines_plan_pdf"),
            ("engineering lines DXF", "lines_plan_dxf")):
        if summary.get(key):
            _perr(f"{label} -> {summary[key]}")
    return 0


def _run_rao(args) -> None:
    """Zero-speed rigid-body RAOs on the transformed real hull (3.8-2)."""
    from .hydrostatics import hydrostatic_draft_rows, hydrostatics_table
    from .linesplan import parent_to_taskbook
    from .seakeeping_bem import CapytaineUnavailable, compute_rigid_rao

    data = _load_taskbook(args.taskbook)
    spec, declared = _ship_spec_from_taskbook(data)
    parent_algorithm, parent_kwargs, _pmeta, _pdef = _parent_hull_selection(
        data)
    kg_value = (data.get("requirements") or {}).get("kg_m")
    if kg_value is None:
        raise SpecValidationError(
            "requirements.kg_m", None, "the RAO sweep needs the loading KG",
            "the roll/pitch stiffness needs the loading KG in the "
            "task book.")
    balance, _hard_used = _resolve_balance(data, spec, declared)
    hull, _transform = parent_to_taskbook(
        lpp=balance.lpp,
        beam=balance.beam,
        draft=balance.draft,
        target_cb=spec.cb,
        parent_hull=parent_algorithm,
        **parent_kwargs,
    )
    design_draft = balance.draft
    rao_drafts = hydrostatic_draft_rows(hull, design_draft, (0.9, 1.0))
    hydro = hydrostatics_table(hull, rao_drafts).at(rao_drafts[-1])
    periods = [float(p.strip()) for p in str(args.periods).split(",")
               if p.strip()]
    try:
        result = compute_rigid_rao(
            hull, float(design_draft),
            displacement_t=balance.displacement_t,
            kg_m=float(kg_value),
            km_m=hydro.km,
            bml_m=hydro.bml,
            waterplane_area_m2=hydro.aw,
            periods_s=periods,
        )
    except CapytaineUnavailable as error:
        _perr(f"error: {error}")
        raise SystemExit(2) from error
    if args.json:
        _emit_json(result.to_dict())
        return
    info = result.mesh_info
    _pout("=" * 64)
    _pout(f"zero-speed RAOs - {data.get('taskbook_id') or '(task book)'} "
          f"({info['n_faces']} panels, deck at {info['deck_z_m']:.2f} m)")
    _pout("=" * 64)
    _pout(f"{'T (s)':>7} | {'heave m/m':>22} | "
          f"{'roll deg/m':>22} | {'pitch deg/m':>22}")
    for seas in ("head", "beam"):
        for period in result.periods_s:
            row = {p.motion: p for p in result.points
                   if p.seas == seas and p.period_s == period}
            _pout(f"{period:>7.1f} | "
                  f"{row['heave'].rao_abs:>22.3f} | "
                  f"{row['roll'].rao_abs:>22.3f} | "
                  f"{row['pitch'].rao_abs:>22.3f}   ({seas})")


def _parse_axis(spec: str) -> tuple[float, float, int]:
    parts = str(spec).split(":")
    if len(parts) != 3:
        raise SpecValidationError(
            "grid axis", spec, "lo:hi:steps  (e.g. 5.5:8.0:6)",
            "the axis is three colon-separated numbers: low, high, "
            "number of steps.")
    try:
        lo, hi, steps = float(parts[0]), float(parts[1]), int(parts[2])
    except ValueError as error:
        raise SpecValidationError(
            "grid axis", spec, "lo:hi:steps  (e.g. 5.5:8.0:6)",
            "all three parts must be numbers.") from error
    if lo > hi or steps < 1:
        raise SpecValidationError(
            "grid axis", spec, "lo <= hi and steps >= 1",
            f"got lo {lo} / hi {hi} / steps {steps}.")
    if lo == hi and steps != 1:
        raise SpecValidationError(
            "grid axis", spec, "a pinned single value uses steps = 1",
            f"lo == hi ({lo}) pins the axis to one point: give steps 1 "
            "(e.g. 2.7:2.7:1).")
    return lo, hi, steps


def _run_check(args) -> int:
    """P1-3 (review 2026-09-25): seconds-level preflight.

    Runs ONLY the cheap part of the chain - the weight balance and the
    dimension-ratio algebra - and predicts which guard bands the full
    `run` would trip, with the numbers.  The expensive stages (hull
    transform, IS Code criteria, cavitation, seakeeping) are listed as
    full-chain-only instead of being guessed at.
    """
    from .main_dimensions import (
        B_OVER_T_BAND,
        FN_BAND,
        GRAVITY,
        L_OVER_B_BAND,
        L_OVER_DEPTH_BAND,
    )
    from .resistance import AYRE_V_SQRT_L_MAX, AYRE_V_SQRT_L_MIN, C0_FAMILY_BAND
    from .weight_balance import (
        solve_weight_balance,
        solve_weight_balance_for_draft,
    )

    data = _load_taskbook(args.taskbook)
    spec, declared_draft = _ship_spec_from_taskbook(data)
    hard = _draft_is_hard(data)
    gates: list[dict] = []

    def gate(name, value, band, unit="", by_construction=False):
        ok = within_band(value, *band)
        entry = {"gate": name, "value": round(value, 4),
                 "band": list(band), "pass": ok, "unit": unit}
        if by_construction:
            entry["by_construction"] = True
        gates.append(entry)
        return ok

    if hard:
        balance = solve_weight_balance_for_draft(spec, declared_draft)
        hard_note = (f"hard draft {declared_draft:.3f} m -> B/T solved "
                     f"{balance.solved_b_over_t:.4f} in "
                     f"{balance.hard_draft_iterations} probes")
    else:
        balance = solve_weight_balance(spec)
        hard_note = None
    mismatch = abs(declared_draft - balance.draft)

    balance_gate = {"gate": "weight balance",
                    "value": round(balance.imbalance_ratio * 100, 4),
                    "band": ["<= 0.1 %", "converged"], "pass": True,
                    "unit": "% |W-B|/W"}
    gates.insert(0, balance_gate)

    lpp, disp = balance.lpp, balance.displacement_t
    gate("Froude number",
         spec.service_speed / math.sqrt(GRAVITY * lpp), FN_BAND)
    # round-7 OH-09: L/B and L/D are CONSTANTS of the statistical
    # algebra (and B/T is too in soft mode) - labelling them keeps the
    # "8/8 PASS" from reading as more assurance than it carries
    gate("L/B", lpp / balance.beam, L_OVER_B_BAND, by_construction=True)
    gate("B/T", balance.beam / balance.draft, B_OVER_T_BAND,
         by_construction=not hard)
    gate("L/D", lpp / balance.depth, L_OVER_DEPTH_BAND,
         by_construction=True)
    v_sqrt_l = _service_kn(spec) / math.sqrt(lpp / 0.3048)
    gate("Ayre speed band V/sqrt(L)", v_sqrt_l,
         (AYRE_V_SQRT_L_MIN, AYRE_V_SQRT_L_MAX), "kn/sqrt-ft")
    length_ratio = lpp / disp ** (1.0 / 3.0)
    gate("Ayre C0 family band L/Delta^(1/3)", length_ratio,
         C0_FAMILY_BAND, "(Delta in tonnes)")
    if hard:
        # the hard solve either converged above or raised: no draft gate
        gates.append({"gate": "declared draft (hard)",
                      "value": round(mismatch, 3),
                      "band": ["converged to ±0.01 m"], "pass": True,
                      "unit": "m"})
    else:
        # soft mode: a mismatch beyond 5 cm is REPORTED, never fatal
        gates.append({"gate": "declared draft vs balance",
                      "value": round(mismatch, 3),
                      "band": ["<= 0.05 m, else reported"],
                      "pass": True, "fatal": False, "unit": "m",
                      "warn": mismatch > 0.05})

    refused = [g for g in gates if not g["pass"]]
    payload = {
        "taskbook_id": data.get("taskbook_id", ""),
        "hard_draft": hard,
        "hard_draft_note": hard_note,
        "lpp_m": round(lpp, 3), "beam_m": round(balance.beam, 3),
        "depth_m": round(balance.depth, 3),
        "draft_m": round(balance.draft, 3),
        "declared_draft_m": round(declared_draft, 3),
        "displacement_t": round(disp, 3),
        "gates": gates,
        "predicted_refusals": len(refused),
    }
    if getattr(args, "json", None):
        if args.json is not True:
            _write_json(payload, args.json)
        else:
            _emit_json(payload)
        return 1 if refused else 0

    _pout("=" * 64)
    _pout(f"OpenHull check - {payload['taskbook_id'] or '(task book)'} "
          f"(preflight: main dimensions + guard bands)")
    _pout("=" * 64)
    _pout(f"Lpp / B / D / T     : {lpp:.2f} / {balance.beam:.2f} / "
          f"{balance.depth:.2f} / {balance.draft:.3f} m"
          f"   ({hard_note or 'soft draft mode'})")
    for g in gates:
        band = g["band"]
        band_txt = (f"[{band[0]}, {band[1]}]"
                    if not isinstance(band[0], str) else str(band))
        if not g["pass"]:
            state = "REFUSED (predicted)"
        elif g.get("warn"):
            state = "WARN (reported in run, not fatal)"
        elif g.get("by_construction"):
            state = "PASS (statistical constant)"
        else:
            state = "PASS"
        _pout(f"{g['gate']:<24s}: {g['value']:>10.4f} {band_txt:<24s} "
              f"{state}")
    missing_deps = _missing_chart_deps()
    if missing_deps:
        _pout(f"note: plotting deps missing ({', '.join(missing_deps)}) "
              f"-> charts will degrade to declared notes; data products "
              f"unaffected (exit code unchanged)")
    if refused:
        _pout("-" * 64)
        _pout(f"verdict             : {len(refused)}/{len(gates)} gates "
              f"predict a refusal - adjust the task book above before "
              f"running; `openhull optimize` can sweep the feasible "
              f"region")
        return 1
    _pout("-" * 64)
    _pout("verdict             : all gates predicted PASS -> run the "
          "full chain")
    _pout("full-chain only     : IS Code 2.2/2.3 criteria, cavitation "
          "check, seakeeping, propeller stage")
    return 0


def _service_kn(spec) -> float:
    return spec.service_speed * 3600.0 / 1852.0


def _run_optimize(args) -> None:
    from .optimize import (
        ScanConfig,
        SweepGrid,
        design_space_scan,
        pareto_front,
    )
    from .weight_balance import (
        solve_weight_balance,
        solve_weight_balance_for_draft,
    )

    data = _load_taskbook(args.taskbook)
    spec, declared_draft = _ship_spec_from_taskbook(data)
    parent_algorithm, parent_kwargs, parent_meta, _pdef = (
        _parent_hull_selection(data))
    resistance_method, _rinfo = _resistance_selection(data)
    if resistance_method != "ayre":
        # the scan's per-candidate balance, band guards and reference
        # classification are Ayre-specific (v1.9.0): refuse rather than
        # run a different method than the one the task book declares
        raise SpecValidationError(
            "performance.resistance_method", resistance_method,
            "ayre (the scan)",
            "the design-space scan balances every candidate against "
            "the Ayre band and digitised C0 family; holtrop_mennen is "
            "selectable in the single-point run only.  The scan "
            "refuses rather than silently run a different method "
            "than declared.")
    hard_mode = _draft_is_hard(data)
    bt_axis = _parse_axis(args.grid_bt)
    if hard_mode and bt_axis[0] != bt_axis[1]:
        # round-8 backlog: the hard-draft scan mode.  B/T is SOLVED per
        # candidate to honour the declared draft, so it is not scanned -
        # the scan sweeps L/B x Cb and reports the solved B/T
        raise SpecValidationError(
            "requirements.drafts.draft_is_hard + --grid-bt",
            args.grid_bt, "a single-value B/T axis (lo:lo:1)",
            "in hard-draft mode B/T is solved per candidate to honour "
            "the declared draft - it is not scanned. Give one B/T "
            "value (e.g. --grid-bt 2.7:2.7:1); the scan sweeps L/B x "
            "Cb and reports the solved B/T for every candidate.")
    requirements = data.get("requirements") or {}
    stability = (data.get("constraints") or {}).get("stability") or {}
    weather_block = stability.get("weather_criterion") or {}
    if isinstance(weather_block, str) and weather_block.strip() == "default":
        # P1-5: resolve the assumed default against the task book's OWN
        # ship (the hard balance when draft_is_hard - the freeboard of
        # the ship that will actually be delivered), then the declared
        # scan limitation applies to those numbers unchanged across
        # candidates
        base_balance = (solve_weight_balance_for_draft(spec, declared_draft)
                        if hard_mode else solve_weight_balance(spec))
        freeboard = base_balance.depth - base_balance.draft
        weather_block = {
            "windage_area_m2": base_balance.lpp * freeboard,
            "windage_lever_z_m": base_balance.depth / 2.0,
            "bilge_keel_area_m2": 0.0,
            "length_waterline_m": 1.025 * base_balance.lpp,
        }
    kg_m = requirements.get("kg_m")
    if kg_m is None:
        raise SpecValidationError(
            "requirements.kg_m", None,
            "the stability part of the scan needs the loading KG",
            "the scan evaluates the IS Code criteria per candidate, "
            "which requires the loading KG in the task book.")
    flooding = stability.get("flooding_angle_deg")
    grid = SweepGrid(
        l_over_b=_parse_axis(args.grid_lob),
        b_over_t=bt_axis,
        cb=_parse_axis(args.grid_cb),
    )
    # round-9: the scan parsed the propeller block with raw int()/float()
    # and `or default` — a bad value surfaced as an "unexpected
    # ValueError" and a declared 0 silently took the default (the OH-04
    # pattern).  Same contract as the run path: _number everywhere, an
    # integral blade count, explicit None handling for the defaults.
    propeller_block = data.get("propeller") or {}
    blades_raw = _number("propeller.blades_z",
                         propeller_block.get("blades_z", 5),
                         "propeller.blades_z")
    if blades_raw != int(blades_raw):
        raise SpecValidationError(
            "propeller.blades_z", blades_raw, "an integer 2-7",
            "the blade count is an integer; a fractional blade is not "
            "a physical propeller.")
    rpm_raw = propeller_block.get("rpm")
    shaft_raw = propeller_block.get("shaft_immersion_m")
    propeller_rpm = (127.0 if rpm_raw is None else _number(
        "propeller.rpm", rpm_raw, "propeller.rpm"))
    if propeller_rpm <= 0:
        raise SpecValidationError(
            "propeller.rpm", propeller_rpm, "> 0",
            "a propeller that does not turn produces no thrust; rpm 0 "
            "used to be silently replaced by the 127 default on the "
            "scan path (the OH-04 falsy-0 pattern) - refusing instead.")
    config = ScanConfig(
        kg_m=_number("requirements.kg_m", kg_m, "requirements.kg_m"),
        hard_draft_m=declared_draft if hard_mode else None,
        flooding_angle_deg=None if flooding is None else _number(
            "constraints.stability.flooding_angle_deg", flooding,
            "constraints.stability.flooding_angle_deg"),
        windage_area_m2=weather_block.get("windage_area_m2"),
        windage_lever_z_m=weather_block.get("windage_lever_z_m"),
        bilge_keel_area_m2=float(
            weather_block.get("bilge_keel_area_m2") or 0.0),
        length_waterline_m=weather_block.get("length_waterline_m"),
        shaft_immersion_m=None if shaft_raw is None else _number(
            "propeller.shaft_immersion_m", shaft_raw,
            "propeller.shaft_immersion_m"),
        propeller_blades=int(blades_raw),
        propeller_aear=_number(
            "propeller.expanded_area_ratio",
            propeller_block.get("expanded_area_ratio", 0.50),
            "propeller.expanded_area_ratio"),
        propeller_rpm=propeller_rpm,
        relative_rotative_eff=_efficiency(
            propeller_block, "relative_rotative_eff"),
    )

    def progress(done: int, total: int, label: str) -> None:
        # one line per candidate keeps redirected logs readable
        _pout("[%d/%d] %s" % (done + 1, total, label), flush=True)

    result = design_space_scan(
        spec, kg_m=float(kg_m), grid=grid, config=config,
        parent_hull=parent_algorithm, parent_form=parent_kwargs,
        progress=None if args.json else progress)
    _pout()
    out_dir = _path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = out_dir / "feasible_designs.csv"
    rows = result.to_dicts()
    # the feasible CSV is ALWAYS written (header only when empty): a
    # missing file would misreport what the run produced
    keys = list(rows[0].keys()) if rows else [
        "l_over_b", "b_over_t", "cb", "lpp_m", "beam_m", "draft_m",
        "depth_m", "displacement_t", "gm_m", "gz_max_m"]
    with csv_path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=keys)
        writer.writeheader()
        writer.writerows(rows)
    # full rejected-point export: the scan's zero-extrapolation promise
    # only reaches the user if the refusals themselves are in the file
    rejected_path = out_dir / "rejected_points.csv"
    with rejected_path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(
            fh, fieldnames=["l_over_b", "b_over_t", "cb", "stage",
                            "reason"])
        writer.writeheader()
        for r in result.rejected:
            writer.writerow({
                "l_over_b": r.l_over_b, "b_over_t": r.b_over_t,
                "cb": r.cb, "stage": r.stage,
                "reason": " ".join(str(r.reason).split())[:200]})
    chart_path = out_dir / "tradeoff_speed_displacement_gm.png"
    chart_fn = sys.modules[__name__].write_tradeoff_chart
    chart_written, chart_note = _write_optional_chart(
        lambda: chart_fn(result, chart_path),
        chart_path, "scan chart")
    front = [c.to_dict() for c in pareto_front(result.feasible)]
    # the stage-only histogram hides WHY points were refused: 192
    # refusals can be "3 systematic gaps + 1 physical conclusion".
    # Export a second breakdown by violating field (parsed from the
    # refusal text) so agents do not report data gaps as design
    # verdicts (review 2026-09-24, section 3)
    import re as _re
    from collections import Counter as _Counter

    def _violating_field(reason) -> str:
        match = _re.search(r"Invalid value for '([^']+)'", str(reason))
        return match.group(1) if match else "other"

    refusal_fields = dict(sorted(_Counter(
        f"{r.stage}.{_violating_field(r.reason)}"
        for r in result.rejected).items()))
    # the attainable-speed axis is the reference power; a feasible
    # design whose hull already absorbs more than that at the Ayre band
    # floor cannot be placed on it and is refused (not extrapolated).
    # Count them, so the sparse axis is declared rather than discovered
    # (review 2026-09-24, §3 lesson: composition must be visible)
    off_axis = sum(1 for c in result.feasible
                   if c.speed_at_reference_power_kn is None)
    off_causes = result.off_axis_causes()
    summary = {
        "taskbook_id": data.get("taskbook_id", ""),
        "grid": {"l_over_b": args.grid_lob, "b_over_t": args.grid_bt,
                 "cb": args.grid_cb},
        "hull_source": (
            f"{parent_meta.algorithm} ({parent_meta.kind}) + Lackenby: "
            f"{parent_meta.citation}"),
        "scan_mode": ("hard draft - B/T solved per candidate to the "
                      "declared %.3f m" % declared_draft
                      if hard_mode else
                      "soft - B/T scanned, declared-draft mismatch "
                      "reported in run"),
        "feasible": len(result.feasible),
        "rejected": len(result.rejected),
        "rejection_histogram": result.rejection_histogram(),
        "refusal_fields": refusal_fields,
        "reference_power_kw": result.reference_power_kw,
        "off_reference_axis": off_axis,
        "off_reference_causes": off_causes,
        "pareto_count": len(front),
        "outputs": {"csv": str(csv_path), "rejected_csv":
                    str(rejected_path),
                    **({"chart": chart_written} if chart_written else {}),
                    **({"chart_note": chart_note} if chart_note else {})},
        "designs": rows,
        "rejected_points": [
            {"l_over_b": r.l_over_b, "b_over_t": r.b_over_t, "cb": r.cb,
             "stage": r.stage,
             "reason": " ".join(str(r.reason).split())[:200]}
            for r in result.rejected],
        "pareto": front,
    }
    json_path = out_dir / "scan_summary.json"
    json_path.write_text(json.dumps(summary, indent=1), encoding="utf-8")
    if args.json:
        _pout(json.dumps(summary, indent=1))
        return
    _pout("=" * 64)
    _pout(f"OpenHull optimize - {summary['taskbook_id'] or '(task book)'}")
    _pout("=" * 64)
    _pout(f"candidates         : {len(result.feasible) + len(result.rejected)}"
          f"  (feasible {len(result.feasible)}, refused "
          f"{len(result.rejected)})")
    _pout(f"refusal histogram  : {result.rejection_histogram()}")
    if refusal_fields:
        _pout(f"refusal by field   : {refusal_fields}")
    if result.reference_power_kw is None:
        _pout("reference power    : unavailable (no feasible design)")
    else:
        _pout(f"reference power    : "
              f"{result.reference_power_kw:,.1f} kW delivered")
    _pout(f"pareto front       : {len(front)} designs")
    if result.reference_power_kw is not None:
        # per-candidate causes, counted: the population is not
        # single-cause (review 2026-09-24, §3)
        _pout(f"off reference axis : {off_axis:>4d} of "
              f"{len(result.feasible)} feasible designs "
              f"(excluded from the Pareto test, not extrapolated)")
        if off_causes:
            _pout(f"  why off-axis     : {off_causes}")
    _pout(f"outputs            : {csv_path}")
    _pout(f"                     {rejected_path}")
    if chart_written:
        _pout(f"                     {chart_written}")
    else:
        _pout(f"  note: {chart_note}")
    _pout(f"                     {json_path}")


def _run_calcbook(args) -> int:
    """calcbook: generate a textbook-traceable AuditTrace calculation book."""
    from .calcbook import (
        build_calcbook,
        render_calcbook_html,
        render_calcbook_latex,
        render_calcbook_markdown,
        write_calcbook,
    )

    book = build_calcbook(
        str(_path(args.taskbook)),
        mode=args.mode,
        hydro_step=args.csv_step,
    )
    written: str | None = None
    if args.out:
        written = str(write_calcbook(book, _path(args.out), fmt=args.format))
        _perr(f"calcbook -> {written}")
    if args.json:
        payload = book.to_dict()
        if written:
            payload["output_file"] = written
        _emit_json(payload)
    elif not written:
        renderers = {
            "md": render_calcbook_markdown,
            "html": render_calcbook_html,
            "tex": render_calcbook_latex,
        }
        _pout(renderers[args.format](book), end="")
    return 0


    return 0


def _run_hull_stl(args) -> int:
    """hull-stl: export single watertight CFD STL or parametric variant batch."""
    from .cfd_export import export_cfd_batch, export_hull_stl

    _ws, _snap, table = _hull_ctx(args)
    if args.batch_dir:
        cbs = (
            _float_list(args.batch_cb, "--batch-cb")
            if args.batch_cb else [None]
        )
        lcbs = (
            _float_list(args.batch_lcb, "--batch-lcb")
            if args.batch_lcb else [None]
        )
        variants = []
        for cb_v in cbs:
            for lcb_v in lcbs:
                tag_parts = []
                if cb_v is not None:
                    tag_parts.append(f"cb{cb_v:.4f}")
                if lcb_v is not None:
                    tag_parts.append(f"lcb{lcb_v:.2f}")
                variants.append({
                    "tag": "_".join(tag_parts) or "baseline",
                    "cb": cb_v,
                    "lcb_pct": lcb_v,
                })
        manifest = export_cfd_batch(
            table,
            _path(args.batch_dir),
            variants=variants,
            scale_factor=args.scale,
            nu=args.nu,
            nv=args.nv,
            binary=not args.ascii,
            with_iges=args.with_iges,
            base_name=args.solid_name or args.hull_id,
        )
        doc = {"ok": True, "hull_id": args.hull_id, **manifest}
        _emit_json(doc)
        _perr(f"CFD batch manifest -> {manifest['manifest_path']}")
        return 0

    if not args.out:
        raise SpecValidationError(
            "--out", None, "an .stl path (or --batch-dir for batch mode)",
            "specify --out FILE.stl or --batch-dir DIR.",
        )
    rep = export_hull_stl(
        table,
        _path(args.out),
        binary=not args.ascii,
        solid_name=args.solid_name or args.hull_id,
        scale_factor=args.scale,
        nu=args.nu,
        nv=args.nv,
    )
    doc = {"ok": True, "hull_id": args.hull_id, "stl": rep.to_dict()}
    _emit_json(doc)
    _perr(f"watertight STL -> {rep.path}")
    return 0


def _run_mercier_savitsky(args) -> int:
    """mercier-savitsky: transition-craft resistance regression."""
    from .mercier_savitsky import mercier_savitsky_resistance

    res = mercier_savitsky_resistance(
        lpp_m=args.lpp,
        beam_m=args.beam,
        draft_m=args.draft,
        displacement_m3=args.displacement_m3,
        speed_ms=args.speed,
        half_entry_angle_deg=args.half_entry,
        transom_area_m2=args.transom_area,
        midship_section_area_m2=args.midship_area,
        cb=args.cb,
    )
    doc = {"ok": True, **res.to_dict()}
    if args.out:
        target = _path(args.out)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
        doc["output_file"] = str(target)
    _emit_json(doc)
    return 0


def _run_manoeuvring(args) -> int:
    """manoeuvring: Nomoto K/T indices (refuses bare L/B/T calls cleanly)."""
    import math as _math
    from .manoeuvring import (
        ManoeuvringDerivatives,
        kt_from_dimensions,
        kt_from_measured,
        kt_plausibility,
        rg_from_derivatives,
        turning_diameter_m,
    )

    if args.derivatives:
        raw = _load_yaml_mapping(
            _path(args.derivatives),
            "derivatives file",
            missing_why="specify the path to an existing YAML/JSON derivatives file.",
            mapping_why="the derivatives file must decode to a top-level YAML/JSON mapping.",
        )
        deriv = ManoeuvringDerivatives(**raw)
        res = rg_from_derivatives(deriv)
    elif args.k is not None and args.t is not None:
        if args.speed is None:
            raise SpecValidationError(
                "--speed", None, "finite ship speed V0 > 0 in m/s",
                "non-dimensional K'/T' and turning diameter require ship speed V0.",
            )
        res = kt_from_measured(
            k_per_s_per_rad=args.k,
            t_s=args.t,
            lpp_m=args.lpp,
            v0_ms=args.speed,
        )
    else:
        kt_from_dimensions(lpp_m=args.lpp, beam_m=args.beam, draft_m=args.draft)
        return 2  # unreachable: kt_from_dimensions always raises §6 refusal

    raw_doc = {
        k: (None if isinstance(v, float) and not _math.isfinite(v) else v)
        for k, v in res.to_dict().items()
    }
    doc: dict = {"ok": True, **raw_doc}
    if args.rudder_deg:
        doc["turning_diameter_m"] = float(
            turning_diameter_m(
                k_per_s_per_rad=res.k_per_s_per_rad,
                rudder_rad=_math.radians(abs(args.rudder_deg)),
                steady_speed_ms=res.v0_ms,
            )
        )
    doc["plausibility"] = kt_plausibility(
        k_prime=res.k_prime,
        t_prime=res.t_prime,
        lpp_m=res.lpp_m,
        ship_type=args.ship_type,
    )
    if args.out:
        target = _path(args.out)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
        doc["output_file"] = str(target)
    _emit_json(doc)
    return 0


def _run_energy_efficiency(args) -> int:
    """energy-efficiency: EEDI/EEXI attained vs required + CII rating."""
    from .energy_efficiency import cii, eedi, eexi, marpol_ship_type

    doc: dict = {
        "ok": True,
        "ship_type_family": marpol_ship_type(args.ship_type),
        "capacity_t": float(args.capacity_dwt),
        "v_ref_kn": float(args.v_ref_kn),
    }
    common = dict(
        ship_type=args.ship_type,
        capacity_t=float(args.capacity_dwt),
        v_ref_kn=float(args.v_ref_kn),
        mcr_kw=float(args.mcr_kw),
        sfc_g_per_kwh=float(args.sfc_g_per_kwh),
        fuel=args.fuel,
        auxiliary_kw=float(args.auxiliary_kw),
        sfc_auxiliary_g_per_kwh=args.auxiliary_sfc_g_per_kwh,
    )
    doc["eedi"] = eedi(phase=args.phase, **common).to_dict()
    doc["eexi"] = eexi(mcr_lim_kw=args.mcr_lim_kw, **common).to_dict()
    if args.annual_fuel_t is not None and args.annual_distance_nm is not None:
        doc["cii"] = cii(
            ship_type=args.ship_type,
            capacity_t=float(args.capacity_dwt),
            annual_fuel_t=float(args.annual_fuel_t),
            fuel=args.fuel,
            annual_distance_nm=float(args.annual_distance_nm),
            year=args.cii_year,
        ).to_dict()
    elif args.annual_fuel_t is not None or args.annual_distance_nm is not None:
        raise SpecValidationError(
            "--annual-fuel-t / --annual-distance-nm", None,
            "both annual values, or neither",
            "attained CII = M/W needs the annual CO2 mass (from the "
            "annual fuel mass) AND the annual distance; one without the "
            "other cannot form a carbon intensity.")
    if args.out:
        target = _path(args.out)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(doc, ensure_ascii=False, indent=2),
                          encoding="utf-8")
        doc["output_file"] = str(target)
    _emit_json(doc)
    return 0


def _run_hull_curvature(args) -> int:
    """hull-curvature: curvature comb of one section (table or cage)."""
    from .hull_curvature import section_curvature
    from .model_registry import get_subdiv_cage, subdiv_path_for
    from .subdiv_hull import SubdivControlNet

    import numpy as np

    _ws, _snap, table = _hull_ctx(args)
    raw = get_subdiv_cage(subdiv_path_for(args.workspace), args.hull_id)
    if raw is not None:
        hull = SubdivControlNet.from_dict(raw)
    else:
        hull = table
    comb = section_curvature(
        hull, float(args.station), levels=int(args.levels),
        scale_m=args.scale_m, max_comb_m=args.max_comb,
        smooth=not args.no_smooth)
    doc: dict = {
        "ok": True,
        "hull_id": args.hull_id,
        "source": comb["source"],
        "station_m": comb["station_m"],
        "n_points": len(comb["points"]),
        "max_abs_kappa_per_m": comb["max_abs_kappa_per_m"],
        "comb_scale_m2": comb["scale_m2"],
        "max_comb_m": comb["max_comb_m"],
    }
    if args.out:
        target = _path(args.out)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(comb, ensure_ascii=False),
                          encoding="utf-8")
        doc["comb_file"] = str(target)
        _perr(f"curvature comb -> {target}")
    if args.svg:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        points = np.asarray(comb["points"], dtype=float)
        segments = np.asarray(comb["comb"], dtype=float)
        fig, ax = plt.subplots(figsize=(8.0, 6.0), dpi=150,
                               facecolor="white")
        ax.plot(points[:, 0], points[:, 1], color="black", linewidth=1.1,
                label="section")
        for segment in segments:
            ax.plot(segment[:, 0], segment[:, 1], color="0.45",
                    linewidth=0.5)
        ax.set_aspect("equal")
        ax.grid(True, color="0.92", linewidth=0.3)
        ax.set_xlabel("half breadth (m)")
        ax.set_ylabel("height above keel (m)")
        ax.set_title(
            f"curvature comb - station {comb['station_m']:.2f} m "
            f"({comb['source']}); kappa max "
            f"{comb['max_abs_kappa_per_m']:.3f} 1/m")
        ax.legend(fontsize=8, loc="lower right")
        target = _path(args.svg)
        target.parent.mkdir(parents=True, exist_ok=True)
        fig.tight_layout()
        fig.savefig(target, facecolor="white")
        plt.close(fig)
        doc["svg_file"] = str(target)
        _perr(f"curvature comb sheet -> {target}")
    _emit_json(doc)
    return 0


def _run_fbm_probe(args) -> int:
    """fbm-probe: read a DELFTship project envelope (preview + metadata)."""
    from .fbm_import import read_fbm

    container = read_fbm(_path(args.file))
    doc = container.to_dict()
    if args.preview:
        target = _path(args.preview)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(container.preview_jpeg)
        doc["preview_file"] = str(target)
    if args.stream:
        target = _path(args.stream)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(container.stream)
        doc["stream_file"] = str(target)
    _emit_json(doc)
    return 0


def _run_tonnage(args) -> int:
    """tonnage: ITC 1969 GT/NT from declared volumes or a registered hull."""
    from .tonnage import tonnage, tonnage_from_hull

    if args.hull_id:
        if args.depth is None:
            raise SpecValidationError(
                "depth", None, "the tonnage-deck height in m",
                "the hull path needs the tonnage deck to integrate V; "
                "pass --depth (or --volume for a declared V).",
            )
        _ws, snap, table = _hull_ctx(args)
        draft = (float(args.draft) if args.draft is not None
                 else float(snap.draft_m))
        doc = tonnage_from_hull(
            table, depth_m=float(args.depth), draft_m=draft,
            cargo_volume_m3=args.cargo_volume,
            above_deck_volume_m3=float(args.above_deck),
            passengers_small=int(args.n1),
            passengers_other=int(args.n2),
        )
        doc["hull_id"] = args.hull_id
        doc["source"] = "hull"
    else:
        if args.volume is None:
            raise SpecValidationError(
                "volume", None,
                "the total enclosed moulded volume V in m3",
                "without a hull handle the calculator needs the declared "
                "enclosed volume; pass --volume or --hull-id.",
            )
        doc = tonnage(
            enclosed_volume_m3=float(args.volume),
            cargo_volume_m3=args.cargo_volume,
            draft_m=args.draft,
            depth_m=args.depth,
            passengers_small=int(args.n1),
            passengers_other=int(args.n2),
        )
        doc["source"] = "declared"
    doc["mode"] = args.mode
    _emit_json(doc)
    return 0


def _run_inclining(args) -> int:
    """inclining: least-squares GM/zG from a trial's shift table."""
    from .inclining import inclining_experiment

    shifts = []
    for raw in args.shift:
        parts = [part.strip() for part in str(raw).split(",")]
        if len(parts) != 3:
            raise SpecValidationError(
                "shift", raw, "P,L,HEEL (three comma-separated numbers)",
                "each shift carries the moved weight, the transverse "
                "distance and the observed heel.",
            )
        try:
            shifts.append(tuple(float(part) for part in parts))
        except ValueError:
            raise SpecValidationError(
                "shift", raw, "P,L,HEEL (three numbers)",
                "a non-numeric shift field has no reading.",
            ) from None
    doc = inclining_experiment(
        displacement_t=float(args.displacement),
        shifts=shifts,
        km_m=args.km, zb_m=args.zb, bm_m=args.bm,
        trim_angle_deg=args.trim, xb_m=args.xb,
    )
    doc["mode"] = args.mode
    _emit_json(doc)
    return 0


def _run_floodable_length(args) -> int:
    """floodable-length: margin-line tangent fan + compartment solve."""
    from .floodable_length import floodable_length

    _ws, _snap, table = _hull_ctx(args)
    doc = floodable_length(
        table,
        design_draft_m=float(args.draft),
        depth_m=float(args.depth),
        permeability=float(args.permeability),
        subdivision_factor=args.subdivision_factor,
    )
    doc["hull_id"] = args.hull_id
    doc["mode"] = args.mode
    _emit_json(doc)
    return 0


def _run_hull_cage(args) -> int:
    """hull-cage: editable Catmull-Clark cage from a registered hull."""
    from .hull_cage import (
        cage_deviation,
        cage_from_offsets,
        cage_hydrostatic_report,
    )
    from .model_registry import save_subdiv_cage, subdiv_path_for

    _ws, snap, table = _hull_ctx(args)
    draft_m = (float(args.draft) if args.draft is not None
               else getattr(snap, "draft_m", None))
    cage = cage_from_offsets(
        table,
        n_ctrl_u=int(args.ctrl_u),
        n_ctrl_v=int(args.ctrl_v),
        name=args.name or f"{args.hull_id}_cage",
        levels=int(args.levels),
        draft_m=draft_m,
    )
    doc: dict = {
        "ok": True,
        "hull_id": args.hull_id,
        "name": cage.name,
        "schema": "openhull-subdiv-v1",
        "symmetry": cage.symmetry,
        "levels": int(cage.levels),
        "control_vertices": len(cage.vertices),
        "control_faces": len(cage.faces),
        "crease_edges": len(cage.crease_edges),
        "source": {"lpp_m": float(snap.lpp_m),
                   "beam_m": float(snap.beam_m)},
        "mode": args.mode,
    }
    if args.report:
        doc["deviation"] = cage_deviation(table, cage)
        draft = (float(draft_m) if draft_m is not None
                 else float(table.waterlines[-1]))
        doc["hydrostatics"] = cage_hydrostatic_report(
            table, cage, draft_m=draft)
    if args.net_out:
        target = _path(args.net_out)
        cage.save_json(target)
        doc["net_file"] = str(target)
        _perr(f"control cage -> {target}")
    if not args.no_register:
        sidecar = subdiv_path_for(args.workspace)
        save_subdiv_cage(sidecar, args.hull_id, cage.to_dict())
        doc["registered"] = True
        doc["subdiv_sidecar"] = str(sidecar)
        _perr(f"registered cage for {args.hull_id} -> {sidecar}")
    _emit_json(doc)
    return 0


def _run_hull_subdiv(args) -> int:
    """hull-subdiv: crease Catmull-Clark hull modeling + one-shot PDF/DXF/STL delivery."""
    from .cad_layout import (
        save_engineering_lines_dwg,
        save_engineering_lines_dxf,
        save_engineering_lines_pdf,
        save_engineering_lines_svg,
    )
    from .cfd_export import write_watertight_stl
    from .hull_mesh import model_mesh_volume
    from .hull_stitch import cut_triangle_mesh, diagnose_mesh_seams
    from .hydrostatics import hydrostatics_at
    from .intersections import CutPlane, curves_for_drawing
    from .model_registry import save_subdiv_cage, subdiv_path_for
    from .subdiv_hull import (
        SUBDIV_PRESETS,
        SubdivControlNet,
        preset_subdiv_hull,
        subdiv_fairness_metrics,
        subdiv_to_model_mesh,
        subdiv_to_offsets_table,
    )
    from .workspace import Workspace

    if args.net and args.preset:
        raise SpecValidationError(
            "hull-subdiv source", (args.net, args.preset), "either --net or --preset",
            "specify either a control-net file (--net) or a preset (--preset), not both.",
        )
    if args.net:
        net = SubdivControlNet.from_file(_path(args.net))
        if args.levels is not None and args.levels != net.levels:
            net = SubdivControlNet(
                name=net.name, vertices=net.vertices, faces=net.faces,
                crease_edges=net.crease_edges, symmetry=net.symmetry,
                levels=int(args.levels), draft_m=args.draft or net.draft_m,
            )
    elif args.preset:
        net = preset_subdiv_hull(
            args.preset,
            lpp_m=float(args.lpp),
            beam_m=float(args.beam),
            depth_m=float(args.depth),
            draft_m=args.draft,
            levels=int(args.levels),
            name=args.label or args.as_hull_id or args.preset,
        )
    else:
        raise SpecValidationError(
            "hull-subdiv source", None, f"--net FILE or --preset one of {SUBDIV_PRESETS}",
            "specify a control-cage file (--net) or a preset (--preset).",
        )

    mesh = subdiv_to_model_mesh(net)
    diag = diagnose_mesh_seams(mesh)
    fair = subdiv_fairness_metrics(mesh)
    vol_full = model_mesh_volume(mesh) if diag.watertight else None
    table = subdiv_to_offsets_table(net, draft_m=args.draft)
    draft_eval = float(args.draft) if args.draft is not None else float(table.waterlines[-1])
    hydro = hydrostatics_at(table, min(draft_eval, float(table.waterlines[-1])))

    doc: dict = {
        "ok": True,
        "name": net.name,
        "schema": "openhull-subdiv-v1",
        "levels": int(net.levels),
        "control_vertices": len(net.vertices),
        "control_faces": len(net.faces),
        "crease_edges": len(net.crease_edges),
        "mesh": {
            "n_vertices": diag.n_vertices,
            "n_triangles": diag.n_triangles,
            "watertight": diag.watertight,
            "open_edges": diag.n_open_edges,
            "nonmanifold_edges": diag.n_nonmanifold_edges,
            "enclosed_volume_m3": float(vol_full) if vol_full is not None else None,
        },
        "fairness": {
            "rms_angle_deficit_rad": fair["rms_angle_deficit_rad"],
            "mean_laplacian_roughness_m": fair["mean_laplacian_roughness_m"],
        },
        "hydrostatics_at_draft": {
            "lpp_m": float(table.lpp),
            "beam_m": float(table.beam),
            "draft_m": float(table.waterlines[-1]),
            "cb": float(hydro.cb),
            "displacement_m3": float(hydro.displacement_volume),
        },
    }

    if args.net_out:
        doc["control_net_file"] = str(net.save_json(_path(args.net_out)))

    if args.as_hull_id:
        ws_path = _path(args.workspace)
        ws = Workspace.load(ws_path) if ws_path.is_file() else Workspace()
        snap = ws.register_hull(table, args.as_hull_id, label=args.label or net.name,
                                draft=float(table.waterlines[-1]))
        target = ws.save(ws_path)
        save_subdiv_cage(subdiv_path_for(ws_path), args.as_hull_id, net.to_dict())
        doc["snapshot"] = snap.to_dict()
        doc["workspace"] = str(target)
        _perr(f"subdiv hull -> {args.as_hull_id} ({target})")

    if args.stl:
        rep = write_watertight_stl(
            mesh.vertices, mesh.triangles, _path(args.stl),
            binary=not args.ascii, solid_name=net.name,
            scale_factor=float(args.scale), source_kind="subdiv_mesh",
        )
        doc["stl"] = rep.to_dict()
        _perr(f"watertight STL -> {rep.path}")

    if args.pdf or args.cad_dxf or args.svg or args.dwg:
        x_lo, x_hi = float(mesh.vertices[:, 0].min()), float(mesh.vertices[:, 0].max())
        z_lo, z_hi = float(mesh.vertices[:, 2].min()), float(mesh.vertices[:, 2].max())
        half_b = 0.5 * float(table.beam)
        lpp_m = x_hi - x_lo
        z_span = z_hi - z_lo
        st_fracs = (0.01, 0.05, 0.10, 0.20, 0.30, 0.40, 0.50, 0.60, 0.70, 0.80, 0.90, 0.95, 0.99)
        wl_fracs = (0.08, 0.22, 0.40, 0.60, 0.80, 0.96)
        bt_fracs = (0.004, 0.20, 0.45, 0.70, 0.90)
        planes: list[CutPlane] = []
        for f in st_fracs:
            xv = x_lo + lpp_m * f
            planes.append(CutPlane("station", xv, 1.0, 0.0, 0.0, -xv, f"ST{f:.2f}"))
        for f in wl_fracs:
            zv = z_lo + z_span * f
            planes.append(CutPlane("waterline", zv, 0.0, 0.0, 1.0, -zv, f"WL{zv:.2f}"))
        for f in bt_fracs:
            yv = half_b * f
            planes.append(CutPlane("buttock", yv, 0.0, 1.0, 0.0, -yv, f"BT{yv:.2f}"))
        raw_curves = []
        for pl in planes:
            try:
                raw_curves.extend(cut_triangle_mesh(mesh.vertices, mesh.triangles, pl))
            except SpecValidationError:
                continue
        grouped = curves_for_drawing(raw_curves)
        principals = {
            "lpp_m": float(lpp_m),
            "beam_m": float(table.beam),
            "draft_m": float(table.waterlines[-1]),
            "cb": float(hydro.cb),
            "displacement_m3": float(hydro.displacement_volume),
        }
        title = args.title or f"{net.name.upper()} LINES PLAN (SUBDIV)"
        if args.pdf:
            spec = save_engineering_lines_pdf(
                table, _path(args.pdf), sheet=args.sheet,
                scale_denom=args.scale_denom, title=title,
                curves=grouped, principals=principals,
            )
            doc["pdf"] = spec.to_dict()
        if args.cad_dxf:
            spec = save_engineering_lines_dxf(
                table, _path(args.cad_dxf), sheet=args.sheet,
                scale_denom=args.scale_denom, title=title,
                curves=grouped, principals=principals,
            )
            doc["cad_dxf"] = spec.to_dict()
        if args.svg:
            spec = save_engineering_lines_svg(
                table, _path(args.svg), sheet=args.sheet,
                scale_denom=args.scale_denom, title=title,
                curves=grouped, principals=principals,
            )
            doc["svg"] = spec.to_dict()
        if args.dwg:
            spec = save_engineering_lines_dwg(
                table, _path(args.dwg), sheet=args.sheet,
                scale_denom=args.scale_denom, title=title,
                curves=grouped, principals=principals,
            )
            doc["dwg"] = spec.to_dict()

    _emit_json(doc)
    return 0


_COMMAND_HANDLERS = {
    "run": _run_run,
    "optimize": _run_optimize,
    "check": _run_check,
    "rao": _run_rao,
    "calcbook": _run_calcbook,
    "hull-register": _run_hull_register,
    "hull-subdiv": _run_hull_subdiv,
    "hull-cage": _run_hull_cage,
    "hull-curvature": _run_hull_curvature,
    "fbm-probe": _run_fbm_probe,
    "tonnage": _run_tonnage,
    "inclining": _run_inclining,
    "floodable-length": _run_floodable_length,
    "hull-lines": _run_hull_lines,
    "hull-attitude": _run_hull_attitude,
    "hull-iges": _run_hull_iges,
    "hull-template": _run_hull_template,
    "hull-model": _run_hull_model,
    "hull-ffd": _run_hull_ffd,
    "hull-stl": _run_hull_stl,
    "hull-unfold": _run_hull_unfold,
    "hull-kn": _run_hull_kn,
    "hull-compartments": _run_hull_compartments,
    "hull-loading": _run_hull_loading,
    "hull-damage": _run_hull_damage,
    "hull-strength": _run_hull_strength,
    "mercier-savitsky": _run_mercier_savitsky,
    "manoeuvring": _run_manoeuvring,
    "energy-efficiency": _run_energy_efficiency,
    "gui": _run_gui,
}


def run_captured(
    argv: list[str], cwd: Path | None = None,
) -> tuple[int, str, str]:
    """Run ``main(argv)`` in-process with isolated stdout/stderr/cwd."""
    out_buf = io.TextIOWrapper(
        io.BytesIO(), encoding="utf-8", errors="replace", write_through=True)
    err_buf = io.TextIOWrapper(
        io.BytesIO(), encoding="utf-8", errors="replace", write_through=True)
    t_out = _STDOUT_VAR.set(out_buf)
    t_err = _STDERR_VAR.set(err_buf)
    t_cwd = _CWD_VAR.set(Path(cwd) if cwd is not None else None)
    try:
        try:
            code = main(list(argv))
        except SystemExit as exc:
            code = (exc.code if isinstance(exc.code, int)
                    else (0 if exc.code is None else 1))
    finally:
        _STDOUT_VAR.reset(t_out)
        _STDERR_VAR.reset(t_err)
        _CWD_VAR.reset(t_cwd)
    return (
        int(code),
        out_buf.buffer.getvalue().decode("utf-8", errors="replace"),
        err_buf.buffer.getvalue().decode("utf-8", errors="replace"),
    )


def _package_version() -> str:
    try:
        return version("openhull")
    except PackageNotFoundError:
        return "0.0.0.dev0"


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
