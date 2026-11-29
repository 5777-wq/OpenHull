"""C6 parametric hull template mechanism (Stage 2.5).

A hull template answers the very first question of early design:
"give me a ship of ROUGHLY this size and fullness to start from".
The mechanism here is deliberately thin and fully whitelisted:

1. a registered PARENT hull (the digitised Series 60 mother, or the
   analytic JBC parent — both AGENTS.md §5-registered chains);
2. the affine mother-ship scaling onto the requested dimensions
   (:func:`openhull.geometry.scale_offsets`, form coefficients
   invariant — the classical mother-ship method);
3. the Lackenby transform onto the requested Cb / LCB
   (:func:`openhull.linesplan.lackenby_transform`, with its own
   first-order validity band and the achieved-versus-requested
   report);
4. the result bridges into a :class:`openhull.hull_model.HullModel`
   through the whitelisted skin, so the whole Stage 1/2 toolchain
   addresses it by handle.

Ship-type awareness (Stage 2.4, registered 2026-11-29): pass
``ship_type=`` with an id from :mod:`openhull.ship_types` and the
build attaches the ADVISORY statistical fit report (L/B, B/d vs the
林焰 §4.3 bands — in-band flags, never a refusal; AGENTS.md §5 entry
2026-11-29).  A type name is a ship_types registry id, NOT a geometry
parent: geometry still grows only from the registered mothers.

Constitution provenance: the parent/scale/Lackenby steps ride the
existing AGENTS.md §5 entries (Series 60 parent 2026-10-05; JBC
analytic parent 2026-11-12; Lackenby transform via the parent-hull
registry); the multi-type statistics carry their own §5 entry
(2026-11-29).
"""

from __future__ import annotations

import dataclasses

import numpy as np

from .geometry import (
    OffsetsTable,
    jbc_parent_offsets,
    load_parent_offsets,
    scale_offsets,
)
from .hull_model import HullModel
from .linesplan import LackenbyReport, lackenby_transform
from .ship_types import type_fit_report
from .spec import SpecValidationError

__all__ = [
    "TEMPLATE_PARENTS",
    "TemplateBuild",
    "build_template",
]

#: registered template parents (the §5-registered mother hulls); the
#: six-ship-type STATISTICAL mapping is declared blocked on §5 data
#: (see module docstring) - a template request therefore names a
#: PARENT, never a ship type.
TEMPLATE_PARENTS = {
    "series60": {
        "registry_id": "series60_digitised",
        "citation": "Todd, DTMB Report 1712 (1963) Table 7 digitisation",
        "loader": load_parent_offsets,
    },
    "jbc": {
        "registry_id": "jbc_analytic",
        "citation": "NMRI JBC task-book anchors (Cb 0.8580, Cm 0.9981, "
                    "LCB +2.5475 %Lpp)",
        "loader": jbc_parent_offsets,
    },
}


@dataclasses.dataclass
class TemplateBuild:
    """What a template build produced (JSON-free handle)."""

    model: HullModel
    table: OffsetsTable
    declaration: dict

    def to_json(self) -> str:
        import json

        return json.dumps(self.declaration, ensure_ascii=False, indent=2)


def build_template(parent: str, *, lpp: float, beam: float, draft: float,
                   cb_target: float | None = None,
                   lcb_target_pct: float | None = None,
                   ship_type: str | None = None,
                   name: str | None = None) -> TemplateBuild:
    """Build one parametric hull template (parent -> scale -> Lackenby).

    Args:
        parent: registered parent id (:data:`TEMPLATE_PARENTS`).
        lpp / beam / draft: moulded dimensions of the new ship, m.
        cb_target: block coefficient at the design (top) waterline.
        lcb_target_pct: LCB, % Lpp, forward of midship positive.
        ship_type: optional registered type id — attaches the ADVISORY
          statistical fit report (L/B, B/d vs the textbook bands,
          AGENTS.md section 5 entry 2026-11-29); unknown ids refuse.
        name: the HullModel handle name (defaults to the parent id).

    Returns:
        :class:`TemplateBuild` (model + table + full declaration with
        the parent provenance and the Lackenby achieved-vs-requested
        report).
    """
    meta = TEMPLATE_PARENTS.get(parent)
    if meta is None:
        raise SpecValidationError(
            "template parent", parent, f"one of {sorted(TEMPLATE_PARENTS)}",
            "a template's GEOMETRY grows from a REGISTERED parent hull "
            "(the whitelisted mothers).  A ship TYPE name (bulk "
            "carrier, tanker, ...) is a ship_types registry id, not a "
            "geometry parent - pass it as ship_type= for the advisory "
            "statistical fit report (AGENTS.md section 5, entry "
            "2026-11-29).")
    for tag, value in (("lpp", lpp), ("beam", beam), ("draft", draft)):
        if not np.isfinite(value) or value <= 0:
            raise SpecValidationError(
                tag, value, "finite positive dimension",
                "the mother-ship scaling stretches the parent onto "
                "these moulded dimensions; a zero or negative one "
                "describes no ship.")
    if name is None:
        name = f"{parent}_template"
    parent_table = meta["loader"]()
    table = scale_offsets(parent_table, lpp=lpp, beam=beam, draft=draft)
    report: LackenbyReport | None = None
    if cb_target is not None or lcb_target_pct is not None:
        table, report = lackenby_transform(
            table,
            target_cb=cb_target,
            target_lcb_pct=lcb_target_pct,
        )
    model = HullModel.from_offsets_table(table, name=name)
    type_fit = None
    if ship_type is not None:
        cb_for_report = cb_target
        if cb_for_report is None and report is not None:
            cb_for_report = report.achieved.get("cb")
        type_fit = type_fit_report(ship_type, lpp=lpp, beam=beam,
                                   draft=draft, cb=cb_for_report)
    declaration = {
        "template": {
            "parent": parent,
            "parent_registry_id": meta["registry_id"],
            "parent_citation": meta["citation"],
            "dimensions_m": {"lpp": float(lpp), "beam": float(beam),
                             "draft": float(draft)},
            "transform": report.to_dict() if report is not None else None,
            "form_coefficients": {
                "cb": (report.achieved["cb"] if report is not None
                       else None),
                "lcb_pct_lpp": (report.achieved["lcb_pct_lpp"]
                                if report is not None else None),
            },
            "type_fit": type_fit,
            "statistical_type_bands": (
                "REGISTERED (AGENTS.md section 5, entry 2026-11-29): "
                "the multi-ship-type L/B, B/d, eta_DW bands and the "
                "Cb-speed formulas come from 林焰《船舶设计原理》"
                "(第4版) §4.3, page-verified; pass ship_type= for the "
                "advisory fit report."),
        },
    }
    return TemplateBuild(model=model, table=table, declaration=declaration)
