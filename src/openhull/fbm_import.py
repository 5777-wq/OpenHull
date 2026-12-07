"""DELFTship ``.fbm`` project container reader (cleanroom, read-only).

The container is documented from the project's own black-box analysis:
a 41-byte (33 for one sample) header, a complete JPEG preview, then a
zlib-compressed ``TFreeFileBuffer`` serialization stream.  This module
reads that envelope and the stream's fixed metadata prefix (version,
identifier, type marker, source path, printable project strings) so a
project can be inspected without the vendor application.

Scope boundary: the geometry/entity block layout after the metadata
prefix is NOT decoded yet (the dossier's D.5).  This reader therefore
does not pretend to import hull geometry; it extracts the preview JPEG,
the decompressed stream and the metadata for further analysis, and
refuses clearly when the envelope is not a DELFTship project.

No third-party code or data is embedded: the format was inferred from
the file's own bytes (magic ``/?&#/``, JPEG SOI/EOI, zlib header), and
the tests build a synthetic container.
"""

from __future__ import annotations

import re
import struct
import zlib
from dataclasses import dataclass
from pathlib import Path

from .spec import SpecValidationError, require

__all__ = ["FbmContainer", "read_fbm"]

_MAGIC = b"/?&#/"
_JPEG_SOI = b"\xff\xd8\xff"
_JPEG_EOI = b"\xff\xd9"
_IDENT = b"DELFTship"
_STRING = re.compile(rb"[ -~]{4,120}")
_METADATA_SCAN_BYTES = 2048


@dataclass(frozen=True)
class FbmContainer:
    """One read-only DELFTship project envelope."""

    path: str
    header: bytes
    preview_jpeg: bytes
    stream: bytes
    version: int
    identifier: str
    type_marker: int
    source_path: str
    strings: tuple[tuple[int, str], ...]

    def to_dict(self) -> dict:
        return {
            "path": self.path,
            "container_bytes": Path(self.path).stat().st_size,
            "header_bytes": len(self.header),
            "preview_bytes": len(self.preview_jpeg),
            "stream_bytes": len(self.stream),
            "version": int(self.version),
            "identifier": self.identifier,
            "type_marker": int(self.type_marker),
            "source_path": self.source_path,
            "strings": [[int(offset), text] for offset, text in self.strings],
            "geometry_decoded": False,
            "note": ("container + metadata reader only; the geometry/entity "
                     "block after the metadata prefix is not decoded"),
        }


def _read_metadata_prefix(stream: bytes) -> tuple[int, str, int, str]:
    require(
        len(stream) >= 16,
        "fbm stream", f"{len(stream)} bytes", ">= 16 bytes",
        "the decompressed stream is shorter than the fixed metadata prefix.")
    version = struct.unpack_from("<I", stream, 0)[0]
    off = 4
    # Samples write the identifier either NUL-terminated (10 bytes) or as
    # the bare 9 characters (the VW beetle project, type marker 216).
    if stream[off:off + 10] == _IDENT + b"\x00":
        off += 10
    elif stream[off:off + 9] == _IDENT:
        off += 9
    else:
        raise SpecValidationError(
            "fbm identifier", stream[off:off + 16],
            "NUL-terminated or bare 'DELFTship'",
            "the decompressed stream is not a DELFTship project stream.")
    identifier = "DELFTship"
    # The type marker width varies with the project flavour: the ship
    # projects carry u16 0x0137 (311), the trace/VW file a single byte
    # 0xd8 (216).  Accept the first width whose following u32 source-path
    # length is plausible.
    chosen: tuple[int, int, int] | None = None
    for width in (2, 1):
        if off + width + 4 > len(stream):
            continue
        marker = int.from_bytes(stream[off:off + width], "little")
        path_off = off + width
        path_len = struct.unpack_from("<I", stream, path_off)[0]
        if path_len <= 4096 and path_off + 4 + path_len <= len(stream):
            chosen = (marker, width, path_len)
            break
    require(
        chosen is not None,
        "fbm type marker", off, "u16 (ship) or u8 (trace) marker followed "
        "by a plausible source-path length",
        "the stream metadata does not match either known project flavour.")
    type_marker, width, path_len = chosen
    off += width + 4
    source_path = stream[off:off + path_len].decode("ascii", "replace")
    return int(version), identifier, int(type_marker), source_path


def read_fbm(path: str | Path) -> FbmContainer:
    """Read the ``.fbm`` envelope, preview and decompressed stream.

    Args:
        path: a DELFTship ``.fbm`` file.

    Returns:
        :class:`FbmContainer` with the header bytes, JPEG preview,
        decompressed stream, fixed metadata and printable strings.

    Raises:
        SpecValidationError: not a DELFTship envelope, no JPEG preview,
            or the zlib stream is corrupt.
    """
    source = Path(path)
    require(
        source.is_file(),
        "fbm path", str(source), "an existing .fbm file",
        "the project file does not exist.")
    data = source.read_bytes()
    require(
        data.startswith(_MAGIC),
        "fbm magic", data[:5].hex(" "), _MAGIC.hex(" "),
        "the file does not start with the DELFTship container magic.")
    soi = data.find(_JPEG_SOI, len(_MAGIC))
    require(
        soi > 0,
        "fbm JPEG preview", "missing", "JPEG SOI after the container header",
        "the container carries no JPEG preview; this is not a standard "
        "DELFTship project envelope.")
    eoi = data.find(_JPEG_EOI, soi + len(_JPEG_SOI))
    require(
        eoi > soi,
        "fbm JPEG preview", "unterminated", "JPEG EOI",
        "the preview JPEG has no EOI marker.")
    eoi += len(_JPEG_EOI)
    payload = data[eoi:]
    try:
        stream = zlib.decompress(payload)
    except zlib.error as error:
        raise SpecValidationError(
            "fbm zlib stream", str(error), "a zlib-compressed stream",
            "the bytes after the JPEG preview are not a valid zlib stream."
        ) from error
    version, identifier, type_marker, source_path = _read_metadata_prefix(
        stream)
    strings: list[tuple[int, str]] = []
    for match in _STRING.finditer(stream[:_METADATA_SCAN_BYTES]):
        text = match.group().decode("ascii", "replace")
        if sum(ch.isalpha() for ch in text) >= 2:
            strings.append((int(match.start()), text))
    return FbmContainer(
        path=str(source),
        header=data[:soi],
        preview_jpeg=data[soi:eoi],
        stream=stream,
        version=version,
        identifier=identifier,
        type_marker=type_marker,
        source_path=source_path,
        strings=tuple(strings),
    )
