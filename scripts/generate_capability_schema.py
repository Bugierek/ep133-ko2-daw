"""Generate schema/ep133-capabilities.json and EP133_MAPPING.md (Phase 1).

Per PROJECT_PLAN.md Phase 1: a machine-readable capability database that's
the single source of truth for both UI metadata and validation, plus a
generated markdown mapping so docs and data can't drift apart.

This does not scrape the reference markdown with regex -- prose byte-tables
are too easy to mis-parse silently. Instead every field below is transcribed
directly from the confidence-graded tables in
references/repos/ep-series-sysex/docs/project-format.md and midi-reference.md
(section anchors in each entry's "source"), so provenance is traceable and
the confidence marker is never upgraded here (same rule those docs use).
Re-run this script whenever those docs change, rather than hand-editing the
JSON -- that's what keeps this "generated," not "written once and drifted."

Run: python3 scripts/generate_capability_schema.py
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_PATH = ROOT / "schema" / "ep133-capabilities.json"
MAPPING_PATH = ROOT / "EP133_MAPPING.md"

_SOURCE = "project-format.md"

PAD_RECORD_FIELDS = {
    "validity_flag": {"byteOffset": 0, "type": "u8", "semantics": "must be 0 -- any nonzero value silences the pad entirely", "writable": True, "confidence": "verified", "source": f"{_SOURCE}#pad-record"},
    "sample_slot": {"byteOffset": [1, 2], "type": "u16LE", "range": [0, 999], "semantics": "1-999 assigned slot, 0 = unassigned. Riddim supertone pads store sym-1 for synth symbols", "writable": True, "confidence": "verified", "source": f"{_SOURCE}#pad-record"},
    "midi_channel": {"byteOffset": 3, "type": "u8", "range": [0, 15], "semantics": "0 = channel 1; N = channel N", "writable": True, "confidence": "verified", "source": f"{_SOURCE}#pad-record"},
    "trim_start": {"byteOffset": [4, 7], "type": "u24-or-u32LE", "unit": "frames", "semantics": "width disputed (u24 vs u32) -- only 0 tested live", "writable": True, "confidence": "observed", "source": f"{_SOURCE}#pad-record"},
    "trim_length": {"byteOffset": [8, 11], "type": "u32LE", "unit": "frames at native sample rate", "semantics": "audibly truncates playback, scaled by repitch rate", "writable": True, "confidence": "verified", "source": f"{_SOURCE}#pad-record"},
    "sample_bpm": {"byteOffset": [12, 15], "type": "f32LE", "semantics": "with time-mode 1, playback rate = clockBPM / sampleBPM (follows external clock)", "writable": True, "confidence": "verified", "source": f"{_SOURCE}#pad-record"},
    "amplitude": {"byteOffset": 16, "type": "u8", "range": [0, 200], "default": 100, "semantics": "dB-domain fader, ~0.5dB/unit below 100, soft +6dB ceiling above", "writable": True, "confidence": "verified", "source": f"{_SOURCE}#pad-record"},
    "pitch": {"byteOffset": 17, "type": "i8", "range": [-12, 12], "unit": "semitones", "semantics": "whole-semitone resample; stacks with event note-root", "writable": True, "confidence": "verified", "source": f"{_SOURCE}#pad-record"},
    "pan": {"byteOffset": 18, "type": "i8", "range": [-16, 16], "semantics": "negative = left, constant-power law, +/-16 fully mutes the far channel", "writable": True, "confidence": "verified", "source": f"{_SOURCE}#pad-record"},
    "attack": {"byteOffset": 19, "type": "u8", "range": [0, 255], "writable": True, "confidence": "verified", "source": f"{_SOURCE}#pad-record"},
    "release": {"byteOffset": 20, "type": "u8", "range": [0, 255], "semantics": "255 = play-through in every mode; <255 in one-shot decays from note-on; <255 in key/legato = release fade at note-off; 0 chokes to a ~20ms click", "writable": True, "confidence": "verified", "source": f"{_SOURCE}#pad-record"},
    "time_stretch_mode": {"byteOffset": 21, "type": "u8", "values": {"0": "off", "1": "bpm", "2": "bar", "3": "reverse"}, "semantics": "modes 1 and 3 audio-verified; mode 2 inconclusive on musical content", "writable": True, "confidence": "partial", "source": f"{_SOURCE}#pad-record"},
    "mute_group": {"byteOffset": 22, "type": "u8", "semantics": "nonzero = member of the single shared choke group; the value itself is ignored (1 vs 200 choke each other); 0 never participates", "writable": True, "confidence": "verified", "source": f"{_SOURCE}#pad-record"},
    "play_mode": {"byteOffset": 23, "type": "u8", "values": {"0": "one-shot", "1": "key", "2": "legato", "3": "loop (Riddim only)"}, "writable": True, "confidence": "verified", "source": f"{_SOURCE}#pad-record"},
    "root_note": {"byteOffset": 24, "type": "u8", "default": 60, "semantics": "playback rate = 2^((event_note - root)/12) in every play mode including one-shot", "writable": True, "confidence": "verified", "source": f"{_SOURCE}#pad-record"},
    "byte25_unknown": {"byteOffset": 25, "semantics": "audibly inert at 255; presumed padding", "writable": False, "confidence": "observed", "source": f"{_SOURCE}#pad-record"},
    "pitch_fraction": {"byteOffset": 26, "type": "i8", "unit": "cents/100 added to byte17", "semantics": "27-byte Sample-Tool form only; +50 measured approx +52 cents", "writable": True, "confidence": "verified", "source": f"{_SOURCE}#pad-record"},
    "_record_size": {"native_bytes": 26, "sample_tool_bytes": 27, "riddim_bytes": 29},
    "_voice_model": "pads are monophonic -- every same-pad retrigger chokes the previous voice (verified, audio-proven)",
}

PATTERN_NOTE_EVENT_FIELDS = {
    "position": {"byteOffset": [0, 1], "type": "u16LE", "unit": "ticks, 96 PPQN", "semantics": "free-time micro-offsets are encoded here", "writable": True, "confidence": "verified", "source": f"{_SOURCE}#pattern-member"},
    "pad": {"byteOffset": 2, "type": "u8", "semantics": "(pad_number - 1) * 8, zero-based; NOT the emitted MIDI pitch", "writable": True, "confidence": "verified", "source": f"{_SOURCE}#pattern-member"},
    "note": {"byteOffset": 3, "type": "u8", "semantics": "musical pitch relative to pad root (byte 24 of the pad record) -- repitches the sample even in one-shot mode, and is the MIDI note emitted during playback. 0x3c (60) = unison", "writable": True, "confidence": "verified", "source": f"{_SOURCE}#pattern-member"},
    "velocity": {"byteOffset": 4, "type": "u8", "range": [1, 127], "semantics": "values >=128 emit velocity 1, not plain 8-bit; never encode silent hits as velocity 0", "writable": True, "confidence": "verified", "source": f"{_SOURCE}#pattern-member"},
    "duration": {"byteOffset": [5, 6], "type": "u16LE", "unit": "ticks, min 1, max 1 bar", "semantics": "audible only in key/legato modes", "writable": True, "confidence": "verified", "source": f"{_SOURCE}#pattern-member"},
    "flag": {"byteOffset": 7, "type": "u8", "semantics": "0/2/4/6/8/255 audibly identical on isolated hits (playback-inert); write 0 for generated hits -- flag 255 caused a rapid retrigger flood over MIDI in testing", "writable": True, "confidence": "partial", "source": f"{_SOURCE}#pattern-member"},
    "_header": {"byte0": "must be 0 (firmware-validated)", "byte1": "bars, 1-99", "byte2": "record count (notes + automation together)", "byte3": "unknown, not time signature"},
    "_resolution_ppqn": 96,
    "_pattern_length_bars_max": 99,
}

PATTERN_AUTOMATION_RECORD_FIELDS = {
    "tick": {"byteOffset": [0, 1], "type": "u16LE", "semantics": "6-tick sampling while the fader moves", "confidence": "verified", "source": f"{_SOURCE}#fader-automation-record"},
    "record_type": {"byteOffset": 2, "type": "u8", "values": {"1": "valid", "5": "also valid"}, "confidence": "verified", "source": f"{_SOURCE}#fader-automation-record"},
    "fader_parameter_index": {"byteOffset": 3, "type": "u8", "range": [0, 11], "semantics": "same index space as fader_parameters below", "confidence": "verified", "source": f"{_SOURCE}#fader-automation-record"},
    "value": {"byteOffset": [5, 6], "type": "u16LE", "range": [0, 32767], "semantics": "latching -- holds until the next record for that parameter; never scale to 0..65535 (err fader 93)", "confidence": "verified", "source": f"{_SOURCE}#fader-automation-record"},
    "_note": "interleaved among pattern note events, counted by the same header record count; separated from note events by pad-byte not being a multiple of 8 below 0x58",
}

SCENES_MEMBER_FIELDS = {
    "header": {"byteOffset": [0, 6], "semantics": "[0,0,0,0,0,4,4] observed; trailing 4/4 = default time signature, internals otherwise unknown", "confidence": "observed", "source": f"{_SOURCE}#scenes-member"},
    "group_patterns": {"byteOffset": "chunk bytes 0-3, one per chunk (99 chunks)", "type": "u8 x4", "semantics": "1-based pattern index per group A-D, 0 = none. Scene 1 = the live/current arrangement", "writable": True, "confidence": "verified", "source": f"{_SOURCE}#scenes-member"},
    "time_signature": {"byteOffset": "chunk bytes 4-5", "type": "u8 numerator, u8 denominator", "semantics": "per-scene, literal values (6/4 -> [6,4]); shared by all 4 groups in a scene. Unused chunks must keep [0,0,0,0,4,4] -- zeroing 4,4 triggers err scene 156", "writable": True, "confidence": "verified", "source": f"{_SOURCE}#scenes-member"},
    "scene_count_cursor": {"byteOffset": "trailer byte 3", "type": "u8", "semantics": "scene count / visible scene count; external MIDI start plays this cursor scene", "confidence": "observed", "source": f"{_SOURCE}#scenes-member"},
    "_size_bytes": 712,
    "_chunk_count": 99,
    "_chunk_size_bytes": 6,
}

SONG_FIELDS = {
    "song_list_length": {"byteOffset": "scenes-member trailer byte 11", "type": "u8", "confidence": "verified", "source": f"{_SOURCE}#scenes-member"},
    "song_entries": {"byteOffset": "scenes-member trailer bytes 12+", "type": "u8[]", "semantics": "one 1-based scene number per song position, e.g. [1,2,1] -- verified by decode, live song-order playback is not (see _playback_caveat)", "confidence": "verified", "source": f"{_SOURCE}#scenes-member"},
    "_playback_caveat": "song-order playback via external transport is UNVERIFIED -- after reload, external MIDI start/clock plays the last-counted scene (trailer byte 3) regardless of the song list; only on-device SONG-mode UI is confirmed to follow it",
    "_confidence_overall": "partial",
}

# --- Sections below folded in from the pre-2026-08-08 hand-curated schema --
# (originally written before this script existed; moved here verbatim so the
# whole file is script-owned/regeneratable, not partly hand-drifted -- see
# PROJECT_PLAN.md Phase 1's "not yet done" note, now done).

FADER_PARAMETERS = {
    "0": {"name": "LVL", "label": "Level", "range": [0, 32767], "writable": True, "confidence": "verified"},
    "1": {"name": "PTC", "label": "Pitch", "range": [0, 32767], "writable": True, "confidence": "verified", "note": "32767 = +12 semitones note-out, 16384 = neutral (live-verified MIDI effect)"},
    "2": {"name": "TIM", "label": "Time", "range": [0, 32767], "writable": True, "confidence": "observed"},
    "3": {"name": "LPF", "label": "Low-pass", "range": [0, 32767], "writable": True, "confidence": "verified"},
    "4": {"name": "HPF", "label": "High-pass", "range": [0, 32767], "writable": True, "confidence": "verified"},
    "5": {"name": "FX", "label": "FX send", "range": [0, 32767], "writable": True, "confidence": "verified"},
    "6": {"name": "ATK", "label": "Attack", "range": [0, 32767], "writable": True, "confidence": "verified"},
    "7": {"name": "REL", "label": "Release", "range": [0, 32767], "writable": True, "confidence": "verified"},
    "8": {"name": "PAN", "label": "Pan", "range": [0, 32767], "writable": True, "confidence": "verified"},
    "9": {"name": "TUNE", "label": "Tune", "range": [0, 32767], "writable": True, "confidence": "verified"},
    "10": {"name": "VEL", "label": "Velocity", "range": [0, 32767], "writable": True, "confidence": "verified", "note": "16384 halves velocity-out, 32767 = neutral (live-verified MIDI effect)"},
    "11": {"name": "MOD", "label": "Modulation", "range": [0, 32767], "writable": True, "confidence": "verified"},
    "_range_warning": "Values MUST stay 0-32767. Writing 0-65535-scaled values is a confirmed crash trigger (err fader 93).",
}

FX_TYPES = {
    "0": {"name": "off", "params": {}},
    "1": {"name": "delay", "params": {"x": "length", "y": "feedback"}},
    "2": {"name": "reverb", "params": {"x": "length", "y": "color"}},
    "3": {"name": "distortion", "params": {"x": "drive", "y": "color"}},
    "4": {"name": "chorus", "params": {"x": "modulation", "y": "feedback"}},
    "5": {"name": "filter", "params": {"x": "cutoff", "y": "resonance"}},
    "6": {"name": "compressor", "params": {"x": "drive", "y": "speed"}},
    "_confidence": "verified (all 6 types, both param banks -- per coverage.md 'solved highlights')",
    "_open": "byte 4 sidechain enable/mode, bytes 8-11 (global wet? punch-in depth?), unused param-bank slots -- all unknown per coverage.md",
}

DEVICE_LIMITS = {
    "sample_slots": {"range": [1, 999], "max_total_mb": 128, "native_rate_hz": 46875},
    "projects": {"range": [1, 9]},
    "groups_per_project": 4,
    "pads_per_group": 12,
    "tempo_bpm": {"range": [40, 399]},
    "pattern_length_bars_max": 99,
    "scenes_max": 99,
    "song_positions_max": 99,
    "sequencer_ppqn": 96,
}

TRANSPORT = {
    "manufacturer_id": "00 20 76",
    "product_byte": {"ep133": "0x33", "ep40": "0x3C", "ep1320": "UNVERIFIED"},
    "normal_frame_protocol_byte": "0x40",
    "debug_frame_protocol_byte": "0x33",
    "debug_frame_detection_warning": "Do NOT detect by 'product byte repeated' -- only matches EP-133 (33 33). EP-40 debug frames read 3c 33.",
}

COVERAGE_SUMMARY_BY_MEMBER = {
    "pad_record_27B_x_48": {"mapped_pct": 96, "verified_pct": 90, "open": "byte 25 (inert), legato overlap, time-mode 2, trim-start width (u24 vs u32 dispute)"},
    "pattern_member": {"mapped_pct": 95, "verified_pct": 90, "open": "header bytes 0/3, flag-byte values (playback-inert)"},
    "settings_222_224B": {"mapped_pct": 90, "verified_pct": 70, "open": "bytes 0-3, 8-23, scale/root offsets (may be global not per-project)"},
    "scenes_712B": {"mapped_pct": 94, "verified_pct": 85, "open": "header internals, trailer flags beyond byte 3, per-scene group mutes"},
    "fx_settings_160B": {"mapped_pct": 80, "verified_pct": 65, "open": "byte 4 sidechain, bytes 8-11, unused param-bank slots"},
    "byte_weighted_total": {"mapped_pct": 85, "verified_pct": 70},
}

KNOWN_CORRECTIONS_TO_OLDER_SECONDARY_SOURCES = [
    "EP-40 product byte is 0x3C, not 0x33 (older sources assumed shared with EP-133)",
    "FILE delete opcode is '0x06 <fid>', not '0x06 0x02' as some references show",
    "Song-order activation: external MIDI start/clock plays the scene at the 1-based cursor (scenes trailer byte 3), looped -- the song list is NOT followed by external transport, only by on-device SONG-mode UI",
]


def build_schema():
    """Every section is owned by this script now -- the whole file is
    deterministic output of the constants above, nothing is read back from
    disk or hand-preserved. Regenerating is idempotent."""
    return {
        "_meta": {
            "generated_from": "scripts/generate_capability_schema.py, transcribed from references/repos/ep-series-sysex/docs/project-format.md and midi-reference.md",
            "firmware_of_record": "EP-133 OS 2.5.1 / EP-40 OS 2.5.1",
            "confidence_vocabulary": {
                "verified": "round-trip proven (bytes -> device -> measured audio/MIDI, or byte-exact write/readback)",
                "observed": "consistent across corpora or explained in principle, not byte-exact validated",
                "partial": "some sub-cases verified, others inconclusive",
                "unknown": "flagged as open in the source repo's own coverage.md",
            },
            "note": "Every section of this file is generated from this script's constants -- do not hand-edit the JSON, it will be overwritten on the next run.",
        },
        "pad_record_fields": PAD_RECORD_FIELDS,
        "pattern_note_event_fields": PATTERN_NOTE_EVENT_FIELDS,
        "pattern_automation_record_fields": PATTERN_AUTOMATION_RECORD_FIELDS,
        "scenes_member_fields": SCENES_MEMBER_FIELDS,
        "song_fields": SONG_FIELDS,
        "fader_parameters": FADER_PARAMETERS,
        "fx_types": FX_TYPES,
        "device_limits": DEVICE_LIMITS,
        "transport": TRANSPORT,
        "coverage_summary_by_member": COVERAGE_SUMMARY_BY_MEMBER,
        "known_corrections_to_older_secondary_sources": KNOWN_CORRECTIONS_TO_OLDER_SECONDARY_SOURCES,
    }


def _render_field_table(title, fields):
    rows = ["| Field | Byte offset | Type/Range | Semantics | Writable | Confidence |",
            "|---|---|---|---|---|---|"]
    for name, spec in fields.items():
        if name.startswith("_"):
            continue
        offset = spec.get("byteOffset", "")
        type_range = spec.get("type", "")
        if "range" in spec:
            type_range = f"{type_range} {spec['range']}".strip()
        semantics = spec.get("semantics", "")
        writable = "yes" if spec.get("writable") else ("no" if "writable" in spec else "")
        confidence = spec.get("confidence", "")
        rows.append(f"| `{name}` | {offset} | {type_range} | {semantics} | {writable} | {confidence} |")
    lines = [f"## {title}", ""] + rows
    notes = {k: v for k, v in fields.items() if k.startswith("_")}
    if notes:
        lines.append("")
        for k, v in notes.items():
            lines.append(f"- **{k.strip('_')}**: {v}")
    return "\n".join(lines) + "\n"


def render_mapping_markdown(schema):
    parts = [
        "# EP-133 Capability Mapping",
        "",
        "**Generated file -- do not hand-edit.** Source of truth is "
        "`schema/ep133-capabilities.json`, produced by "
        "`scripts/generate_capability_schema.py`. Regenerate after changing that script.",
        "",
        f"Firmware of record: {schema['_meta']['firmware_of_record']}.",
        "",
    ]
    parts.append(_render_field_table("Pad record fields", schema["pad_record_fields"]))
    parts.append(_render_field_table("Pattern note event fields", schema["pattern_note_event_fields"]))
    parts.append(_render_field_table("Pattern automation record fields", schema["pattern_automation_record_fields"]))
    parts.append(_render_field_table("Scenes member fields", schema["scenes_member_fields"]))
    parts.append(_render_field_table("Song fields", schema["song_fields"]))

    fader_rows = ["| Index | Name | Label | Range | Confidence |", "|---|---|---|---|---|"]
    for idx, spec in schema["fader_parameters"].items():
        if idx.startswith("_"):
            continue
        fader_rows.append(f"| {idx} | `{spec['name']}` | {spec['label']} | {spec['range']} | {spec['confidence']} |")
    parts.append("## Fader parameters\n\n" + "\n".join(fader_rows) + "\n")

    fx_rows = ["| Type | Name | Knob X | Knob Y |", "|---|---|---|---|"]
    for idx, spec in schema["fx_types"].items():
        if idx.startswith("_"):
            continue
        params = spec.get("params", {})
        fx_rows.append(f"| {idx} | `{spec['name']}` | {params.get('x', '-')} | {params.get('y', '-')} |")
    parts.append("## FX types\n\n" + "\n".join(fx_rows) + "\n")

    return "\n".join(parts)


def main():
    schema = build_schema()
    SCHEMA_PATH.write_text(json.dumps(schema, indent=2) + "\n")
    MAPPING_PATH.write_text(render_mapping_markdown(schema))
    print(f"wrote {SCHEMA_PATH}")
    print(f"wrote {MAPPING_PATH}")


if __name__ == "__main__":
    main()
