# KO2 Family — Confirmed Protocol Knowledge

Primary source: `kmorrill/ep-series-sysex` (MIT, capture-verified against
real EP-133/EP-40 hardware on OS 2.5.1, with its own verified/observed/
inferred confidence markers and a hardware-in-the-loop test suite) —
supersedes most byte-level claims from the earlier, less-verified prior art
(`ep133-ppak`, `ep133-krate`) where the two disagree. Cross-checked against
wmealing's KO2-SYSEX capture notes, EP Sample Tool's JS bundle, and TE's
Update tool JS bundle. See `sources.md` for per-claim confidence tiers.

## Transport & framing

All communication is USB-MIDI SysEx:

```
F0 00 20 76 <product> 40 <flags|reqid> <cmd...> F7
```

- `00 20 76` — Teenage Engineering's registered manufacturer ID.
- `<product>` — **differs by device, not shared across the family as
  earlier assumed**: `0x33` for EP-133 K.O. II, `0x3C` for EP-40 Riddim.
  EP-1320 Medieval's product byte is unconfirmed — no Medieval hardware has
  been available to any known reverse-engineering effort (see
  `open-questions.md`).
- `40` — normal-frame protocol byte. **A debug/error SysEx frame replaces
  this with `0x33`** — see the Safety section below; do not assume the
  frame shape is fixed just because the header looks similar.
- `<flags|reqid>` byte increments per message; treat as an opaque
  counter/direction tag rather than something to decode further.
- Multi-byte 8-bit payloads are packed 7-bit-clean ("Packed7"): groups of up
  to 7 data bytes prefixed by 1 flag byte carrying their high bits, because
  raw SysEx data bytes must stay ≤ `0x7F`.

## Identity / handshake ("GREET")

Standard MIDI Universal Non-Real-Time identity request/reply happens first:

```
Host → Device: F0 7E 7F 06 01 F7
Device → Host: F0 7E <device> 06 02 00 20 76 <sku bytes...> F7
```

Historically documented as followed by a TE-specific identity reply carrying
a semicolon-delimited ASCII string: product name (`EP-133` / `EP-40` /
etc.), mode (`normal` or `bootloader`), SKU (`TE032AS001` for EP-133,
`TE032AS006` for EP-40), OS version, software version, bootloader version,
and serial number — presented in earlier versions of this skill as
confirmed. **Live hardware disconfirmation (2026-08-08, real EP-133, OS
2.5.1):** only the standard MIDI Universal Identity reply arrived —
`family=32` (matches the `TE032` SKU prefix), zeroed version bytes, no
follow-up TE-specific frame of any kind within a 5 s window. This matches
`ep-series-sysex`'s own `sysex-protocol.md`, which documents *only* the
standard Universal Identity handshake and states plainly that OS 2.5.x
returns zeroed version bytes and the version "must then be attested from the
device UI or a `.pak` backup's `meta.json`." Treat the semicolon-delimited
string as **unconfirmed on current firmware** — it may be real on older
firmware (≤2.0.5, matching the zeroed-version-bytes note's "vs <=2.0.5"
phrasing), specific to a DFU/bootloader context rather than the general live
handshake, or simply a stale claim. Serial number and OS version are not
obtainable via live SysEx identity on 2.5.1 — use the device's own UI or a
`.pak` backup's `meta.json` instead.

## Filesystem model

Everything above the transport is a virtual filesystem addressed by a
**fid/node tree** (`file-protocol.md`): samples, projects, groups, and pads
are all files, manipulated through a small set of generic commands rather
than per-feature commands — `STAT`, `FILE_METADATA_GET/SET`,
`FILE_READ_OPEN/DATA`, `FILE_PUT_META/DATA`, list, and `FILE_DELETE`. The
sample library (slots 1–999) is **global and separate from any project** —
it's never embedded in a project TAR, only referenced by slot number, which
is why a byte-exact, successfully-written project can still play silently if
a referenced slot isn't actually populated (see Safety below).

**`STAT`** is always safe to call freely; it's your existence check before
any write. **`FILE_DELETE`** is destructive — never call it on an
unconfirmed fileId, and the reference tooling requires an explicit
acknowledgement string before it will run one.

## Pad addressing — three numbering schemes that do NOT line up

This is a real gotcha, confirmed by live pad-press calibration, not just
inferred: archive member names (`p01`…`p12`), physical keypad position, and
MIDI note numbers follow **three different orderings**. Archive numbering
follows the physical keypad's **top row first**; MIDI notes run
chromatically from the **bottom row**. Never assume `p01` = the first note
in a group — the mapping is:

```
Archive  Physical   Note offset (from group base)
p01      key 7      +9        p07      key 1      +3
p02      key 8      +10       p08      key 2      +4
p03      key 9      +11       p09      key 3      +5
p04      key 4      +6        p10      key "."     +0
p05      key 5      +7        p11      key "0"     +1
p06      key 6      +8        p12      key "enter"  +2
```

Group note bases: A=36, B=48, C=60, D=72 (`note = 36 + group*12 + offset`).
Pattern-event pad bytes use a fourth convention: zero-based on the archive
number, `(pad_number − 1) * 8`.

## Sample/pad metadata JSON schema (confirmed via live capture)

Per-sample playback parameters, returned by `FILE_METADATA_GET` as ASCII
JSON:

```json
{
  "sound.playmode": "oneshot",
  "sample.start": 0,
  "sample.end": 37784,
  "envelope.attack": 0,
  "envelope.release": 255,
  "sound.pitch": 0,
  "sound.amplitude": 100,
  "sound.pan": 0,
  "sound.mutegroup": false,
  "beatmatch.mode": 0,
  "midi.channel": 0
}
```

Container-level metadata (separate from the above, describes the raw audio
asset itself):

```json
{
  "channels": 1,
  "sample_rate": 46875,
  "format": "s16",
  "crc": 2874448156,
  "loop_start": -1,
  "loop_end": -1,
  "name": "kick"
}
```

`loop_start`/`loop_end` default to `-1` (no loop) — loop points are
trim-only in this firmware generation, not auto-loop. As of firmware 2.5.x,
samples can retain their native sample rate rather than being upsampled to
46875 Hz on import (confirmed via linecross.ing's factory-bank testing) —
relevant if you're building an importer and want to preserve original
quality/size.

**Write caution:** some enum fields are documented as needing to be written
as strings (e.g. `"oneshot"`) even though the device emits them as integers
in some contexts. Verify per-field before assuming symmetry between what you
read and what you're allowed to write.

## X/Y knobs: complete mode table (official manual, `docs/1064743.pdf`)

The physical KNOBX/KNOBY are the single most overloaded control on the
device — confirmed exhaustively by reading the full user manual (fetched
2026-08-08), not just the changelog. Section 4.6 states it plainly: "allow
you to control the various parameters within K.O.II ranging from FX levels
through to tempo, swing and compressor speed." Holding SHIFT while turning
either knob makes it react slower (finer adjustment), in every mode.

| Mode / context | KnobX | KnobY |
|---|---|---|
| SOUND | amplitude (AMP) | pitch (PTC) |
| SOUND EDIT → sound | play mode (oneshot/key/legato) | pan |
| SOUND EDIT → trim | start point | length (end point) |
| SOUND EDIT → envelope | attack | release |
| SOUND EDIT → time | time-stretch mode (bpm/bar/rev) | sample tempo (BPM mode) or sample length (BAR mode) |
| SOUND EDIT → midi | MIDI channel (pad sends to) | MIDI root note |
| TEMPO | BPM | metronome volume |
| MAIN+TEMPO (time signature) | numerator | denominator |
| STEP mode, hold SHIFT+pad | note velocity (all notes in that step) | note duration (all notes in that step) |
| TIMING | note interval | swing (1/8 and 1/16 intervals only) |
| TIMING+SHIFT (timing correct) | note interval to correct to | swing to correct to |
| CHOP → live chop, hold SHIFT | fine chop start point | fine chop end point |
| LOOP | loop length | slide loop position (tempo-locked) |
| SAMPLE mode | input level (recording gain) | threshold (hands-free record trigger level) |
| FX → delay | length | feedback |
| FX → reverb | length | colour |
| FX → distortion | drive | color |
| FX → chorus | modulation | feedback |
| FX → filter | cutoff | resonance (the manual's own diagram graphic has X/Y swapped vs. its prose text in this one spot — prose matches `fx_settings`' existing decode, trust that) |
| FX → compressor | drive | speed |
| FX → punch-in FX 2.0 | **no knob at all** — see below | |
| Live input FX (MAIN mode, line-in signal) | input gain | internal FX send level |
| OUTPUT (SHIFT+FX, master compressor) | drive | speed |

**Punch-in FX 2.0 resolved: it's pad-triggered, not knob-controlled, and
almost certainly not persisted.** Manual §11.7: "holding down FX turns the
pads into punch-in fx... hold FX and press the pads to trigger punch-in FX.
Punch-in FX are pressure sensitive and can be combined." No knob involvement
anywhere in the description. Combined with every OS-changelog fix for it
describing live playback/timing behavior (never save/load), this confirms
the earlier hypothesis: punch-in FX is a momentary, velocity-sensitive,
combinable live-performance trigger, not project-format data — which is
almost certainly *why* `fx_settings`' unused param-bank slots (`coverage.md`)
have never been mapped: there may be nothing there to map.

## CC12/CC13: CLOSED — FX-only, and write-only (live-verified 2026-08-08, real EP-133)

**Resolved by direct hardware test.** With the device on the TEMPO screen,
sending CC12 (values 20 then 110) produced **no change to BPM at all**. The
user then independently confirmed CC12/13 only ever affects the parameter
belonging to whichever FX type is currently selected (e.g. "cc12 only
affects FX length of delay if fx is selected to be delay"). This confirms
interpretation (a) outright: CC12/13 is hard-wired to the FX view's X/Y
parameters specifically — it is **not** a live mirror of whatever the
physical knob currently shows, despite that knob doing ~20 different things
depending on screen (see the table above). Matches TE's changelog wording
exactly, with no hidden multiplexing.

**Second finding, equally important: CC12/13 is write-only, and now we know
why.** Turning the physical X/Y knob by hand — including while on the FX
screen, and including while the sequencer was actively playing — produces
**no MIDI CC and no SysEx traffic back to the host at all**. Verified twice,
rigorously: a live before/after event-count capture while the knob was
continuously turned (33→33, zero new CC/sysex events against a listener
independently proven alive via a self-triggered pad test in the same
window), then again during playback (20 new events, all playback note-out,
still zero CC/sysex). **Root cause, confirmed behaviorally by the user**:
KNOBX/KNOBY are **potentiometers, not rotary encoders** — turning one snaps
the parameter straight to the pot's absolute physical position (overwriting
whatever value was last set, e.g. via an incoming CC12/13 write), rather
than nudging relative to the current value the way an encoder with
soft-takeover would. A potentiometer has no inherent reason to transmit
anything over MIDI; nothing in TE's manual or changelog ever claims it does
(CC12/13 is only ever described as something the device *receives*). This
means:
- A host can *push* an FX X/Y value via CC12/13 and it will land, but has
  **no way to observe** a human performer adjusting the same knob by hand.
- A control-surface UI showing "current FX X/Y position" will silently go
  stale the moment someone touches the physical knob — there is no live
  readback path, only a possible periodic re-read of the project's
  `fx_settings` member via FILE protocol (slow, and only reflects the last
  *saved* state, not necessarily live knob position pre-commit).
- Design accordingly: treat CC12/13 as a one-way "set" control, never build
  a two-way synced fader/knob assuming MIDI will report the human's changes.

**Structural consequence, unrelated to the above but still true**: there is
no way for a host-side tool to know which screen the device is currently
showing — `file-protocol.md`'s unsolicited FILE-event list
(`METADATA_UPDATED`/`FILE_ADDED`/`FILE_UPDATED`/`FILE_DELETED`/`FILE_MOVED`)
has no "mode changed" event, and this manual confirms no MIDI message
reports it either. Practical effect for CC12/13 specifically: since it's
FX-only anyway, this mostly just means a host can't confirm the device is
actually *on* the FX screen before sending — sending CC12/13 while on some
other screen is now confirmed to simply do nothing, not misfire onto that
screen's own function.

## Facts sourced from TE's official OS changelog and guide (fetched 2026-08-08)

`teenage.engineering/downloads/ep-133` (full OS 2.0 through 2.5.1 changelog)
and `teenage.engineering/guides/ep-133/whats-new` — first-party, Tier 1, and
in two places (swing, scale/key scope — both above) it directly corrects
this skill's prior claims. A local copy of the full user manual PDF lives at
`docs/1064743.pdf` in this project for offline reference.

- **Punch-in FX is a real, confirmed feature**, referenced across several OS
  fix entries: "tape-stop-punch in FX," "punch in fx pad 0," "punch-in FX
  ENTER." All the associated fixes describe *live playback/timing behavior*
  (stuck notes, sync during tape-stop, sample-start offset with external
  clock) rather than anything about saved data — consistent with this being
  a **performance-only, momentary effect** (triggered live, not part of the
  persisted project state), which would also explain why `fx_settings`'
  "unused param-bank slots, possibly punch-in FX 2.0 assignments" in
  `coverage.md` remain unmapped: there may be nothing there to map if
  punch-in FX doesn't serialize at all. Unconfirmed either way — test by
  engaging punch-in FX, saving, and diffing against a save with it untouched.
- **CC12/13 "FX X/Y" is deliberate and documented**, not a guess: "Hold FX
  during latched resampling (SHIFT+pad) to tweak FX X/Y live" (OS 2.5) and
  the CC12/13 MIDI mapping itself, both official. Reinforces (but doesn't
  fully resolve) the open multiplexing question above.
- **MIDI Song Position Pointer works for song mode** (OS 2.5): "MIDI Song
  Position Pointer is now relative to song start, not scene start. DAW
  playhead navigation works correctly." Relevant for any future
  arrangement-window work that wants real playhead sync with a DAW — not yet
  used anywhere in this project's `live_midi.py` (only Start/Stop/Continue +
  Clock are implemented there so far).
- **Sidechain UI gesture matches this skill's existing `fx_settings` decode**
  exactly: "select the sidechain source... select destination groups...
  dial in length and shape with knobX and knobY" — cross-validates
  `core/decode.py`'s `sidechain: {length, shape, routing}` fields
  independently of the live decoder work that produced them.
- **Sample reverse = pad record byte 21 time-mode 3**, already documented in
  this skill as "reverse" — OS 2.5's reverse feature (Sound Edit → tim →
  KnobX → "rev") is the on-device UI for the same field, not a new one.
  Cross-validates rather than changes anything.

## Fader parameter indices (confirmed, `midi-reference.md`)

Used by automation lanes, fader assignment, and `settings` fader bases:

```
0 LVL(level) · 1 PTC(pitch) · 2 TIM(time) · 3 LPF(low-pass) · 4 HPF(high-pass) ·
5 FX · 6 ATK(attack) · 7 REL(release) · 8 PAN · 9 TUNE · 10 VEL(velocity) · 11 MOD(modulation)
```

Automation values are `0…32767` (NOT 0…65535 — writing out-of-range values
here is a confirmed crash trigger, `err fader 93`). Live-verified effect on
MIDI output: pitch automation (param 1) at 32767 transposes note-out **+12
semitones** (16384 = neutral); velocity automation (param 10) at 16384
halves velocity-out (32767 = neutral). **No CC maps to these 12 parameters**
— fader automation cannot be recorded live over MIDI, only authored directly
in pattern bytes.

## FX type enum (confirmed, `midi-reference.md`)

`fx_settings` byte 4:

```
0 off · 1 delay (X=length, Y=feedback) · 2 reverb (X=length, Y=color) ·
3 distortion (X=drive, Y=color) · 4 chorus (X=modulation, Y=feedback) ·
5 filter (X=cutoff, Y=resonance) · 6 compressor (X=drive, Y=speed)
```

## Device limits (from TE's official guides, confirmed)

- Samples: 1–999 slots / 128 MB total; native rate 46,875 Hz; mono 40 s /
  stereo 20 s per sample.
- Projects: 1–9 slots; 4 groups × 12 pads each.
- Tempo 40–399 BPM; pattern length up to 99 bars; 99 scenes; song list up to
  99 positions.
- Sequencer runs at 96 PPQN internally (4× the 24 PPQN MIDI clock).

## USB transport specifics (confirmed)

- USB-MIDI and 5-pin DIN are equivalent for notes/CC/clock/SysEx.
- USB audio (OS 2.5+) is class-compliant stereo in/out only — no per-track
  stems. macOS enumerates it at 48,000 Hz while the engine runs natively at
  46,875 Hz — expect device-side resampling; don't treat captured sample
  counts as device-native frames.
- Sample transfer is FILE-protocol only — **no mass-storage/drag-and-drop
  mode exists.**
- Firmware update is a browser-based WebUSB tool; no documented DFU/
  mass-storage recovery path if a flash is interrupted.

## Project / `.ppak` format

Full project backups are `.ppak` files: a ZIP containing —
- A TAR of fixed-size (26-byte) binary pad records — one per pad, covering
  slot, BPM, volume, pitch, pan, envelope, playmode, root note.
- WAV sample data for each referenced sample.
- A `meta.json` describing the project.

Byte-level pad record offsets are documented in `ep133-ppak` and
`ep133-krate` but the two sources are known to disagree on some fields —
treat any specific offset as needing verification against your own device
before you rely on it for a write path (see `sources.md`).

## Safety invariants (confirmed via live incidents — `errors.md`)

These are not theoretical; each was learned by tripping it on real hardware.

- **Two failure surfaces, handled differently.** A status-byte rejection
  (status ≠ 0, ASCII reason like `invalid id`) is a **clean, safe** failure
  — the device stays healthy, just fix the request. A **debug SysEx frame**
  (`F0 00 20 76 <product> 33 <ASCII log> F7` — note the `33` where a normal
  frame has `40`) is not safe: stop all FILE traffic immediately, do not use
  restore/readback as automatic recovery while it's looping, and
  power-cycle before any further FILE work. **Don't detect debug frames by
  "product byte repeated"** — that only works on EP-133 (`33 33`); EP-40's
  debug frames read `3c 33` and will be missed by that check.
- **Pattern header byte 0 must always be 0.** Writing anything else
  (`err pattern 71`) wedges the FILE subsystem until power-cycle, and has
  required a full flash format to recover from.
- **Every defined scene must reference a pattern in all four groups — never
  a zero/missing reference.** This is a confirmed universal rule across
  both EP-133 (`err pattern 187`) and EP-40 (`err pattern 213`), root-caused
  after an extensive incident investigation. To silence a group, reference
  an *empty* pattern member — never a zero index.
- **Never fabricate the `settings` member from scratch.** A synthesized
  `settings` block causes a fatal `ERR CLOCK 43` that has required a flash
  format to recover from. Always transplant a device-written `settings`
  member (from a checkpoint/backup) rather than generating one.
- **Automation values must stay in `0…32767`.** Values scaled to 0…65535
  cause a repeating `err fader 93` crash loop once transport starts.
- **The FILE subsystem is globally single-threaded.** Even two read-only
  clients open at once can trigger `err lfs 6327`. Serialize all live FILE
  traffic behind one lock — never run two device tools in parallel.
- **After any abandoned/killed mid-stream FILE session (e.g. a crashed
  client mid-read), power-cycle before the next write.** Successful reads
  afterward are not proof the session state is clean — a write can still
  drop the device into an `err 8200` loop from stale session state.
- **A byte-exact, successfully-written project can still play silently** if
  it references a sound slot not actually present in `/sounds` — the
  project TAR and the sample library are separate deliverables. Preflight:
  derive referenced slots from pad assignments, list `/sounds`, upload
  anything missing, before writing the project.
- **Recovery ladder:** clean rejection → just fix the request. Debug frame
  → stop, power-cycle, verify via read-only readback before writing again.
  Wedged/corrupted project → flash format, then restore from a `.pak`
  backup and re-upload sounds (a format also wipes device-global system
  settings like clock-in mode).

## Firmware / DFU (separate command family — only relevant if explicitly in scope)

Firmware files (`.tfw`) are a different container from the file/project
protocol above, transferred via a separate DFU SysEx command family:
`DFU_ENTER → DFU_BEGIN → DFU_CHUNK (repeated) → DFU_PERFORM → DFU_EXIT`.

`.tfw` structure:
- Magic bytes `BA BE CA FE` at offset 0.
- Firmware type byte, then a CRC-16/XMODEM checksum covering byte `0x40`
  through EOF (confirms integrity; NOT covering the SKU field below).
- 8-byte version field.
- 4-byte SKU field at offset 15–18 (e.g. `00 08 00 01` = `TE032AS001` /
  EP-133; `00 08 00 06` = `TE032AS006` / EP-40). This is a **client-side
  label only** — the real security boundary is a per-device-family
  encryption key (`KEYHASH`) baked into the encrypted firmware payload.
  EP-133 and EP-40 share a `KEYHASH`; EP-1320 Medieval uses a different one.
  This is *why* EP-133 ↔ EP-40 cross-flashing works but nothing crosses into
  the EP-1320 family.
- A second SKU-mirroring field exists deeper in the file (`~0x57`,
  `beefcafe` header) that stock TE firmware always keeps consistent with the
  first, but which the device does not appear to actually check on the path
  that's been tested.

Known device-side failure modes after a bad/mismatched flash (all
recoverable so far, none reported as a hard brick):
- Stuck on `RDY` screen, `GREET` reports `mode:bootloader` → wrong-family
  image was rejected after transfer; flash a stock same-family `.tfw` from
  bootloader to recover.
- `ERR SoUnD` spam (~1/sec) → sound store version mismatch with OS, not a
  firmware problem per se. Fix: power off, hold SHIFT+ERASE, power on
  (formats sound store), reflash, restore projects from `.ppak` backup.
- `ERR SYSTEM_MODEL` → restore didn't fit in free space; check space first.

**This is out of scope for a library/project-management tool.** Treat it as
its own isolated, explicitly-opted-into feature if the user ever wants it.
