"""Decode an EP project TAR back into an ``ep.project.v1``-shaped document.

The inverse of `kmorrill/ep-series-sysex`'s ``epsysex.compile.compile_project``
(see references/repos/ep-series-sysex/epsysex/compile.py and
docs/project-format.md). Byte offsets and confidence markers below mirror
that doc exactly; anything marked *unknown*/*disputed* there is decoded as
raw bytes here rather than guessed at.

This module is intentionally self-contained (no import of ``epsysex``): the
project's architecture keeps the adapter/model layer independent of the
vendored reference clone, which is not a committed dependency (see
../scripts/fetch-references.sh and ../.gitignore).

Design choice — auto-detect shape from the bytes, not a passed-in profile:
* pad record size comes directly from the TAR member's own recorded size
  (26 native / 27 Sample-Tool / 29 Riddim) — no ambiguity, no guessing.
* pattern header dialect is read from header byte 0 (0 = EP 4-byte header,
  1 = Riddim 6-byte header) rather than requiring the caller to already know
  the product.

Round-trip contract: decode_project() output is meant to be re-compiled with
``epsysex.compile.compile_project(doc, base_archive=<original tar_bytes>)``
for a *patch* — you only need to re-author the specific pads/patterns/fx you
changed; untouched members and undecoded bytes are preserved byte-for-byte
by compile_project's patch mode, not by anything in this module. Members
this module doesn't understand (e.g. the Riddim ``live`` member, or a future
firmware's new member) are preserved as ``rawMembers`` entries so a
decode -> recompile round trip never silently drops data.
"""
from __future__ import annotations

import base64
import struct

GROUPS = "ABCD"
FADER_PARAMETERS = (
    "level", "pitch", "time", "lowpass", "highpass", "fx",
    "attack", "release", "pan", "tune", "velocity", "modulation",
)
FX_TYPE_NAMES = {
    0: "off", 1: "delay", 2: "reverb", 3: "distortion",
    4: "chorus", 5: "filter", 6: "compressor",
}

SCENE_HEADER_SIZE = 7
SCENE_CHUNK_SIZE = 6
SCENE_CURSOR_OFFSET = SCENE_HEADER_SIZE + 99 * SCENE_CHUNK_SIZE + 3
SONG_LENGTH_OFFSET = SCENE_HEADER_SIZE + 99 * SCENE_CHUNK_SIZE + 11
SONG_ENTRIES_OFFSET = SCENE_HEADER_SIZE + 99 * SCENE_CHUNK_SIZE + 12
DEFAULT_SCENE_CHUNK = bytes([0, 0, 0, 0, 4, 4])


class DecodeError(ValueError):
    """Malformed or unrecognized member payload."""


def _u16le(data, offset):
    return struct.unpack_from("<H", data, offset)[0]


def _i8(data, offset):
    return struct.unpack_from("<b", data, offset)[0]


def _f32le(data, offset):
    return struct.unpack_from("<f", data, offset)[0]


# ---------------------------------------------------------------------------
# Minimal TAR member walker (device dialect — see docs/project-format.md
# "The EP TAR dialect"). Reimplemented locally rather than imported so this
# module has no dependency on the vendored, gitignored reference clone.
# ---------------------------------------------------------------------------

def _iter_tar_members(tar_bytes):
    offset = 0
    block = 512
    while offset + block <= len(tar_bytes):
        header = tar_bytes[offset:offset + block]
        if header == b"\0" * block:
            break
        size_text = header[124:136].split(b"\0", 1)[0].strip() or b"0"
        size = int(size_text, 8)
        typeflag = chr(header[156]) if header[156] else "0"
        name = header[0:100].split(b"\0", 1)[0].decode("utf-8", errors="replace")
        content_start = offset + block
        yield name, tar_bytes[content_start:content_start + size], typeflag
        padding = (block - (size % block)) % block
        offset = content_start + size + padding


# ---------------------------------------------------------------------------
# Pad record — pads/{group}/pNN (26 B native / 27 B Sample-Tool / 29 B Riddim)
# Byte map: docs/project-format.md "Pad record"
# ---------------------------------------------------------------------------

def decode_pad(payload):
    """Decode one pad record. Fields follow compile.encode_pad's byte map."""
    if len(payload) < 26:
        raise DecodeError(f"pad record too short: {len(payload)} bytes (need >= 26)")
    if payload[0] != 0:
        raise DecodeError(
            f"pad record byte 0 = {payload[0]!r}, expected 0 "
            "(nonzero silences the pad per the safety invariant — this is likely not a real pad record)"
        )
    pad = {
        "slot": _u16le(payload, 1),
        "midiChannel": payload[3],
        "trimStart": struct.unpack_from("<I", payload, 4)[0],
        "trimEnd": struct.unpack_from("<I", payload, 8)[0],
        "sampleBpm": round(_f32le(payload, 12), 6),
        "amplitude": payload[16],
        "pitch": _i8(payload, 17),
        "pan": _i8(payload, 18),
        "attack": payload[19],
        "release": payload[20],
        "timeMode": payload[21],
        "chokeGroup": payload[22],
        "playMode": payload[23],
        "rootNote": payload[24],
    }
    if len(payload) >= 27:
        pad["pitchFraction"] = _i8(payload, 26)
    if len(payload) > 27:
        # Bytes 27+ (Riddim 29-byte records): supertone knobX/knobY per
        # compile.encode_pad *when the pad is a supertone pad*, but nothing
        # in project-format.md distinguishes that from an ordinary EP-40
        # sample pad's padding at this offset. Surface raw, don't guess.
        pad["extraBytesHex"] = payload[27:].hex()
    return pad


# ---------------------------------------------------------------------------
# Pattern member — patterns/{group}NN
# Byte map: docs/project-format.md "Pattern member"
# ---------------------------------------------------------------------------

def decode_pattern_member(name, payload):
    """Decode a pattern member. Dialect auto-detected from header byte 0."""
    if len(payload) < 4:
        raise DecodeError(f"pattern member too short: {len(payload)} bytes")
    dialect = "ep40" if payload[0] == 1 else "ep"
    if dialect == "ep40":
        if len(payload) < 6:
            raise DecodeError("ep40-dialect pattern header needs 6 bytes")
        bars = payload[1]
        header_marker = payload[2:4]  # documented as 0xFF 0xFF; preserved, not enforced
        count = _u16le(payload, 4)
        body = payload[6:]
    else:
        bars = payload[1]
        header_marker = None
        count = payload[2]
        header_byte3 = payload[3]  # unknown; preserved for round-trip inspection
        body = payload[4:]

    events = []
    automation = []
    expected_len = count * 8
    if len(body) < expected_len:
        raise DecodeError(
            f"{name}: header claims {count} records ({expected_len} bytes) "
            f"but only {len(body)} bytes follow"
        )
    for index in range(count):
        record = body[index * 8:index * 8 + 8]
        tick = _u16le(record, 0)
        marker = record[2]
        # Automation records use marker 0x01 (0x05 also documented valid);
        # every real note-hit padByte is (pad-1)*8, i.e. a multiple of 8 in
        # 0..88 — markers 1/5 never collide with that set. See
        # "Fader-automation record" in docs/project-format.md.
        if marker % 8 != 0 or marker > 88:
            automation.append({
                "tick": tick,
                "recordType": marker,
                "parameterID": record[3],
                "value": _u16le(record, 5),
                "trailByte": record[7],  # 0x00 normally; ep40 supertone shows 6/8/16, undecoded
            })
        else:
            pad_number = marker // 8 + 1
            events.append({
                "tick": tick,
                "padByte": marker,
                "pad": pad_number,
                "note": record[3],
                "velocity": record[4],
                "duration": _u16le(record, 5),
                "flag": record[7],
            })

    result = {"id": _pattern_id_from_name(name), "bars": bars, "events": events, "automation": automation}
    if dialect == "ep":
        result["headerByte3"] = header_byte3
    else:
        result["headerMarkerHex"] = header_marker.hex()
    return result


def _pattern_id_from_name(name):
    base = name.rsplit("/", 1)[-1]
    if len(base) != 3 or base[0].upper() not in GROUPS or not base[1:].isdigit():
        raise DecodeError(f"unrecognized pattern member name: {name!r}")
    return base.upper()


# ---------------------------------------------------------------------------
# scenes member (712 B)
# Byte map: docs/project-format.md "`scenes` member"
# ---------------------------------------------------------------------------

def decode_scenes_member(payload):
    if len(payload) != 712:
        raise DecodeError(f"scenes member must be 712 bytes, got {len(payload)}")
    header_raw = payload[0:5]  # documented all-zero/unknown; preserved raw
    chunks = []
    for index in range(99):
        offset = SCENE_HEADER_SIZE + index * SCENE_CHUNK_SIZE
        chunks.append(payload[offset:offset + SCENE_CHUNK_SIZE])

    # Trim trailing default (unused) chunks so the decoded list mirrors the
    # compact `scenes: [...]` shape compile.make_scenes_member expects back.
    last_defined = -1
    for index, chunk in enumerate(chunks):
        if chunk != DEFAULT_SCENE_CHUNK:
            last_defined = index
    scene_count_byte = payload[SCENE_HEADER_SIZE + 99 * SCENE_CHUNK_SIZE + 3]
    keep = max(last_defined + 1, scene_count_byte, 1 if last_defined >= 0 or scene_count_byte else 0)

    scenes = []
    for chunk in chunks[:keep]:
        scenes.append({
            "groupPatterns": list(chunk[0:4]),
            "timeSignature": [chunk[4], chunk[5]],
        })

    song_length = payload[SONG_LENGTH_OFFSET]
    song = list(payload[SONG_ENTRIES_OFFSET:SONG_ENTRIES_OFFSET + song_length])

    return {
        "headerRawHex": header_raw.hex(),
        "scenes": scenes,
        "currentScene": scene_count_byte,
        "song": song,
    }


# ---------------------------------------------------------------------------
# settings member (~222/224 B)
# Byte map: docs/project-format.md "`settings` member"
# ---------------------------------------------------------------------------

def decode_settings_member(payload):
    if len(payload) not in (222, 224):
        raise DecodeError(f"settings member must be 222 or 224 bytes, got {len(payload)}")
    bpm = round(_f32le(payload, 4), 6)
    group_faders = []
    bases = [[None] * 12 for _ in GROUPS]
    for group_index in range(4):
        for param_index in range(12):
            offset = 24 + group_index * 48 + param_index * 4
            value = _f32le(payload, offset)
            bases[group_index][param_index] = round(value, 6)
            if value != -1.0:
                group_faders.append({
                    "group": GROUPS[group_index],
                    "parameter": param_index,
                    "parameterName": FADER_PARAMETERS[param_index],
                    "baseValue": round(value, 6),
                })
    assignment = {GROUPS[i]: payload[216 + i] for i in range(4)}
    return {
        "bpm": bpm,
        "groupFaders": group_faders,
        "faderBasesRaw": bases,  # full 4x12 table incl. untouched (-1.0) slots, for inspection
        "assignment": assignment,
        "unknownPrefixHex": payload[0:4].hex(),
        "unknownMidHex": payload[8:24].hex(),
        "disputedTailHex": payload[220:].hex(),
    }


# ---------------------------------------------------------------------------
# fx_settings member (144/152/160 B)
# Byte map: docs/project-format.md "`fx_settings` member"
# ---------------------------------------------------------------------------

def decode_fx_settings_member(payload):
    if len(payload) not in (144, 152, 160):
        raise DecodeError(f"fx_settings member must be 144, 152, or 160 bytes, got {len(payload)}")
    fx_type = payload[4]
    result = {
        "type": FX_TYPE_NAMES.get(fx_type, fx_type),
        "unknownBytes8to11Hex": payload[8:12].hex(),
    }
    if fx_type:
        result["parameters"] = {
            "x": round(_f32le(payload, 12 + (fx_type - 1) * 4), 6),
            "y": round(_f32le(payload, 76 + (fx_type - 1) * 4), 6),
        }
    if len(payload) >= 144:
        result["outputCompressor"] = {
            "drive": round(_f32le(payload, 136), 6),
            "speed": round(_f32le(payload, 140), 6),
        }
    if len(payload) >= 160:
        routing = {}
        for index, group in enumerate(GROUPS):
            word = _u16le(payload, 152 + index * 2)
            routing[group] = {
                "destination": bool(word & 0x8000),
                "sourcePads": [pad for pad in range(1, 13) if word & (1 << (pad - 1))],
            }
        result["sidechain"] = {
            "length": round(_f32le(payload, 144), 6),
            "shape": round(_f32le(payload, 148), 6),
            "routing": routing,
        }
    return result


# ---------------------------------------------------------------------------
# Whole-project decoder
# ---------------------------------------------------------------------------

def decode_project(tar_bytes):
    """Decode a project TAR into an ``ep.project.v1``-shaped document.

    Unrecognized members (directories, the Riddim ``live`` member, anything
    from a future firmware) are preserved verbatim under ``rawMembers`` so
    nothing is silently dropped. ``baseArchiveBase64`` carries the original
    bytes through for direct use as
    ``compile_project(doc, base_archive=...)``'s patch base.
    """
    doc = {
        "schema": "ep.project.v1",
        "pads": [],
        "patterns": [],
        "rawMembers": [],
        "baseArchiveBase64": base64.b64encode(tar_bytes).decode("ascii"),
    }
    for name, payload, typeflag in _iter_tar_members(tar_bytes):
        if typeflag == "5":
            continue  # directory entry, nothing to decode
        try:
            if name.startswith("pads/") and name.count("/") == 2:
                _, group, pad_name = name.split("/")
                if group.upper() not in GROUPS or not pad_name.startswith("p"):
                    raise DecodeError(f"unrecognized pad member name: {name!r}")
                pad = decode_pad(payload)
                pad["group"] = group.upper()
                pad["pad"] = int(pad_name[1:])
                doc["pads"].append(pad)
            elif name.startswith("patterns/"):
                doc["patterns"].append(decode_pattern_member(name, payload))
            elif name == "scenes":
                scenes_doc = decode_scenes_member(payload)
                doc["scenes"] = scenes_doc["scenes"]
                doc["song"] = scenes_doc["song"]
                doc["currentScene"] = scenes_doc["currentScene"]
                doc["scenesHeaderRawHex"] = scenes_doc["headerRawHex"]
            elif name == "settings":
                doc["settings"] = decode_settings_member(payload)
            elif name == "fx_settings":
                doc["fxSettings"] = decode_fx_settings_member(payload)
            else:
                doc["rawMembers"].append({"name": name, "base64": base64.b64encode(payload).decode("ascii")})
        except DecodeError as exc:
            # Never drop data because one member didn't parse — keep it raw
            # and let the caller decide whether that's acceptable.
            doc["rawMembers"].append({
                "name": name,
                "base64": base64.b64encode(payload).decode("ascii"),
                "decodeError": str(exc),
            })
    doc["pads"].sort(key=lambda p: (p["group"], p["pad"]))
    doc["patterns"].sort(key=lambda p: p["id"])
    return doc
