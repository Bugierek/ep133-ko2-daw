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

---

## Phase 0 — Environment & first contact
*(unchanged from v2 — identity check, read a real project, confirm the
offline test suite passes before writing any new code)*

## Phase 1 — Capability schema (generated, not handwritten)
**Objective:** a machine-readable capability database, derived from the
reference repo, that becomes the single source of truth for both UI
metadata and validation.

- [ ] Write a small script that parses `docs/project-json.md`,
      `docs/midi-reference.md`, and `docs/coverage.md` (plus spot-checks
      against the actual `epsysex` source) into `schema/ep133-capabilities.json`
      — entries like `{parameter, ep_parameter_id, scope, range, writable,
      hardware_verified, source}`
- [ ] Generate `EP133_MAPPING.md` *from* that JSON (not the other way
      around) — keeps docs and data from drifting apart
- [ ] Anything not represented in the source docs gets added manually and
      flagged `hardware_verified: false` until you verify it yourself
- **Acceptance test:** the generated mapping covers pads, patterns,
  scenes, song, the 12 fader parameters, and the 6 FX types with correct
  ranges — spot-check a handful of entries against the actual doc text.
- **Safety:** zero device risk — this is pure data transformation.

## Phase 2 — Golden-fixture round-trip test suite
**Objective:** prove the compiler is trustworthy *before* building anything
on top of it — this is more important than starting the UI.

- [ ] Build fixtures: minimal, one-pad, one-pattern, automation,
      four-groups, scenes, song, FX, full-project — start from the repo's
      own `examples/`, then add your own once Phase 0's read path works
- [ ] For each: JSON → compile → TAR → decode back → JSON, diff the
      round-trip
- [ ] Where you have hardware access: also do JSON → compile → **write to
      a scratch slot** → read back → decode → diff, so the fixture proves
      device behavior, not just the offline compiler
- **Acceptance test:** all fixtures round-trip cleanly offline; at least
  the `full-project` fixture round-trips cleanly through real hardware.
- **Safety:** offline fixtures are risk-free. Hardware fixtures: scratch
  slot only, same discipline as everything else past this point.

## Phase 3 — Python sidecar service
**Objective:** the backend, speaking JSON-RPC over stdio, wrapping
`epsysex` behind the validation/adapter layer from the architecture above.

- [ ] JSON-RPC methods: `identity`, `read_project`, `list_sounds`,
      `compile` (pure, no device I/O), `write_project` (defaults to
      requiring a non-active slot), `upload_sound`, `delete_sound`
      (requires explicit acknowledgement string, mirroring the CLI)
- [ ] Build a minimal standalone JSON-RPC test client (plain Python script
      is fine) so you can exercise every method without the UI
- [ ] Adapter layer: translate between your own typed project model and
      `epsysex`'s JSON shape; this is where firmware-specific quirks and
      EP-133-vs-EP-40 differences get isolated
- **Acceptance test:** every method works via the standalone test client;
  `compile` round-trips against Phase 2's fixtures through this new path
  too (not just the raw `epsysex` CLI).
- **Safety:** `compile` is risk-free. `write_project` is your first
  device-mutating method here — scratch slot only for the rest of this
  phase.

## Phase 4 — Tauri shell
**Objective:** package the sidecar, establish the frontend↔backend wire
protocol.

- [ ] Bundle the Python sidecar per Tauri's sidecar mechanism
- [ ] Frontend JSON-RPC client, matching Phase 3's protocol
- [ ] Basic shell: connect/identity screen, nothing else yet
- **Acceptance test:** the Tauri app launches, spawns the sidecar,
  successfully calls `identity` and displays the result.

## Phase 5 — Sample + pad editor
*(as in v2 Phase 3–4's sample/pad content, now built on the sidecar+adapter
rather than calling CLI tools directly)*

## Phase 6 — Pattern editor
Step sequencer + piano-roll, per v2 Phase 4.

## Phase 7 — Automation + FX
Per v2 Phases 5–6: 12 fader parameters clamped to `0…32767` in the UI
layer itself, 6 FX types with correct per-type X/Y param labels. Clearly
label anything that's a PC-side approximation vs. actual hardware behavior
— don't let a preview effect masquerade as what the device will do.

## Phase 8 — Scenes + song arranger
Per v2 Phase 5's scene/song content: enforce the four-group-reference
invariant structurally in the UI, not just as a validation error message.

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

