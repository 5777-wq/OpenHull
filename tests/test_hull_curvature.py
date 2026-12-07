"""Tests for curvature-comb diagnostics.

Analytic anchors: a circle has kappa = 1/R everywhere; a parabola
y = a x^2 has kappa = 2a at its vertex.  Hull anchors: the Series 60
table and its 13 x 9 cage both produce a finite comb at the midbody.
"""

import json
from pathlib import Path

import numpy as np
import pytest

from openhull import SpecValidationError
from openhull.cli import main as cli_main
from openhull.geometry import load_offsets_csv
from openhull.hull_cage import cage_from_offsets
from openhull.hull_curvature import curvature_comb, curve_curvature, section_curvature

CSV = Path(__file__).resolve().parents[1] / "examples" / "data" / \
    "parent_hull_offsets.csv"


def series60():
    return load_offsets_csv(str(CSV), lpp=280.0, beam=45.0, draft=16.5)


def test_circle_curvature_is_one_over_radius():
    t = np.linspace(0.0, 2.0 * np.pi, 400, endpoint=False)
    radius = 10.0
    points = np.column_stack([radius * np.cos(t), radius * np.sin(t)])
    kappa, normal = curve_curvature(np.vstack([points, points[0]]))
    # the seam (duplicated first point) and the two edge samples carry a
    # one-sided finite-difference bias; the interior is a true circle
    assert np.allclose(kappa[3:-3], 1.0 / radius, atol=2e-3)
    # the normal of a CCW circle points toward the centre
    centre = np.zeros(2)
    probe = points[len(points) // 2]
    assert np.dot(normal[len(points) // 2], centre - probe) > 0.0


def test_parabola_curvature_at_the_vertex():
    a = 0.2
    x = np.linspace(-2.0, 2.0, 401)
    points = np.column_stack([x, a * x * x])
    kappa, _normal = curve_curvature(points, smooth=False)
    vertex = int(np.argmin(np.abs(x)))
    assert kappa[vertex] == pytest.approx(2.0 * a, abs=2e-3)


def test_comb_segments_follow_kappa_and_the_cap():
    radius = 5.0
    t = np.linspace(0.0, np.pi, 120)
    points = np.column_stack([radius * np.cos(t), radius * np.sin(t)])
    comb = curvature_comb(points, scale_m=2.0)
    segments = np.asarray(comb["comb"])
    lengths = np.linalg.norm(segments[:, 1] - segments[:, 0], axis=1)
    expected = np.abs(np.asarray(comb["curvature_per_m"])) * 2.0
    assert np.allclose(lengths, expected, atol=1e-9)
    capped = curvature_comb(points, scale_m=100.0, max_comb_m=0.5)
    capped_lengths = np.linalg.norm(
        np.asarray(capped["comb"])[:, 1] - np.asarray(capped["comb"])[:, 0],
        axis=1)
    assert capped_lengths.max() <= 0.5 + 1e-12


def test_table_section_comb_at_the_midbody():
    table = series60()
    comb = section_curvature(table, 140.0, max_comb_m=0.4)
    assert comb["source"] == "table"
    assert len(comb["points"]) > 50
    assert np.isfinite(comb["max_abs_kappa_per_m"])
    assert comb["max_abs_kappa_per_m"] > 0.0
    assert comb["max_comb_m"] <= 0.4 + 1e-12


def test_cage_section_comb_at_the_midbody():
    table = series60()
    cage = cage_from_offsets(table, n_ctrl_u=13, n_ctrl_v=9)
    comb = section_curvature(cage, 140.0)
    assert comb["source"] == "cage"
    assert len(comb["points"]) > 50
    assert np.isfinite(comb["max_abs_kappa_per_m"])


def test_curvature_refuses_short_curves_and_out_of_span_stations():
    with pytest.raises(SpecValidationError):
        curve_curvature(np.zeros((4, 2)))
    table = series60()
    with pytest.raises(SpecValidationError):
        section_curvature(table, 999.0)
    with pytest.raises(SpecValidationError):
        section_curvature("not a hull", 140.0)


def test_hull_curvature_cli_writes_svg_and_json(tmp_path, capsys):
    workspace = str(tmp_path / "ws.json")
    assert cli_main([
        "hull-register", str(CSV),
        "--lpp", "280", "--beam", "45", "--draft", "16.5",
        "--hull-id", "PARENT", "--workspace", workspace,
    ]) == 0
    capsys.readouterr()
    assert cli_main([
        "hull-cage", "PARENT", "--workspace", workspace,
    ]) == 0
    capsys.readouterr()
    svg = tmp_path / "comb.svg"
    out = tmp_path / "comb.json"
    rc = cli_main([
        "hull-curvature", "PARENT", "--station", "140",
        "--workspace", workspace, "--svg", str(svg), "--out", str(out),
    ])
    assert rc == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["ok"] is True
    assert doc["source"] == "cage"
    assert doc["station_m"] == 140.0
    assert doc["max_abs_kappa_per_m"] > 0.0
    assert svg.is_file() and svg.stat().st_size > 1000
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert len(payload["points"]) == doc["n_points"]
    assert len(payload["comb"]) == doc["n_points"]
