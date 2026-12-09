"""Trimmed-waterplane module - anchor tests.

Anchors b1-b7 of the approved trimmed-waterline plan (owner-ordered
2026-11-27; sources in AGENTS.md section 5, entry 2026-11-27).  The
b3 equilibrium halves (trim solve for a given LCG) wait for the
floating-attitude iteration stage; here b3 is the analytic
displacement anchor.  Thresholds are the plan's suggested values
calibrated against the measured numbers of this build
per R3; the measured record lives in VALIDATION.md (only numbers).

The three analytic hulls below are built from PLANAR faces only, and
the bicubic interpolating skin reproduces their linear coordinate
fields exactly - so the fitted surface, the faceted mesh and BOTH
buoyancy paths are exact and every analytic assertion is pinned to
float noise, not to a sampling tolerance.  The Series 60 tests carry
the tier-2 dual-path and tier-3 cross-module anchors.
"""

import json
import math

import numpy as np
import pytest

from openhull import (
    OffsetsTable,
    SpecValidationError,
    fit_offsets_surface,
    load_parent_offsets,
    skin_mesh,
)
from openhull.attitude import (
    Attitude,
    attitude_plane,
    buoyancy_at_attitude,
    buoyancy_mesh_clip,
    buoyancy_sectional,
    waterline_at_attitude,
    waterplane_properties,
)
from openhull.geometry import jbc_parent_offsets
from openhull.hydrostatics import hydrostatics_at, waterplane
from openhull.stability import floating_position

# analytic hull dimensions (m): lpp x beam x depth, midship at lpp/2
L = 100.0
B = 20.0
D = 20.0
XM = L / 2.0


def _box_table() -> OffsetsTable:
    """Rectangular barge: vertical sides, flat bottom, flat deck."""
    return OffsetsTable(
        lpp=L, beam=B,
        stations=np.linspace(0.0, L, 21),
        waterlines=np.linspace(0.0, D, 5),
        half_breadths=np.full((21, 5), B / 2.0),
    )


def _wedge_table() -> OffsetsTable:
    """Longitudinal V-prism: y(z) = (b/2)(1 - z/D), flat bottom width b.

    The deck edge closes at the centreline ridge (top row half-breadth
    0), the sides are planes, so every mesh face stays planar.
    """
    wl = np.linspace(0.0, D, 5)
    return OffsetsTable(
        lpp=L, beam=B,
        stations=np.linspace(0.0, L, 21),
        waterlines=wl,
        half_breadths=np.tile((B / 2.0) * (1.0 - wl / D), (21, 1)),
    )


def _tapered_table() -> OffsetsTable:
    """Rectangular section whose beam tapers linearly AP -> FP."""
    st = np.linspace(0.0, L, 21)
    widths = 24.0 + (16.0 - 24.0) * st / L          # 24 m AP -> 16 m FP
    return OffsetsTable(
        lpp=L, beam=24.0,
        stations=st,
        waterlines=np.linspace(0.0, D, 5),
        half_breadths=np.tile(widths / 2.0, (5, 1)).T,
    )


@pytest.fixture(scope="module")
def box_mesh():
    return skin_mesh(fit_offsets_surface(_box_table()), nu=60, nv=24)


@pytest.fixture(scope="module")
def wedge_mesh():
    return skin_mesh(fit_offsets_surface(_wedge_table()), nu=60, nv=24)


@pytest.fixture(scope="module")
def tapered_mesh():
    return skin_mesh(fit_offsets_surface(_tapered_table()), nu=60, nv=24)


@pytest.fixture(scope="module")
def s60_mesh():
    return skin_mesh(fit_offsets_surface(load_parent_offsets()),
                     nu=200, nv=80)


@pytest.fixture(scope="module")
def s60_table(s60_mesh):
    return s60_mesh.skin.table


# ---------------------------------------------------------------------------
# b3 - analytic anchors (box / wedge / tapered box at an attitude)
# ---------------------------------------------------------------------------

def test_b3_box_displacement_exact(box_mesh):
    """Small trim, waterplane inside the box: grad = L * B * T exactly.

    The trimmed box keeps its volume but NOT its symmetric centres:
    with z_w(x) = T + t*(x - xm) the section areas b*z_w grow forward,
    so LCB = xm + t*L^2/(12*T) and VCB = (T^2 + t^2*L^2/12)/(2*T).
    """
    trim = 2.0
    t = math.tan(math.radians(trim))
    att = Attitude(draft_mid_m=10.0, trim_deg=trim)
    lcb = XM + t * L**2 / (12.0 * 10.0)
    vcb = (100.0 + t * t * L**2 / 12.0) / 20.0
    p1 = buoyancy_sectional(box_mesh, att, x_mid_m=XM)
    p2 = buoyancy_mesh_clip(box_mesh, att, x_mid_m=XM)
    # the mesh vertex (xm, +/-B/2, T) sits EXACTLY on the tilted
    # waterline: the cap must still chain into exactly ONE loop
    assert p2["n_cap_loops"] == 1
    for grad in (p1["grad_m3"], p2["grad_m3"]):
        assert grad == pytest.approx(L * B * 10.0, rel=1e-8)
    for centre in (p1["lcb_m"], p2["lcb_m"]):
        assert centre == pytest.approx(lcb, rel=1e-7)
    for vz in (p1["vcb_m"], p2["vcb_m"]):
        assert vz == pytest.approx(vcb, rel=1e-7)
    res = buoyancy_at_attitude(box_mesh, att, x_mid_m=XM)
    assert res.volume_m3 == pytest.approx(L * B * 10.0, rel=1e-8)
    assert res.lcb_m == pytest.approx(lcb, rel=1e-7)
    assert res.vcb_m == pytest.approx(vcb, rel=1e-7)


def test_b3_box_waterplane_exact(box_mesh):
    """Trimmed waterplane of the box: a true rectangle in its own plane.

    In-plane length ell = L / cos(trim); area = ell * B; lcf at the
    midship x; transverse inertia ell * B^3 / 12 about the centreline,
    longitudinal inertia ell^3 * B / 12 about the lcf.
    """
    trim = 2.0
    att = Attitude(draft_mid_m=10.0, trim_deg=trim)
    loop = waterline_at_attitude(box_mesh, att, x_mid_m=XM)
    assert loop.closed
    wp = waterplane_properties(loop)
    ell = L / math.cos(math.radians(trim))
    assert wp.area_m2 == pytest.approx(ell * B, rel=1e-7)
    assert wp.lcf_m == pytest.approx(XM, abs=1e-5)
    assert wp.tcf_m == pytest.approx(0.0, abs=1e-5)
    assert wp.ix_m4 == pytest.approx(ell * B**3 / 12.0, rel=1e-6)
    assert wp.iy_m4 == pytest.approx(ell**3 * B / 12.0, rel=1e-6)


def test_b3_wedge_displacement_exact(wedge_mesh):
    """V-prism at trim: closed-form volume / LCB / VCB.

    Section area below z: A(z) = b*z - b*z^2/(2D); the waterline draft
    z_w(x) = T + t*(x - xm) is linear, so the x-integrals of z_w, z_w^2
    and z_w^3 over the symmetric span are elementary.
    """
    trim = 1.5
    t = math.tan(math.radians(trim))
    att = Attitude(draft_mid_m=10.0, trim_deg=trim)
    volume = B * 10.0 * L - (B / (2.0 * D)) * L * (100.0 + t * t * L**2 / 12.0)
    d_mom = (B * t * L**3 / 12.0
             - (B / (2.0 * D)) * 2.0 * 10.0 * t * L**3 / 12.0)
    lcb = XM + d_mom / volume
    # the V-section's submerged centroid is NOT z_w/2 (that holds for
    # rectangles only): VCB*V = (b/2)*int(z_w^2) - (b/(3D))*int(z_w^3)
    v_num = ((B / 2.0) * L * (100.0 + t * t * L**2 / 12.0)
             - B * L * (10.0**3 + 10.0 * t * t * L**2 / 4.0) / (3.0 * D))
    vcb = v_num / volume
    res = buoyancy_at_attitude(wedge_mesh, att, x_mid_m=XM)
    assert res.volume_m3 == pytest.approx(volume, rel=1e-7)
    assert res.lcb_m == pytest.approx(lcb, abs=1e-5)
    assert res.vcb_m == pytest.approx(vcb, rel=1e-7)


def test_b3_wedge_waterplane_exact(wedge_mesh):
    """V-prism waterplane: width b*(1 - z_w/D), area / lcf / ix exact."""
    trim = 1.5
    t = math.tan(math.radians(trim))
    att = Attitude(draft_mid_m=10.0, trim_deg=trim)
    loop = waterline_at_attitude(wedge_mesh, att, x_mid_m=XM)
    wp = waterplane_properties(loop)
    a = 1.0 - 10.0 / D
    area = L * B * a / math.cos(math.radians(trim))
    lcf = XM - ((B / D) * t * L**3 / 12.0) / (B * a * L)
    ix = (B**3 / (12.0 * math.cos(math.radians(trim)))
          * (a**3 * L + a * (t / D) ** 2 * L**3 / 4.0))
    assert wp.area_m2 == pytest.approx(area, rel=1e-7)
    assert wp.lcf_m == pytest.approx(lcf, abs=1e-5)
    assert wp.tcf_m == pytest.approx(0.0, abs=1e-5)
    assert wp.ix_m4 == pytest.approx(ix, rel=1e-6)


def test_b3_tapered_box_displacement_exact(tapered_mesh):
    """Linear beam taper b(x) = b0 + k*(x - xm) at trim, closed form.

    grad = T*L*b_mid + t*k*L^3/12; LCB = xm + (b_mid*t + k*T)*L^3/(12V);
    VCB*V = (T^2*b_mid*L + t^2*b_mid*L^3/12 + 2*T*t*k*L^3/12) / 2.
    """
    trim = 1.0
    t = math.tan(math.radians(trim))
    att = Attitude(draft_mid_m=10.0, trim_deg=trim)
    b_mid = 20.0
    k = (16.0 - 24.0) / L
    volume = 10.0 * L * b_mid + t * k * L**3 / 12.0
    lcb = XM + (b_mid * t + k * 10.0) * L**3 / (12.0 * volume)
    vcb = ((10.0**2 * b_mid * L + t * t * b_mid * L**3 / 12.0
            + 2.0 * 10.0 * t * k * L**3 / 12.0) / (2.0 * volume))
    res = buoyancy_at_attitude(tapered_mesh, att, x_mid_m=XM)
    assert res.volume_m3 == pytest.approx(volume, rel=1e-7)
    assert res.lcb_m == pytest.approx(lcb, abs=1e-5)
    assert res.vcb_m == pytest.approx(vcb, rel=1e-7)


def test_b3_tapered_box_waterplane_exact(tapered_mesh):
    """Tapered waterplane: area = L*b_mid/cos, lcf shifted by the taper."""
    trim = 1.0
    att = Attitude(draft_mid_m=10.0, trim_deg=trim)
    loop = waterline_at_attitude(tapered_mesh, att, x_mid_m=XM)
    wp = waterplane_properties(loop)
    b_mid = 20.0
    k = (16.0 - 24.0) / L
    area = L * b_mid / math.cos(math.radians(trim))
    lcf = XM + k * L**2 / (12.0 * b_mid)
    ix = ((b_mid**3 * L + b_mid * k**2 * L**3 / 4.0)
          / (12.0 * math.cos(math.radians(trim))))
    assert wp.area_m2 == pytest.approx(area, rel=1e-7)
    assert wp.lcf_m == pytest.approx(lcf, abs=1e-5)
    assert wp.tcf_m == pytest.approx(0.0, abs=1e-5)
    assert wp.ix_m4 == pytest.approx(ix, rel=1e-6)


# ---------------------------------------------------------------------------
# b1 - upright degeneration to the even-keel chain (Series 60)
# ---------------------------------------------------------------------------

S60_T = 8.0   # midship draft inside the parent span (top waterline 16.5)


def test_b1_upright_degenerates_to_even_keel(s60_mesh, s60_table):
    """trim = 0 must reproduce the existing table-level chain.

    The declared difference source is table-level linear interpolation
    vs the smooth surface: Aw/Ix/Iy <= 0.5%, grad <= 0.2%,
    LCB <= 0.05% Lpp (anchor b1).
    """
    lpp = float(s60_table.lpp)
    xm = lpp / 2.0
    att = Attitude(draft_mid_m=S60_T, trim_deg=0.0)
    wp = waterplane_properties(waterline_at_attitude(s60_mesh, att,
                                                     x_mid_m=xm))
    aw, lcf_m, ix, iy = waterplane(s60_table, S60_T)
    assert wp.area_m2 == pytest.approx(aw, rel=5e-3)
    assert wp.lcf_m == pytest.approx(lcf_m, abs=5e-4 * lpp)
    assert wp.ix_m4 == pytest.approx(ix, rel=5e-3)
    assert wp.iy_m4 == pytest.approx(iy, rel=5e-3)
    res = buoyancy_at_attitude(s60_mesh, att, x_mid_m=xm)
    hs = hydrostatics_at(s60_table, S60_T)
    assert res.volume_m3 == pytest.approx(hs.displacement_volume, rel=2e-3)
    lcb_x = lpp / 2.0 + hs.lcb / 100.0 * lpp    # hs.lcb: % Lpp, fwd +ve
    assert res.lcb_m == pytest.approx(lcb_x, abs=5e-4 * lpp)


# ---------------------------------------------------------------------------
# b2 - dual-path agreement across the trim grid (Series 60)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("trim_deg", [-3.0, -2.0, -1.0, 0.0, 1.0, 2.0, 3.0])
def test_b2_dual_path_agrees_across_trim_grid(s60_mesh, s60_table, trim_deg):
    """Both paths on the same attitude: grad rel diff <= 1e-3 and
    LCB difference <= 0.05% Lpp at every grid point -3..+3 deg."""
    lpp = float(s60_table.lpp)
    att = Attitude(draft_mid_m=S60_T, trim_deg=trim_deg)
    res = buoyancy_at_attitude(s60_mesh, att, x_mid_m=lpp / 2.0)
    assert res.volume_rel_diff <= 1e-3
    assert abs(res.sectional["lcb_m"] - res.mesh_clip["lcb_m"]) \
        <= 5e-4 * lpp


# ---------------------------------------------------------------------------
# b4 - physical identity: trimming about the lcf preserves grad
# ---------------------------------------------------------------------------

def test_b4_trim_about_lcf_preserves_displacement(s60_mesh, s60_table):
    """Trimming about the centre of flotation cancels the FIRST-order
    volume change: the residual must be SECOND order in the trim angle
    - doubling delta quadruples the residual (a linear leak would keep
    the ratio near 2).  The plan's 1e-6 bound is the delta -> 0
    limit; the residual magnitude is pinned at the measured second-
    order floor per R3."""
    lpp = float(s60_table.lpp)
    xm = lpp / 2.0
    att0 = Attitude(draft_mid_m=S60_T, trim_deg=0.0)
    base = buoyancy_at_attitude(s60_mesh, att0, x_mid_m=xm)
    lcf = waterplane_properties(waterline_at_attitude(s60_mesh, att0,
                                                      x_mid_m=xm)).lcf_m
    shifts = {}
    for delta in (0.25, 0.5):
        t = math.tan(math.radians(delta))
        att = Attitude(draft_mid_m=S60_T - (lcf - xm) * t, trim_deg=delta)
        res = buoyancy_at_attitude(s60_mesh, att, x_mid_m=xm)
        shifts[delta] = res.volume_m3 - base.volume_m3
        # second-order magnitude floor at half a degree (measured ~4e-4)
        assert abs(shifts[delta]) <= 1e-3 * base.volume_m3
        assert shifts[delta] != 0.0          # a pure zero would hide a
                                             # stubbed-out path, not physics
    ratio = shifts[0.5] / shifts[0.25]
    assert 3.5 <= ratio <= 4.5               # pure theta^2 scaling is 4


# ---------------------------------------------------------------------------
# b5 - cross-check against the existing floating_position (both ships)
# ---------------------------------------------------------------------------

def test_b5_matches_floating_position_series60(s60_mesh, s60_table):
    """The surface-level attitude vs the table-level equilibrium solve:
    fore / aft drafts agree within 0.05 m (anchor b5; the known
    difference source is floating_position's per-station local-draft
    approximation)."""
    lpp = float(s60_table.lpp)
    xm = lpp / 2.0
    trim = 1.0
    t = math.tan(math.radians(trim))
    att = Attitude(draft_mid_m=S60_T, trim_deg=trim)
    res = buoyancy_at_attitude(s60_mesh, att, x_mid_m=xm)
    fp = floating_position(s60_table, res.volume_m3 * 1.025, res.lcb_m)
    assert fp.draft_fore == pytest.approx(S60_T + (lpp - xm) * t, abs=0.05)
    assert fp.draft_aft == pytest.approx(S60_T - xm * t, abs=0.05)


@pytest.mark.timeout(600)
@pytest.mark.slow
def test_b5_matches_floating_position_jbc():
    """Same cross-check on the JBC analytic parent (second ship)."""
    table = jbc_parent_offsets()
    mesh = skin_mesh(fit_offsets_surface(table), nu=160, nv=64)
    xm = float(table.lpp) / 2.0
    trim = 1.0
    t = math.tan(math.radians(trim))
    att = Attitude(draft_mid_m=10.0, trim_deg=trim)
    res = buoyancy_at_attitude(mesh, att, x_mid_m=xm)
    fp = floating_position(table, res.volume_m3 * 1.025, res.lcb_m)
    assert fp.draft_fore == pytest.approx(10.0 + xm * t, abs=0.05)
    assert fp.draft_aft == pytest.approx(10.0 - xm * t, abs=0.05)


# ---------------------------------------------------------------------------
# b6 - guards refuse with the four-element message
# ---------------------------------------------------------------------------

def test_b6_trim_outside_band_refuses():
    with pytest.raises(SpecValidationError) as ei:
        attitude_plane(Attitude(draft_mid_m=8.0, trim_deg=3.5),
                       x_mid_m=XM)
    assert ei.value.field == "trim_deg"
    assert "3.5" in str(ei.value) and "3.0" in str(ei.value)


def test_b6_heel_refused_in_this_increment():
    with pytest.raises(SpecValidationError) as ei:
        attitude_plane(Attitude(draft_mid_m=8.0, trim_deg=0.0,
                                heel_deg=2.0), x_mid_m=XM)
    assert ei.value.field == "heel_deg"


def test_b6_draft_above_span_refuses(s60_mesh):
    with pytest.raises(SpecValidationError) as ei:
        waterline_at_attitude(s60_mesh, Attitude(draft_mid_m=20.0,
                                                 trim_deg=0.0),
                              x_mid_m=140.0)
    assert ei.value.field == "draft_mid_m"


def test_b6_waterplane_leaving_hull_refuses(s60_mesh):
    """Draft 12 m at trim 3 deg puts the bow waterline over the deck
    edge (12 + 7.33 > 16.5): the open waterline must be refused with
    the offending end positions, never silently integrated."""
    with pytest.raises(SpecValidationError) as ei:
        waterline_at_attitude(s60_mesh, Attitude(draft_mid_m=12.0,
                                                 trim_deg=3.0),
                              x_mid_m=140.0)
    assert ei.value.field == "attitude domain"
    assert "open end" in str(ei.value)


# ---------------------------------------------------------------------------
# b7 - determinism + JSON serializability
# ---------------------------------------------------------------------------

def test_b7_deterministic_and_json_serializable(s60_mesh):
    att = Attitude(draft_mid_m=S60_T, trim_deg=1.0)
    r1 = buoyancy_at_attitude(s60_mesh, att, x_mid_m=140.0)
    r2 = buoyancy_at_attitude(s60_mesh, att, x_mid_m=140.0)
    assert r1.to_dict() == r2.to_dict()
    wp1 = waterplane_properties(
        waterline_at_attitude(s60_mesh, att, x_mid_m=140.0))
    wp2 = waterplane_properties(
        waterline_at_attitude(s60_mesh, att, x_mid_m=140.0))
    assert wp1.to_dict() == wp2.to_dict()
    blob = json.dumps({"buoyancy": r1.to_dict(),
                       "waterplane": wp1.to_dict()})
    assert "grad_m3" in blob and "area_m2" in blob
