# TEKO2EPDAW

A desktop authoring workstation for Teenage Engineering's **EP-133 K.O. II**
(and later **EP-40 riddim**): compose complete projects — pads, patterns,
scenes, song, fader automation, FX — on a computer, compile them to the
device's real project format, and transfer them to hardware.

The KO2 stays the performance instrument. The computer is the authoring tool.
This is **not** a replacement for the device's sound engine, and not an
audio-recording DAW.

## Status

There are **two UIs right now, at different stages of proof** — that split is
the single most important thing to understand before touching this repo:

1. **The Flask MVP** (`app.py` + `core/` + `web/index.html`) — a real,
   browser-based control surface. Pad triggering, transport, CC knobs, a live
   device-feedback feed, project read/decode. Run it, click things, it works,
   hardware-verified extensively.
2. **The Tauri desktop app** (`desktop/`) — the real target architecture from
   `PROJECT_PLAN.md`, started 2026-08-09. A React+TypeScript control surface
   (pad grid + group selector using physical labels, transport bar, live
   activity feed, project/sample browsers, backup/restore panel) talking to
   the Python sidecar (`sidecar/`) over JSON-RPC via a Rust bridge
   (`desktop/src-tauri/src/sidecar.rs`) that also pushes live device events
   to the UI in real time (no polling). **Builds clean end to end** (`npm run
   build` + a full `cargo build`) but **has not been run as a live app
   against real hardware yet** — that's the next thing to actually do, not a
   research gap. See `docs/control-surface-design.md` for the design (and its
   honest list of what the device's protocol does *not* let a UI mirror —
   screen contents, system-global settings, live knob position).

The sidecar (`sidecar/`) itself is real and hardware-verified independent of
either UI: `identity`/`read_project`/`list_sounds`/`write_project`/
`upload_sound`/`backup_project` have all been run against a real EP-133 this
session (including the plan's first two device-*write* methods). It's also
drivable standalone via `scripts/rpc_test_client.py` without either UI.

The Flask MVP and the Tauri app are independent front ends to overlapping-but-
different backends (Flask talks to `core/` directly; Tauri talks to `core/`
*through* the sidecar) — they don't share state or route to each other. That's
fine for now; the Flask MVP stays useful as the hardware-proven fallback while
the Tauri app catches up to actually being run live.

**Test suite**: `.venv` + `pytest tests/` — 62 tests, all passing, covering
the scheduler, the safety guard, capability schema coverage, golden fixture
round-trips, sidecar protocol framing, live-event push (including a
4-thread concurrency test), and the `.ppak` backup format.

## What's implemented — the map

Every module below, what it does, and what actually exercises it. "Verified"
means run against a real EP-133 this session, not just reviewed.

| Module | What it does | Key entry points | Verified? |
|---|---|---|---|
| `core/live_midi.py` | Plain MIDI: pad on/off, transport, CC, live event feed. Also the **playback pad-attribution scheduler** — cross-references a decoded project's pattern data against elapsed clock ticks (self- or device-driven) so the live event feed can correctly say *which pad* is sounding during sequencer playback, not just during manual presses. | `connect`, `pad_on`/`pad_off`, `transport_start`/`stop`/`continue`, `set_project_schedule`, `get_events`, `is_playing` | Yes — playback attribution, the note-off retrigger fix, and the tick-drift fix were all found and fixed against real hardware this session |
| `core/device.py` | SysEx FILE-protocol reads: identity, list sounds, read a project (auto-decoded), read a sample's raw audio. Deliberately read-only — see its docstring. | `get_identity`, `list_sounds`, `read_project`, `read_sound`, `audition_sound` | Yes |
| `core/decode.py` | Pure decoder: project TAR bytes → JSON (`ep.project.v1` shape). No device I/O, no `epsysex` dependency. | `decode_project` | Yes (real device data, all session) + 9 golden-fixture round-trips through the real compiler |
| `core/pak.py` | Builds a real `.ppak` (project + every sample it references, zipped per TE's own container format) — see "Two kinds of backup" below. | `build_ppak`, `pcm_to_wav` | Yes — `scripts/backup_project.py 9` produced a real, valid 5.4MB `.ppak` |
| `app.py` | Flask MVP server. Every route: connect, pad on/off, transport, CC, live events, identity, audition, project read. Guards every SysEx call with `is_playing()` — reading a project while the sequencer plays wedges the device (`err lfs 6327`), learned the hard way this session. | `python3 app.py`, browser at `localhost:5000` | Yes, extensively |
| `web/index.html` | The Flask MVP's UI. Talks to `app.py`'s routes. | — | Yes |
| `sidecar/protocol.py` | Line-delimited JSON-RPC 2.0 framing (chose this over LSP-style `Content-Length` framing — simpler, debuggable), plus `Notifier` for server-push notifications (thread-safe, shares a lock with response writes). No device logic. | `serve`, `handle_line`, `Notifier` | N/A (pure, unit tested) |
| `sidecar/notifier.py` | Polls `live_midi.get_events()` at ~33Hz, forwards each as a `device_event` push notification — the live-data path the Tauri UI's activity feed and pad grid depend on. | `start(notifier)` | N/A (pure/offline, unit tested incl. concurrency) |
| `sidecar/methods.py` | The RPC surface: live control (`connect`, `pad_on`/`off`, `transport_*`, `send_cc`, `get_events`), FILE-protocol (`identity`, `read_project`, `list_sounds`, `compile`, `write_project`, `upload_sound`, `delete_sound`), and composites (`backup_project`, `restore_ppak`). Every FILE-protocol method is guarded by the same `is_playing()` check as `app.py` — added *because* live control methods now exist here too (see PROJECT_PLAN.md Phase 3). | `python3 -m sidecar` | `compile`/`write_project`/`upload_sound`/`backup_project` hardware-verified; `delete_sound`/`restore_ppak` built + safety-gate tested, not yet run live |
| `desktop/` | The Tauri app — see "Status" above. `src-tauri/src/sidecar.rs` (Rust↔Python bridge), `src/hooks/` (RPC + live-event client), `src/components/` (control surface UI). | `npm run tauri dev` (from `desktop/`) | Builds clean end to end; not yet run live |
| `scripts/backup_project.py` | CLI: reads a project + all its referenced samples, writes a self-contained `.ppak`. | `python3 scripts/backup_project.py <n>` | Yes |
| `scripts/rpc_test_client.py` | Standalone JSON-RPC client for exercising the sidecar without a UI. | `python3 scripts/rpc_test_client.py <compile\|identity\|read_project\|list_sounds\|write_project\|upload_sound> ...` | Yes |
| `scripts/generate_capability_schema.py` | Generates `schema/ep133-capabilities.json` and `EP133_MAPPING.md` from source-cited, confidence-graded field data (pad record, pattern events, scenes, song, fader params, FX types). | `python3 scripts/generate_capability_schema.py` | N/A (pure data transform, tested) |
| `scripts/listen_notes.py` | Live pad-numbering calibration tool — prints incoming MIDI notes as pads are pressed. This is the tool that originally exposed the documented pad-numbering table not matching real hardware. | `python3 scripts/listen_notes.py` | Yes |

## Two kinds of backup

Matches the convention other EP tools (EP Patch Studio, EP Sample Tool)
already use — there wasn't a reason to invent a third:

- **Project-only** (`device.read_project()`'s `baseArchiveBase64`, or a saved
  `.tar`): assignments, patterns, scenes, song — fast, small, but assumes the
  samples it references already exist on the target device's `/sounds`
  library. This is what `write_project` restores, and it's what got
  hardware-verified (checkpoint → clear on-device → restore → byte-for-byte
  confirmed).
- **Project + samples** (`.ppak`, `core/pak.py`): fully self-contained — the
  project TAR plus a real `.wav` for every sample slot it references, zipped
  per TE's own `.ppak` container format. Works even on a device that's never
  seen those samples before. **Backup side is built** (`scripts/
  backup_project.py`) and **the write primitive it needs to restore exists
  now too** (`upload_sound`, hardware-verified) — but there's no orchestration
  script yet that unpacks a `.ppak` and drives `upload_sound`/`write_project`
  for every sample + the project in one go. That's a straightforward
  composition of two already-proven pieces, not a research gap.

## How to run things

```sh
# Flask MVP (proven UI)
source .venv/bin/activate && python3 app.py
# open http://127.0.0.1:5000

# Tauri desktop app (real target UI, not yet run live)
cd desktop && npm install && npm run tauri dev

# Sidecar directly, no UI — CLI only
python3 scripts/rpc_test_client.py compile examples/full-project.json
python3 scripts/rpc_test_client.py identity              # needs real hardware
python3 scripts/rpc_test_client.py write_project <n> <doc.json> [--allow-active-slot]
python3 scripts/rpc_test_client.py upload_sound <slot> <wav_path> [--name NAME] [--allow-overwrite]
python3 scripts/rpc_test_client.py delete_sound <slot>
python3 scripts/rpc_test_client.py backup_project <n>
python3 scripts/rpc_test_client.py restore_ppak <ppak_path> <n> [--allow-active-slot] [--allow-overwrite]

# Backup a project (project + all referenced samples) -- standalone script,
# same operation backup_project the RPC method above also does
python3 scripts/backup_project.py <project_number>
python3 scripts/restore_ppak.py <ppak_path> <project_number> [--allow-active-slot] [--allow-overwrite]

# Regenerate the capability schema + docs after editing its source constants
python3 scripts/generate_capability_schema.py

# Tests
python3 -m pytest tests/ -q
```

## Architecture

```
   Today (working, has a UI):
   web/index.html  ──HTTP──  app.py (Flask)  ──MIDI/SysEx──  core/{live_midi,device,decode}.py  ──USB──  EP-133

   In progress (Phase 3, no UI yet):
   ??? (nothing yet)  ──JSON-RPC/stdio──  sidecar/  ──imports──  core/{device,decode}.py + epsysex  ──USB──  EP-133

   Eventually (PROJECT_PLAN.md's target, not started):
   React + TypeScript  ──JSON-RPC/stdio──  sidecar/ (Tauri-packaged)  ──USB──  EP-133
```

**Do not reimplement the SysEx/TAR/compiler layer.**
[`kmorrill/ep-series-sysex`](https://github.com/kmorrill/ep-series-sysex) is a
capture-verified Python implementation of it (`epsysex`, used by both
`core/device.py` and `sidecar/methods.py`). This project builds the control
surface and the adapter layer on top, not a replacement for it.

## Setup

Third-party reference repos are not vendored here (licenses, size). Fetch them:

```sh
./scripts/fetch-references.sh
```

## Safety

Writing to KO2 hardware can wedge or corrupt a device — several failure modes
have required a flash format or power-cycle to recover from, and this session
hit two of them for real (a `SysEx-while-playing` wedge, recovered by
power-cycle). Before touching any write path, read the invariants in
[`.claude/skills/ko2-family-expert/SKILL.md`](.claude/skills/ko2-family-expert/SKILL.md).
The short version: read-only commands are always safe *except* while the
sequencer is playing (the FILE subsystem is globally single-threaded — `app.py`
and `sidecar/methods.py` both guard against this now); every write goes to a
project slot with a checkpoint already taken, and `write_project` refuses the
device's currently active slot unless you explicitly override it.

This is unsupported, tolerated hobbyist reverse engineering. Not affiliated
with or endorsed by Teenage Engineering.
