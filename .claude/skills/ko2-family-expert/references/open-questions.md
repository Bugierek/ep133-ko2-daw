# KO2 Family — Open Questions

Sourced directly from `kmorrill/ep-series-sysex`'s own `docs/coverage.md` —
the primary source's own honest frontier tracker, with byte-weighted
mapped/verified percentages per project-format member. This is precise
enough to cite specific byte ranges; treat it as authoritative for "is this
resolved yet" and re-check the live doc if it's been a while, since it's
actively being closed via community contributions.

## Coverage by member (mapped% / verified%)

| Member | Mapped | Verified | Open |
|---|---:|---:|---|
| pad record (27B × 48) | 96% | 90% | byte 25 (inert), legato overlap, time-mode 2, trim-start width (u24 vs u32 dispute) |
| pattern member | 95% | 90% | header bytes 0/3, flag-byte values (playback-inert) |
| settings (222/224B) | 90% | 70% | bytes 0–3, 8–23 (also candidate swing storage, per-project since OS 2.0), scale/root byte-level meaning at 220-223 (scope confirmed per-project by TE's OS 2.5 notes; exact bytes still unmapped) |
| scenes (712B) | 94% | 85% | header internals, remaining trailer flags, per-scene group mutes |
| fx_settings (160B) | 80% | 65% | byte 4 sidechain enable/mode, bytes 8–11, unused param-bank slots |
| **byte-weighted total** | **~85%** | **~70%** | |

## Resolved since earlier versions of this skill (do not re-derive)

- **Scene/pattern storage format** — solved. Full 27-byte pad record, note
  events (velocity/pitch/amp/pan/release laws), fader automation encoding,
  scenes chunks + per-scene time signature, settings BPM/fader
  bases/FX sends, fx_settings type + both param banks (all 6 types), mute
  groups, MIDI channel, pad monophony — all in `project-format.md`.
- **Song-order activation — CLOSED.** External MIDI start/clock plays
  exactly the scene at the **1-based cursor** (scenes trailer byte 3),
  looped. The song list is only followed by the device's own on-device
  SONG-mode UI transport, never by external transport. (An earlier "last
  counted scene" theory was a misread — the cursor happened to rest on the
  last-created scene in every prior capture.)
- **Swing/timing is per-project, not global — this skill previously had it
  backwards.** TE's own official OS changelog
  (`teenage.engineering/downloads/ep-133`, fetched 2026-08-08) states plainly
  under OS 2.0: **"made swing a project setting instead of a global
  setting,"** and OS 2.0.2 fixes "Swing was not updated when loading a new
  project" — both confirm swing has been project-scoped since OS 2.0. The
  "resolved as global" claim below was `ep-series-sysex`'s own capture
  evidence (three byte-identical archives across swing moves), which was
  either captured pre-2.0 or missed the actual storage location. **Do not
  bake swing into note ticks** as the previous guidance said — find where in
  `settings` (bytes 0-3 or 8-23, both currently "unknown, all 0 in corpus")
  it actually lives instead, via the diff method: change swing on-device,
  save, diff two otherwise-identical projects.
- **FILE delete opcode** — confirmed `0x06 <fid>`, not `0x06 0x02` as some
  older secondary references show.
- **Direction/counter byte** — deprioritized; not needed for any known
  feature, not worth chasing further.

## Still genuinely open (verify current state in `docs/coverage.md` directly)

**Pattern member:** header byte 3 (candidate record-count high byte or
reserved; header byte 0 is CLOSED — firmware-validated must-be-zero, never
fuzz it). Event flag byte 7 values are playback-inert but their specific
meanings (device writes 0/6/8/31/255) are unknown; flag 255 as an accent
floods over MIDI.

**settings member:** bytes 0–3 and 8–23 (all zero in corpus — version/
header, quantize, input-gain candidates; byte range 8-23 is also now the
prime suspect for swing storage, see the swing correction above). Member
size itself is inconsistent (222 vs 224B) across captures.

**Scale/root scope — resolved the opposite way from this skill's earlier
claim.** TE's own official OS 2.5 changelog
(`teenage.engineering/downloads/ep-133`, fetched 2026-08-08) states under
Keys mode: **"Scale and key are now saved per project"** (changed alongside
"New scale/key selection: Hold KEYS + turn X knob for key, Y knob for
scale," plus three new scales added: Blues, Harmonic Minor, Melodic Minor).
This directly resolves the disputed bytes 220–223 region (`[0,1]` on 2.5.1,
`[0,2]` on 2.0.5) as a strong candidate for scale+key, not global-only as
previously guessed from an older TE tutorial — the tutorial likely predated
this OS 2.5 change. Still needs a byte-level diff to confirm which of the
two bytes is scale vs. key and what the enum values mean, but the *scope*
question (project vs. global) is now settled by TE's own release notes.

**scenes/song:** header internals (`[0,0,0,0,0,4,4]`), remaining trailer
zeros (repeat/loop flags?), whether per-scene group mutes exist (current
evidence: mutes look runtime-only, not saved). 2.0.5-era scenes members do
not transplant to 2.5.1 (project plays nothing) — cross-version scenes
compatibility is itself undocumented.

**fx_settings:** byte 4 sidechain-adjacent enable/mode semantics; bytes
8–11 (f32 0.5 written — global wet? punch-in depth?); unused param-bank
slots, possibly punch-in FX 2.0 assignments, likely performance-only.

**Pad record:** trim-start width dispute (bytes 4–7: u24 vs u32, only 0
tested live); 26 vs 27-byte record provenance (27B is a Sample-Tool
artifact that can throw `ERR PATTERN 189` — prefer native 26-byte records);
byte 25 audibly inert (one older parser called it bar/stretch); time-stretch
mode 2 (bar) behavior on musical content; legato-overlap voice behavior;
extreme BPM-stretch ratios.

**OS 2.5 features, unprobed as format extensions:** arpeggiator persistence
(TE docs silent on whether arp state saves with the project); per-pad
pattern copy/paste and per-pad time shift; auto-chop serialization; sample
reverse vs. existing time-mode 3.

**Misc:** which UI gesture (hold-group+fader vs. plain fader move) writes
settings base vs. pattern automation; whether input gain/internal FX send
(MAIN-mode knobs) is per-project or global; bank/program-change sound
selection on 2.5.1 has a conflicting secondary source (see
`midi-reference.md`); FILE `MOVE` (`0x0c`) payload shape.

**Riddim-specific** (`ep40.md`): supertone automation flag byte values
6/8/16; subtle knobY parameters (age/PWM/sweep) unquantified; `live` +
`patterns` coexistence and whether time-signature persistence differs from
the shared per-scene representation.

## Device-family scope

**EP-1320 Medieval remains unverified by every known source**, including
the primary reference — its author explicitly asked the community for
Medieval hardware access in the OP Forums announcement thread. Confirmed
separately: `szeraf/ep_1320_sample_tool` explicitly does not recognize a
Medieval device at all; `garrettjwilke/ep_133_sample_tool` has a Medieval
build branch, which is basic-connectivity support, not protocol-level
verification. Do not assume the product byte or anything beyond shared
transport framing transfers without independent verification.

## How to contribute a fix (if you want to close one of these yourself)

Per `coverage.md`: the highest-value contributions are **one-gesture
captures** — put the device in a known state, change exactly one thing,
export/read the project before and after, diff. Always record firmware
version with the capture. Keep one variable per capture. Mind the safety
invariants in `project-format.md` — some zero bytes are firmware-validated
and fuzzing them on a live device has required a flash format to undo.

## Practical implication for building a tool

At ~85% mapped / ~70% verified byte-weighted coverage, the core project
model (pads, patterns, scenes, song, automation, FX) is solid enough to
build a real editor on. The remaining gaps are mostly edge cases (specific
inert bytes, OS 2.5 feature persistence, Riddim knob nuances) rather than
blockers to the core DAW functionality in the project plan.
