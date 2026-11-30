"""Trimmed waterlines, waterplane particulars and displacement at an
attitude (trimmed-waterplane upgrade, approved 2026-11-27).

A ship rarely floats upright: at a given midship draft and trim the
waterplane is a TILTED plane and the waterline is its true
intersection with the hull.  This module makes that plane the input:

- ``attitude_plane`` builds the plane from an :class:`Attitude`
  (z = T_mid + (x - x_mid)·tan(theta), heel refused in this increment);
- ``waterline_at_attitude`` cuts it with the intersection engine
  (mirror pass) and requires ONE closed loop - an open waterline means
  the tilted plane leaves the tabulated span through a deck edge or
  the hull bottom, which the domain guard refuses (with the offending
  open ends reported);
- ``waterplane_properties`` evaluates area / centres of flotation /
  transverse and longitudinal inertias from the closed loop as a planar
  polygon in the waterplane's own frame;
- ``buoyancy_at_attitude`` computes displacement volume, LCB and VCB
  by TWO independent paths and refuses unless they agree:
    * sectional (path 1) - per-station sections clipped by the
      per-station horizontal waterline, shoelace areas and centroids,
      Simpson along x;
    * mesh-clip (path 2) - the closed hull polyhedron (skin + mirror +
      transom, stem and baseline-tangent closure faces) clipped against
      the plane; submerged pieces plus the waterplane cap accumulate as
      signed tetrahedra (divergence theorem).

Constitution provenance (AGENTS.md section 5, entry 2026-11-27): the
polygon formulas are the polygonal form of the ALREADY-WHITELISTED
Ship Theory ch. 2 integrands; the signed-tetrahedron accumulation is
elementary vector calculus (classical lineage cited: Mirtich 1996);
the sectional path reuses the whitelisted Simpson's first
rule.  Reuses the whitelisted geomdl skin and the intersection engine;
feeds no default chain and touches no existing module.

SIGN CONVENTION (declared deviation, flagged R4): trim_deg > 0 = trim
BY THE BOW (fore draft deeper) - consistent with
``stability.floating_position`` (task 1.5, trim = fore - aft, positive
by the bow).  The illustrative plane in the originally proposed
sign-convention entry carries the opposite sign to
its own "positive by the bow" note; the implementation follows the
note.  Plane coefficients: a = -tan(theta), b = -tan(phi), c = 1,
d = x_mid·tan(theta) - T_mid.

Declared approximations: the trim band is |trim| <= 3 deg (small-angle
convention, ch. 3/4); each closure face is fanned from its loop
centroid with a star-shape sanity check (Newell normal vs the face's
outward axis) - a mis-oriented fan refuses rather than distorts; the
waterplane frame's e2 axis equals ship y EXACTLY here because the
plane normal lies in the x-z plane (heel = 0 enforced upstream), so
the transverse inertia about the centreline needs no axis shift.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Sequence

import numpy as np

from .intersections import CutCurve, CutPlane, SkinMesh, cut_plane
from .spec import SpecValidationError

__all__ = [
    "Attitude",
    "BuoyancyAtAttitude",
    "TRIM_BAND_DEG",
    "WaterplaneAtAttitude",
    "attitude_plane",
    "buoyancy_at_attitude",
    "buoyancy_mesh_clip",
    "buoyancy_sectional",
    "waterline_at_attitude",
    "waterplane_properties",
]

#: small-angle trim band (AGENTS.md section 5 entry 2026-11-27; the
#: downstream MTC-style formulas assume small inclinations)
TRIM_BAND_DEG = 3.0

#: the two paths must agree to this relative volume difference or the
#: engine refuses (declared discipline: rather refuse than hand over
#: an untrustworthy number)
CROSSCHECK_REL_DIFF = 1e-3


# ---------------------------------------------------------------------------
# containers
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Attitude:
    """A floating attitude: midship draft + trim + heel.

    ``trim_deg`` > 0 = trim BY THE BOW (fore draft deeper) - see the
    module docstring for the declared sign deviation.  This increment
    accepts ``heel_deg`` = 0 only (heeling is gz_curve's territory).
    """

    draft_mid_m: float
    trim_deg: float
    heel_deg: float = 0.0

    def to_dict(self) -> dict:
        return {
            "draft_mid_m": float(self.draft_mid_m),
            "trim_deg": float(self.trim_deg),
            "heel_deg": float(self.heel_deg),
        }


@dataclass(frozen=True)
class WaterplaneAtAttitude:
    """Waterplane particulars measured in the tilted waterplane itself.

    ``ix_m4`` is the transverse inertia about the SHIP CENTRELINE,
    ``iy_m4`` the longitudinal inertia about the axis through the
    centre of flotation (parallel-axis ready).  ``lcf_m`` is from the
    AP (ship x of the centroid), ``tcf_m`` the transverse centre (0 by
    symmetry within numeric noise).
    """

    area_m2: float
    lcf_m: float
    tcf_m: float
    ix_m4: float
    iy_m4: float

    def to_dict(self) -> dict:
        return {
            "area_m2": float(self.area_m2),
            "lcf_m": float(self.lcf_m),
            "tcf_m": float(self.tcf_m),
            "ix_m4": float(self.ix_m4),
            "iy_m4": float(self.iy_m4),
        }


@dataclass(frozen=True)
class BuoyancyAtAttitude:
    """Displacement volume and centres at an attitude, two-path checked.

    ``sectional`` / ``mesh_clip`` carry each path's own dict (gradient,
    lcb, vcb and path-specific audit fields); ``volume_rel_diff`` is
    the cross-check figure the gate acts on.
    """

    volume_m3: float
    lcb_m: float
    vcb_m: float
    sectional: dict
    mesh_clip: dict
    volume_rel_diff: float

    def to_dict(self) -> dict:
        return {
            "volume_m3": float(self.volume_m3),
            "lcb_m": float(self.lcb_m),
            "vcb_m": float(self.vcb_m),
            "sectional": dict(self.sectional),
            "mesh_clip": dict(self.mesh_clip),
            "volume_rel_diff": float(self.volume_rel_diff),
        }


# ---------------------------------------------------------------------------
# plane construction and guards
# ---------------------------------------------------------------------------

def attitude_plane(att: Attitude, *, x_mid_m: float,
                   top_draft_m: float | None = None,
                   trim_band_deg: float | None = None,
                   allow_heel: bool = False) -> CutPlane:
    """The tilted waterplane as an intersection-engine :class:`CutPlane`.

    z = T_mid + (x - x_mid)·tan(trim) + y·tan(heel); coefficients
    a = -tan(trim), b = -tan(heel), c = 1, d = x_mid·tan(trim) - T_mid.
    With ``top_draft_m`` given, the draft is guarded against the
    tabulated span first.

    Declared bands, default unchanged: |trim| <= 3 deg and heel == 0
    for THIS module's small-angle quantities.  Stage 3's B2 balance
    (``openhull.b2``) passes ``trim_band_deg`` / ``allow_heel`` to run
    the same general-plane machinery over arbitrary attitudes — the
    caller then owns the wall-sided/large-angle declarations.
    """
    band = TRIM_BAND_DEG if trim_band_deg is None else float(trim_band_deg)
    if not allow_heel and att.heel_deg != 0.0:
        raise SpecValidationError(
            "heel_deg", att.heel_deg, "0 (upright) unless allow_heel",
            "heeling changes the waterplane into a heeled plane whose "
            "stability side belongs to gz_curve / the Stage 3 B2 "
            "balance; this module's small-angle quantities refuse it "
            "unless the caller explicitly takes the large-angle "
            "declaration (allow_heel=True).")
    if not np.isfinite(att.trim_deg) or abs(att.trim_deg) > band:
        wording = ("small-angle band" if trim_band_deg is None
                   else "declared band")
        raise SpecValidationError(
            "trim_deg", att.trim_deg,
            f"|trim| <= {band} deg ({wording})",
            "the trial waterline leaves the caller's declared trim "
            "band; the engine refuses instead of extrapolating.")
    if not np.isfinite(att.draft_mid_m) or att.draft_mid_m <= 0:
        raise SpecValidationError(
            "draft_mid_m", att.draft_mid_m, "finite draft > 0",
            "a non-positive midship draft puts the waterplane below the "
            "keel; there is no hull below it to cut.")
    if top_draft_m is not None and att.draft_mid_m > top_draft_m:
        raise SpecValidationError(
            "draft_mid_m", att.draft_mid_m,
            f"<= {top_draft_m:.3f} m (deepest tabulated waterline)",
            "the skin interpolates the tabulated span only; a draft "
            "above the top row has no surface to cut.")
    t = float(np.tan(np.deg2rad(att.trim_deg)))
    return CutPlane(kind="waterline", value=att.draft_mid_m,
                    a=-t, b=-float(np.tan(np.deg2rad(att.heel_deg))),
                    c=1.0, d=x_mid_m * t - att.draft_mid_m,
                    label=(f"ATT T={att.draft_mid_m:.3f} "
                           f"trim={att.trim_deg:+.2f}deg"))


def _validated_plane(mesh: SkinMesh, att: Attitude,
                     x_mid_m: float, **plane_flags) -> CutPlane:
    """attitude_plane with the mesh's tabulated-span guard applied."""
    table = mesh.skin.table
    return attitude_plane(
        att, x_mid_m=x_mid_m,
        top_draft_m=float(np.max(table.waterlines)), **plane_flags)


# ---------------------------------------------------------------------------
# waterline loop (domain guard)
# ---------------------------------------------------------------------------

def waterline_at_attitude(mesh: SkinMesh, att: Attitude, *,
                          x_mid_m: float, **plane_flags) -> CutCurve:
    """The tilted waterline as ONE closed loop (port + starboard).

    The loop closes in one of two legitimate ways: through y = 0 where
    the plane crosses the stem/stern profiles, or ACROSS the transom /
    stem FACES (the straight segment joining the port and starboard
    ends on the x = 0 / x = Lpp hull boundary - a real ship's waterplane
    ends at its transom).  Open ends anywhere ELSE (a deck edge, the
    baseline) mean the plane leaves the tabulated span - refused with
    the offending end positions (trimmed-waterline domain guard).
    """
    plane = _validated_plane(mesh, att, x_mid_m, **plane_flags)
    # mirror pass: cut the y-flipped model with b negated (d keeps the
    # plane's other offsets - flipping d would move z-offsets too)
    curves = cut_plane(mesh, plane, mirror=True)
    if len(curves) == 1 and curves[0].closed:
        return curves[0]
    lpp = float(mesh.skin.table.lpp)
    tol = 1e-6 * lpp
    open_curves = [c for c in curves if not c.closed]
    stranded = [c for c in curves if c.closed]
    ends: list = []

    def on_end_face(p: np.ndarray) -> bool:
        return bool(p[0] <= tol or p[0] >= lpp - tol)

    if (not stranded and open_curves
            and len(open_curves) <= 2
            and all(on_end_face(c.points[0]) and on_end_face(c.points[-1])
                    for c in open_curves)):
        # close across the transom / stem faces.  One open curve = the
        # mirror merge already joined the halves at a y~0 profile; two
        # open curves = the port/starboard halves joined face to face.
        if len(open_curves) == 1:
            c = open_curves[0]
            ring = np.vstack([c.points, c.points[:1]])
            seg = float(np.linalg.norm(c.points[0] - c.points[-1]))
            total = float(c.length_m + seg)
            return replace(c, points=ring, closed=True, length_m=total)
        a, b = open_curves
        if a.points[0, 0] > a.points[-1, 0]:
            a = replace(a, points=a.points[::-1])
        if b.points[0, 0] > b.points[-1, 0]:
            b = replace(b, points=b.points[::-1])
        ring = np.vstack([a.points, b.points[::-1]])
        seg = (float(np.linalg.norm(ring[len(a.points) - 1]
                                    - ring[len(a.points)]))
               + float(np.linalg.norm(ring[-1] - ring[0])))
        return replace(a, points=ring, closed=True,
                       length_m=float(a.length_m + b.length_m + seg))
    for c in curves:
        if not c.closed:
            ends.append({
                "end_stern": [float(v) for v in c.points[0]],
                "end_bow": [float(v) for v in c.points[-1]],
            })
    raise SpecValidationError(
        "attitude domain", att.to_dict(),
        "the tilted waterline must cut the whole hull (one closed loop)",
        f"the waterline leaves the tabulated span with open end(s) at "
        f"{ends} - the tilted plane exits over a deck edge or the hull "
        f"bottom there; reduce |trim| or the midship draft.")


# ---------------------------------------------------------------------------
# waterplane properties (planar polygon in the waterplane frame)
# ---------------------------------------------------------------------------

def _polygon_summary(u: np.ndarray, v: np.ndarray
                     ) -> tuple[float, float, float]:
    """Area, centroid-u, centroid-v of a closed 2D polygon (shoelace)."""
    u2 = np.roll(u, -1)
    v2 = np.roll(v, -1)
    cross = u * v2 - u2 * v
    area = 0.5 * float(cross.sum())
    if abs(area) < 1e-15:
        return 0.0, 0.0, 0.0
    cu = float(((u + u2) * cross).sum() / (6.0 * area))
    cv = float(((v + v2) * cross).sum() / (6.0 * area))
    return area, cu, cv


def waterplane_properties(loop: CutCurve) -> WaterplaneAtAttitude:
    """Area / LCF / TCF / inertias from ONE closed waterline loop.

    The loop is evaluated in an orthonormal frame of the waterplane
    (e1 = in-plane ship-x direction; e2 = ship y EXACTLY here, since
    the trimmed plane's normal lies in the x-z plane with heel = 0
    enforced upstream - so the transverse inertia needs no axis shift).
    ix is about the ship centreline (v measured from y = 0), iy about
    the centre of flotation (parallel axis moved from the frame's u).
    """
    if not loop.closed:
        raise SpecValidationError(
            "waterline loop", loop.label, "a closed loop",
            "waterplane particulars integrate over a closed polygon; an "
            "open waterline cannot close the area integral.")
    pts = np.asarray(loop.points, dtype=float)
    p2 = np.vstack([pts, pts[:1]])
    # plane normal by Newell's method over the closed loop
    n = np.cross(p2[:-1] - p2[1:], p2[:-1] + p2[1:]).sum(axis=0)
    norm = float(np.linalg.norm(n))
    if norm < 1e-12:
        raise SpecValidationError(
            "waterline loop", loop.label, "non-degenerate polygon",
            "the loop's Newell normal vanished; the waterline collapsed.")
    n = n / norm
    if n[2] < 0.0:      # orient the waterplane normal UP (+z) so the
        n = -n          # frame below keeps e2 on the +y side
    # in-plane frame: e1 = ship-x direction projected INTO the plane
    # (drop the component along the normal), e2 = n x e1 completes the
    # right-handed frame (e1 x e2 = n, so the shoelace signed area
    # stays consistent with the loop winding).  For a trimmed plane
    # n = (-tan, 0, 1)/norm, e1 = (cos, 0, sin) of the trim angle and
    # e2 = ship y EXACTLY - the transverse inertia needs no axis shift.
    x_hat = np.array([1.0, 0.0, 0.0])
    e1 = x_hat - float(x_hat @ n) * n
    e1 /= float(np.linalg.norm(e1))
    e2 = np.cross(n, e1)
    u = pts @ e1
    v = pts @ e2
    area, cu, cv = _polygon_summary(u, v)
    u2 = np.roll(u, -1)
    v2 = np.roll(v, -1)
    cross = u * v2 - u2 * v
    ix = float((cross * (v * v + v * v2 + v2 * v2)).sum() / 12.0)
    iy_abs = float((cross * (u * u + u * u2 + u2 * u2)).sum() / 12.0)
    iy = iy_abs - area * cu * cu              # parallel axis to the LCF
    # every loop point lies ON the plane, so the plane offset along n
    # is one constant (averaged for float robustness); the 3D centroid
    # reconstructs from the in-plane coordinates plus that offset -
    # never from pts[0], whose coordinates are NOT the frame origin
    w = float((pts @ n).mean())
    centroid_ship = cu * e1 + cv * e2 + w * n
    return WaterplaneAtAttitude(area_m2=abs(area),
                                lcf_m=float(centroid_ship[0]),
                                tcf_m=float(centroid_ship[1]),
                                ix_m4=abs(ix), iy_m4=abs(iy))


# ---------------------------------------------------------------------------
# path 1: sectional (per-station clip + shoelace + Simpson)
# ---------------------------------------------------------------------------

def _swap_yz(arr: np.ndarray) -> np.ndarray:
    """geomdl embedding (x, height, half-breadth) -> ship (x, y, z)."""
    return arr[..., [0, 2, 1]]


def _section_polygon(mesh: SkinMesh, x_station: float,
                     n_samples: int = 801) -> np.ndarray:
    """The closed (y, z) section polygon at one station: half + mirror."""
    surface = mesh.skin.surface
    u_i = mesh.inv_u.invert(x_station)
    vs = np.union1d(np.linspace(0.0, 1.0, n_samples),
                    np.asarray(mesh.skin.v_nodes, dtype=float))
    vs = vs[np.concatenate([[True], np.diff(vs) > 1e-9])]
    ev = surface.evaluate_list([(float(u_i), float(v)) for v in vs])
    half = _swap_yz(np.array(ev, dtype=float))[:, 1:]   # (y, z), keel->top
    full = np.vstack([half, half[::-1] * np.array([-1.0, 1.0])])
    keep = np.concatenate([[True],
                           (np.abs(np.diff(full[:, 0]))
                            + np.abs(np.diff(full[:, 1]))) > 1e-12])
    return full[keep]


def _clip_below(points: np.ndarray, z_w: float) -> np.ndarray:
    """Sutherland-Hodgman clip of a closed (y, z) polygon to z <= z_w."""
    out: list = []
    n = points.shape[0]
    for k in range(n):
        cur = points[k]
        nxt = points[(k + 1) % n]
        in_cur = cur[1] <= z_w
        in_nxt = nxt[1] <= z_w
        if in_cur:
            out.append(cur)
        if in_cur != in_nxt:
            t = (z_w - cur[1]) / (nxt[1] - cur[1])
            out.append([cur[0] + t * (nxt[0] - cur[0]),
                        cur[1] + t * (nxt[1] - cur[1])])
    return np.array(out) if out else np.zeros((0, 2))


def buoyancy_sectional(mesh: SkinMesh, att: Attitude, *,
                       x_mid_m: float) -> dict:
    """Path 1: per-station clipped sections, shoelace, Simpson along x.

    Returns gradient, LCB (from AP), VCB (above baseline) plus the
    per-station audit arrays.  Upright only: the per-station clip is a
    HORIZONTAL line, so a heeled attitude refuses here (the B2
    balance / mesh-clip path carries heel).
    """
    if att.heel_deg != 0.0:
        raise SpecValidationError(
            "heel_deg", att.heel_deg, "0 (upright) on this path",
            "the sectional path clips each station against a "
            "horizontal waterline; a heeled attitude on this path "
            "would silently mis-integrate - heel belongs to the "
            "mesh-clip path (Stage 3 B2).")
    table = mesh.skin.table
    plane = _validated_plane(mesh, att, x_mid_m)
    t = -plane.a                    # tan(trim), per the sign convention
    xs = np.asarray(table.stations, dtype=float)
    areas = np.zeros(xs.size)
    mom_x = np.zeros(xs.size)
    mom_z = np.zeros(xs.size)
    for i, x_station in enumerate(xs):
        poly = _section_polygon(mesh, float(x_station))
        z_w = att.draft_mid_m + (float(x_station) - x_mid_m) * t
        wet = _clip_below(poly, z_w)
        if wet.shape[0] < 3:
            continue
        area, _cy, cz = _polygon_summary(wet[:, 0], wet[:, 1])
        areas[i] = abs(area)
        mom_x[i] = areas[i] * float(x_station)
        mom_z[i] = areas[i] * cz
    from .hydrostatics import simpson
    h = float(xs[1] - xs[0])
    grad = simpson(areas, h)
    if grad <= 0.0:
        raise SpecValidationError(
            "attitude domain", att.to_dict(), "a submerged hull",
            "the sectional path integrated zero submerged area; the "
            "attitude sits outside the hull's usable span.")
    lcb = float(simpson(mom_x, h) / grad)
    vcb = float(simpson(mom_z, h) / grad)
    return {
        "grad_m3": float(grad),
        "lcb_m": lcb,
        "vcb_m": vcb,
        "stations_m": xs.tolist(),
        "section_areas_m2": areas.tolist(),
        "note": "path 1: per-station shoelace areas, Simpson along x",
    }


# ---------------------------------------------------------------------------
# path 2: closed hull polyhedron, plane clip, signed tetrahedra
# ---------------------------------------------------------------------------

def _hull_registry(mesh: SkinMesh):
    """Vertices + faces (index triples) of the CLOSED hull polyhedron.

    Half skin (windings for +y outward) + the MIRRORED half (vertices
    y-negated; the reflection itself flips the normal to -y outward, so
    the index pattern is reused) + three closure faces fanned from
    their boundary loops (transom at x = 0, stem at x = Lpp, baseline
    tangent strip at v = 0).  Fan orientations are checked globally
    after assembly (the signed volume of a closed, consistently-outward
    polyhedron is positive).
    """
    nu, nv = mesh.nu, mesh.nv
    flat = mesh.points.reshape(-1, 3)

    def nid(i, j):
        return i * (nv + 1) + j

    verts: list = [flat, flat * np.array([1.0, -1.0, 1.0])]
    faces: list = []
    kinds: list = []
    for i in range(nu):
        for j in range(nv):
            faces.append((nid(i, j), nid(i + 1, j + 1), nid(i + 1, j)))
            faces.append((nid(i, j), nid(i, j + 1), nid(i + 1, j + 1)))
            kinds += ["skin", "skin"]
    off = flat.shape[0]           # mirrored block offset
    for i in range(nu):
        for j in range(nv):
            # reflection flips the winding's normal sign, so the
            # mirrored faces swap their last two indices to stay outward
            faces.append((off + nid(i, j), off + nid(i + 1, j),
                          off + nid(i + 1, j + 1)))
            faces.append((off + nid(i, j), off + nid(i + 1, j + 1),
                          off + nid(i, j + 1)))
            kinds += ["mirror", "mirror"]

    def add_loop(half: np.ndarray, kind: str, outward: np.ndarray) -> None:
        ring = np.vstack([half, half[::-1] * np.array([1.0, -1.0, 1.0])])
        # drop only TRUE 3D duplicates: the half+mirror seam repeats the
        # corner (x, y AND z equal); filtering on x/y alone would also
        # swallow the along-z points of the stem/transom columns and
        # collapse those closure fans into degenerate triangles
        keep = np.concatenate(
            [[True],
             (np.abs(np.diff(ring[:, 0])) + np.abs(np.diff(ring[:, 1]))
              + np.abs(np.diff(ring[:, 2]))) > 1e-12])
        ring = ring[keep]
        # orient the ring so its Newell normal matches the face's known
        # outward axis (transom -x / stem +x / baseline -z)
        p2 = np.vstack([ring, ring[:1]])
        nrm = np.cross(p2[:-1] - p2[1:], p2[:-1] + p2[1:]).sum(axis=0)
        if float(nrm @ outward) < 0:
            ring = ring[::-1].copy()
        base = sum(v.shape[0] for v in verts)
        verts.append(ring)
        centre = ring.mean(axis=0)
        verts.append(centre[None, :])
        ci = base + ring.shape[0]
        for k in range(ring.shape[0]):
            faces.append((ci, base + k, base + (k + 1) % ring.shape[0]))
            kinds.append(kind)

    add_loop(mesh.points[0, :, :], "transom", np.array([-1.0, 0.0, 0.0]))
    add_loop(mesh.points[nu, :, :], "stem", np.array([1.0, 0.0, 0.0]))
    add_loop(mesh.points[:, 0, :], "baseline", np.array([0.0, 0.0, -1.0]))
    # deck face: the grid's v = 1 boundary (top waterline row) closes
    # the hull at its tabulated top - outward +z
    add_loop(mesh.points[:, nv, :], "deck", np.array([0.0, 0.0, 1.0]))
    return np.vstack(verts), faces, kinds


def _accumulate(verts: np.ndarray, faces: Sequence | np.ndarray
                ) -> tuple[float, tuple]:
    """Signed-tetrahedron volume/centroid over (already outward) faces."""
    if isinstance(faces, np.ndarray):
        tris = faces
    else:
        if not faces:
            return 0.0, (0.0, 0.0, 0.0)
        tris = np.asarray(faces, dtype=float)
    if tris.size == 0:
        return 0.0, (0.0, 0.0, 0.0)
    p = tris[:, 0, :]
    q = tris[:, 1, :]
    r = tris[:, 2, :]
    vols = np.einsum("ij,ij->i", p, np.cross(q, r)) / 6.0
    total = float(vols.sum())
    if abs(total) < 1e-12:
        return 0.0, (0.0, 0.0, 0.0)
    cent = (vols[:, None] * ((p + q + r) / 4.0)).sum(axis=0) / total
    return total, (float(cent[0]), float(cent[1]), float(cent[2]))


def _clip_volume(verts: np.ndarray, faces: np.ndarray,
                 plane_abcd) -> tuple[float, tuple[float, float, float],
                                      dict]:
    """Clip a CLOSED, outward polyhedron against the general plane
    a*x + b*y + c*z + d = 0; the submerged part + waterplane cap
    accumulate as signed tetrahedra.  Returns (volume, centroid xyz).

    Stage 3 B2 consumes this with its OWN table-lofted hull mesh - the
    extraction keeps one audited clip implementation for both paths.
    Returns (volume, centroid xyz, audit counts dict) - the audit
    figures (submerged faces / cap tris / cap loops) are pinned by the
    attitude tests, so the wrapper keeps surfacing them.
    """
    a, b, c, d = (float(v) for v in plane_abcd)
    g3 = np.array([a, b, c])
    faces_arr = np.asarray(faces, dtype=np.int64)
    fv = verts @ g3 + d
    # snap near-plane vertices to the plane (fitting noise ~1e-14 at
    # rows that lie exactly on the waterplane would otherwise breed
    # degenerate cap slivers and poison the centroid)
    fv[np.abs(fv) < 1e-9] = 0.0
    # global orientation: a closed, consistently-outward polyhedron has
    # a POSITIVE signed volume; flip every face if it comes out negative
    v0, _ = _accumulate(verts, verts[faces_arr])
    if v0 < 0:
        faces_arr = faces_arr[:, [0, 2, 1]]
        v0, _ = _accumulate(verts, verts[faces_arr])
    if v0 <= 0:
        raise SpecValidationError(
            "hull polyhedron", float(v0), "positive enclosed volume",
            "the assembled hull polyhedron does not enclose a positive "
            "volume; the mesh closure failed - refusing rather than "
            "handing over garbage.")
    volume, centroid, audit = _accumulate_submerged(
        verts, faces_arr, fv, g3)
    return volume, centroid, audit


def _accumulate_submerged(verts: np.ndarray, faces_arr: np.ndarray,
                          fv: np.ndarray, g3: np.ndarray,
                         ) -> tuple[float, tuple[float, float, float],
                                    dict]:

    fd = fv[faces_arr]
    all_sub = (fd <= 0.0).all(axis=1)
    all_dry = (fd > 0.0).all(axis=1)
    sub_tris = verts[faces_arr[all_sub]]

    # only straddling faces cross the waterplane: vectorised mask skips
    # ~99% of triangles instead of running Python loops over all 64k faces
    straddle_idx = np.flatnonzero(~(all_sub | all_dry))
    submerged: list = []
    cap_segs: list = []
    point_of: dict = {}
    for fi in straddle_idx:
        a = int(faces_arr[fi, 0])
        b = int(faces_arr[fi, 1])
        c = int(faces_arr[fi, 2])
        order = (a, b, c)
        poly_pts: list = []
        crossings: list = []
        for k in range(3):
            i, j = order[k], order[(k + 1) % 3]
            di, dj = float(fv[i]), float(fv[j])
            if di <= 0.0:
                poly_pts.append(verts[i])
            if (di <= 0.0) != (dj <= 0.0):
                t = di / (di - dj)
                p = verts[i] + t * (verts[j] - verts[i])
                poly_pts.append(p)
                crossings.append(p)
        if len(crossings) == 2:
            # key crossings on a 1e-9 m grid: two adjacent triangles
            # share the crossing edge but traverse it in OPPOSITE
            # directions, and verts[i] + t*(verts[j]-verts[i]) is NOT
            # bit-identical to the reversed computation - exact byte
            # keys would fragment the cap chain at every such edge
            ka = tuple(np.round(crossings[0], 9))
            kb = tuple(np.round(crossings[1], 9))
            if ka == kb:
                # a mesh vertex snapped exactly ON the waterplane makes
                # both "crossings" the same point: zero-length chord,
                # not a cap boundary - dropping it keeps the cap-loop
                # count clean (volume was never affected)
                continue
            cap_segs.append((ka, kb))
            point_of.setdefault(ka, crossings[0])
            point_of.setdefault(kb, crossings[1])
        arr = np.array(poly_pts)
        if arr.shape[0] >= 3:            # wet sub-polygon (3 or 4 gon)
            for k in range(1, arr.shape[0] - 1):
                submerged.append(arr[[0, k, k + 1]])

    # chain the cap segments (1e-9 m quantised endpoint keys) into
    # loops; fan each loop from its centroid with the outward normal
    # along +plane gradient
    loops = _chain_cap(cap_segs)
    cap_tris: list = []
    for loop in loops:
        arr = np.array([point_of[k] for k in loop])
        p2 = np.vstack([arr, arr[:1]])
        nrm = np.cross(p2[:-1] - p2[1:], p2[:-1] + p2[1:]).sum(axis=0)
        if float(nrm @ g3) < 0:
            arr = arr[::-1].copy()
        centre = arr.mean(axis=0)
        for k in range(arr.shape[0]):
            cap_tris.append((centre, arr[k], arr[(k + 1) % arr.shape[0]]))

    extra = (np.asarray(submerged + cap_tris, dtype=float)
             if (submerged or cap_tris)
             else np.zeros((0, 3, 3), dtype=float))
    all_tris = np.concatenate([sub_tris, extra], axis=0)
    total, (cx, cy, cz) = _accumulate(verts, all_tris)
    if total <= 0:
        raise SpecValidationError(
            "submerged volume", float(total),
            "a positive submerged volume",
            "the mesh-clip path accumulated a non-positive submerged "
            "volume; the attitude is outside the hull's usable span.")
    audit = {
        "n_submerged_faces": int(sub_tris.shape[0] + len(submerged)),
        "n_cap_tris": len(cap_tris),
        "n_cap_loops": len(loops),
    }
    return total, (cx, cy, cz), audit


def buoyancy_mesh_clip(mesh: SkinMesh, att: Attitude, *,
                       x_mid_m: float, **plane_flags) -> dict:
    """Path 2: clip the closed hull polyhedron against the waterplane,
    accumulate the submerged part + waterplane cap as signed tetrahedra.

    The plane is general (trim AND heel coefficients flow through);
    the caller owns the band declarations via ``plane_flags``.
    """
    plane = _validated_plane(mesh, att, x_mid_m, **plane_flags)
    verts, faces, kinds = _hull_registry(mesh)
    volume, (cx, cy, cz), audit = _clip_volume(
        verts, np.asarray(faces, dtype=np.int64),
        (plane.a, plane.b, plane.c, plane.d))
    return {
        "grad_m3": float(volume),
        "lcb_m": float(cx),
        "vcb_m": float(cz),
        "n_submerged_faces": audit["n_submerged_faces"],
        "n_cap_tris": audit["n_cap_tris"],
        "n_cap_loops": audit["n_cap_loops"],
        "face_kinds_kept": sorted(set(kinds)),
        "note": "path 2: closed polyhedron clip, signed tetrahedra",
    }


def _chain_cap(segments: Sequence) -> list:
    """Chain crossing segments (1e-9 m quantised endpoint keys) into
    closed loops."""
    segments = [(a, b) for a, b in segments if a != b]
    if not segments:
        return []
    adj: dict = {}
    for ka, kb in segments:
        adj.setdefault(ka, []).append(kb)
        adj.setdefault(kb, []).append(ka)
    visited: set = set()
    loops: list = []
    for ka0, kb0 in segments:
        e0 = frozenset((ka0, kb0))
        if e0 in visited:
            continue
        visited.add(e0)
        loop = [ka0, kb0]
        cur = kb0
        while cur != loop[0]:
            step = None
            for k in adj.get(cur, ()):
                e = frozenset((cur, k))
                if e not in visited:
                    step = (k, e)
                    break
            if step is None:
                break
            k, e = step
            visited.add(e)
            loop.append(k)
            cur = k
        pts = loop[:-1] if loop[-1] == loop[0] else loop
        loops.append(pts)
    return loops


# ---------------------------------------------------------------------------
# the two-path entry point
# ---------------------------------------------------------------------------

def buoyancy_at_attitude(mesh: SkinMesh, att: Attitude, *,
                         x_mid_m: float,
                         max_rel_diff: float = CROSSCHECK_REL_DIFF
                         ) -> BuoyancyAtAttitude:
    """Displacement volume + LCB + VCB at an attitude, two-path checked.

    The domain guard runs first (one closed waterline loop), then both
    paths compute independently; a relative volume difference beyond
    ``max_rel_diff`` refuses with BOTH numbers (declared discipline:
    rather refuse than hand over an untrustworthy figure).
    """
    waterline_at_attitude(mesh, att, x_mid_m=x_mid_m)  # domain guard
    path1 = buoyancy_sectional(mesh, att, x_mid_m=x_mid_m)
    path2 = buoyancy_mesh_clip(mesh, att, x_mid_m=x_mid_m)
    v1, v2 = path1["grad_m3"], path2["grad_m3"]
    rel = abs(v1 - v2) / max(abs(v1), 1e-12)
    if rel > max_rel_diff:
        raise SpecValidationError(
            "two-path volume cross-check", rel,
            f"relative difference <= {max_rel_diff}",
            f"the sectional path gives {v1:.6f} m^3 and the mesh-clip "
            f"path gives {v2:.6f} m^3; they disagree beyond the gate - "
            f"the engine refuses rather than hand over an untrustworthy "
            f"number.")
    return BuoyancyAtAttitude(
        volume_m3=float(0.5 * (v1 + v2)),
        lcb_m=float(0.5 * (path1["lcb_m"] + path2["lcb_m"])),
        vcb_m=float(0.5 * (path1["vcb_m"] + path2["vcb_m"])),
        sectional=path1, mesh_clip=path2, volume_rel_diff=float(rel))
