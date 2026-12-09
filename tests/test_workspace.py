"""Shared workspace state layer (Stage 1 increment 1.1) - anchor tests.

Anchors w1-w4 of the Stage 1 plan (owner-approved 2026-11-28; the
blueprint's Stage 1 first checklist item; contracts in
ARCHITECTURE.md section 3.2).  Infrastructure only - the snapshot's
displacement figures reuse the whitelisted even-keel hydrostatics
chain, so no new formula enters AGENTS.md section 5.

Constitution provenance: AGENTS.md section 7 (AI-first tri-surface,
workspace handles) and section 8 (deterministic, no hidden globals -
the workspace is an explicit object, snapshots frozen, no wall clock).
"""

import json

import numpy as np
import pytest

from openhull import (
    OffsetsTable,
    SpecValidationError,
    Workspace,
    jbc_parent_offsets,
    load_parent_offsets,
)
from openhull.hydrostatics import hydrostatics_at


def _box_table(lpp=100.0, beam=20.0, depth=20.0):
    """Rectangular barge: vertical sides, flat bottom, flat deck."""
    return OffsetsTable(
        lpp=lpp, beam=beam,
        stations=np.linspace(0.0, lpp, 21),
        waterlines=np.linspace(0.0, depth, 5),
        half_breadths=np.full((21, 5), beam / 2.0),
    )


# ---------------------------------------------------------------------------
# w1 - snapshot figures are the whitelisted chain, exactly
# ---------------------------------------------------------------------------

def test_w1_box_snapshot_exact_and_identity_with_chain():
    """The box registered at its full depth: Cb = 1.0 and
    grad = L*B*D exactly; the snapshot volume must be the whitelisted
    hydrostatics chain's own number to the last float (the workspace
    NEVER recomputes displacement)."""
    table = _box_table()
    ws = Workspace()
    snap = ws.register_hull(table, "barge_01", label="Test barge")
    assert snap.volume_m3 == pytest.approx(100.0 * 20.0 * 20.0, rel=1e-12)
    assert snap.cb == pytest.approx(1.0, rel=1e-12)
    assert (snap.lpp_m, snap.beam_m, snap.draft_m) == (100.0, 20.0, 20.0)
    assert (snap.stations, snap.waterlines) == (21, 5)
    direct = hydrostatics_at(table, 20.0)
    assert snap.volume_m3 == direct.displacement_volume
    assert snap.cb == direct.cb
    assert snap.label == "Test barge"
    assert snap.step == 0          # deterministic ordinal, no clock


# ---------------------------------------------------------------------------
# w2 - tier-3 anchor: the JBC analytic parent at its fitted target
# ---------------------------------------------------------------------------

@pytest.mark.timeout(600)
@pytest.mark.slow
def test_w2_jbc_parent_snapshot_hits_fitted_cb():
    """jbc_parent_offsets is built AT the block-coefficient target
    0.8580 (NMRI): the workspace snapshot must reproduce it - the
    registration path adds nothing that could bend the number."""
    table = jbc_parent_offsets()
    ws = Workspace()
    snap = ws.register_hull(table, "jbc_reference")
    assert snap.cb == pytest.approx(0.8580, rel=5e-3)
    assert snap.volume_m3 > 0.0
    assert snap.draft_m == pytest.approx(float(np.max(table.waterlines)))


@pytest.mark.timeout(600)
@pytest.mark.slow
def test_w2_series60_registers_with_chain_identity():
    """Second parent: packaged Series 60 - volume identity with the
    whitelisted chain and deterministic handle ordering."""
    s60 = load_parent_offsets()
    jbc = jbc_parent_offsets()
    ws = Workspace()
    ws.register_hull(s60, "s60_parent")
    ws.register_hull(jbc, "jbc_parent")
    assert ws.hull_ids() == ("s60_parent", "jbc_parent")  # registration order
    hs = hydrostatics_at(s60, float(np.max(s60.waterlines)))
    assert ws.hull("s60_parent").volume_m3 == hs.displacement_volume


# ---------------------------------------------------------------------------
# w3 - determinism: same ops on two workspaces -> identical JSON
# ---------------------------------------------------------------------------

def test_w3_deterministic_and_json_round_trip():
    """Two fresh workspaces running the same registration sequence
    produce byte-identical to_dict() JSON (no wall clock anywhere),
    and the JSON round-trips."""
    def run(ws: Workspace) -> None:
        ws.register_hull(_box_table(), "barge_01")
        ws.register_hull(load_parent_offsets(), "s60_parent")

    a, b = Workspace(), Workspace()
    run(a)
    run(b)
    blob_a = json.dumps(a.to_dict(), sort_keys=True)
    blob_b = json.dumps(b.to_dict(), sort_keys=True)
    assert blob_a == blob_b
    restored = json.loads(blob_a)
    assert restored["hulls"][0]["cb"] == pytest.approx(1.0, rel=1e-12)
    assert [e["kind"] for e in restored["events"]] == \
        ["hull_registered", "hull_registered"]


@pytest.mark.timeout(600)
@pytest.mark.slow
def test_w3_subscribers_receive_replayable_events_in_order():
    """A live subscriber sees exactly the events the log stores, in
    the same order, with the same ordinals (live push and replay can
    never disagree)."""
    seen = []
    ws = Workspace()
    ws.subscribe(seen.append)
    ws.register_hull(_box_table(), "barge_01")
    ws.register_hull(jbc_parent_offsets(), "jbc_reference")
    assert [e.step for e in seen] == [0, 1]
    assert [e.kind for e in seen] == ["hull_registered", "hull_registered"]
    assert [e.hull_id for e in seen] == ["barge_01", "jbc_reference"]
    assert seen[0].to_dict() == ws.events()[0].to_dict()
    assert seen[1].to_dict() == ws.events()[1].to_dict()


def test_w3_subscription_order_is_deterministic():
    """Subscribers fire in subscription order (the GUI server hangs
    several taps; their order must never depend on set iteration)."""
    order = []
    ws = Workspace()
    ws.subscribe(lambda e: order.append("first"))
    ws.subscribe(lambda e: order.append("second"))
    ws.register_hull(_box_table(), "barge_01")
    assert order == ["first", "second"]


# ---------------------------------------------------------------------------
# w4 - refusals carry the four elements
# ---------------------------------------------------------------------------

@pytest.mark.timeout(600)
@pytest.mark.slow
def test_w4_duplicate_handle_refuses_and_preserves_history():
    ws = Workspace()
    ws.register_hull(_box_table(), "barge_01")
    original = ws.hull("barge_01")
    with pytest.raises(SpecValidationError) as ei:
        ws.register_hull(jbc_parent_offsets(), "barge_01")
    assert ei.value.field == "hull_id"
    message = str(ei.value)
    assert "barge_01" in message
    assert "_rev2" in message            # names the correct alternative
    assert ws.hull("barge_01") == original   # history untouched


def test_w4_unknown_handle_refuses_listing_known_ones():
    ws = Workspace()
    ws.register_hull(_box_table(), "barge_01")
    with pytest.raises(SpecValidationError) as ei:
        ws.hull("ghost_ship")
    assert ei.value.field == "hull_id"
    assert "barge_01" in str(ei.value)   # the refusal lists what IS known


def test_w4_blank_handle_refuses():
    ws = Workspace()
    for bad in ("", "   "):
        with pytest.raises(SpecValidationError) as ei:
            ws.register_hull(_box_table(), bad)
        assert ei.value.field == "hull_id"


def test_w4_non_table_input_refuses():
    ws = Workspace()
    with pytest.raises(SpecValidationError) as ei:
        ws.register_hull({"lpp": 100.0}, "bad_input")
    assert ei.value.field == "hull source"
    assert "OffsetsTable" in str(ei.value)


def test_w4_non_callable_subscriber_refuses():
    ws = Workspace()
    with pytest.raises(SpecValidationError) as ei:
        ws.subscribe("not-a-callback")
    assert ei.value.field == "callback"


def test_save_is_atomic_and_leaves_no_temporary_file(tmp_path):
    """Third-party review P1-3: a failed replace must not truncate the
    ledger, and a successful save must not leave a .tmp sibling."""
    ws = Workspace()
    ws.register_hull(_box_table(), "barge")
    path = tmp_path / "ws.json"
    ws.save(path)
    assert json.loads(path.read_text(encoding="utf-8"))["schema"]
    assert not list(tmp_path.glob(".ws.json.*.tmp"))

    before = path.read_bytes()
    ws.register_hull(_box_table(), "barge_2")
    import openhull.workspace as workspace_mod

    def _boom(_src, _dst):
        raise OSError("simulated replace failure")

    original = workspace_mod.os.replace
    workspace_mod.os.replace = _boom
    try:
        with pytest.raises(OSError):
            ws.save(path)
    finally:
        workspace_mod.os.replace = original
    # the old ledger is byte-identical, and the temp file was cleaned
    assert path.read_bytes() == before
    assert not list(tmp_path.glob(".ws.json.*.tmp"))
