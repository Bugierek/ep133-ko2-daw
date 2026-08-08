# TEKO2EPDAW

A desktop authoring workstation for Teenage Engineering's **EP-133 K.O. II**
(and later **EP-40 riddim**): compose complete projects — pads, patterns,
scenes, song, fader automation, FX — on a computer, compile them to the
device's real project format, and transfer them to hardware.

The KO2 stays the performance instrument. The computer is the authoring tool.
This is **not** a replacement for the device's sound engine, and not an
audio-recording DAW.

## Status

Pre-implementation. Phase 0 (reference audit) is complete for everything that
doesn't need the device physically attached. No application code written yet —
`core/`, `docs/`, `examples/` and `tests/` are placeholders.

- [PROJECT_PLAN.md](PROJECT_PLAN.md) — the phased build plan (v3)
- [PROJECT_SUMMARY.md](PROJECT_SUMMARY.md) — read this first in a new session
- [schema/ep133-capabilities.json](schema/ep133-capabilities.json) — first-pass
  capability database (hand-derived; Phase 1 replaces it with a generated one)
- [.claude/skills/ko2-family-expert/](.claude/skills/ko2-family-expert/) —
  protocol knowledge base + safety invariants, loaded by Claude Code

## Architecture

```
React + TypeScript  ──JSON-RPC/stdio──  Tauri sidecar (Python, wraps epsysex)
                                                │
                                    validation/adapter layer
                                                │
                                      SysEx / USB-MIDI → EP-133 / EP-40
```

**Do not reimplement the SysEx/TAR/compiler layer.**
[`kmorrill/ep-series-sysex`](https://github.com/kmorrill/ep-series-sysex) is a
capture-verified Python implementation of it. This project builds the UI and
the adapter layer on top.

## Setup

Third-party reference repos are not vendored here (licenses, size). Fetch them:

```sh
./scripts/fetch-references.sh
```

## Safety

Writing to KO2 hardware can wedge or corrupt a device — several failure modes
have required a flash format to recover from. Before touching any write path,
read the invariants in
[`.claude/skills/ko2-family-expert/SKILL.md`](.claude/skills/ko2-family-expert/SKILL.md).
The short version: read-only commands are always safe; every write goes to a
**scratch project slot** until the read → compile → write → read-back →
compare pipeline is proven end to end.

This is unsupported, tolerated hobbyist reverse engineering. Not affiliated
with or endorsed by Teenage Engineering.
