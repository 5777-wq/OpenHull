"""Watertight CFD STL export and parametric hull-batch pipeline (Stage 3 closure).

Prepares watertight, consistently outward-oriented surface triangulations
(OpenFOAM ``snappyHexMesh`` / STAR-CCM+ / external viscous-CFD ready) from:

1. Any fair hull :class:`~openhull.geometry.OffsetsTable` (reusing the proven
   closed boundary polyhedron from :func:`openhull.attitude._hull_registry`);
2. Any multi-patch :class:`~openhull.hull_model.HullModel` (optionally repaired
   via :func:`openhull.hull_stitch.stitch_model_mesh` with declared tolerances).

Refuses (``SpecValidationError`` per ``AGENTS.md §6``) unless every edge in
the exported triangulation is shared by exactly two triangles (0 open edges,
0 non-manifold edges) and enclosed volume is strictly positive.

Also provides :func:`export_cfd_batch` for parametric hull sweeps (target
``Cb``, ``LCB``, main-dimension scaling, and FFD bulge variants), writing per-
variant watertight STL files, optional IGES-128 NURBS surfaces, and a JSON
manifest (``schema: openhull-cfd-batch-v1``).
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import math
from pathlib import Path
import struct
from typing import Any, Sequence

import numpy as np

from .geometry import OffsetsTable
from .hull_ffd import bulge_table
from .hull_mesh import ModelMesh, assemble_model_mesh
from .hull_model import HullModel
from .hull_stitch import (
    _clean_triangles,
    _edge_stats,
    _orient_manifold_consistently,
    stitch_model_mesh,
)
from .iges import save_skin_iges
from .intersections import skin_mesh
from .linesplan import lackenby_transform
from .spec import SpecValidationError, require
from .surface import fit_offsets_surface

__all__ = [
    "CFDExportReport",
    "export_cfd_batch",
    "export_hull_stl",
    "table_closed_polyhedron",
    "write_watertight_stl",
]


@dataclass(frozen=True)
class CFDExportReport:
    """Verified watertightness, geometry, and disk artifact summary for CFD STL."""

    path: str
    binary: bool
    solid_name: str
    facet_count: int
    vertex_count: int
    watertight: bool
    open_edges: int
    nonmanifold_edges: int
    volume_m3: float
    surface_area_m2: float
    bounds_m: dict[str, list[float]]
    scale_factor: float
    source_kind: str
    stitch_summary: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "format": "binary_stl" if self.binary else "ascii_stl",
            "solid_name": self.solid_name,
            "facet_count": int(self.facet_count),
            "vertex_count": int(self.vertex_count),
            "watertight": bool(self.watertight),
            "open_edges": int(self.open_edges),
            "nonmanifold_edges": int(self.nonmanifold_edges),
            "volume_m3": float(self.volume_m3),
            "surface_area_m2": float(self.surface_area_m2),
            "bounds_m": self.bounds_m,
            "scale_factor": float(self.scale_factor),
            "source_kind": self.source_kind,
            "stitch_summary": self.stitch_summary,
        }


def table_closed_polyhedron(
    table: OffsetsTable, *, nu: int = 120, nv: int = 48,
) -> tuple[np.ndarray, np.ndarray]:
    """Build a conformal watertight outward-oriented closed mesh from an offsets table.

    Constructs shared-vertex starboard & port grids plus clean bottom/keel, deck,
    transom, and stem closures that collapse degenerate ``y = 0`` centerline strips
    without creating zero-width non-manifold fins.
    """
    require(
        isinstance(nu, int) and nu >= 8 and isinstance(nv, int) and nv >= 4,
        "mesh resolution", (nu, nv), "nu >= 8 and nv >= 4",
        "a closed CFD polyhedron requires adequate skin resolution.",
    )
    surf = fit_offsets_surface(table)
    s_mesh = skin_mesh(surf, nu=nu, nv=nv)
    pts = np.asarray(s_mesh.points, dtype=float)
    x = pts[..., 0]
    y = np.maximum(pts[..., 1], 0.0)
    z = pts[..., 2]
    n_u, n_v = x.shape

    tol_cl = max(1e-9, float(table.beam) * 1e-9)
    verts: list[tuple[float, float, float]] = []
    stbd_idx = np.empty((n_u, n_v), dtype=np.int64)
    port_idx = np.empty((n_u, n_v), dtype=np.int64)

    for i in range(n_u):
        for j in range(n_v):
            yj = float(y[i, j])
            if yj <= tol_cl:
                vid = len(verts)
                verts.append((float(x[i, j]), 0.0, float(z[i, j])))
                stbd_idx[i, j] = vid
                port_idx[i, j] = vid
            else:
                vs = len(verts)
                verts.append((float(x[i, j]), yj, float(z[i, j])))
                vp = len(verts)
                verts.append((float(x[i, j]), -yj, float(z[i, j])))
                stbd_idx[i, j] = vs
                port_idx[i, j] = vp

    tris: list[tuple[int, int, int]] = []

    def add_quad(a: int, b: int, c: int, d: int) -> None:
        # Degenerate-safe quad (a -> b -> c -> d) across possible centerline welds
        if len({a, b, c}) == 3:
            tris.append((a, b, c))
        if len({a, c, d}) == 3 and (len({a, b, c}) < 3 or (a, c, d) != (a, b, c)):
            tris.append((a, c, d))

    # Starboard and mirrored port hull shell strips
    for i in range(n_u - 1):
        for j in range(n_v - 1):
            add_quad(
                int(stbd_idx[i, j]), int(stbd_idx[i + 1, j]),
                int(stbd_idx[i + 1, j + 1]), int(stbd_idx[i, j + 1]),
            )
            add_quad(
                int(port_idx[i, j]), int(port_idx[i, j + 1]),
                int(port_idx[i + 1, j + 1]), int(port_idx[i + 1, j]),
            )

    # Bottom / keel closure (j = 0) and top / deck closure (j = n_v - 1)
    for i in range(n_u - 1):
        add_quad(
            int(port_idx[i, 0]), int(port_idx[i + 1, 0]),
            int(stbd_idx[i + 1, 0]), int(stbd_idx[i, 0]),
        )
        add_quad(
            int(stbd_idx[i, n_v - 1]), int(stbd_idx[i + 1, n_v - 1]),
            int(port_idx[i + 1, n_v - 1]), int(port_idx[i, n_v - 1]),
        )

    # Aft transom (i = 0) and fore stem (i = n_u - 1) horizontal strip closures
    for j in range(n_v - 1):
        add_quad(
            int(stbd_idx[0, j]), int(stbd_idx[0, j + 1]),
            int(port_idx[0, j + 1]), int(port_idx[0, j]),
        )
        add_quad(
            int(port_idx[n_u - 1, j]), int(port_idx[n_u - 1, j + 1]),
            int(stbd_idx[n_u - 1, j + 1]), int(stbd_idx[n_u - 1, j]),
        )

    V = np.asarray(verts, dtype=float)
    T, _ = _clean_triangles(np.asarray(tris, dtype=np.int64))
    T = _orient_manifold_consistently(V, T)
    return V, T


def _validate_watertight_manifold(
    verts: np.ndarray, tris: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, float, float]:
    clean_t, _ = _clean_triangles(tris)
    if clean_t.shape[0] < 4:
        raise SpecValidationError(
            "triangle count", int(clean_t.shape[0]), ">= 4 closed faces",
            "a watertight 3D volume requires a closed polyhedron with at least four faces.",
        )
    open_edges, _, n_nonmanifold = _edge_stats(clean_t)
    if open_edges or n_nonmanifold:
        raise SpecValidationError(
            "mesh watertightness",
            f"open={len(open_edges)}, nonmanifold={n_nonmanifold}",
            "0 open edges and 0 non-manifold edges",
            "CFD pre-processing requires a completely closed watertight manifold; "
            "repair open seams with stitch=True / gap tolerances first.",
        )
    oriented = _orient_manifold_consistently(verts, clean_t)
    a = verts[oriented[:, 0]]
    b = verts[oriented[:, 1]]
    c = verts[oriented[:, 2]]
    cross_prod = np.cross(b - a, c - a)
    area = float(0.5 * np.linalg.norm(cross_prod, axis=1).sum())
    vol = abs(float(np.einsum("ij,ij->", a, np.cross(b, c)) / 6.0))
    if vol <= 1e-12:
        raise SpecValidationError(
            "enclosed volume", vol, "> 0 m^3",
            "degenerate zero-volume mesh cannot serve as a CFD surface.",
        )
    return oriented, cross_prod, vol, area


def write_watertight_stl(
    vertices: np.ndarray,
    triangles: np.ndarray,
    path: str | Path,
    *,
    binary: bool = True,
    solid_name: str = "openhull",
    scale_factor: float = 1.0,
    source_kind: str = "triangle_mesh",
    stitch_summary: dict[str, Any] | None = None,
) -> CFDExportReport:
    """Validate watertightness and write a binary or ASCII STL file."""
    require(
        math.isfinite(scale_factor) and scale_factor > 0.0,
        "scale_factor", scale_factor, "finite scale_factor > 0",
        "coordinate scaling must be positive (e.g. 1.0 for metres, 0.025 for 1:40 model).",
    )
    safe_name = "".join(
        ch if (ch.isalnum() or ch in ("_", "-")) else "_"
        for ch in (solid_name or "openhull").strip()
    ) or "openhull"

    V = np.asarray(vertices, dtype=float)
    require(
        V.ndim == 2 and V.shape[1] == 3 and V.shape[0] >= 4 and np.isfinite(V).all(),
        "vertices", tuple(V.shape), "finite (N, 3) vertices",
        "STL export needs finite 3D coordinates.",
    )
    if scale_factor != 1.0:
        V = V * float(scale_factor)

    T = np.asarray(triangles, dtype=np.int64)
    oriented, cross_prod, vol, area = _validate_watertight_manifold(V, T)
    norms = cross_prod.copy()
    lengths = np.linalg.norm(norms, axis=1, keepdims=True)
    good = lengths[:, 0] > 1e-18
    norms[good] /= lengths[good]
    norms[~good] = np.array([0.0, 0.0, 1.0])

    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    n_facets = int(oriented.shape[0])

    if binary:
        header_text = f"OpenHull CFD watertight STL ({safe_name})".encode("ascii", "replace")
        header = header_text[:80].ljust(80, b" ")
        v32 = V.astype(np.float32)
        n32 = norms.astype(np.float32)
        with out_path.open("wb") as fh:
            fh.write(header)
            fh.write(struct.pack("<I", n_facets))
            for ti in range(n_facets):
                ia, ib, ic = int(oriented[ti, 0]), int(oriented[ti, 1]), int(oriented[ti, 2])
                fh.write(struct.pack(
                    "<12fH",
                    float(n32[ti, 0]), float(n32[ti, 1]), float(n32[ti, 2]),
                    float(v32[ia, 0]), float(v32[ia, 1]), float(v32[ia, 2]),
                    float(v32[ib, 0]), float(v32[ib, 1]), float(v32[ib, 2]),
                    float(v32[ic, 0]), float(v32[ic, 1]), float(v32[ic, 2]),
                    0,
                ))
    else:
        lines = [f"solid {safe_name}"]
        for ti in range(n_facets):
            ia, ib, ic = int(oriented[ti, 0]), int(oriented[ti, 1]), int(oriented[ti, 2])
            nx, ny, nz = norms[ti]
            ax, ay, az = V[ia]
            bx, by, bz = V[ib]
            cx, cy, cz = V[ic]
            lines.append(f"  facet normal {nx:.6e} {ny:.6e} {nz:.6e}")
            lines.append("    outer loop")
            lines.append(f"      vertex {ax:.6e} {ay:.6e} {az:.6e}")
            lines.append(f"      vertex {bx:.6e} {by:.6e} {bz:.6e}")
            lines.append(f"      vertex {cx:.6e} {cy:.6e} {cz:.6e}")
            lines.append("    endloop")
            lines.append("  endfacet")
        lines.append(f"endsolid {safe_name}")
        out_path.write_text("\n".join(lines) + "\n", encoding="ascii")

    lo = V.min(axis=0)
    hi = V.max(axis=0)
    return CFDExportReport(
        path=str(out_path.resolve()),
        binary=bool(binary),
        solid_name=safe_name,
        facet_count=n_facets,
        vertex_count=int(V.shape[0]),
        watertight=True,
        open_edges=0,
        nonmanifold_edges=0,
        volume_m3=vol,
        surface_area_m2=area,
        bounds_m={
            "min": [float(lo[0]), float(lo[1]), float(lo[2])],
            "max": [float(hi[0]), float(hi[1]), float(hi[2])],
        },
        scale_factor=float(scale_factor),
        source_kind=source_kind,
        stitch_summary=stitch_summary,
    )


def export_hull_stl(
    source: OffsetsTable | HullModel | ModelMesh,
    path: str | Path,
    *,
    binary: bool = True,
    solid_name: str = "openhull",
    scale_factor: float = 1.0,
    nu: int = 120,
    nv: int = 48,
    stitch: bool = False,
    weld_tol: float = 1e-5,
    gap_tol: float = 0.0,
    cap_planar: bool = False,
) -> CFDExportReport:
    """Export an ``OffsetsTable``, ``HullModel``, or ``ModelMesh`` as watertight STL."""
    stitch_info: dict[str, Any] | None = None
    if isinstance(source, OffsetsTable):
        verts, tris = table_closed_polyhedron(source, nu=nu, nv=nv)
        src_kind = "offsets_polyhedron"
    else:
        mesh = (
            source if isinstance(source, ModelMesh)
            else assemble_model_mesh(source, nu=nu, nv=nv)
        )
        src_kind = "model_mesh"
        if stitch:
            res = stitch_model_mesh(
                mesh, weld_tol=weld_tol, gap_tol=gap_tol, cap_planar=cap_planar,
            )
            verts, tris = res.mesh.vertices, res.mesh.triangles
            stitch_info = res.summary_dict()
        else:
            verts, tris = mesh.vertices, mesh.triangles
    return write_watertight_stl(
        verts, tris, path,
        binary=binary,
        solid_name=solid_name,
        scale_factor=scale_factor,
        source_kind=src_kind,
        stitch_summary=stitch_info,
    )


def _scale_table(
    table: OffsetsTable,
    *,
    lpp_m: float | None = None,
    beam_m: float | None = None,
    draft_m: float | None = None,
) -> OffsetsTable:
    l_new = float(lpp_m) if lpp_m is not None else float(table.lpp)
    b_new = float(beam_m) if beam_m is not None else float(table.beam)
    t_old = float(table.waterlines[-1])
    t_new = float(draft_m) if draft_m is not None else t_old
    for nm, v in (("lpp_m", l_new), ("beam_m", b_new), ("draft_m", t_new)):
        require(math.isfinite(v) and v > 0.0, nm, v, "finite > 0",
                "CFD variant principal dimensions must be positive.")
    return OffsetsTable(
        lpp=l_new,
        beam=b_new,
        stations=np.asarray(table.stations, dtype=float) * (l_new / float(table.lpp)),
        waterlines=np.asarray(table.waterlines, dtype=float) * (t_new / t_old),
        half_breadths=np.asarray(table.half_breadths, dtype=float) * (b_new / float(table.beam)),
    )


def export_cfd_batch(
    parent_table: OffsetsTable,
    out_dir: str | Path,
    *,
    variants: Sequence[dict[str, Any]],
    scale_factor: float = 1.0,
    nu: int = 120,
    nv: int = 48,
    binary: bool = True,
    with_iges: bool = False,
    base_name: str = "hull",
) -> dict[str, Any]:
    """Generate a parametric batch of watertight CFD STL (+ optional IGES) geometries."""
    require(
        isinstance(variants, Sequence) and len(variants) >= 1,
        "variants", len(variants) if isinstance(variants, Sequence) else type(variants).__name__,
        "at least one parametric variant dict",
        "CFD batch export requires one or more parameter configurations.",
    )
    out_root = Path(out_dir)
    out_root.mkdir(parents=True, exist_ok=True)
    records: list[dict[str, Any]] = []

    for idx, spec in enumerate(variants, start=1):
        require(
            isinstance(spec, dict),
            f"variants[{idx - 1}]", type(spec).__name__, "dict mapping",
            "each variant configuration must be a mapping.",
        )
        tag = str(spec.get("tag") or f"v{idx:03d}")
        safe_tag = "".join(ch if (ch.isalnum() or ch in ("_", "-")) else "_" for ch in tag)
        work = _scale_table(
            parent_table,
            lpp_m=spec.get("lpp_m"),
            beam_m=spec.get("beam_m"),
            draft_m=spec.get("draft_m"),
        )
        if spec.get("cb") is not None or spec.get("lcb_pct") is not None:
            work, _lackenby_rep = lackenby_transform(
                work,
                target_cb=spec.get("cb"),
                target_lcb_pct=spec.get("lcb_pct"),
            )
        if spec.get("bulge") is not None:
            bulge = spec["bulge"]
            require(
                isinstance(bulge, (tuple, list)) and len(bulge) == 3,
                "bulge", bulge, "(x_frac, amp, length_frac)",
                "FFD bulge variation takes three floats (x_frac, amp, length_frac).",
            )
            work, _ffd_rep = bulge_table(
                work,
                x_frac=float(bulge[0]),
                amp=float(bulge[1]),
                length_frac=float(bulge[2]),
            )

        stl_path = out_root / f"{base_name}_{safe_tag}.stl"
        report = export_hull_stl(
            work, stl_path,
            binary=binary,
            solid_name=f"{base_name}_{safe_tag}",
            scale_factor=scale_factor,
            nu=nu,
            nv=nv,
        )
        iges_path_str: str | None = None
        if with_iges:
            iges_path = out_root / f"{base_name}_{safe_tag}.igs"
            surf = fit_offsets_surface(work)
            save_skin_iges(surf, str(iges_path))
            iges_path_str = str(iges_path.resolve())

        from .hydrostatics import hydrostatics_at
        hydro = hydrostatics_at(work, float(work.waterlines[-1]))
        records.append({
            "index": idx,
            "tag": tag,
            "lpp_m": float(work.lpp),
            "beam_m": float(work.beam),
            "draft_m": float(work.waterlines[-1]),
            "cb": float(hydro.cb),
            "lcb_pct": float(hydro.lcb),
            "stl": report.to_dict(),
            "iges": iges_path_str,
        })

    manifest = {
        "schema": "openhull-cfd-batch-v1",
        "count": len(records),
        "all_watertight": all(r["stl"]["watertight"] for r in records),
        "scale_factor": float(scale_factor),
        "nu": int(nu),
        "nv": int(nv),
        "variants": records,
    }
    manifest_path = out_root / "cfd_batch_manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    manifest["manifest_path"] = str(manifest_path.resolve())
    return manifest
