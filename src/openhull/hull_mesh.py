"""Multi-patch hull meshing and true plane cuts (Stage 2.3a).

Stage 2.1/2.2 assembled multi-patch :class:`~openhull.hull_model.HullModel`
objects (the official JBC IGES archive loads as 45 patches) but the
mesh/curve side still ran on the single heightfield skin only — a TRUE
multi-patch model refused meshing.  This module generalises it:

- :func:`assemble_model_mesh` evaluates every patch on its own
  parameter domain and assembles the model mesh (all patches, all
  symmetry images: port mirror, multihull demihull pairs);
- :func:`cut_model_plane` cuts a plane against the assembled mesh and
  chains the per-triangle segments ACROSS patch boundaries by
  position-keyed stitching (a waterline over 45 patches comes out as
  the closed loop it physically is);
- :func:`model_mesh_volume` computes the enclosed volume by the
  divergence theorem when the mesh is edge-watertight and refuses when
  it is not.

Why in-package evaluation: geomdl 5.4.0's ``NURBS.Surface`` evaluation
was probed (2026-11-29) and found DEFECTIVE on non-unit weights — a
minimal rational Bezier patch evaluates to mathematically impossible
points (all three coordinate slots return the same number; on the
official JBC patches the clamped boundary rows evaluate outside their
own control polygon, which no positive-weight rational surface can
do).  The unit-weight ``BSpline`` evaluation the whole v1.x pipeline
rides on is unaffected.  Multi-patch meshes therefore evaluate through
the in-package homogeneous de Boor evaluator below (Piegl & Tiller
A2.1/A2.2 tensor products with the weight sums — the same audited
basis already backing :mod:`openhull.hull_fit`), and the probe is
pinned as a permanent regression anchor in the tests.

Constitution provenance: pure computational geometry (B-spline tensor
evaluation, marching-cubes edge interpolation, divergence theorem —
the latter already whitelisted through the hydrostatics chain); no
empirical coefficients, no new AGENTS.md section 5 entry.  Refusals
carry the four elements per section 6.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .hull_fit import _basis_funs, _find_span
from .hull_model import HullModel, SurfacePatch
from .intersections import (
    _EPS_CROSS,
    _EPS_DROP,
    _EPS_ON_PLANE,
    CutCurve,
    CutPlane,
    _chain_segments,
    _finalize,
    _orient_chains,
)
from .spec import SpecValidationError

__all__ = [
    "ModelMesh",
    "assemble_model_mesh",
    "cut_model_all",
    "cut_model_plane",
    "model_mesh_volume",
    "patch_evaluation_data",
    "rational_surface_grid",
]

#: position-stitching tolerance for cross-patch chain keys (in the
#: mesh's AS-MODELLED units).  Adjacent CAD patches that share an edge
#: reproduce the same crossing points to far below this; two DISTINCT
#: hull features never sit this close, so wrong merges cannot happen.
_KEY_ROUND = 1e-6

#: vertex dedup tolerance for the watertightness check (same units)
_VERT_ROUND = 1e-6


# ---------------------------------------------------------------------------
# in-package rational surface evaluation (geomdl 5.4 NURBS workaround)
# ---------------------------------------------------------------------------

def patch_evaluation_data(patch: SurfacePatch):
    """(ctrlpts, weights, knots_u, knots_v, degrees) of one patch.

    Patches imported from IGES carry their evaluation data verbatim
    from the entity (``SurfacePatch.evaluation_data``) — the authoritative
    raw values.  Patches built directly on a geomdl surface extract the
    control net from it (unit weights for the polynomial class; the
    homogeneous fourth slot for NURBS).
    """
    data = getattr(patch, "evaluation_data", None)
    if data is not None:
        ctrl, weights, ku, kv, (pu, pv) = data
        return (np.asarray(ctrl, dtype=float),
                np.asarray(weights, dtype=float),
                np.asarray(ku, dtype=float), np.asarray(kv, dtype=float),
                (int(pu), int(pv)))
    surf = patch.surface
    nu, nv = surf.ctrlpts_size_u, surf.ctrlpts_size_v
    net = np.array([surf.ctrlpts2d[i][j] for i in range(nu)
                    for j in range(nv)], dtype=float).reshape(nu, nv, -1)
    if net.shape[-1] == 4:               # NURBS: homogeneous slot last
        return (net[..., :3].copy(), net[..., 3].copy(),
                np.asarray(surf.knotvector_u, dtype=float),
                np.asarray(surf.knotvector_v, dtype=float),
                (int(surf.degree_u), int(surf.degree_v)))
    return (net, np.ones((nu, nv)),
            np.asarray(surf.knotvector_u, dtype=float),
            np.asarray(surf.knotvector_v, dtype=float),
            (int(surf.degree_u), int(surf.degree_v)))


def rational_surface_grid(ctrl: np.ndarray, weights: np.ndarray,
                          ku: np.ndarray, kv: np.ndarray,
                          pu: int, pv: int,
                          us: np.ndarray, vs: np.ndarray) -> np.ndarray:
    """Evaluate the rational tensor surface on (``us`` x ``vs``).

    Homogeneous de Boor: the weighted control points are summed in 4-D
    (x, y, z, w) and the first three slots divide by the weight sum —
    the classical rational surface definition (Piegl & Tiller eq. 2.5
    applied tensor-wise with the A2.1/A2.2 basis already in-package).
    Works on ANY clamped knot vector (the IGES archive carries raw
    parameter domains like [0, 1895]; no normalisation is required).
    """
    ctrl = np.asarray(ctrl, dtype=float)
    weights = np.asarray(weights, dtype=float)
    ku = np.asarray(ku, dtype=float)
    kv = np.asarray(kv, dtype=float)
    if weights.min() <= 0.0:
        raise SpecValidationError(
            "patch weights", float(weights.min()), "all positive",
            "a rational surface with a non-positive weight is not a "
            "valid point map (the denominator can vanish); the model "
            "refuses rather than emit geometry from a broken basis.")
    out = np.empty((us.size, vs.size, 3))
    for gi, u in enumerate(us):
        spu = _find_span(pu, ku, float(u))
        Nu = _basis_funs(pu, ku, spu, float(u))
        i0 = spu - pu
        for gj, v in enumerate(vs):
            spv = _find_span(pv, kv, float(v))
            Nv = _basis_funs(pv, kv, spv, float(v))
            j0 = spv - pv
            coef = np.outer(Nu, Nv) * weights[i0:i0 + pu + 1,
                                              j0:j0 + pv + 1]
            den = float(coef.sum())
            if den <= 0.0:
                raise SpecValidationError(
                    "patch weights", den, "positive basis-weight sum",
                    "the weighted basis sum vanished at this parameter "
                    "point - the surface cannot be evaluated there.")
            out[gi, gj] = (coef[..., None]
                           * ctrl[i0:i0 + pu + 1, j0:j0 + pv +1]
                           ).sum(axis=(0, 1)) / den
    return out


def _patch_domain(knots: np.ndarray, degree: int) -> tuple[float, float]:
    """The clamped parameter domain of one direction."""
    return float(knots[degree]), float(knots[-degree - 1])


# ---------------------------------------------------------------------------
# model mesh assembly
# ---------------------------------------------------------------------------

@dataclass
class ModelMesh:
    """The assembled full-hull triangle mesh (JSON-free handle).

    ``vertices`` (N, 3) ship coordinates in the model's own units, one
    entry per grid node of every patch IMAGE (a mirrored or offset copy
    of a patch is its own image).  ``triangles`` (T, 3) vertex indices,
    each quad split along its fixed diagonal like the single-skin
    engine — mirrored images carry REVERSED winding so every image's
    normals point the same way out (the divergence-theorem volume of a
    mirrored half must ADD, not cancel).  ``patch_images`` names the
    source patch of every image; ``patch_spans`` carries
    (start, count) per image and ``grid_shapes`` the matching
    (rows, cols) node-grid shapes — stored EXPLICITLY because a
    non-square (nu+1) x (nv+1) grid cannot be recovered from its node
    count (the review round's P0: sqrt-count guessing re-indexed
    non-square grids into silent garbage).
    """

    vertices: np.ndarray
    triangles: np.ndarray
    patch_images: tuple[str, ...]
    patch_spans: tuple[tuple[int, int], ...]   # (start, count) per image
    symmetry: dict
    grid_shapes: tuple[tuple[int, int], ...] = ()   # (rows, cols) per image

    def bounds(self) -> tuple[np.ndarray, np.ndarray]:
        pts = self.vertices
        return pts.min(axis=0), pts.max(axis=0)

    def image_grid(self, index: int) -> tuple[str, np.ndarray]:
        """(name, (rows, cols, 3) grid) of one patch image.

        Shapes come from ``grid_shapes`` (recorded at assembly) — a
        non-square grid is NOT recoverable from its node count.
        """
        name = self.patch_images[index]
        start, count = self.patch_spans[index]
        rows, cols = self.grid_shapes[index]
        return name, self.vertices[start:start + count].reshape(
            rows, cols, 3)


def _patch_grid(patch: SurfacePatch, nu: int, nv: int) -> np.ndarray:
    ctrl, weights, ku, kv, (pu, pv) = patch_evaluation_data(patch)
    du = _patch_domain(ku, pu)
    dv = _patch_domain(kv, pv)
    us = np.linspace(du[0], du[1], nu + 1)
    vs = np.linspace(dv[0], dv[1], nv + 1)
    return rational_surface_grid(ctrl, weights, ku, kv, pu, pv, us, vs)


def assemble_model_mesh(model: HullModel, *, nu: int = 24,
                        nv: int = 24) -> ModelMesh:
    """Evaluate every patch and assemble the FULL-hull mesh.

    Symmetry images per :attr:`HullModel.symmetry`: ``port_starboard``
    adds the y -> -y mirror of every patch (reversed winding);
    ``multihull`` places every patch at ``+y_offset_m`` AND its mirror
    at ``-y_offset_m`` (the catamaran's two demihulls); ``none`` takes
    the patches as modelled.  Grid resolution is per patch; the total
    node count is the sum over images.
    """
    if nu < 2 or nv < 2:
        raise SpecValidationError(
            "mesh resolution", (nu, nv), ">= 2 cells in each direction",
            "a triangle mesh needs at least a 2x2 node grid per patch.")
    patches = model.patches()
    if not patches:
        raise SpecValidationError(
            "hull model", model.name, "at least one patch",
            "an empty model has no surface to mesh.")
    vertices: list[np.ndarray] = []
    tris: list[np.ndarray] = []
    images: list[str] = []
    spans: list[tuple[int, int]] = []
    shapes: list[tuple[int, int]] = []
    offset = 0

    def add_image(name: str, grid: np.ndarray, flip: bool,
                  y_shift: float) -> None:
        nonlocal offset
        g = grid.copy()
        if flip:
            g[..., 1] = -g[..., 1]
        if y_shift:
            g[..., 1] += y_shift
        base = offset
        count = g.shape[0] * g.shape[1]
        vertices.append(g.reshape(-1, 3))
        idx = (base + np.arange(count)).reshape(g.shape[0], g.shape[1])
        if flip:
            # mirrored geometry: flip the y slot AND reverse each
            # triangle's winding, so the image's normals point the same
            # way out as the original's (a plain y-negation mirrors the
            # orientation too; keeping the vertex order would turn the
            # port half inside out and the divergence-theorem volume of
            # the closed assembly would CANCEL to zero - the review
            # round's P0, measured 0.0 on a two-box catamaran)
            t1 = np.stack([idx[1:, :-1], idx[:-1, :-1], idx[1:, 1:]],
                          axis=-1)
            t2 = np.stack([idx[1:, 1:], idx[:-1, :-1], idx[:-1, 1:]],
                          axis=-1)
        else:
            t1 = np.stack([idx[:-1, :-1], idx[1:, :-1], idx[1:, 1:]],
                          axis=-1)
            t2 = np.stack([idx[:-1, :-1], idx[1:, 1:], idx[:-1, 1:]],
                          axis=-1)
        tris.append(np.concatenate([t1.reshape(-1, 3), t2.reshape(-1, 3)]))
        images.append(name)
        spans.append((base, count))
        shapes.append((int(g.shape[0]), int(g.shape[1])))
        offset += count

    mode = model.symmetry.mode
    for p in patches:
        grid = _patch_grid(p, nu, nv)
        if mode == "none":
            add_image(p.name, grid, False, 0.0)
        elif mode == "port_starboard":
            add_image(f"{p.name}@stbd", grid, False, 0.0)
            add_image(f"{p.name}@port", grid, True, 0.0)
        elif mode == "multihull":
            y_off = float(model.symmetry.y_offset_m)
            add_image(f"{p.name}@stbd_demihull", grid, False, y_off)
            add_image(f"{p.name}@port_demihull", grid, True, -y_off)
        else:                                # unreachable (validated spec)
            raise SpecValidationError(
                "symmetry mode", mode, "one of port_starboard/none/"
                "multihull", "unknown assembly rule.")
    return ModelMesh(vertices=np.vstack(vertices),
                     triangles=np.vstack(tris),
                     patch_images=tuple(images),
                     patch_spans=tuple(spans),
                     symmetry=model.symmetry.to_dict(),
                     grid_shapes=tuple(shapes))


# ---------------------------------------------------------------------------
# multi-patch plane cutting
# ---------------------------------------------------------------------------

def _poskey(key_pos: dict, pos: np.ndarray, param: tuple,
            decimals: int = 6) -> tuple:
    """The shared position key of one crossing point (chain glue)."""
    key = ("pos", round(float(pos[0]), decimals),
           round(float(pos[1]), decimals), round(float(pos[2]), decimals))
    if key not in key_pos:
        key_pos[key] = (pos, param)
    return key


def _image_segments(grid: np.ndarray, start: int, plane: CutPlane,
                    g3: np.ndarray, key_pos: dict,
                    key_decimals: int) -> list | None:
    """The per-triangle crossing segments of ONE patch image.

    Returns ``None`` when the plane misses the image entirely.  The
    endpoint keys are position-rounded (shared across images), which
    is what lets the chain walk continue across patch seams.
    """
    F = grid @ g3 + plane.d
    if F.min() > _EPS_ON_PLANE or F.max() < -_EPS_ON_PLANE:
        return None                       # this image is untouched
    nu_p, nv_p = grid.shape[0] - 1, grid.shape[1] - 1
    on = np.abs(F) <= _EPS_ON_PLANE

    def nid(i: int, j: int) -> int:
        return start + i * (nv_p + 1) + j

    def param(k: int) -> tuple:
        i, j = divmod(k - start, nv_p + 1)
        return (start, i / nu_p, j / nv_p)

    def node_key(k: int) -> tuple:
        i, j = divmod(k - start, nv_p + 1)
        return _poskey(key_pos, grid[i, j], param(k), key_decimals)

    def edge_keys(a: int, b: int) -> list:
        ia, ja = divmod(a - start, nv_p + 1)
        ib, jb = divmod(b - start, nv_p + 1)
        fa, fb = float(F[ia, ja]), float(F[ib, jb])
        keys: list = []
        if on[ia, ja]:
            keys.append(node_key(a))
        if on[ib, jb]:
            keys.append(node_key(b))
        if not keys and ((fa < -_EPS_CROSS < fb)
                         or (fb < -_EPS_CROSS < fa)):
            t = fa / (fa - fb)
            keys.append(_poskey(key_pos,
                                grid[ia, ja] + t * (grid[ib, jb]
                                                    - grid[ia, ja]),
                                param(a), key_decimals))
        return keys

    segments: list = []
    for i in range(nu_p):
        for j in range(nv_p):
            for tri in ((nid(i, j), nid(i + 1, j), nid(i + 1, j + 1)),
                        (nid(i, j), nid(i + 1, j + 1), nid(i, j + 1))):
                keys = (edge_keys(tri[0], tri[1])
                        + edge_keys(tri[1], tri[2])
                        + edge_keys(tri[2], tri[0]))
                for nd in tri:
                    ii, jj = divmod(nd - start, nv_p + 1)
                    if on[ii, jj]:
                        keys.append(node_key(nd))
                uniq = list(dict.fromkeys(keys))
                if len(uniq) != 2 or uniq[0] == uniq[1]:
                    continue
                pa, pb = key_pos[uniq[0]][0], key_pos[uniq[1]][0]
                if float(np.linalg.norm(pb - pa)) < _EPS_DROP:
                    continue
                segments.append(tuple(sorted((uniq[0], uniq[1]))))
    return segments


def cut_model_plane(mesh: ModelMesh, plane: CutPlane, *,
                    key_tol: float = _KEY_ROUND) -> list[CutCurve]:
    """Cut one plane against the multi-patch mesh; chains cross patches.

    Every patch image contributes per-triangle segments with
    position-keyed endpoints; adjacent patches that share a boundary
    reproduce the same crossing positions, so the chain walk continues
    across the seam and a waterline over many patches comes out closed.
    ``key_tol`` (mesh units) is the stitching rounding: two crossings
    within it merge into one chain node.  The default 1e-6 suits
    exact-shared-edge assemblies (the split-skin and panel anchors);
    coarse CAD grids with independent seam parameterisations need it
    set to their chord-error scale (measured, declared - see the JBC
    archive notes in VALIDATION.md).  A plane wholly outside the mesh
    refuses with its reachable band; patches the plane misses simply
    contribute nothing (normal for a bulb or skeg patch below the cut).
    """
    key_decimals = max(0, int(round(-np.log10(key_tol))))
    g3 = np.array([plane.a, plane.b, plane.c], dtype=float)
    key_pos: dict = {}
    segments: list = []
    any_node = False

    if mesh.patch_images == ("stitched",) and not mesh.grid_shapes:
        from .hull_stitch import cut_triangle_mesh

        return cut_triangle_mesh(
            mesh.vertices, mesh.triangles, plane, key_tol=key_tol,
        )
    if len(mesh.grid_shapes) != len(mesh.patch_spans):
        raise SpecValidationError(
            "mesh grid shapes", len(mesh.grid_shapes),
            f"{len(mesh.patch_spans)} recorded shapes",
            "the mesh carries no per-image grid shapes (pre-review "
            "mesh or a hand-built one) - rebuild it through "
            "to_model_mesh so the rows/cols are stored explicitly.")
    for (start, count), (rows, cols) in zip(mesh.patch_spans,
                                            mesh.grid_shapes):
        grid = mesh.vertices[start:start + count].reshape(
            rows, cols, 3)
        segs = _image_segments(grid, start, plane, g3, key_pos,
                               key_decimals)
        if segs is not None:
            any_node = True
            segments.extend(segs)
    if not any_node:
        lo_hi = _model_reachable_range(mesh, plane)
        raise SpecValidationError(
            f"{plane.kind} position", plane.value,
            f"reachable band [{lo_hi[0]:.3f}, {lo_hi[1]:.3f}] m",
            "the plane lies wholly outside the assembled model - no "
            "intersection exists; the engine refuses rather than "
            "return an empty curve that reads like a valid cut.")
    segments = sorted(set(segments))
    chains = _chain_segments(segments, key_pos)
    chains = _orient_chains(chains)
    return [_finalize(plane, c) for c in chains]


def _model_reachable_range(mesh: ModelMesh,
                           plane: CutPlane) -> tuple[float, float]:
    lo, hi = mesh.bounds()
    if plane.kind == "station":
        return float(lo[0]), float(hi[0])
    if plane.kind == "buttock":
        return float(lo[1]), float(hi[1])
    if plane.kind == "waterline":
        return float(lo[2]), float(hi[2])
    if abs(plane.c) < 1e-12:
        return -float("inf"), float("inf")
    qa = (plane.b * lo[1] + plane.c * lo[2]) / plane.c
    qb = (plane.b * hi[1] + plane.c * hi[2]) / plane.c
    return (float(min(qa, qb)), float(max(qa, qb)))


def cut_model_all(mesh: ModelMesh,
                  planes: list[CutPlane]) -> list[CutCurve]:
    """Cut every plane against the model mesh (order preserved)."""
    out: list[CutCurve] = []
    for plane in planes:
        out.extend(cut_model_plane(mesh, plane))
    return out


# ---------------------------------------------------------------------------
# watertightness + divergence-theorem volume
# ---------------------------------------------------------------------------

def model_mesh_volume(mesh: ModelMesh, *,
                      vert_tol: float = _VERT_ROUND) -> float:
    """Enclosed volume by the divergence theorem, watertight or refuse.

    Vertices closer than ``vert_tol`` are merged first (imported CAD
    seams coincide far below ship scale); the mesh is watertight when
    every edge is shared by exactly two triangles.  DECLARED
    requirement: adjacent patches must meet at CONFORMING boundaries —
    the same node positions along every shared edge — which holds when
    the assembly is built with matching boundary densities (the box,
    split-skin and catamaran anchors do; a 200x80 box probe whose
    neighbours sample the shared edge at different densities measured
    1680 open edges and was REFUSED, not silently integrated).  The
    divergence sum is SIGNED: a consistently outward-oriented closed
    shell yields the positive enclosed volume, a fully inverted one its
    negation — either magnitude is the volume, but MIXED winding
    cancels and is worthless, which is why the catamaran anchor pins
    the mirrored-winding fix (48.0, not 0.0).
    """
    V = mesh.vertices
    # deterministic vertex dedup by quantised position (a plain dict:
    # np.unique's axis-0 inverse mapping has been version-flaky)
    groups: dict[tuple, int] = {}
    inv = np.empty(V.shape[0], dtype=np.int64)
    reps: list[int] = []
    for k in range(V.shape[0]):
        qkey = (round(float(V[k, 0]) / vert_tol),
                round(float(V[k, 1]) / vert_tol),
                round(float(V[k, 2]) / vert_tol))
        gid = groups.get(qkey)
        if gid is None:
            gid = len(reps)
            groups[qkey] = gid
            reps.append(k)
        inv[k] = gid
    verts = V[np.asarray(reps, dtype=np.int64)]
    tris = inv[mesh.triangles]
    degenerate = (tris[:, 0] == tris[:, 1]) | (tris[:, 1] == tris[:, 2]) \
        | (tris[:, 0] == tris[:, 2])
    tris = tris[~degenerate]
    edges = np.concatenate([tris[:, [0, 1]], tris[:, [1, 2]],
                            tris[:, [2, 0]]])
    edges = np.sort(edges, axis=1)
    uniq, counts = np.unique(edges, axis=0, return_counts=True)
    if counts.max() != 2 or int((counts == 1).sum()):
        n_open = int((counts == 1).sum())
        raise SpecValidationError(
            "mesh watertightness", n_open, "0 open edges (closed hull)",
            "the divergence theorem needs a closed boundary: every "
            "edge shared by exactly two triangles.  This model mesh "
            f"has {n_open} open edge(s) - the patches do not close an "
            "envelope, so no enclosed volume exists to report.")
    a, b, c = verts[tris[:, 0]], verts[tris[:, 1]], verts[tris[:, 2]]
    return abs(float(np.einsum("ij,ij->", np.cross(a, b), c)) / 6.0)
