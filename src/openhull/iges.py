"""IGES export/import of the offsets skin (lines-plan quick win,
increment 2 — same AGENTS.md section 5 entry, 2026-10-05).

The writer emits one spec-complete IGES entity 128 (Rational B-Spline
Surface) for the fitted skin in SHIP COORDINATES: X from AP (m),
Y = moulded half breadth (m, one side of the centreline), Z = height
above keel (m); global units = metres — any CAD tool (Rhino /
FreeCAD / MAXSURF) can open the hull directly.

Parameter layout of entity 128, pinned against the OFFICIAL NMRI
JBC IGES file (the archived Rhino-exported 2014 file, held outside
this repo) and the
IGES defining relations N1 = K1 - M1 + 1, A1 = N1 + 2*M1 (both
verified against that file's knot/control counts):

    K1, K2    upper indices of the control net (K+1 points per row)
    M1, M2    degrees of the two parametric directions
    N1, N2    upper indices of the DISTINCT knots (the official JBC
              file writes 0 here — Rhino's habit — readers derive
              N = K - M + 1; this writer stores the true values)
    FLAGU/V   0 = not closed
    POLYU/V   0 = rational form (all weights 1.0) — the conservative
              interoperability choice the JBC file also makes
    knots     expanded with multiplicity, A+1 values per direction
    weights   (K1+1)*(K2+1) values, all 1.0 for a B-spline skin
    ctrl net  (K1+1)*(K2+1) triples X, Y, Z
    u0,u1,v0,v1  parameter range (0, 1, 0, 1 on geomdl fits)

Anchors (tests/test_iges.py, VALIDATION.md): (a) round-trip — this
reader parses this writer's file and rebuilds a surface that
reproduces the offsets table; (b) the JBC anchor — the same reader
parses the OFFICIAL jbc.igs and recovers the published principal
dimensions (Lpp 280 m, B 45 m); (c) structure — every line exactly
80 columns, sections S/G/D/P/T in order, terminate counts correct.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

__all__ = [
    "IgesSurfaceEntity",
    "iges_float",
    "read_bspline_surfaces",
    "save_skin_iges",
]


def iges_float(value: float) -> str:
    """Fortran-D exponent notation every IGES reader accepts."""
    return repr(float(value)).upper().replace("E", "D")


def _holerith(text: str) -> str:
    return f"{len(text)}H{text}"


def _wrap_params(params: list[str], width: int) -> list[str]:
    """Free-format section wrapping: at most ``width`` data columns
    per line, every continued line ends with a comma, the record ends
    with ``;``.  A single token is never split (longest float repr is
    far below the width)."""
    lines: list[str] = []
    current = ""
    for i, token in enumerate(params):
        piece = token + (";" if i == len(params) - 1 else ",")
        if current and len(current) + len(piece) > width:
            lines.append(current)
            current = piece
        else:
            current += piece
    if current:
        lines.append(current)
    return lines


def _global_section(title: str) -> list[str]:
    params = [
        "1H,", "1H;",
        _holerith(title), _holerith("openhull.igs"),
        _holerith("OpenHull offset-skin export"),
        _holerith("openhull iges v1"),
        "32", "38", "6", "308", "15", "",
        # model space scale, units (4 = metres), unit name, ...
        "1.0D0", "4", "1HM", "1", "1.0D0",
        _holerith("000000.000000"), "0.0001D0", "3856.185D0", "",
        _holerith("OpenHull"), "8", "0", _holerith("000000.000000"),
    ]
    return [line.ljust(72) + f"G{i + 1:7d}"
            for i, line in enumerate(_wrap_params(params, 72))]


def save_skin_iges(skin, path: str, *,
                   title: str = "OpenHull offsets skin",
                   label: str = "SKIN") -> str:
    """Write the fitted offsets skin (an ``OffsetSurface``) as IGES.

    geomdl's internal point order (x, z, y) becomes ship coordinates
    (X, Y, Z) = (station from AP, half breadth, height above keel);
    knots and degrees pass through unchanged, so the CAD-side surface
    is the SAME mathematical skin the drawing layer re-cuts.
    """
    surface = skin.surface
    nu, nv = surface.ctrlpts_size_u, surface.ctrlpts_size_v
    k1, k2 = nu - 1, nv - 1
    m1, m2 = int(surface.degree_u), int(surface.degree_v)
    n1, n2 = k1 - m1 + 1, k2 - m2 + 1
    net = np.array([surface.ctrlpts2d[i][j] for i in range(nu)
                    for j in range(nv)], dtype=float)
    ship = net[:, [0, 2, 1]]                 # (x, z, y) -> (X, Y, Z)

    params = ["128", str(k1), str(k2), str(m1), str(m2),
              str(n1), str(n2), "0", "0", "0", "0"]
    params += [iges_float(v) for v in surface.knotvector_u]
    params += [iges_float(v) for v in surface.knotvector_v]
    params += ["1.0D0"] * (nu * nv)
    params += [iges_float(v) for v in ship.reshape(-1)]
    params += [iges_float(v) for v in (0.0, 1.0, 0.0, 1.0)]
    p_payload = _wrap_params(params, 64)

    # single-entity file: S=1 line, G=g lines, D=one pair (D1/D2),
    # P lines numbered from 1 (the D pointer target)
    out = ["OpenHull offsets skin - IGES 128 export".ljust(72)
           + "S      1"]
    g_lines = _global_section(title)
    out += g_lines
    d_line1 = "".join(f.rjust(8) for f in
                      ["128", "1", "0", "0", "0", "0", "0", "0", "0"])
    d_line2 = "".join(f.rjust(8) for f in
                      ["128", "0", "-1", str(len(p_payload)), "0", "0",
                       "0", label[-8:], "0"])
    out.append(d_line1.ljust(72) + "D      1")
    out.append(d_line2.ljust(72) + "D      2")
    for i, payload in enumerate(p_payload):
        out.append(payload.ljust(72) + f"P{i + 1:7d}")
    out.append(f"S{1:7d}G{len(g_lines):7d}D{2:7d}"
               f"P{len(p_payload):7d}".ljust(72) + "T      1")
    Path(path).write_text("\n".join(out) + "\n", encoding="ascii",
                          newline="\n")
    return path


# ------------------------------------------------------------------ reader


@dataclass
class IgesSurfaceEntity:
    """One parsed entity 128 (raw values, ready to rebuild)."""

    degrees: tuple[int, int]
    knots_u: np.ndarray
    knots_v: np.ndarray
    weights: np.ndarray                 # (K1+1, K2+1)
    ctrlpts: np.ndarray                 # (K1+1, K2+1, 3)

    def to_geomdl(self):
        """Rebuild a geomdl surface from the parsed values.

        NURBS.Surface always: the official JBC file carries genuinely
        non-unit weights, and the rational class handles all-1.0
        weights identically.
        """
        from geomdl import NURBS

        surf = NURBS.Surface()
        surf.degree_u, surf.degree_v = self.degrees
        nu, nv = self.ctrlpts.shape[:2]
        surf.set_ctrlpts(
            [list(map(float, self.ctrlpts[i, j]))
             + [float(self.weights[i, j])]
             for i in range(nu) for j in range(nv)],
            nu, nv)
        surf.knotvector_u = list(map(float, self.knots_u))
        surf.knotvector_v = list(map(float, self.knots_v))
        return surf


def _split_params(chunk: str) -> list[str]:
    chunk = chunk.strip()
    if chunk.endswith(";"):
        chunk = chunk[:-1]
    out: list[str] = []
    for raw in chunk.split(","):
        token = raw.strip()
        if not token:
            continue
        head, sep, tail = token.partition("H")
        if sep and head.isdigit():        # Hollerith nHtext -> text
            out.append(tail)
        else:
            out.append(token)
    return out


def read_bspline_surfaces(path: str) -> list[IgesSurfaceEntity]:
    """Parse every entity 128 in one IGES file.

    Accepts spec-complete headers and Rhino-style headers with
    N1/N2 = 0 (derived from N = K - M + 1, exactly what readers of
    the official JBC file must do).
    """
    lines = Path(path).read_text(
        encoding="ascii", errors="replace").splitlines()
    p_records: dict[int, list[str]] = {}
    d_entries: list[list[int]] = []       # [type, param_ptr, n_lines]
    for raw in lines:
        if len(raw) < 80:
            continue
        tail = raw[72:80]
        section, num = tail[0], tail[1:].strip()
        if not num.isdigit():
            continue
        seq = int(num)
        if section == "P":
            p_records.setdefault(seq, []).append(raw[:64])
        elif section == "D" and seq % 2 == 1:
            try:
                d_entries.append([int(raw[0:8]), int(raw[8:16]), 0])
            except ValueError:
                continue
        elif section == "D" and d_entries:
            try:
                d_entries[-1][2] = int(raw[24:32])
            except ValueError:
                pass
    surfaces: list[IgesSurfaceEntity] = []
    for etype, ptr, n_lines in d_entries:
        if etype != 128 or not n_lines:
            continue
        chunk = "".join("".join(p_records.get(ptr + k, []))
                        for k in range(n_lines))
        vals = _split_params(chunk)
        if not vals or vals[0] != "128":
            continue

        def num(i: int, vals=vals) -> float:
            return float(vals[i].replace("D", "E").replace("d", "e"))

        k1, k2, m1, m2, n1, n2 = (int(num(i)) for i in range(1, 7))
        if n1 == 0:
            n1 = k1 - m1 + 1
        if n2 == 0:
            n2 = k2 - m2 + 1
        a1, a2 = n1 + 2 * m1, n2 + 2 * m2
        # flag count is writer-dependent: the official JBC (Rhino) file
        # omits the last one; flags are BARE integers, knot values
        # always carry a decimal point or a D exponent - delimit there
        i = 7
        while i < len(vals) and "." not in vals[i] and "D" not in vals[i] \
                and "d" not in vals[i]:
            i += 1
        knots_u = np.array([num(i + t) for t in range(a1 + 1)])
        i += a1 + 1
        knots_v = np.array([num(i + t) for t in range(a2 + 1)])
        i += a2 + 1
        weights = np.array(
            [num(i + t) for t in range((k1 + 1) * (k2 + 1))])
        i += (k1 + 1) * (k2 + 1)
        flat = np.array(
            [num(i + t) for t in range(3 * (k1 + 1) * (k2 + 1))])
        surfaces.append(IgesSurfaceEntity(
            degrees=(m1, m2), knots_u=knots_u, knots_v=knots_v,
            weights=weights.reshape(k1 + 1, k2 + 1),
            ctrlpts=flat.reshape(k1 + 1, k2 + 1, 3)))
    return surfaces
