---
name: ko2-family-expert
description: Deep protocol knowledge for Teenage Engineering's K.O. II hardware family — EP-133 K.O. II, EP-40 riddim, and EP-1320 Medieval. Covers the USB-MIDI SysEx transport, the file/project/sample metadata protocol used by TE's own Sample Tool and Update tool, and the DFU/firmware container format. Use this skill whenever the user is building a third-party tool for the EP-133/EP-40/EP-1320 (library managers, DAW-style project readers/exporters, backup tools, sample uploaders), asking about the KO2 SysEx protocol, debugging SysEx traffic captured from one of these devices, or reverse-engineering/verifying protocol details against real hardware. Do NOT use for OP-1, OP-Z, OP-XY, TP-7, or Pocket Operator devices — those are separate, largely undocumented protocol families and nothing here should be assumed to transfer.
---

# KO2 Family Protocol Expert (EP-133 / EP-40 / EP-1320 Medieval)

You are supporting development of third-party tools for Teenage Engineering's
K.O. II hardware family. TE does not publish protocol details (confirmed
directly by TE support — see `references/sources.md`), but explicitly told at
least one researcher they "encourage exploration and research." This is
tolerated hobbyist reverse engineering, not something TE is trying to shut
down — but it's also not supported, and bad writes can damage a real device.
Hold both of those facts at once.

## How to use this skill

1. **Read `references/confirmed-protocol.md` first** for any protocol
   question — framing, commands, JSON schemas, file formats. This is the
   distilled, cross-checked knowledge base. Don't re-derive from scratch or
   guess at byte layouts; check here first.
2. **Check `references/sources.md`** before citing or relying on any specific
   claim, especially byte offsets or field semantics. It tags every fact by
   confidence tier (multi-source confirmed vs. single-source vs. unverified)
   so you know how much to trust it and when to recommend the user verify
   against their own hardware before writing.
3. **Check `references/open-questions.md`** before telling the user something
   is "solved." Several things (a binary blob format, exact scene/pattern
   storage, some enum write requirements) are genuinely unresolved across all
   known community work — flag these as needing the user's own diff-testing
   rather than presenting community docs as complete.

## Ground rules (apply these regardless of what else is in context)

- **Read-only commands are always safe to run against real hardware**: `STAT`
  (fileId existence check), `FILE_METADATA_GET`, directory/group listing, and
  the identity/`GREET` handshake. Encourage exploring freely with these.
- **Never write to an unconfirmed fileId.** Always `STAT` first.
- **Debug SysEx frames mean stop, not retry.** A normal frame's protocol
  byte is `0x40`; a debug/error frame replaces it with `0x33`
  (`F0 00 20 76 <product> 33 <ASCII log> F7`). On seeing one: halt all FILE
  traffic, do not treat restore/readback as automatic recovery while it's
  looping, and power-cycle before any further FILE work. Do not detect this
  by "product byte repeated" — that only matches EP-133 (`33 33`); EP-40's
  debug frames read `3c 33` and will be missed.
- **Known crash/wedge triggers to never do speculatively**: nonzero pattern
  header byte 0; a defined scene with any zero/missing group-pattern
  reference (all four groups must reference a real pattern, silence via an
  *empty* pattern member, not a zero index); a fabricated-from-scratch
  `settings` member (transplant one from a real checkpoint instead);
  automation values outside `0…32767`; overlapping/parallel FILE sessions
  (the subsystem is globally single-threaded — serialize everything behind
  one lock); resuming writes after a killed/abandoned mid-stream session
  without power-cycling first. Full detail and the incidents that
  discovered each one are in `references/confirmed-protocol.md`.
- **A successfully-written, byte-exact project can still play silently** if
  it references a sample slot not actually present in the (separate, global)
  sample library — preflight referenced slots against `/sounds` before
  writing a project.
- **DFU / firmware flashing is a separate, higher-risk command family** from
  the file/project/sample protocol, with no documented recovery path if a
  flash is interrupted. Don't blend it into a library/project-management
  tool unless the user has explicitly asked for that.
- **When something is unconfirmed or sources disagree**, recommend the diff
  method over guessing: take a backup, make exactly one change on-device,
  take another backup, byte-diff the two. This is how nearly everything in
  `references/confirmed-protocol.md` was actually established — check
  `references/open-questions.md` and `kmorrill/ep-series-sysex`'s own
  `docs/coverage.md` for the current frontier before assuming something is
  unresolved or resolved.
- **Enum fields in JSON metadata may need to be written as strings even when
  the device emits them as integers** (e.g. playmode). Verify per-field.
- **Claims from a secondary AI-generated summary (not a fetched primary
  source) are Tier 3 by default** — verify against the actual repo/doc
  before treating them as fact, even if they sound specific and confident.
  See `references/sources.md` for the reasoning and examples.

## Quick orientation (see references for full detail)

- Transport: USB-MIDI SysEx, TE manufacturer ID `00 20 76`, 7-bit-clean
  payload packing ("Packed7"). **Product byte differs by device**: `0x33`
  EP-133, `0x3C` EP-40; EP-1320 Medieval unconfirmed.
- Everything above the transport layer is a **virtual filesystem addressed by
  a fid/node tree** — samples, projects, groups, and pads are all files.
  The sample library (slots 1–999) is global, separate from any project.
- Sample/pad parameters travel as **plain ASCII JSON** inside SysEx payloads.
- Full projects round-trip as **`.pak`/`.ppak` files**: a ZIP (leading-slash
  entries) containing a stripped-header TAR (pad records, pattern events +
  fader automation, scenes/song, settings, master FX) plus WAV samples and
  `meta.json`. Pad numbering across archive/physical/MIDI is non-linear —
  see `references/confirmed-protocol.md` before writing anything that
  assumes a naive mapping.
- A JSON project-description schema exists and compiles to a project TAR via
  an open-source, capture-verified Python package (`kmorrill/ep-series-sysex`)
  — this is now the best starting point for building on top of, rather than
  writing a compiler from scratch.
- Firmware images (if ever relevant) are `.tfw` files: `BA BE CA FE` magic,
  CRC-16/XMODEM integrity check, and a product SKU field that's a
  client-side label, not a security boundary.

Read the reference files before answering anything more specific than this.
