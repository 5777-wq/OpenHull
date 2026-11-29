"""Multi-patch 3D hull model (Stage 2 increment 2.1; blueprint 2026-11-27).

The ARCHITECTURE.md section 3.1 contracts, made concrete:

- :class:`SurfacePatch` — one 3D parametric patch (a geomdl NURBS/BSpline
  surface) with a kind tag and optional feature labels;
- :class:`FeatureCurve` — an explicit topological polyline with a
  continuity flag (``C0`` hard crease such as a chine, ``C2`` smooth
  such as a sheer) for keel / stem / stern / chine / sheer / transom /
  flat_of_bottom / flat_of_side;
- :class:`SymmetrySpec` — ``port_starboard`` (half hull mirrored across
  y = 0, the default), ``none`` (asymmetric), ``multihull`` (demihull
  lateral offset, reserved for Stage 2.5);
- :class:`HullModel` — the ordered patch container that the whole
  toolchain will address by handle instead of the single heightfield.

Stage 2.1 scope (honest): the ONLY construction path is the bridge
:meth:`HullModel.from_offsets_table`, which reuses the ALREADY-WHITELISTED
``fit_offsets_surface`` skin (AGENTS.md section 5, entry 2026-10-05) as a
single starboard patch — so every existing consumer (intersection
engine, attitude, IGES, GUI) keeps its proven numbers EXACTLY
(:meth:`HullModel.to_skin_mesh` delegates to
``intersections.skin_mesh``; the bridge-identity anchors pin that
delegation to the last float).  Real multi-patch construction (multi
-patch IGES import, chine/feature import, least-squares fitting) is
increment 2.2 — the data model exists first so those importers have a
destination.

Constitution provenance: geometry data structures only — no empirical
coefficients, no statistics, hence no AGENTS.md section 5 entry (the
whitelisted geomdl skin it wraps already carries its own entry).
Refusals carry the four elements per section 6.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

import numpy as np

from .geometry import OffsetsTable
from .intersections import SkinMesh, skin_mesh
from .spec import SpecValidationError
from .surface import OffsetSurface, fit_offsets_surface

__all__ = [
    "FEATURE_CONTINUITIES",
    "FEATURE_ROLES",
    "SYMMETRY_MODES",
    "FeatureCurve",
    "HullModel",
    "SurfacePatch",
    "SymmetrySpec",
]

#: explicit topological roles (ARCHITECTURE.md 3.1) — a role names WHERE
#: a feature curve lives on the hull; unknown roles refuse
FEATURE_ROLES = (
    "keel", "stem", "stern", "chine", "sheer", "transom",
    "flat_of_bottom", "flat_of_side",
)

#: C0 = hard crease (chine/knuckle — tangent discontinuous),
#: C2 = smooth (sheer/keel line on a round-bilge hull)
FEATURE_CONTINUITIES = ("C0", "C2")

#: symmetry modes: port_starboard = half hull mirrored across y = 0;
#: none = asymmetric hull as modelled; multihull = demihull(s) offset
#: laterally by ``y_offset_m`` (construction lands with Stage 2.5)
SYMMETRY_MODES = ("port_starboard", "none", "multihull")


@dataclass(frozen=True)
class SurfacePatch:
    """One 3D parametric patch: a geomdl surface + identity + tags.

    ``kind`` says what the patch represents in the hull assembly
    (``"starboard"`` half shell, ``"port"`` mirror, ``"bulb"``,
    ``"transom_plate"``, ... — free tags, non-empty).  ``feature_tags``
    are optional labels marking boundary roles this patch carries.
    ``evaluation_data`` (Stage 2.3) optionally carries the patch's raw
    B-spline values (ctrlpts, weights, knots_u, knots_v, degrees) —
    the IGES importer fills it from the entity so meshing evaluates
    the AUTHORITATIVE data (geomdl 5.4's NURBS evaluation is defective
    on non-unit weights; see openhull.hull_mesh).
    """

    name: str
    kind: str
    surface: object                      # geomdl NURBS/BSpline surface
    feature_tags: tuple[str, ...] = ()
    evaluation_data: tuple | None = None

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "kind": self.kind,
            "feature_tags": list(self.feature_tags),
        }


@dataclass(frozen=True)
class FeatureCurve:
    """An explicit topological curve: role + continuity + polyline.

    ``points`` is the sampled polyline in ship coordinates (x from AP,
    y moulded, z above keel — AGENTS.md section 1 units).
    """

    role: str
    continuity: str
    points: tuple[tuple[float, float, float], ...]
    name: str = ""

    def __post_init__(self) -> None:
        if self.role not in FEATURE_ROLES:
            raise SpecValidationError(
                "feature role", self.role, f"one of {FEATURE_ROLES}",
                "a feature curve names a physical hull break (keel, "
                "stem, chine, sheer, ...); an unknown role cannot be "
                "interpreted by any consumer downstream.")
        if self.continuity not in FEATURE_CONTINUITIES:
            raise SpecValidationError(
                "feature continuity", self.continuity,
                f"one of {FEATURE_CONTINUITIES}",
                "C0 = hard crease (tangent discontinuous, e.g. a chine "
                "or knuckle), C2 = smooth; the flag decides whether "
                "fairness and meshing may smooth across the curve.")
        if len(self.points) < 2:
            raise SpecValidationError(
                "feature points", len(self.points),
                "a polyline with at least 2 vertices",
                "a feature curve is a topological break on the hull; a "
                "single point describes no line to follow.")

    def to_dict(self) -> dict:
        return {
            "role": self.role,
            "continuity": self.continuity,
            "name": self.name,
            "n_points": len(self.points),
        }


@dataclass(frozen=True)
class SymmetrySpec:
    """How the patches assemble into the full hull (ARCHITECTURE 3.1)."""

    mode: str = "port_starboard"
    y_offset_m: float = 0.0              # multihull demihull offset

    def __post_init__(self) -> None:
        if self.mode not in SYMMETRY_MODES:
            raise SpecValidationError(
                "symmetry mode", self.mode, f"one of {SYMMETRY_MODES}",
                "the assembly rule decides how patches mirror or offset "
                "into the full hull; an unknown mode cannot be applied.")
        if self.mode == "multihull" and not np.isfinite(self.y_offset_m):
            raise SpecValidationError(
                "y_offset_m", self.y_offset_m, "a finite lateral offset",
                "a multihull demihull sits at a finite lateral offset "
                "from the centreline; a non-finite offset places the "
                "demihull nowhere.")
        if self.mode == "multihull" and self.y_offset_m <= 0.0:
            raise SpecValidationError(
                "y_offset_m", self.y_offset_m, "a positive lateral offset",
                "a demihull at or inboard of the centreline collides "
                "with its own mirror image (y_offset_m <= 0 places the "
                "two hulls on top of each other); give the half gap "
                "between the demihull centreplanes as a positive "
                "metre value.")

    def to_dict(self) -> dict:
        return {"mode": self.mode, "y_offset_m": float(self.y_offset_m)}


def patch_from_offsets_skin(name: str, skin: OffsetSurface, *,
                            kind: str = "shell", dx: float = 0.0,
                            feature_tags: tuple[str, ...] = ()
                            ) -> SurfacePatch:
    """Wrap one whitelisted offsets skin as a ship-frame patch.

    The geomdl skin's own control embedding is (x, height,
    half-breadth) — the general mesh pipeline works in SHIP
    coordinates (x, y, z), so the patch carries its evaluation data
    pre-swapped (optionally shifted by ``dx`` along x for module
    assembly).  IGES patches are already ship-frame and carry their
    entity values verbatim; this helper is the bridge-side equivalent.
    """
    surf = skin.surface
    nu, nv = surf.ctrlpts_size_u, surf.ctrlpts_size_v
    net = np.array([surf.ctrlpts2d[i][j] for i in range(nu)
                    for j in range(nv)], dtype=float).reshape(nu, nv, 3)
    ship = np.ascontiguousarray(net[..., [0, 2, 1]])
    if dx:
        ship[..., 0] += dx
    return SurfacePatch(
        name=name, kind=kind, surface=surf,
        feature_tags=feature_tags,
        evaluation_data=(ship, np.ones((nu, nv)),
                         np.asarray(surf.knotvector_u, dtype=float),
                         np.asarray(surf.knotvector_v, dtype=float),
                         (int(surf.degree_u), int(surf.degree_v))))


class HullModel:
    """The ordered multi-patch hull the whole toolchain addresses.

    Stage 2.1 carries ONE construction bridge (an ``OffsetsTable``
    fitted through the whitelisted skin as a single starboard patch);
    importers (multi-patch IGES, chine/offset files, fitting) land in
    2.2 and assemble :class:`SurfacePatch` lists through the same
    public surface below.  The legacy skin handle is kept so
    :meth:`to_skin_mesh` delegates to the exact pipeline every Stage 0
    anchor was pinned on — zero numeric drift.
    """

    def __init__(self, *, name: str = "hull_01") -> None:
        if not isinstance(name, str) or not name.strip():
            raise SpecValidationError(
                "model name", name, "a non-empty string",
                "the model name is the identity surfaced in summaries "
                "and artifacts; an empty name cannot be addressed.")
        self.name = name
        self.symmetry = SymmetrySpec()
        self._patches: list[SurfacePatch] = []
        self._patch_names: set[str] = set()
        self._features: list[FeatureCurve] = []
        self._legacy_skin: OffsetSurface | None = None

    # ------------------------------------------------------- construction

    @classmethod
    def from_offsets_table(cls, table: OffsetsTable, *,
                           name: str = "hull_01") -> "HullModel":
        """Bridge: the whitelisted single-patch skin as a HullModel.

        The fitted ``OffsetSurface`` (AGENTS.md §5, 2026-10-05) becomes
        the sole ``starboard`` patch; the model keeps the skin handle so
        meshing delegates to the exact pipeline every existing anchor
        was pinned on (zero numeric drift by construction).
        """
        if not isinstance(table, OffsetsTable):
            raise SpecValidationError(
                "hull source", type(table).__name__,
                "an OffsetsTable (tabulated moulded half-breadths)",
                "the bridge fits the whitelisted skin over the "
                "tabulated geometry; nothing else describes a hull the "
                "toolchain can share yet (importers land in 2.2).")
        model = cls(name=name)
        skin = fit_offsets_surface(table)
        model._legacy_skin = skin
        model._register(patch_from_offsets_skin(
            f"{name}_starboard", skin, kind="starboard",
            feature_tags=("sheer", "keel")))
        return model

    @classmethod
    def from_iges(cls, path: str, *, name: str = "iges_hull") -> "HullModel":
        """Import EVERY entity-128 surface of an IGES file as patches.

        The official NMRI JBC archive (45 surfaces) loads as a 45-patch
        model with ``symmetry = none`` — an IGES file is taken as
        modelled, not mirrored by assumption.  The patches carry the
        geomdl surfaces read by the packaged entity-128 reader;
        meshing/curve-cutting across a TRUE multi-patch assembly lands
        with the 2.3 generalisation, so this model refuses
        :meth:`to_skin_mesh` rather than pretending one patch is the
        hull.
        """
        from .iges import read_bspline_surfaces   # local: light import

        try:
            entities = read_bspline_surfaces(str(path))
        except FileNotFoundError as error:
            raise SpecValidationError(
                "iges file", str(path), "a readable IGES file",
                "the archive does not exist at this path; there is no "
                "hull to import without it.") from error
        except Exception as error:
            raise SpecValidationError(
                "iges file", str(path),
                "a file of IGES entity-128 B-spline surfaces",
                f"the reader could not parse it ({error}); a broken or "
                f"foreign IGES is refused, not half-loaded.") from error
        if not entities:
            raise SpecValidationError(
                "iges file", str(path),
                "at least one entity-128 surface",
                "the file parsed but carries no B-spline surfaces; an "
                "empty hull cannot be registered.")
        model = cls(name=name)
        model.set_symmetry(SymmetrySpec(mode="none"))
        for index, entity in enumerate(entities, start=1):
            surface = entity.to_geomdl()   # raises on any bad knot net
            model._register(SurfacePatch(
                name=f"{name}_surface_{index:02d}", kind="iges",
                surface=surface,
                evaluation_data=(entity.ctrlpts, entity.weights,
                                 entity.knots_u, entity.knots_v,
                                 entity.degrees)))
        return model

    # ------------------------------------------------------------- public

    def patches(self) -> tuple[SurfacePatch, ...]:
        """The ordered patch list (registration order, deterministic)."""
        return tuple(self._patches)

    def features(self) -> tuple[FeatureCurve, ...]:
        """The explicit feature curves (keel/stem/chine/...), in order."""
        return tuple(self._features)

    def set_symmetry(self, spec: SymmetrySpec) -> None:
        """Replace the assembly rule (validated by SymmetrySpec)."""
        if not isinstance(spec, SymmetrySpec):
            raise SpecValidationError(
                "symmetry", type(spec).__name__,
                "a SymmetrySpec",
                "the assembly rule is a validated SymmetrySpec; any "
                "other object cannot be applied to the patches.")
        self.symmetry = spec

    def add_feature(self, curve: FeatureCurve) -> None:
        """Attach an explicit feature curve (validated by FeatureCurve)."""
        if not isinstance(curve, FeatureCurve):
            raise SpecValidationError(
                "feature curve", type(curve).__name__,
                "a FeatureCurve",
                "features are explicit topological breaks; arbitrary "
                "objects cannot play that role.")
        self._features.append(curve)

    def add_patch(self, patch: SurfacePatch) -> None:
        """Append one patch (module assembly, Stage 2.5).

        The assembly path for bow/stern modules and panel-built hulls:
        patches registered here mesh and cut like any other.  Duplicate
        names refuse (same rule as every registration path).
        """
        if not isinstance(patch, SurfacePatch):
            raise SpecValidationError(
                "patch", type(patch).__name__, "a SurfacePatch",
                "a patch is a validated surface + identity + tags; "
                "arbitrary objects cannot be assembled into the hull.")
        self._register(patch)

    @classmethod
    def from_patches(cls, patches, *, name: str = "assembled_hull",
                     symmetry: SymmetrySpec | None = None) -> "HullModel":
        """Assemble a model from an ordered patch list (Stage 2.5).

        The multi-patch construction entry: bow/midbody/stern modules,
        panel-built hard-chine hulls, imported IGES assemblies.  No
        legacy skin is attached - this is a TRUE multi-patch model, so
        meshing/curves go through :meth:`to_model_mesh` (generalised in
        2.3), not the heightfield fast path.
        """
        model = cls(name=name)
        if symmetry is not None:
            model.set_symmetry(symmetry)
        for patch in patches:
            model.add_patch(patch)
        return model

    def to_skin_mesh(self, *, nu: int = 400, nv: int = 160) -> SkinMesh:
        """The intersection-engine mesh over this model.

        Stage 2.1: models built through the offsets bridge delegate to
        ``intersections.skin_mesh`` on their stored skin — the exact
        code path every existing anchor (a1-a9, b1-b7) was pinned on,
        so the bridge cannot drift.  Models without a legacy skin
        (true multi-patch assemblies) refuse until 2.2 generalises
        meshing."""
        if self._legacy_skin is None:
            raise SpecValidationError(
                "hull model", self.name,
                "a model built via from_offsets_table (legacy bridge)",
                "the heightfield fast path is for bridge models only; "
                "a true multi-patch assembly meshes through "
                "to_model_mesh (Stage 2.3) - refusing beats silently "
                "meshing only the first patch.")
        return skin_mesh(self._legacy_skin, nu=nu, nv=nv)

    def legacy_skin(self) -> OffsetSurface | None:
        """The whitelisted skin handle (single-patch bridge models)."""
        return self._legacy_skin

    def to_model_mesh(self, *, nu: int = 24, nv: int = 24):
        """The assembled full-hull mesh over every patch (Stage 2.3).

        Generalises :meth:`to_skin_mesh`: every patch is evaluated on
        its own parameter domain and every symmetry image (port mirror,
        multihull demihull pair) is assembled.  Bridge models may still
        use :meth:`to_skin_mesh` for the legacy fast path; multi-patch
        assemblies mesh ONLY here.  Plane cuts against this mesh run
        through ``openhull.hull_mesh.cut_model_plane``.
        """
        from .hull_mesh import assemble_model_mesh

        return assemble_model_mesh(self, nu=nu, nv=nv)

    def summary(self) -> dict:
        """Compact JSON-serializable identity (no geometry arrays)."""
        return {
            "name": self.name,
            "symmetry": self.symmetry.to_dict(),
            "patches": [p.to_dict() for p in self._patches],
            "features": [f.to_dict() for f in self._features],
            "mesh_bridge": ("legacy-skin" if self._legacy_skin
                            is not None else "none"),
        }

    def to_json(self) -> str:
        return json.dumps(self.summary(), ensure_ascii=False, indent=2)

    # ---------------------------------------------------------- internal

    def _register(self, patch: SurfacePatch) -> None:
        if patch.name in self._patch_names:
            raise SpecValidationError(
                "patch name", patch.name,
                "a name not yet used in this model",
                f"patch '{patch.name}' already exists; two patches "
                f"under one name cannot be told apart by any consumer "
                f"- rename or merge them.")
        self._patch_names.add(patch.name)
        self._patches.append(patch)
