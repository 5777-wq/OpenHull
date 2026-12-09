"""Performance commands: Mercier-Savitsky, manoeuvring, energy indices.

Split out of the cli package during step 2 of the CLI refactor.  The
handlers are verbatim; they use the package JSON emitter plus the
chain-level path/YAML helpers and the spec refusal type.
"""

from __future__ import annotations

import json

from ..chains import _load_yaml_mapping, _path
from ..spec import SpecValidationError
from . import _emit_json



def _run_mercier_savitsky(args) -> int:
    """mercier-savitsky: transition-craft resistance regression."""
    from ..mercier_savitsky import mercier_savitsky_resistance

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
    from ..manoeuvring import (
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
    from ..energy_efficiency import cii, eedi, eexi, marpol_ship_type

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
