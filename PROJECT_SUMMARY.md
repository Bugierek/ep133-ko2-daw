# EP-133/EP-40 KO2 DAW — Project Summary & Init

Read this first in any new Claude Code session on this project. It's the
condensed state of everything established so far, with pointers to the full
detail rather than repeating it.

## What this project is

An EP-133-native (and eventually EP-40, and if verified EP-1320) desktop
DAW/editor: author complete projects (pads, patterns, scenes, song,
automation, FX) on a computer with a real UI, compile them to the device's
actual project format, and transfer them to hardware — the KO2 device
remains the performance instrument, the computer is the authoring
workstation. See `PROJECT_PLAN.md` for the full phased build plan (v3).

## Architecture (locked in, see PROJECT_PLAN.md for reasoning)

```
React + TypeScript  ──JSON-RPC/stdio──  Tauri sidecar (Python, wraps epsysex)
                                                │
                                    validation/adapter layer
                                                │
                                      SysEx / USB-MIDI → EP-133/EP-40
```

**Do not reimplement the SysEx/TAR/compiler layer.** `references/repos/
ep-series-sysex` already has a capture-verified Python implementation
(compiler, transport, sample tooling) — build the UI and the adapter layer
on top of it, not a replacement for it.

## What's cloned locally (`references/repos/`)

| Repo | Role | License |
|---|---|---|
| `ep-series-sysex` | **Primary source.** Compiler, protocol docs, HIL test suite. 32/32 offline tests pass in this environment (verified — see below). | MIT |
| `ep133-ppak` | Prior art, cross-reference only | MIT |
| `ep133-krate` | Prior art, cross-reference only | MIT |
| `ep133-export-to-daw` | Prior art, cross-reference only — **AGPL-3.0, do not copy code from it directly** | AGPL-3.0 |
| `KO2-SYSEX` (wmealing) | Raw capture notes, historical/cross-reference | unclear, treat as reference-only |
| `ep_133_sample_tool` (garrettjwilke) | Reference for FILE-protocol traffic patterns, has an EP-1320 build branch (connectivity only, not protocol-verified) | check repo |
| `mcp-koii` (benjaminr) | MCP server exposing EP-133 control to Claude — architecture reference, not a dependency | MIT |

Not cloned (named but unverified — check before relying on): `EP-PatchStudio`
(closed-source web tool, mentioned secondhand), `eptoolkit.ep133-to-daw.cc`
(mentioned secondhand, never independently confirmed).

**Explicitly avoid:** `heatreleasing-blueflag888/awesome-te` — distributes an
unsigned `.exe` with SmartScreen-bypass instructions and unrelated
malware-tooling topic tags. Not cloned, not a real source.

## Verified in this environment (not just claimed)

```
$ pip install -e ".[device]"  &&  python3 tests/test_roundtrip.py
32/32 tests passed
```

Run inside `references/repos/ep-series-sysex`. This confirms the compiler
actually works here, today, in this container — a real check, not a repeat
of the README's claims.

## Skill (`.claude/skills/ko2-family-expert/`)

Project-scoped skill with the distilled, tiered protocol knowledge:
- `SKILL.md` — ground rules, safety invariants, quick orientation
- `references/confirmed-protocol.md` — transport, filesystem model, pad
  numbering, fader/FX enums, safety invariants with the incidents that
  established them
- `references/sources.md` — every source, confidence-tiered, license notes
- `references/open-questions.md` — precise byte-weighted coverage
  (~85% mapped / ~70% verified) and exact open byte ranges, sourced
  directly from `ep-series-sysex`'s own `docs/coverage.md`

Claude Code should read `SKILL.md` at the start of any session touching
this project.

## Capability schema (`schema/ep133-capabilities.json`)

**Done, script-generated** (2026-08-08) — `scripts/generate_capability_schema.py`
owns the entire file end to end: pad record, pattern note events, pattern
automation, scenes, song, the 12 fader parameters, 6 FX types, device
limits, transport constants. Every field is source-cited (which doc,
which byte offset) and confidence-graded using the source docs' own
vocabulary. `EP133_MAPPING.md` is generated from the same script. Edit the
script's constants, not the JSON directly — `tests/test_capability_schema.py`
fails if they drift apart.

## Safety invariants (do not skip — full detail in the skill)

1. Debug SysEx frame (protocol byte `0x33` not `0x40`) → stop, power-cycle,
   don't auto-retry. Detection must be per-product (`33 33` EP-133 vs
   `3c 33` EP-40) — a real bug in the reference implementation once missed
   this.
2. Every defined scene needs a real pattern reference in all four groups —
   never a zero/missing reference.
3. Never fabricate a `settings` member from scratch — transplant from a
   real checkpoint.
4. Automation values: `0…32767`, never scaled to 65535.
5. FILE I/O is globally single-threaded on the device — one lock, ever.
6. Preflight sample-slot references against `/sounds` before writing a
   project — byte-perfect writes can still play silently otherwise.
7. Never write to the **active** project slot until read-only and
   scratch-slot paths are proven. Every phase before UI work is scratch-slot
   only.

## Current status / where to resume

**Stale-doc warning, fixed 2026-08-08:** this section used to say "Phase 0
not done, connect the device and run identity.py to start." That happened
hours ago and a lot has shipped since — read `README.md`'s "Status" and
"What's implemented" sections for the actual current map before assuming
anything below the "Verified in this environment" line above is still true.

**Real status as of 2026-08-08, hardware-verified this session:**
- Phase 0: done. Device identity, project reads, live MIDI all working.
- Phase 1 (capability schema): done — script-generated, not hand-derived
  (see `scripts/generate_capability_schema.py`; the "first-pass, hand-derived"
  note above about `schema/ep133-capabilities.json` is itself now stale).
- Phase 2 (golden fixtures): offline half done, 9 fixtures round-trip
  cleanly. Hardware half (write→read-back→diff a fixture) not done.
- Phase 3 (sidecar): `identity`/`read_project`/`list_sounds`/`compile`/
  `write_project` implemented. `write_project` — the plan's first
  device-*writing* method — is hardware-verified: checkpointed a real
  project, cleared it on-device, restored it, confirmed byte-for-byte.
  No UI wired to the sidecar yet.
- Separately, ahead of the plan's own sequencing: a working Flask MVP
  (`app.py`/`core/`/`web/index.html`) exists with a real browser UI,
  covering pad triggering, transport, CC, live device feedback, and project
  read/decode. It found and fixed three real playback-attribution bugs live
  on hardware this session (see `PROJECT_PLAN.md`'s Phase 3 section and git
  log for the incident writeups).
- A `.ppak` (project + samples) backup tool exists (`core/pak.py`,
  `scripts/backup_project.py`), verified against real hardware.

**Next concrete step:** see README.md's "Status" section — the two
surfaces (Flask MVP vs. sidecar) aren't unified, and that's the next real
architectural decision, not a specific coding task.
