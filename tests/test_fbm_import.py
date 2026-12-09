"""Tests for the DELFTship .fbm container reader.

The fixtures are synthetic envelopes built in the test (magic, a tiny
JPEG and a zlib stream); no vendor file or data is shipped with the
project.
"""

import json
import struct
import zlib

import pytest

from openhull import SpecValidationError
from openhull.cli import main as cli_main
from openhull.fbm_import import read_fbm

MAGIC = b"/?&#/"
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 16 + b"\xff\xd9"


def make_fbm(tmp_path, *, ident=b"DELFTship\x00", marker=311,
             marker_width=2, source=b"", payload=None, jpeg=True):
    stream = struct.pack("<I", 9) + ident
    if marker_width == 2:
        stream += struct.pack("<H", marker)
    else:
        stream += bytes([marker])
    stream += struct.pack("<I", len(source)) + source + b"\x00"
    stream += b"Demo ship\x00" + b"owner\x00" + b"\x00" * 8
    body = zlib.compress(stream if payload is None else payload)
    data = MAGIC + b"\x00" * 36
    if jpeg:
        data += JPEG
    data += body
    path = tmp_path / "sample.fbm"
    path.write_bytes(data)
    return path, stream


def test_read_fbm_container_and_metadata(tmp_path):
    path, stream = make_fbm(tmp_path, source=b"C:/ships/demo.fbm")
    container = read_fbm(path)
    assert container.version == 9
    assert container.identifier == "DELFTship"
    assert container.type_marker == 311
    assert container.source_path == "C:/ships/demo.fbm"
    assert container.preview_jpeg == JPEG
    assert container.stream == stream
    texts = [text for _offset, text in container.strings]
    assert "Demo ship" in texts
    doc = container.to_dict()
    assert doc["geometry_decoded"] is False
    assert doc["preview_bytes"] == len(JPEG)


def test_read_fbm_trace_flavour_one_byte_marker(tmp_path):
    path, _stream = make_fbm(
        tmp_path, ident=b"DELFTship", marker=216, marker_width=1)
    container = read_fbm(path)
    assert container.type_marker == 216
    assert container.source_path == ""


def test_read_fbm_refuses_bad_magic(tmp_path):
    path = tmp_path / "bad.fbm"
    path.write_bytes(b"not a project" + JPEG + zlib.compress(b"\x00" * 32))
    with pytest.raises(SpecValidationError):
        read_fbm(path)


def test_read_fbm_refuses_missing_preview(tmp_path):
    path, _ = make_fbm(tmp_path, jpeg=False)
    with pytest.raises(SpecValidationError):
        read_fbm(path)


def test_read_fbm_refuses_corrupt_stream(tmp_path):
    path, _ = make_fbm(tmp_path, payload=b"not a delftship stream")
    with pytest.raises(SpecValidationError):
        read_fbm(path)


def test_read_fbm_refuses_missing_file(tmp_path):
    with pytest.raises(SpecValidationError):
        read_fbm(tmp_path / "absent.fbm")


def test_fbm_probe_cli_extracts_preview_and_stream(tmp_path, capsys):
    path, stream = make_fbm(tmp_path, source=b"demo.fbm")
    preview_out = tmp_path / "preview.jpg"
    stream_out = tmp_path / "stream.bin"
    rc = cli_main([
        "fbm-probe", str(path),
        "--preview", str(preview_out),
        "--stream", str(stream_out),
    ])
    assert rc == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["version"] == 9
    assert doc["type_marker"] == 311
    assert preview_out.read_bytes() == JPEG
    assert stream_out.read_bytes() == stream


def test_mcp_fbm_probe_writes_preview_and_stream(tmp_path):
    from openhull.mcp_server import tool_fbm_probe

    path, stream = make_fbm(tmp_path, source=b"demo.fbm")
    doc = json.loads(tool_fbm_probe(
        str(path), stream=True, output_dir=str(tmp_path / "probe"),
        timeout_s=120))
    assert doc["ok"] is True, doc.get("stderr_tail")
    assert doc["result"]["geometry_decoded"] is False
    assert doc["result"]["source_path"] == "demo.fbm"
    assert "sample_preview.jpg" in doc["artifacts"]
    assert "sample_stream.bin" in doc["artifacts"]
    assert (tmp_path / "probe" / "sample_preview.jpg").read_bytes() == JPEG
    assert (tmp_path / "probe" / "sample_stream.bin").read_bytes() == stream
