"""Tests for the offsets-table -> sparse Catmull-Clark cage conversion.

Anchors:
  * the uniform cubic B-spline inverse passes through every sampled row
    (1e-12), the core of the DELFTship-style cage reconstruction;
  * the Series 60 parent becomes a 13 x 9 symmetric cage (145
    vertices including the two end-cap centres) with measured RMS
    deviation ~0.28 m; a 17 x 11 cage meets the AGENTS.md section-4
    hydrostatic gates;
  * moving one control vertex moves the limit surface (the design loop);
  * bad control counts and unnamed cages refuse.
"""

import json
from pathlib import Path

import numpy as np
import pytest

from openhull import SpecValidationError
from openhull.cli import main as cli_main
from openhull.geometry import load_offsets_csv
from openhull.hull_cage import (
    _invert_uniform_cubic,
    cage_control_points,
    cage_deviation,
    cage_from_offsets,
    cage_hydrostatic_report,
)
from openhull.model_registry import get_subdiv_cage, subdiv_path_for
from openhull.subdiv_hull import subdiv_to_model_mesh

CSV = Path(__file__).resolve().parents[1] / "examples" / "data" / \
    "parent_hull_offsets.csv"


def series60():
    return load_offsets_csv(str(CSV), lpp=280.0, beam=45.0, draft=16.5)


def test_uniform_inverse_satisfies_the_delftship_system():
    """The inverse is defined by the DELFTship matrix M = [1; 1/6,2/3,1/6; 1]:
    the pinned ends are the end samples, and every interior control row
    satisfies (C[i-1] + 4 C[i] + C[i+1]) / 6 = P[i]."""
    n = 11
    data = np.column_stack([
        np.linspace(0.0, 10.0, n),
        np.sin(np.linspace(0.0, 2.0, n)),
    ])
    recovered = _invert_uniform_cubic(data)
    assert np.allclose(recovered[0], data[0])
    assert np.allclose(recovered[-1], data[-1])
    for i in range(1, n - 1):
        averaged = (recovered[i - 1] + 4.0 * recovered[i]
                    + recovered[i + 1]) / 6.0
        assert np.allclose(averaged, data[i], atol=1e-12)


def test_uniform_inverse_edge_counts():
    two = _invert_uniform_cubic(np.array([[0.0], [1.0]]))
    assert two.shape == (2, 1)
    assert two[:, 0].tolist() == [0.0, 1.0]
    three_data = np.array([[0.0], [1.0], [3.0]])
    three = _invert_uniform_cubic(three_data)
    assert np.allclose((three[0] + 4.0 * three[1] + three[2]) / 6.0,
                       three_data[1], atol=1e-12)


def test_cage_from_series60_is_sparse_and_deterministic():
    table = series60()
    first = cage_from_offsets(table, n_ctrl_u=13, n_ctrl_v=9)
    second = cage_from_offsets(table, n_ctrl_u=13, n_ctrl_v=9)
    assert first.vertices == second.vertices
    assert first.faces == second.faces
    assert first.symmetry == "port_starboard"
    assert 130 <= len(first.vertices) <= 160
    assert all(vertex[1] >= 0.0 for vertex in first.vertices)
    assert first.levels == 3
    x, z, y = cage_control_points(table, n_ctrl_u=13, n_ctrl_v=9)
    assert x.shape == (13,) and z.shape == (9,)
    assert y.shape == (13, 9)
    assert np.all(y > 0.0)


def test_cage_deviation_within_calibrated_band():
    table = series60()
    cage = cage_from_offsets(table)
    report = cage_deviation(table, cage)
    assert report["n_samples"] > 400
    assert report["max_abs_m"] < 1.2          # measured 1.028 m
    assert report["rms_abs_m"] < 0.35         # measured 0.276 m
    assert report["max_rel_half_beam"] < 0.05  # measured 0.0457


def test_17x11_cage_meets_the_hydrostatic_gates():
    table = series60()
    cage = cage_from_offsets(table, n_ctrl_u=17, n_ctrl_v=11)
    report = cage_hydrostatic_report(table, cage, draft_m=16.5)
    delta = report["delta"]
    assert abs(delta["displacement_rel"]) <= 0.01
    assert abs(delta["cb"]) <= 0.005
    assert abs(delta["km_rel"]) <= 0.02


def test_moving_a_cage_vertex_changes_the_limit_surface():
    table = series60()
    cage = cage_from_offsets(table, n_ctrl_u=9, n_ctrl_v=7)
    vertices = np.asarray(cage.vertices)
    index = int(np.argmax(vertices[:, 1]))       # widest starboard vertex
    moved = cage.moved_vertex(
        index, (float(vertices[index, 0]),
                float(vertices[index, 1]) + 0.3,
                float(vertices[index, 2])))
    base = subdiv_to_model_mesh(cage, levels=1)
    edited = subdiv_to_model_mesh(moved, levels=1)
    assert edited.vertices.shape == base.vertices.shape
    displacement = np.linalg.norm(
        edited.vertices - base.vertices, axis=1).max()
    assert displacement > 0.1


@pytest.mark.parametrize("kwargs", [
    {"n_ctrl_u": 3},
    {"n_ctrl_v": 3},
    {"n_ctrl_u": 999},
    {"n_ctrl_v": 999},
])
def test_bad_control_counts_refuse(kwargs):
    with pytest.raises(SpecValidationError):
        cage_from_offsets(series60(), **kwargs)


def test_unnamed_cage_refuses():
    with pytest.raises(SpecValidationError):
        cage_from_offsets(series60(), name="  ")


def test_hull_cage_cli_registers_the_workspace_sidecar(tmp_path, capsys):
    workspace = str(tmp_path / "ws.json")
    rc = cli_main([
        "hull-register", str(CSV),
        "--lpp", "280", "--beam", "45", "--draft", "16.5",
        "--hull-id", "PARENT", "--workspace", workspace,
    ])
    assert rc == 0
    capsys.readouterr()
    net_out = tmp_path / "parent_cage.json"
    rc = cli_main([
        "hull-cage", "PARENT",
        "--workspace", workspace,
        "--net-out", str(net_out),
    ])
    assert rc == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["ok"] is True
    assert doc["registered"] is True
    assert doc["control_vertices"] >= 100
    sidecar = subdiv_path_for(workspace)
    stored = get_subdiv_cage(sidecar, "PARENT")
    assert stored is not None
    assert len(stored["vertices"]) == doc["control_vertices"]
    assert net_out.is_file()
