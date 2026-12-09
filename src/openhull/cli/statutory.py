"""Statutory input commands: tonnage, inclining, floodable length.

Split out of the cli package during step 2 of the CLI refactor.  The
handlers are verbatim; they use the package's stdout JSON emitter and
the registered-hull context, plus the spec refusal type.
"""

from __future__ import annotations

from ..spec import SpecValidationError
from . import _emit_json, _hull_ctx



def _run_tonnage(args) -> int:
    """tonnage: ITC 1969 GT/NT from declared volumes or a registered hull."""
    from ..tonnage import tonnage, tonnage_from_hull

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
    from ..inclining import inclining_experiment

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
    from ..floodable_length import floodable_length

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
