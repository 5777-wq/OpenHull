"""C6 parametric template mechanism (Stage 2.5) - anchor tests.

Anchors t1-t7: a template reaches the requested Cb/LCB through the
whitelisted scale+Lackenby chain (achieved = requested within the
transform's tolerance), builds are byte-deterministic, unknown
parents and impossible targets refuse with the four elements, the
six-ship-type statistical bands stay BLOCKED (declared, no type
names accepted), and the resulting model bridges into the whole
toolchain without drift.
"""

import json

import numpy as np
import pytest

from openhull import (
    HullModel,
    SpecValidationError,
    build_template,
)
from openhull.hydrostatics import hydrostatics_at


def test_t1_series60_template_reaches_cb_target():
    build = build_template("series60", lpp=100.0, beam=20.0, draft=6.0,
                           cb_target=0.75, name="t60")
    report = build.declaration["template"]["transform"]
    assert report["achieved"]["cb"] == pytest.approx(0.75, abs=1e-4)
    # measured independently on the carried table (the numbers
    # hydrostatics will see), not just the report's own claim
    hs = hydrostatics_at(build.table, 6.0)
    cb_measured = hs.displacement_volume / (100.0 * 20.0 * 6.0)
    assert cb_measured == pytest.approx(0.75, abs=1e-4)


def test_t2_template_build_is_byte_deterministic():
    a = build_template("series60", lpp=100.0, beam=20.0, draft=6.0,
                       cb_target=0.75)
    b = build_template("series60", lpp=100.0, beam=20.0, draft=6.0,
                       cb_target=0.75)
    assert a.to_json() == b.to_json()
    assert a.model.to_json() == b.model.to_json()


def test_t3_unknown_parent_refuses_and_names_the_registry():
    with pytest.raises(SpecValidationError) as ei:
        build_template("bulk_carrier", lpp=100.0, beam=20.0, draft=6.0)
    assert ei.value.field == "template parent"
    assert "ship_type" in str(ei.value)


def test_t4_type_name_is_not_a_geometry_parent():
    """A ship TYPE name is a ship_types registry id (the advisory
    report), never a geometry parent - it must not slip through."""
    with pytest.raises(SpecValidationError) as ei:
        build_template("tanker", lpp=100.0, beam=20.0, draft=6.0)
    assert ei.value.field == "template parent"


def test_t5_impossible_cb_refuses():
    with pytest.raises(SpecValidationError):
        build_template("series60", lpp=100.0, beam=20.0, draft=6.0,
                       cb_target=0.05)


@pytest.mark.timeout(600)
@pytest.mark.slow
def test_t6_jbc_template_reaches_lcb_target():
    build = build_template("jbc", lpp=180.0, beam=32.0, draft=10.0,
                           lcb_target_pct=2.0)
    report = build.declaration["template"]["transform"]
    assert report["achieved"]["lcb_pct_lpp"] == pytest.approx(2.0,
                                                              abs=5e-3)
    hs = hydrostatics_at(build.table, 10.0)
    # hs.lcb is already % Lpp with forward positive
    assert hs.lcb == pytest.approx(2.0, abs=5e-3)


def test_t7_template_bridges_without_drift():
    """The template's HullModel is the standard offsets bridge - its
    mesh matches the direct bridge of the same table to the last
    float."""
    build = build_template("series60", lpp=100.0, beam=20.0, draft=6.0,
                           cb_target=0.75)
    direct = HullModel.from_offsets_table(build.table, name="direct")
    m1 = build.model.to_skin_mesh(nu=12, nv=12)
    m2 = direct.to_skin_mesh(nu=12, nv=12)
    assert float(np.abs(m1.points - m2.points).max()) == 0.0
    doc = json.loads(build.to_json())
    assert doc["template"]["dimensions_m"] == {"lpp": 100.0,
                                               "beam": 20.0,
                                               "draft": 6.0}
    assert "REGISTERED" in doc["template"]["statistical_type_bands"]
