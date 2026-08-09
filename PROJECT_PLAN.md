# EP-133/EP-40 KO2 DAW — Project Plan v3

**Supersedes v2.** Architecture revised after review: Tauri + Python sidecar
over stdio JSON-RPC (not HTTP), a machine-readable capability schema
*generated from* the reference repo's docs (not handwritten), a validation
adapter layer between the UI and `epsysex`, and a golden-fixture round-trip
test suite built before any UI code. `kmorrill/ep-series-sysex` remains the
foundation — **do not reimplement the SysEx/TAR/compiler layer.**

**Architecture:**

```
   React + TypeScript (arrangement, pattern editor, automation, sample
   browser, pad editor, hardware manager)
                          │  JSON-RPC over stdio
   Tauri shell ───────────┴──── Python sidecar (subprocess)
                          │
                    validation/adapter layer
                          │
                    epsysex (compiler, transport, sound_tool)
                          │
                       SysEx / USB-MIDI
                          │
                       EP-133 / EP-40
```

Why stdio over HTTP: no local port, tighter lifecycle coupling to the app
process, nothing to accidentally expose on the network. Trade-off: build a
small standalone JSON-RPC test client early (Phase 3) so you're not stuck
debugging the backend exclusively through the UI.

Why an adapter layer between the UI model and `epsysex`'s JSON: firmware
quirks, field quantization, and EP-133-vs-EP-40 differences will surface
over time (`this value is legal in JSON but crashes on firmware X`, `this
field only exists on EP-40`) — better contained in one adapter than leaked
into UI code.

**Ground rules:** unchanged from v2 — see that section for the six safety
invariants (debug-frame handling, scene group-reference requirement,
`settings` fabrication ban, sample-slot preflight, single FILE lock, active-
slot write gating). Repeating here would just drift out of sync; the skill
(`ko2-family-expert`) is the source of truth for these.

**2026-08-08 addendum, hardware-verified:** the "single FILE lock" invariant
above is stricter than it might read — it's not just about serializing two
concurrent FILE clients. A **single** client issuing a FILE-protocol request
(project read, identity, audition) while the sequencer is actively playing
also wedged a real EP-133 into the `err lfs 6327` debug loop this session
(recovered by power-cycle; see file-protocol.md's "FILE subsystem is
globally single-threaded" warning). The Flask MVP (`app.py`/`core/`) now
gates every FILE-protocol endpoint behind `live_midi.is_playing()`
(`core/live_midi.py`, `app.py`'s `_refuse_if_playing`) — any future backend
(including the Phase 3 sidecar) needs the equivalent guard: never issue a
FILE session while transport is running, full stop, not just "don't overlap
two FILE sessions."

---

## Phase 0 — Environment & first contact
*(unchanged from v2 — identity check, read a real project, confirm the
offline test suite passes before writing any new code)*

## Phase 1 — Capability schema (generated, not handwritten)
**Objective:** a machine-readable capability database, derived from the
reference repo, that becomes the single source of truth for both UI
metadata and validation.

- [x] Write a small script that parses the reference docs into
      `schema/ep133-capabilities.json` — `scripts/generate_capability_schema.py`,
      entries carry `{byteOffset, type, range, semantics, writable, confidence,
      source}` per field, transcribed with citations rather than regex-scraped
      (2026-08-08: prose byte-tables are too easy to mis-parse silently, so this
      encodes curated, source-cited data instead — still script-owned/regeneratable,
      not hand-drifted)
- [x] Generate `EP133_MAPPING.md` *from* that JSON — same script, `main()`
- [x] Confidence markers (`verified`/`observed`/`partial`/`unknown`) are
      transcribed directly from the source docs' own grading, never upgraded
- **Acceptance test:** `tests/test_capability_schema.py` — automated, not just
  spot-checked: confirms pads/patterns/scenes/song/12 fader params/6 FX types
  are all present with correct ranges, confidence values are all from the
  documented vocabulary, and the on-disk JSON matches what the generator would
  produce right now (catches hand-edit drift). 26/26 tests passing.
- **Safety:** zero device risk — this is pure data transformation.
- [x] Folded the pre-existing hand-curated sections (`fader_parameters`,
      `fx_types`, `device_limits`, `transport`, `coverage_summary_by_member`,
      `known_corrections_to_older_secondary_sources`) into the generator
      script too — the entire `schema/ep133-capabilities.json` is now
      deterministic output of `scripts/generate_capability_schema.py`,
      nothing hand-drifted. Values unchanged (diff is purely additive/
      provenance), verified via `git diff`.

## Phase 2 — Golden-fixture round-trip test suite
**Objective:** prove the compiler is trustworthy *before* building anything
on top of it — this is more important than starting the UI.

- [x] Build fixtures: minimal, one-pad, one-pattern, automation,
      four-groups, scenes, song, FX, full-project — `examples/*.json`
      (2026-08-08; this project's own, not the reference repo's — that one's
      single `example-project.json` stays as-is, exercised by
      `tests/test_decode_roundtrip.py`)
- [x] For each: JSON → compile → TAR → decode back → JSON, diff the
      round-trip — `tests/test_golden_fixtures.py`, generic field-by-field
      diff (pads/patterns/events/automation/scenes/song) plus per-fixture
      spot checks for fx/settings. 9/9 fixtures round-trip cleanly, first try.
- [ ] Where you have hardware access: also do JSON → compile → **write to
      a scratch slot** → read back → decode → diff, so the fixture proves
      device behavior, not just the offline compiler — **not done**, needs
      a human at the hardware (background/unattended iterations of this plan
      are constrained not to touch the live device, see the FILE-subsystem
      addendum above)
- **Acceptance test:** all fixtures round-trip cleanly offline (done, 5 new
  tests / 31 total passing repo-wide); `full-project` through real hardware
  is still open.
- **Safety:** offline fixtures are risk-free. Hardware fixtures: scratch
  slot only, same discipline as everything else past this point.

## Phase 3 — Python sidecar service
**Objective:** the backend, speaking JSON-RPC over stdio, wrapping
`epsysex` behind the validation/adapter layer from the architecture above.

- [x] Live control methods added (2026-08-09), not just FILE-protocol reads:
      `connect`, `pad_on`/`pad_off`, `transport_start`/`stop`/`continue`,
      `send_cc`, `get_events` -- thin wrappers over `core/live_midi.py`,
      needed once the Tauri UI (see `desktop/`) started needing an actual
      control surface, not just project/sample I/O. Caught in the same pass:
      `_refuse_if_playing()` (the FILE-subsystem-while-playing guard) existed
      in `app.py` but NOT in `sidecar/methods.py` -- harmless while the
      sidecar only had read/write methods with no way to drive transport
      itself, but live_midi.is_playing() becomes real the moment
      transport_start exists here too, so it's now applied to every
      FILE-protocol method here exactly like app.py.
- [x] Live event push: `sidecar/protocol.py`'s `Notifier` (thread-safe,
      shares a lock with request/response writes so a background thread
      can't corrupt line framing) + `sidecar/notifier.py` (polls
      `live_midi.get_events()` at ~33Hz, forwards each as a `device_event`
      JSON-RPC notification). This is what lets the UI be live instead of
      polling — see `docs/control-surface-design.md`'s "Live data flow".
      Tested offline (`tests/test_notifier.py`) including a concurrency
      test (200 notifications from 4 threads, zero corrupted lines).
- [x] JSON-RPC methods, partial: `identity`, `read_project`, `list_sounds`,
      `compile` (pure, no device I/O) — `sidecar/methods.py`, line-delimited
      JSON-RPC 2.0 framing in `sidecar/protocol.py` (chose newline-delimited
      over LSP-style `Content-Length` framing: simpler, debuggable, plenty
      for a local subprocess — see protocol.py's docstring for the full
      reasoning). Run: `python3 -m sidecar`.
  - [x] `write_project` — implemented (`sidecar/methods.py`): requires an
        exact `f"WRITE PROJECT {project_number}"` acknowledgement string
        (mirrors `sound_tool.py`'s `--acknowledge-delete` convention),
        refuses to target the device's currently active project slot unless
        `allow_active_slot=True`, does not auto-checkpoint (caller calls
        `read_project` first and keeps the result), and delegates the actual
        write+reload to `epsysex`'s own `write_project_archive_and_reload`
        rather than reimplementing that activation dance. `scripts/
        rpc_test_client.py write_project <n> <doc.json>` exercises it.
        **Hardware-verified (2026-08-08):** checkpointed project 9 (read +
        saved to `backups/`), the user cleared it on-device, then
        `write_project` restored it from the checkpoint's raw TAR --
        confirmed byte-for-byte via a fresh read-back afterward (same 6
        pads/slots, same pattern event counts, same scene config). Real
        FILE_PUT + reload against real hardware, not just code review.
  - [x] `upload_sound` — implemented (`sidecar/methods.py`): requires an
        exact `f"UPLOAD SOUND {slot}"` acknowledgement string, refuses to
        overwrite an already-occupied slot unless `allow_overwrite=True`
        (epsysex's own upload_sound silently replaces otherwise). `scripts/
        rpc_test_client.py upload_sound <slot> <wav_path>` exercises it,
        reading a real WAV file and shuttling raw PCM (device wants no WAV
        header). **Hardware-verified (2026-08-08):** uploaded a synthetic
        440Hz test tone to a confirmed-empty slot (900 — checked via
        `list_sounds` first; 257/999 slots were occupied, all in 1–602, so
        900 was picked to stay well clear of real content), read it back,
        confirmed byte-for-byte identical PCM and correct echoed metadata
        (samplerate/channels/name). Leaves a harmless test tone in slot 900,
        now cleanable via `delete_sound` (implemented, see below) — device's
        own UI works too.
  - [x] `delete_sound` — implemented (2026-08-09), same acknowledge-string
        pattern (`f"DELETE SOUND {slot}"`). **Not yet hardware-verified** --
        deleting the slot-900 test tone would be its first real test.
  - [x] `backup_project`/`restore_ppak` — composite RPC methods (2026-08-09)
        so the UI doesn't orchestrate read_project + N×read_sound +
        zip-building, or unzip + N×upload_sound + write_project, itself.
        `backup_project` is hardware-verified (via the CLI script it
        parallels). `restore_ppak` is not yet run end to end, though both
        primitives it composes (`upload_sound`, `write_project`) are.
- [x] Standalone JSON-RPC test client — `scripts/rpc_test_client.py`
      (`python3 scripts/rpc_test_client.py compile examples/full-project.json`,
      also supports `identity`/`read_project`/`list_sounds`,
      `write_project <n> <doc.json> [--allow-active-slot]`,
      `delete_sound <slot>`, `backup_project <n>`, `restore_ppak`, and
      `upload_sound <slot> <wav_path> [--name NAME] [--allow-overwrite]`)
- [ ] Adapter layer beyond param/result shuttling (base64 for TAR/PCM bytes)
      is thin so far — no firmware-quirk isolation has been needed yet.
- **Acceptance test:** `tests/test_sidecar.py` (framing + 4 acknowledge-gate
  subprocess tests) + `tests/test_notifier.py` (live-event push, including a
  4-thread/200-notification concurrency test) — 62/62 tests passing
  repo-wide as of 2026-08-09. `identity`/`read_project`/`list_sounds`/
  `write_project`/`upload_sound`/`backup_project` are hardware-verified live
  this session; `delete_sound`/`restore_ppak` are built and safety-gate
  tested but not yet run against real hardware.
- **Safety:** `compile` is risk-free, confirmed via passing tests.
  `write_project`'s guards (acknowledge string, active-slot refusal) and the
  write/reload path itself are now hardware-verified — proven with a real
  checkpoint-clear-restore cycle, not just reviewed.

## Phase 4 — Tauri shell
**Objective:** package the sidecar, establish the frontend↔backend wire
protocol.

Started 2026-08-09 (decision made explicitly: build the real Tauri app now
rather than keep patching the Flask MVP). Went further than "basic shell" —
see `docs/control-surface-design.md` for the design behind it.

- [x] Frontend JSON-RPC client, matching Phase 3's protocol — `desktop/
      src-tauri/src/sidecar.rs` spawns `python3 -m sidecar` (preferring the
      project's own `.venv`) and bridges request/response (by id) plus
      server-push notifications (no id → forwarded as a `device-event`
      Tauri event) to `desktop/src/hooks/useSidecar.ts` /
      `useLiveEvents.ts`. Dev-mode path resolution only (`CARGO_MANIFEST_DIR`-
      relative) — not yet packaged as a bundled sidecar binary, see
      sidecar.rs's module docs for exactly where that plugs in later.
- [x] Basic shell, and beyond: connect/identity, a live pad
      grid + group selector (physical-label based, matches this session's
      standing convention) with correct playback-vs-press attribution via
      the live-event push, transport bar, live activity feed, project
      browser, sample browser, and a backup/restore panel wired to the new
      composite `backup_project`/`restore_ppak` RPC methods.
- [ ] Bundle the Python sidecar per Tauri's sidecar mechanism — still dev-
      mode only (see above).
- [ ] FX knobs (CC12/13) — deliberately deferred, see control-surface-
      design.md's "one-way control only" caveat.
- **Acceptance test:** both sides build clean (`npm run build` — tsc +
  vite; `cargo build`, a full debug build not just `cargo check`) — verified
  2026-08-09. **Not yet run as a live desktop app against real hardware**
  (`npm run tauri dev`) — needs the user present, same rule as every other
  live-device action this session.

## Phase 5 — Sample + pad editor
*(as in v2 Phase 3–4's sample/pad content, now built on the sidecar+adapter
rather than calling CLI tools directly)*

- [x] Pad grid already shows live assignment + sample name (Phase 4's
      control surface work covers the "editor surface exists" part); actual
      *editing* of pad params (trim/pitch/pan/envelope/play mode -- the
      26-byte pad record) not started.

## Phase 6 — Pattern editor
Step sequencer + piano-roll, per v2 Phase 4.

- [x] Read-only visualization started 2026-08-09 (`desktop/src/components/
      PatternView.tsx` + `PatternBrowser.tsx`): timeline view of a
      pattern's note events (positioned by tick, labeled by physical pad
      label) and fader-automation lane, driven entirely by `read_project`'s
      already-decoded output -- no new device I/O. This is real groundwork
      for the eventual piano-roll/step-sequencer *editor*, not the editor
      itself -- no editing capability yet (nothing writes pattern data;
      `write_project` exists but nothing constructs a modified pattern to
      feed it).
- [ ] Actual editing (add/move/delete note events, then compile + write
      the result) — not started.

## Phase 7 — Automation + FX
Per v2 Phases 5–6: 12 fader parameters clamped to `0…32767` in the UI
layer itself, 6 FX types with correct per-type X/Y param labels. Clearly
label anything that's a PC-side approximation vs. actual hardware behavior
— don't let a preview effect masquerade as what the device will do.

## Phase 8 — Scenes + song arranger
Per v2 Phase 5's scene/song content: enforce the four-group-reference
invariant structurally in the UI, not just as a validation error message.

- [x] Read-only visualization started 2026-08-09 (`desktop/src/components/
      SceneBrowser.tsx`): table of all defined scenes (per-group pattern
      assignment, time signature), cursor scene highlighted (the one
      external MIDI start actually plays), song list shown separately.
      Same no-new-device-I/O groundwork pattern as Phase 6's PatternView --
      driven entirely by `read_project`'s existing output.
- [ ] Actual scene *editing* (author group-pattern assignments, enforce the
      four-group-reference invariant before write, not just error on it) —
      not started. Same for song-list editing.

## Phase 9 — Hardware workflow: backup, transfer, verify, rollback
- [ ] Every transfer automatically creates a version-history checkpoint
      (git-like project history — cheap to add, valuable in a live session
      where you make a mistake and need to roll back)
- [ ] "Promote scratch → active" as a distinct, confirmed, checkpointed
      action — never silent
- [ ] `.pak` backup/restore as an independent safety net

## Phase 10 — Performance / transfer UX polish
Undo/redo, project history browser, sample search, drag/drop, keyboard
shortcuts, external MIDI controller integration.

## Phase 11 — EP-40 profile, then (deferred) EP-1320
- [ ] EP-40 as a second profile sharing the same project engine — the
      adapter layer from Phase 3 is exactly where its differences (product
      byte `0x3C`, Riddim-specific pattern header dialect, supertone
      engines) get isolated from the shared UI
- [ ] EP-1320 Medieval: **explicitly deferred**, same caveat as v2 — no
      source has verified its protocol; if you get hardware, restart at
      Phase 0 for that device specifically

---

## What NOT to build initially (unchanged principle, worth restating)

AI beat generation, cloud sync, accounts/collaboration, VST plugin, full
audio recording/DAW-style multitrack recording, a large generic effects
library, a sample marketplace. The differentiator is: **author a complex
EP project on a computer, then put the real project on real hardware and
perform it** — not replacing the hardware's own sound engine.

## How to run this with Claude Code

Same as v2: skill loaded, one phase/checkbox at a time, scratch-slot-only
until a phase is proven, print exact bytes/diffs before any hardware write.
Phases 0–4 now end with a proven `read → decode → modify → compile →
upload → read-back → compare` pipeline and a generated capability map —
don't start Phase 5's UI work before that pipeline is solid, per the same
reasoning as the earlier revision: a beautiful UI on a broken writer is
worse than no UI.

