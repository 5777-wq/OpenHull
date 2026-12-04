"""Multi-patch mesh seam diagnostics, stitching, and watertight repair (Stage 2 closure).

Bridges real CAD surface patch assemblies (adjacent patches with tiny
coordinate drift, non-conforming T-junction subdivisions, narrow slit gaps, or
open planar closures) to downstream plane cutting and divergence-theorem volume
verification without hiding unclosed defects:

1. :func:`diagnose_mesh_seams` inspects open boundary edges, non-manifold edges,
   chained open loops, and narrow cross-seam distances without altering the mesh.
2. :func:`stitch_model_mesh` runs up to four explicitly bounded, declared
   geometric repair stages:
   - spatial vertex welding inside ``weld_tol`` (Union-Find over 27 grid cells);
   - in-plane T-junction splitting inside ``tjunc_tol`` (fixes mismatched
     patch edge subdivisions cleanly with zero geometric drift);
   - narrow slit seam zipping inside ``gap_tol`` (bridges parallel opposite
     open seam edges across small CAD tolerances);
   - optional planar loop capping via 2D ear-clipping (``cap_planar=True``,
     bounded by ``planarity_tol``).
3. :func:`cut_triangle_mesh` slices any general triangle mesh ``(V, T)`` by an
   arbitrary :class:`~openhull.intersections.CutPlane`, reusing the existing
   chain-stitching primitives from :mod:`openhull.intersections`.

Constitution provenance: pure computational geometry (Union-Find welding,
edge splitting, ear-clipping triangulation, divergence theorem) — no empirical
coefficients and no ``AGENTS.md §5`` addition required. Refusals obey ``§6``.
"""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
import math
from typing import TYPE_CHECKING

import numpy as np
from scipy.spatial import cKDTree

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
from .spec import SpecValidationError, require

if TYPE_CHECKING:
    from .hull_mesh import ModelMesh

__all__ = [
    "SeamDiagnosticReport",
    "StitchResult",
    "cut_triangle_mesh",
    "diagnose_mesh_seams",
    "stitch_model_mesh",
]


@dataclass(frozen=True)
class SeamDiagnosticReport:
    """Seam and watertightness summary for one triangle mesh."""

    n_vertices: int
    n_triangles: int
    n_edges: int
    n_open_edges: int
    n_nonmanifold_edges: int
    n_open_loops: int
    watertight: bool
    max_seam_gap: float | None
    median_seam_gap: float | None
    open_loop_lengths: tuple[int, ...]
    suggested_weld_tol: float | None
    notes: tuple[str, ...]

    def to_dict(self) -> dict:
        return {
            "n_vertices": int(self.n_vertices),
            "n_triangles": int(self.n_triangles),
            "n_edges": int(self.n_edges),
            "n_open_edges": int(self.n_open_edges),
            "n_nonmanifold_edges": int(self.n_nonmanifold_edges),
            "n_open_loops": int(self.n_open_loops),
            "watertight": bool(self.watertight),
            "max_seam_gap": (
                float(self.max_seam_gap) if self.max_seam_gap is not None else None
            ),
            "median_seam_gap": (
                float(self.median_seam_gap)
                if self.median_seam_gap is not None else None
            ),
            "open_loop_lengths": list(self.open_loop_lengths),
            "suggested_weld_tol": (
                float(self.suggested_weld_tol)
                if self.suggested_weld_tol is not None else None
            ),
            "notes": list(self.notes),
        }


@dataclass(frozen=True)
class StitchResult:
    """Output mesh plus exact accounting of every stitch action."""

    mesh: "ModelMesh"
    before: SeamDiagnosticReport
    after: SeamDiagnosticReport
    welded_vertices: int
    tjunc_splits: int
    zip_triangles: int
    cap_triangles: int
    dropped_degenerate: int
    max_weld_shift: float
    notes: tuple[str, ...]

    def summary_dict(self) -> dict:
        return {
            "before": self.before.to_dict(),
            "after": self.after.to_dict(),
            "welded_vertices": int(self.welded_vertices),
            "tjunc_splits": int(self.tjunc_splits),
            "zip_triangles": int(self.zip_triangles),
            "cap_triangles": int(self.cap_triangles),
            "dropped_degenerate": int(self.dropped_degenerate),
            "max_weld_shift": float(self.max_weld_shift),
            "notes": list(self.notes),
        }


# ---------------------------------------------------------------------------
# Topology helpers
# ---------------------------------------------------------------------------


def _clean_triangles(tris: np.ndarray) -> tuple[np.ndarray, int]:
    """Drop degenerate (repeated vertex) or duplicate triangles."""
    if tris.size == 0:
        return np.zeros((0, 3), dtype=np.int64), 0
    tris = np.asarray(tris, dtype=np.int64).reshape(-1, 3)
    valid_mask = (
        (tris[:, 0] != tris[:, 1])
        & (tris[:, 1] != tris[:, 2])
        & (tris[:, 0] != tris[:, 2])
    )
    valid = tris[valid_mask]
    dropped = int(tris.shape[0] - valid.shape[0])
    seen: set[tuple[int, int, int]] = set()
    kept: list[np.ndarray] = []
    for row in valid:
        key = tuple(sorted((int(row[0]), int(row[1]), int(row[2]))))
        if key not in seen:
            seen.add(key)
            kept.append(row)
        else:
            dropped += 1
    out = np.vstack(kept) if kept else np.zeros((0, 3), dtype=np.int64)
    return out, dropped


def _edge_stats(
    tris: np.ndarray,
) -> tuple[list[tuple[int, int, int, int]], int, int]:
    """Return ``(open_half_edges, n_total_edges, n_nonmanifold_edges)``.

    Each open half-edge entry is ``(u, v, tri_index, opposite_vertex)``.
    """
    edge_map: dict[tuple[int, int], list[tuple[int, int, int, int]]] = defaultdict(list)
    for ti, row in enumerate(tris):
        a, b, c = int(row[0]), int(row[1]), int(row[2])
        for u, v, opp in ((a, b, c), (b, c, a), (c, a, b)):
            ekey = (u, v) if u < v else (v, u)
            edge_map[ekey].append((u, v, ti, opp))
    open_edges: list[tuple[int, int, int, int]] = []
    n_nonmanifold = 0
    for entries in edge_map.values():
        if len(entries) == 1:
            open_edges.append(entries[0])
        elif len(entries) > 2:
            n_nonmanifold += 1
    return open_edges, len(edge_map), n_nonmanifold


def _chain_open_loops(
    open_edges: list[tuple[int, int, int, int]],
) -> tuple[list[list[int]], list[tuple[int, int]]]:
    """Chain boundary open edges into closed loops and unclosed segments.

    Uses undirected boundary-vertex incidence so CAD patches whose parametric
    ``(u, v)`` normals happen to point opposite ways still chain cleanly around
    every closed geometric hole.
    """
    if not open_edges:
        return [], []
    adj: dict[int, list[tuple[int, int]]] = defaultdict(list)
    for eid, (u, v, _, _) in enumerate(open_edges):
        adj[u].append((v, eid))
        adj[v].append((u, eid))

    used_eids: set[int] = set()
    loops: list[list[int]] = []
    unclosed: list[tuple[int, int]] = []
    for start_eid, (u0, v0, _, _) in enumerate(open_edges):
        if start_eid in used_eids:
            continue
        used_eids.add(start_eid)
        cur = [u0, v0]
        head = v0
        closed = False
        for _ in range(len(open_edges) + 2):
            nxts = [(w, eid) for w, eid in adj.get(head, ()) if eid not in used_eids]
            if not nxts:
                break
            # Prefer immediately closing back to start if available
            close_hit = next(((w, eid) for w, eid in nxts if w == cur[0]), None)
            nxt, next_eid = close_hit if close_hit is not None else nxts[0]
            used_eids.add(next_eid)
            if nxt == cur[0]:
                closed = True
                break
            cur.append(nxt)
            head = nxt
        if closed and len(cur) >= 3:
            loops.append(cur)
        else:
            # Also extend backward from u0 in case start_eid sat inside an open chain
            tail = cur[0]
            rev_prefix: list[int] = []
            for _ in range(len(open_edges) + 2):
                prevs = [(w, eid) for w, eid in adj.get(tail, ()) if eid not in used_eids]
                if not prevs:
                    break
                close_hit = next(((w, eid) for w, eid in prevs if w == head), None)
                prv, prev_eid = close_hit if close_hit is not None else prevs[0]
                used_eids.add(prev_eid)
                if prv == head:
                    closed = True
                    break
                rev_prefix.append(prv)
                tail = prv
            full = list(reversed(rev_prefix)) + cur
            if closed and len(full) >= 3:
                loops.append(full)
            else:
                for a, b in zip(full, full[1:]):
                    unclosed.append((a, b))
    return loops, unclosed


# ---------------------------------------------------------------------------
# Stage 1: Spatial vertex welding (deterministic 27-neighbor hash Union-Find)
# ---------------------------------------------------------------------------


def _weld_vertices(
    verts: np.ndarray, tris: np.ndarray, tol: float,
) -> tuple[np.ndarray, np.ndarray, int, float]:
    n = verts.shape[0]
    if n == 0 or tol <= 0.0:
        clean_t, _ = _clean_triangles(tris)
        return verts.copy(), clean_t, 0, 0.0

    # Non-transitive greedy cKDTree ball clustering guarantees cluster radius <= tol
    # (prevents transitive chain collapse across fine curved NURBS strips).
    tree = cKDTree(verts)
    neighbors = tree.query_ball_point(verts, r=float(tol))
    assigned = np.full(n, -1, dtype=np.int64)
    clusters: list[list[int]] = []
    for seed in range(n):
        if assigned[seed] >= 0:
            continue
        cid = len(clusters)
        members = [m for m in neighbors[seed] if assigned[m] < 0]
        if not members:
            members = [seed]
        for m in members:
            assigned[m] = cid
        clusters.append(members)

    new_verts = np.empty((len(clusters), 3), dtype=float)
    remap = np.empty(n, dtype=np.int64)
    max_shift = 0.0
    for new_id, members in enumerate(clusters):
        pts = verts[members]
        center = pts.mean(axis=0) if len(members) > 1 else pts[0]
        new_verts[new_id] = center
        if len(members) > 1:
            shifts = np.linalg.norm(pts - center, axis=1)
            smax = float(shifts.max())
            if smax > max_shift:
                max_shift = smax
        for m in members:
            remap[m] = new_id

    remapped_t, _ = _clean_triangles(remap[tris])
    welded_count = n - len(clusters)
    return new_verts, remapped_t, welded_count, max_shift


# ---------------------------------------------------------------------------
# Stage 2: Conforming T-junction edge splitting
# ---------------------------------------------------------------------------


def _edge_multiplicities(tris: np.ndarray) -> dict[tuple[int, int], int]:
    counts: dict[tuple[int, int], int] = defaultdict(int)
    for row in tris:
        a, b, c = int(row[0]), int(row[1]), int(row[2])
        for u, v in ((a, b), (b, c), (c, a)):
            counts[(u, v) if u < v else (v, u)] += 1
    return counts


def _split_t_junctions(
    verts: np.ndarray, tris: np.ndarray, tol: float, max_passes: int = 6,
) -> tuple[np.ndarray, int]:
    cur_t = tris.copy()
    total_splits = 0
    for _ in range(max_passes):
        open_edges, _, _ = _edge_stats(cur_t)
        if not open_edges:
            break
        edge_counts = _edge_multiplicities(cur_t)
        open_verts = np.array(
            sorted({u for u, v, _, _ in open_edges} | {v for u, v, _, _ in open_edges}),
            dtype=np.int64,
        )
        if open_verts.size == 0:
            break
        pts_ov = verts[open_verts]
        order = np.argsort(pts_ov[:, 0])
        ov_sorted = open_verts[order]
        ov_pts = pts_ov[order]
        ov_x = ov_pts[:, 0]

        split_by_tri: dict[int, tuple[int, int, int, list[int]]] = {}
        live_counts: dict[tuple[int, int], int] = dict(edge_counts)
        for u, v, ti, opp in open_edges:
            if ti in split_by_tri:
                continue  # one edge per triangle per pass keeps topology simple
            pa, pb = verts[u], verts[v]
            ab = pb - pa
            len2 = float(np.dot(ab, ab))
            if len2 <= 1e-24:
                continue
            lo_x = min(float(pa[0]), float(pb[0])) - tol
            hi_x = max(float(pa[0]), float(pb[0])) + tol
            i0 = int(np.searchsorted(ov_x, lo_x, side="left"))
            i1 = int(np.searchsorted(ov_x, hi_x, side="right"))
            if i1 <= i0:
                continue
            cand_pts = ov_pts[i0:i1]
            cand_ids = ov_sorted[i0:i1]
            lo_y = min(float(pa[1]), float(pb[1])) - tol
            hi_y = max(float(pa[1]), float(pb[1])) + tol
            lo_z = min(float(pa[2]), float(pb[2])) - tol
            hi_z = max(float(pa[2]), float(pb[2])) + tol
            in_box = (
                (cand_pts[:, 1] >= lo_y) & (cand_pts[:, 1] <= hi_y)
                & (cand_pts[:, 2] >= lo_z) & (cand_pts[:, 2] <= hi_z)
            )
            hits: list[tuple[float, int]] = []
            for p_cand, vid_np in zip(cand_pts[in_box], cand_ids[in_box]):
                vid = int(vid_np)
                if vid in (u, v, opp):
                    continue
                t = float(np.dot(p_cand - pa, ab)) / len2
                if not (1e-5 < t < 1.0 - 1e-5):
                    continue
                proj = pa + t * ab
                if float(np.linalg.norm(p_cand - proj)) <= tol:
                    hits.append((t, vid))
            if hits:
                hits.sort(key=lambda item: item[0])
                chain_mids = [vid for _t, vid in hits]
                chain = [u, *chain_mids, v]
                # Exact edge-multiplicity delta check: never allow any edge count > 2.
                delta: dict[tuple[int, int], int] = defaultdict(int)
                for ea, eb in ((u, v), (v, opp), (opp, u)):
                    delta[(ea, eb) if ea < eb else (eb, ea)] -= 1
                for a, b in zip(chain, chain[1:]):
                    for ea, eb in ((a, b), (b, opp), (opp, a)):
                        delta[(ea, eb) if ea < eb else (eb, ea)] += 1
                if any(live_counts.get(ek, 0) + dc > 2 for ek, dc in delta.items()):
                    continue
                for ek, dc in delta.items():
                    live_counts[ek] = live_counts.get(ek, 0) + dc
                split_by_tri[ti] = (u, v, opp, chain_mids)

        if not split_by_tri:
            break

        next_tris: list[np.ndarray] = []
        for ti, row in enumerate(cur_t):
            spec = split_by_tri.get(ti)
            if spec is None:
                next_tris.append(row)
                continue
            u, v, opp, mids = spec
            chain = [u, *mids, v]
            for a, b in zip(chain, chain[1:]):
                next_tris.append(np.array([a, b, opp], dtype=np.int64))
            total_splits += len(mids)
        cur_t, _ = _clean_triangles(np.vstack(next_tris))

    return cur_t, total_splits


# ---------------------------------------------------------------------------
# Stage 3: Narrow slit seam zipping
# ---------------------------------------------------------------------------


def _pair_distance(
    p0: np.ndarray, p1: np.ndarray, q0: np.ndarray, q1: np.ndarray,
) -> tuple[float, bool]:
    """Return ``(max_endpoint_dist, reverse_q)`` aligning segment q to p."""
    d_same = max(float(np.linalg.norm(p0 - q0)), float(np.linalg.norm(p1 - q1)))
    d_rev = max(float(np.linalg.norm(p0 - q1)), float(np.linalg.norm(p1 - q0)))
    if d_rev <= d_same:
        return d_rev, True
    return d_same, False


def _zip_narrow_seams(
    verts: np.ndarray, tris: np.ndarray, gap_tol: float,
) -> tuple[np.ndarray, int]:
    if gap_tol <= 0.0:
        return tris, 0
    open_edges, _, _ = _edge_stats(tris)
    n_open = len(open_edges)
    if n_open < 2:
        return tris, 0

    edge_counts = _edge_multiplicities(tris)
    open_by_vert: dict[int, list[int]] = defaultdict(list)
    for idx, (u, v, _, _) in enumerate(open_edges):
        open_by_vert[u].append(idx)
        open_by_vert[v].append(idx)

    ov_ids = np.array(sorted(open_by_vert), dtype=np.int64)
    ov_pos = {int(vid): pos for pos, vid in enumerate(ov_ids)}
    tree = cKDTree(verts[ov_ids])
    nearby = tree.query_ball_point(verts[ov_ids], r=float(gap_tol) * 1.0001)

    candidates: list[tuple[float, int, int, bool]] = []
    seen_pairs: set[tuple[int, int]] = set()
    for i_orig, (u1, v1, ti1, _) in enumerate(open_edges):
        p0, p1 = verts[u1], verts[v1]
        cand_edges: set[int] = set()
        for w_pos in nearby[ov_pos[u1]]:
            cand_edges.update(open_by_vert[int(ov_ids[w_pos])])
        for j_orig in cand_edges:
            if j_orig <= i_orig:
                continue
            pair_key = (i_orig, j_orig)
            if pair_key in seen_pairs:
                continue
            seen_pairs.add(pair_key)
            u2, v2, ti2, _ = open_edges[j_orig]
            if ti1 == ti2:
                continue
            dist, rev = _pair_distance(p0, p1, verts[u2], verts[v2])
            if dist <= gap_tol:
                candidates.append((dist, i_orig, j_orig, rev))

    candidates.sort(key=lambda item: item[0])
    used: set[int] = set()
    added: list[tuple[int, int, int]] = []
    for _dist, i_e, j_e, rev in candidates:
        if i_e in used or j_e in used:
            continue
        u1, v1, _, _ = open_edges[i_e]
        u2, v2, _, _ = open_edges[j_e]
        q0, q1 = (v2, u2) if rev else (u2, v2)
        if len({u1, v1, q0, q1}) < 3:
            continue
        if u1 == q0:
            new_tris = [(v1, u1, q1)]
        elif v1 == q1:
            new_tris = [(v1, u1, q0)]
        else:
            d_diag1 = float(np.linalg.norm(verts[v1] - verts[q0]))
            d_diag2 = float(np.linalg.norm(verts[u1] - verts[q1]))
            if d_diag1 <= d_diag2:
                new_tris = [(v1, u1, q0), (v1, q0, q1)]
            else:
                new_tris = [(v1, u1, q1), (u1, q0, q1)]

        # Never create a non-manifold edge (>2 incident faces) when zipping seams.
        temp_add: dict[tuple[int, int], int] = defaultdict(int)
        for ta, tb, tc in new_tris:
            for ea, eb in ((ta, tb), (tb, tc), (tc, ta)):
                ek = (ea, eb) if ea < eb else (eb, ea)
                temp_add[ek] += 1
        if any(edge_counts[ek] + dc > 2 for ek, dc in temp_add.items()):
            continue

        used.add(i_e)
        used.add(j_e)
        for ek, dc in temp_add.items():
            edge_counts[ek] += dc
        added.extend(new_tris)

    if not added:
        return tris, 0
    combined = np.vstack([tris, np.asarray(added, dtype=np.int64)])
    cleaned, _ = _clean_triangles(combined)
    return cleaned, int(cleaned.shape[0] - tris.shape[0])


# ---------------------------------------------------------------------------
# Stage 4: Planar hole capping via 2D ear clipping
# ---------------------------------------------------------------------------


def _polygon_area_2d(pts: np.ndarray) -> float:
    x = pts[:, 0]
    y = pts[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y))


def _ear_clip_loop(
    verts: np.ndarray, loop: list[int], planarity_tol: float,
) -> list[tuple[int, int, int]]:
    if len(loop) < 3:
        return []
    pts = verts[loop]
    center = pts.mean(axis=0)
    shifted = np.vstack([pts, pts[:1]])
    newell = np.cross(shifted[:-1] - shifted[1:], shifted[:-1] + shifted[1:]).sum(axis=0)
    norm_len = float(np.linalg.norm(newell))
    if norm_len <= 1e-12:
        return []
    n_hat = newell / norm_len
    if float(np.abs((pts - center) @ n_hat).max()) > planarity_tol:
        return []

    # Orthonormal 2D basis in the loop's plane; preserve opposite half-edge
    # orientation relative to existing shell edges (reverse loop for cap faces).
    ref = np.array([1.0, 0.0, 0.0]) if abs(float(n_hat[0])) < 0.8 else np.array([0.0, 1.0, 0.0])
    e1 = ref - float(np.dot(ref, n_hat)) * n_hat
    e1 /= float(np.linalg.norm(e1))
    e2 = np.cross(n_hat, e1)

    poly3 = pts[::-1]
    ids = list(reversed(loop))
    pts2 = np.column_stack([(poly3 - center) @ e1, (poly3 - center) @ e2])
    if _polygon_area_2d(pts2) < 0.0:
        pts2 = pts2[::-1]
        ids = list(reversed(ids))

    if len(ids) == 3:
        return [(ids[0], ids[1], ids[2])]

    avail = list(range(len(ids)))
    tris_out: list[tuple[int, int, int]] = []
    guard = 0
    while len(avail) > 3 and guard < len(ids) * len(ids):
        guard += 1
        clipped = False
        m = len(avail)
        rem_pts = pts2[avail]
        for k in range(m):
            ia = avail[(k - 1) % m]
            ib = avail[k]
            ic = avail[(k + 1) % m]
            a, b, c = pts2[ia], pts2[ib], pts2[ic]
            cross = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
            if cross <= 1e-12:
                continue
            d1 = (rem_pts[:, 0] - b[0]) * (a[1] - b[1]) - (a[0] - b[0]) * (rem_pts[:, 1] - b[1])
            d2 = (rem_pts[:, 0] - c[0]) * (b[1] - c[1]) - (b[0] - c[0]) * (rem_pts[:, 1] - c[1])
            d3 = (rem_pts[:, 0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (rem_pts[:, 1] - a[1])
            has_neg = (d1 < -1e-12) | (d2 < -1e-12) | (d3 < -1e-12)
            has_pos = (d1 > 1e-12) | (d2 > 1e-12) | (d3 > 1e-12)
            inside = ~(has_neg & has_pos)
            inside[(k - 1) % m] = False
            inside[k] = False
            inside[(k + 1) % m] = False
            if bool(inside.any()):
                continue
            tris_out.append((ids[ia], ids[ib], ids[ic]))
            del avail[k]
            clipped = True
            break
        if not clipped:
            return []
    if len(avail) == 3:
        tris_out.append((ids[avail[0]], ids[avail[1]], ids[avail[2]]))
    return tris_out


def _cap_planar_loops(
    verts: np.ndarray, tris: np.ndarray, planarity_tol: float,
) -> tuple[np.ndarray, int]:
    open_edges, _, _ = _edge_stats(tris)
    loops, _unclosed = _chain_open_loops(open_edges)
    if not loops:
        return tris, 0
    edge_counts = _edge_multiplicities(tris)
    added: list[tuple[int, int, int]] = []
    for lp in loops:
        cand_tris = _ear_clip_loop(verts, lp, planarity_tol)
        if not cand_tris:
            continue
        delta: dict[tuple[int, int], int] = defaultdict(int)
        for ta, tb, tc in cand_tris:
            for ea, eb in ((ta, tb), (tb, tc), (tc, ta)):
                delta[(ea, eb) if ea < eb else (eb, ea)] += 1
        if any(edge_counts[ek] + dc > 2 for ek, dc in delta.items()):
            continue
        for ek, dc in delta.items():
            edge_counts[ek] += dc
        added.extend(cand_tris)
    if not added:
        return tris, 0
    combined = np.vstack([tris, np.asarray(added, dtype=np.int64)])
    cleaned, _ = _clean_triangles(combined)
    return cleaned, int(cleaned.shape[0] - tris.shape[0])


# ---------------------------------------------------------------------------
# Consistent manifold orientation & public diagnostics / stitching API
# ---------------------------------------------------------------------------


def _orient_manifold_consistently(verts: np.ndarray, tris: np.ndarray) -> np.ndarray:
    """Propagate coherent triangle winding across shared edges and point outward."""
    if tris.size == 0:
        return tris
    out = tris.copy()
    edge_tris: dict[tuple[int, int], list[tuple[int, int, int]]] = defaultdict(list)
    for ti, row in enumerate(out):
        a, b, c = int(row[0]), int(row[1]), int(row[2])
        for u, v in ((a, b), (b, c), (c, a)):
            ek = (u, v) if u < v else (v, u)
            edge_tris[ek].append((ti, u, v))

    visited = [False] * out.shape[0]
    for start in range(out.shape[0]):
        if visited[start]:
            continue
        comp: list[int] = []
        queue = deque([start])
        visited[start] = True
        while queue:
            cur = queue.popleft()
            comp.append(cur)
            row = out[cur]
            a, b, c = int(row[0]), int(row[1]), int(row[2])
            for u, v in ((a, b), (b, c), (c, a)):
                ek = (u, v) if u < v else (v, u)
                for nti, nu, nv in edge_tris[ek]:
                    if visited[nti]:
                        continue
                    # Shared manifold edge in opposite direction => consistent winding
                    if (nu, nv) == (u, v):
                        out[nti] = np.array(
                            [out[nti, 0], out[nti, 2], out[nti, 1]],
                            dtype=np.int64,
                        )
                    visited[nti] = True
                    queue.append(nti)
        ctris = out[comp]
        comp_verts = np.unique(ctris.ravel())
        comp_center = verts[comp_verts].mean(axis=0)
        pa = verts[ctris[:, 0]] - comp_center
        pb = verts[ctris[:, 1]] - comp_center
        pc = verts[ctris[:, 2]] - comp_center
        signed_vol = float(np.einsum("ij,ij->", pa, np.cross(pb, pc)) / 6.0)
        if signed_vol < 0.0:
            out[comp] = out[comp][:, [0, 2, 1]]
    return out


def _estimate_cross_seam_gaps(
    verts: np.ndarray, open_edges: list[tuple[int, int, int, int]],
    probe_tol: float,
) -> tuple[float | None, float | None]:
    n_open = len(open_edges)
    if n_open < 2:
        return None, None
    mids = np.array(
        [0.5 * (verts[u] + verts[v]) for u, v, _, _ in open_edges], dtype=float,
    )
    tree = cKDTree(mids)
    k_cand = min(12, n_open)
    _dists, nbrs = tree.query(
        mids, k=k_cand, distance_upper_bound=float(probe_tol) + 1e-12,
    )
    if k_cand == 1:
        nbrs = nbrs[:, None]
    gaps: list[float] = []
    for i_e, (u1, v1, ti1, _) in enumerate(open_edges):
        p0, p1 = verts[u1], verts[v1]
        best = float("inf")
        for j_np in nbrs[i_e]:
            j_e = int(j_np)
            if j_e >= n_open or j_e == i_e:
                continue
            u2, v2, ti2, _ = open_edges[j_e]
            if ti1 == ti2:
                continue
            d, _ = _pair_distance(p0, p1, verts[u2], verts[v2])
            if d < best:
                best = d
        if math.isfinite(best) and best <= probe_tol:
            gaps.append(best)
    if not gaps:
        return None, None
    arr = np.asarray(gaps, dtype=float)
    return float(arr.max()), float(np.median(arr))


def diagnose_mesh_seams(
    mesh: "ModelMesh",
    *,
    weld_tol: float = 1e-6,
    gap_probe_tol: float | None = None,
) -> SeamDiagnosticReport:
    """Measure open edges, boundary loops, and cross-seam gaps on a mesh."""
    require(
        math.isfinite(weld_tol) and weld_tol > 0.0,
        "weld_tol", weld_tol, "finite tol > 0",
        "seam diagnostics require a positive vertex-merging tolerance.",
    )
    V = np.asarray(mesh.vertices, dtype=float)
    T = np.asarray(mesh.triangles, dtype=np.int64)
    wV, wT, _, _ = _weld_vertices(V, T, weld_tol)
    open_edges, n_edges, n_nonmanifold = _edge_stats(wT)
    loops, unclosed = _chain_open_loops(open_edges)

    bounds = wV.max(axis=0) - wV.min(axis=0) if wV.size else np.zeros(3)
    diag = float(np.linalg.norm(bounds))
    probe = float(gap_probe_tol) if gap_probe_tol is not None else max(diag * 0.05, weld_tol * 100.0)
    max_gap, med_gap = _estimate_cross_seam_gaps(wV, open_edges, probe)

    watertight = (len(open_edges) == 0) and (n_nonmanifold == 0) and wT.size > 0
    notes: list[str] = []
    if watertight:
        notes.append("every triangle edge is shared by exactly two faces (watertight manifold).")
    else:
        notes.append(f"{len(open_edges)} open boundary edge(s) across {len(loops)} closed loop(s).")
        if unclosed:
            notes.append(f"{len(unclosed)} open boundary segment(s) terminate at open endpoints.")
        if n_nonmanifold:
            notes.append(f"{n_nonmanifold} non-manifold edge(s) shared by >2 triangles.")
        if max_gap is not None:
            notes.append(
                f"detected nearby cross-seam pairs (median {med_gap:.4g}, max {max_gap:.4g} in mesh units)."
            )

    suggested = (
        max(float(weld_tol), float(max_gap) * 1.1)
        if max_gap is not None and max_gap > 0.0 else None
    )
    return SeamDiagnosticReport(
        n_vertices=int(wV.shape[0]),
        n_triangles=int(wT.shape[0]),
        n_edges=int(n_edges),
        n_open_edges=int(len(open_edges)),
        n_nonmanifold_edges=int(n_nonmanifold),
        n_open_loops=int(len(loops)),
        watertight=watertight,
        max_seam_gap=max_gap,
        median_seam_gap=med_gap,
        open_loop_lengths=tuple(len(lp) for lp in loops),
        suggested_weld_tol=suggested,
        notes=tuple(notes),
    )


def stitch_model_mesh(
    mesh: "ModelMesh",
    *,
    weld_tol: float = 1e-5,
    tjunc_tol: float | None = None,
    gap_tol: float = 0.0,
    cap_planar: bool = False,
    planarity_tol: float = 1e-3,
) -> StitchResult:
    """Repair multi-patch seams (weld -> T-junction split -> zip -> cap)."""
    from .hull_mesh import ModelMesh

    require(
        math.isfinite(weld_tol) and weld_tol > 0.0,
        "weld_tol", weld_tol, "finite tol > 0",
        "vertex welding requires a positive spatial tolerance.",
    )
    tj_tol = float(weld_tol) if tjunc_tol is None else float(tjunc_tol)
    require(
        math.isfinite(tj_tol) and tj_tol > 0.0,
        "tjunc_tol", tj_tol, "finite tol > 0",
        "T-junction splitting requires a positive edge distance tolerance.",
    )
    require(
        math.isfinite(gap_tol) and gap_tol >= 0.0,
        "gap_tol", gap_tol, "finite gap_tol >= 0",
        "seam zip tolerance cannot be negative.",
    )
    require(
        math.isfinite(planarity_tol) and planarity_tol > 0.0,
        "planarity_tol", planarity_tol, "finite tol > 0",
        "planar loop capping requires a positive flatness bound.",
    )

    V0 = np.asarray(mesh.vertices, dtype=float)
    T0 = np.asarray(mesh.triangles, dtype=np.int64)
    require(
        V0.ndim == 2 and V0.shape[1] == 3 and V0.shape[0] >= 3 and np.isfinite(V0).all(),
        "vertices", tuple(V0.shape), "finite (N, 3) array with N >= 3",
        "a triangle mesh requires valid 3D vertices.",
    )
    require(
        T0.ndim == 2 and T0.shape[1] == 3 and T0.shape[0] >= 1,
        "triangles", tuple(T0.shape), "(T, 3) array with T >= 1",
        "a triangle mesh requires at least one triangle.",
    )

    before = diagnose_mesh_seams(mesh, weld_tol=min(weld_tol, 1e-6))
    wV, wT, welded, max_shift = _weld_vertices(V0, T0, weld_tol)
    wT, dropped = _clean_triangles(wT)
    wT, tj_splits = _split_t_junctions(wV, wT, tj_tol)
    wT, zip_tris = _zip_narrow_seams(wV, wT, gap_tol)
    cap_tris = 0
    if cap_planar:
        wT, cap_tris = _cap_planar_loops(wV, wT, planarity_tol)
    wT = _orient_manifold_consistently(wV, wT)

    stitched = ModelMesh(
        vertices=wV,
        triangles=wT,
        patch_images=("stitched",),
        patch_spans=((0, int(wV.shape[0])),),
        symmetry=dict(mesh.symmetry),
        grid_shapes=(),
    )
    after = diagnose_mesh_seams(stitched, weld_tol=min(weld_tol, 1e-6))
    notes = [
        f"welded {welded} duplicate seam vertices (max shift {max_shift:.3e})",
        f"split {tj_splits} non-conforming T-junction edge attachments",
        f"zipped {zip_tris} seam-bridging triangles (gap_tol={gap_tol:.4g})",
    ]
    if cap_planar:
        notes.append(f"added {cap_tris} planar hole-cap triangles")
    return StitchResult(
        mesh=stitched,
        before=before,
        after=after,
        welded_vertices=welded,
        tjunc_splits=tj_splits,
        zip_triangles=zip_tris,
        cap_triangles=cap_tris,
        dropped_degenerate=dropped,
        max_weld_shift=max_shift,
        notes=tuple(notes),
    )


# ---------------------------------------------------------------------------
# General triangle-mesh slicing (post-stitch plane cuts)
# ---------------------------------------------------------------------------


def cut_triangle_mesh(
    vertices: np.ndarray,
    triangles: np.ndarray,
    plane: CutPlane,
    *,
    key_tol: float = 1e-6,
) -> list[CutCurve]:
    """Slice an unstructured triangle mesh by ``plane`` and chain intersections."""
    V = np.asarray(vertices, dtype=float)
    T = np.asarray(triangles, dtype=np.int64)
    g3 = np.array([plane.a, plane.b, plane.c], dtype=float)
    F = V @ g3 + plane.d
    if float(F.min()) > _EPS_ON_PLANE or float(F.max()) < -_EPS_ON_PLANE:
        raise SpecValidationError(
            f"{plane.kind} position", plane.value, "plane intersecting the mesh",
            "the requested plane lies wholly outside the triangle mesh bounds.",
        )

    decimals = max(0, int(round(-math.log10(max(key_tol, 1e-12)))))
    key_pos: dict[tuple, tuple[np.ndarray, tuple]] = {}

    def poskey(pos: np.ndarray) -> tuple:
        key = (
            "pos",
            round(float(pos[0]), decimals),
            round(float(pos[1]), decimals),
            round(float(pos[2]), decimals),
        )
        if key not in key_pos:
            key_pos[key] = (pos, (0, 0.0, 0.0))
        return key

    fa = F[T[:, 0]]
    fb = F[T[:, 1]]
    fc = F[T[:, 2]]
    active = ~(
        ((fa > _EPS_ON_PLANE) & (fb > _EPS_ON_PLANE) & (fc > _EPS_ON_PLANE))
        | ((fa < -_EPS_ON_PLANE) & (fb < -_EPS_ON_PLANE) & (fc < -_EPS_ON_PLANE))
    )
    cand = T[active]
    segments: list[tuple] = []
    for row in cand:
        keys: list[tuple] = []
        a, b, c = int(row[0]), int(row[1]), int(row[2])
        for vid in (a, b, c):
            if abs(float(F[vid])) <= _EPS_ON_PLANE:
                keys.append(poskey(V[vid]))
        for u, v in ((a, b), (b, c), (c, a)):
            fu, fv = float(F[u]), float(F[v])
            if abs(fu) <= _EPS_ON_PLANE or abs(fv) <= _EPS_ON_PLANE:
                continue
            if (fu < -_EPS_CROSS < fv) or (fv < -_EPS_CROSS < fu):
                t = fu / (fu - fv)
                keys.append(poskey(V[u] + t * (V[v] - V[u])))
        uniq = list(dict.fromkeys(keys))
        if len(uniq) != 2 or uniq[0] == uniq[1]:
            continue
        pa, pb = key_pos[uniq[0]][0], key_pos[uniq[1]][0]
        if float(np.linalg.norm(pb - pa)) < _EPS_DROP:
            continue
        segments.append(tuple(sorted((uniq[0], uniq[1]))))

    if not segments:
        raise SpecValidationError(
            f"{plane.kind} position", plane.value, "non-empty intersection",
            "the plane grazes vertices/bounds without producing interior cut segments.",
        )
    chains = _chain_segments(sorted(set(segments)), key_pos)
    chains = _orient_chains(chains)
    return [_finalize(plane, c) for c in chains]
