# KO2 Family — Sources & Confidence Tiers

When citing a protocol detail, prefer Tier 1. Present Tier 2 claims as
"documented but not independently verified." Always suggest the user verify
Tier 2/3 claims against their own device with the diff method before relying
on them for a write path.

## Tier 0 — Primary reference (capture-verified methodology, supersedes Tier 1/2 where it conflicts)

- **`kmorrill/ep-series-sysex`** — MIT-licensed, capture-verified against
  real EP-133/EP-40 hardware (OS 2.5.1), with its own internal confidence
  markers (verified/observed/inferred) and a byte-diff/HIL test suite.
  Explicitly documents its own methodology (single-variable captures,
  full-archive before/after diffs, audio-measured claims) and catalogs open
  questions rather than papering over gaps. Where this disagrees with
  `ep133-ppak`/`ep133-krate` (e.g. EP-40 using product byte `0x3C`, not
  `0x33`), **trust this repo** — it's the only source with a documented,
  reproducible verification methodology behind each claim, and it
  explicitly re-verified prior art against its own captures rather than
  copying it. Treat this as the primary reference; other sources are useful
  for cross-checking or historical context.

## Tier 1 — TE's own official documentation (user-facing features, not wire protocol)

- **`teenage.engineering/downloads/ep-133`** (full OS changelog, 2.0 through
  2.5.1) and **`teenage.engineering/guides/ep-133`** (user manual; local copy
  at `docs/1064743.pdf`) — first-party, authoritative for *what a feature
  does and when it shipped*, though it says nothing about wire-level byte
  layout. Has directly corrected this skill twice already (swing scope,
  scale/key scope — see `confirmed-protocol.md`), so treat it as
  higher-confidence than the reverse-engineering corpus for user-facing
  behavior claims specifically, and re-check it before trusting an RE-sourced
  claim about *what* a control does (vs. how it's encoded on the wire, which
  this doesn't cover).

## Tier 1 — Confirmed by 2+ independent sources

These are cross-checked across independently-produced work and can be
treated as reliable ground truth:

- **Transport framing** (manufacturer ID `00 20 76`, Packed7 encoding) —
  confirmed by `ep133-ppak`, `ep133-krate`, wmealing's live capture, and
  `ep-series-sysex`. **Device/product byte is NOT shared across the family**
  — `0x33` (EP-133) vs `0x3C` (EP-40), corrected by `ep-series-sysex` after
  earlier sources assumed a single shared ID.
- **Sample/pad metadata JSON schema** (`sound.playmode`, `sample.start`,
  `sample.end`, `envelope.attack`, `envelope.release`, `sound.pitch`,
  `sound.amplitude`, `sound.pan`, `sound.mutegroup`, `beatmatch.mode`,
  `midi.channel`) — confirmed via wmealing's raw capture, matching field
  names documented in `ep133-ppak`/`ep133-krate`.
- **`.tfw` firmware container format** (magic bytes, SKU offset, CRC-16/XMODEM
  checksum) — confirmed by linecross.ing's own testing plus independent
  verification from a second researcher (Charles Vestal) who identified the
  checksum algorithm after the fact.

## Tier 2 — Documented by one source, internally consistent, not cross-verified

Treat as a strong prior, but verify against real hardware before relying on
for writes:

- **`.ppak`/`.pak` pad-record byte offsets** — `ep133-ppak` and
  `ep133-krate` disagree on some fields; `ep-series-sysex`'s
  `docs/project-format.md` is the newer, capture-verified source and should
  be checked first and preferred over either when they conflict.
- **DFU command sequence and numeric command IDs** (`DFU_ENTER`,
  `DFU_BEGIN`, etc.) — sourced from TE's own Update tool JS bundle
  (linecross.ing), so high confidence it's accurate to what TE's tool does,
  but not independently re-derived by a second party.
- **Enum write-as-string requirement** for some metadata fields — documented
  in community notes; verify per-field, since which fields need this isn't
  exhaustively confirmed.

## Tier 3 — Single-source, exploratory, or explicitly marked unverified by the author

- **wmealing/KO2-SYSEX** — the author's own README states commands are
  documented but "NOT tested," and explicitly requests corroborating
  captures from others. Treat the raw capture data itself (Tier 1, since
  it's real traffic) as more reliable than any interpretive claims layered
  on top of it.
- **Large binary blob responses** (the ~384-byte payloads to a `10`-prefixed
  command in wmealing's capture) — observed but not decoded by any source.
  See `open-questions.md`.

## Source list

| Source | What it covers | Tier |
|---|---|---|
| `github.com/ZacharySBrown/ep133-ppak` | SysEx wire format, `.ppak` file format, pad byte layout, Python client library | 1–2 |
| `github.com/icherniukh/ep133-krate` | Live SysEx capture, per-command confidence matrix, Packed7 | 1–2 |
| `github.com/phones24/ep133-export-to-daw` | Filesystem-to-DAW-project pipeline; built partly on reverse-engineered Sample Tool code | 2 |
| `github.com/wmealing/KO2-SYSEX` | Author's RE notes; documents the direct correspondence with TE support confirming "unsupported but not discouraged" stance | 3 (notes) / 1 (raw capture) |
| `wmealing.github.io/KO2-EP-133-midi-sysex-messages.html` | Full raw SysEx capture from Sample Tool bring-up, annotated | 1 (raw data) |
| `punchkit.dev` | Closed-source iOS app; local-first, no cloud, USB-based project/sample management — useful as a UX reference, not a protocol source | n/a (behavior only) |
| EP Sample Tool forks (garrettjwilke, szeraf) | TE's own official web tool, patched to expose SysEx traffic in DevTools — primary method for live traffic capture | 1 (as a capture method) |
| `github.com/seajaysec/ep-unity` | DFU/firmware cross-flash tool; builds on ppak/krate/wmealing's work, adds `.tfw` parsing and CRC discovery | 1–2 (firmware-specific) |
| `linecross.ing/ko-ii-boots-as-a-riddim/` | Firmware container format writeup (`.tfw`, SKU gate, KEYHASH boundary), sourced from TE's own Update tool JS bundle | 1 (with follow-up correction already incorporated) |
| TE support correspondence (via wmealing) | Confirms TE won't share protocol details but "encourage[s] exploration and research" | 1 (as a policy statement) |
| **`github.com/kmorrill/ep-series-sysex`** | Full protocol docs (wire, file, project TAR, `.pak` container, JSON schema), HIL test suite, error taxonomy, MIDI reference. Cross-checks and re-verifies `ep133-ppak`, `ep133-krate`, `knockout` (gabriel-roth), `ep133-export-to-daw` against its own captures | **0 (primary reference)** |
| `github.com/gabriel-roth/knockout` | Newly discovered via `ep-series-sysex`'s prior-art list; not yet independently reviewed by this skill | Unreviewed — check before citing |
| OP Forums: "Opening up the EP series for third-party development" (kmorrill, 2026-07-11) | Author's own announcement/context for `ep-series-sysex`; states EP-1320 Medieval support is unverified and explicitly requests community help testing it | 1 (as author statement) |
| `github.com/benjaminr/mcp-koii` | MIT-licensed MCP server exposing EP-133 control (pad triggering, pattern playback) to Claude/MCP clients over MIDI. Not a protocol-documentation source, but directly relevant as an architecture reference for a Claude-native control surface | n/a (tool, not protocol source) |
| `github.com/te-archive/ep-133_firmware` | Archive of official firmware images by version | n/a (firmware archive, not protocol docs) |
| `garrettjwilke/ep_133_sample_tool` EP-1320 branch, `szeraf/ep_1320_sample_tool` | Confirms EP-1320 Medieval support is genuinely unresolved: szeraf's tool explicitly does not recognize a Medieval device at all; garrettjwilke's has a separate build branch, which is basic-connectivity support, not evidence of protocol-level verification | Confirms `open-questions.md`, not a new protocol source |

## Explicitly NOT covered by this skill

No credible KO2-family-specific sources were found for: OP-1, OP-Z, OP-XY,
TP-7, Stem Player, or Pocket Operator protocols. Do not assume anything in
this skill transfers to those devices even though they share a
manufacturer — TE's protocols are not confirmed to be consistent across
product lines (device ID `33` is KO2-specific, for example).

## License note (matters if you look at any prior-art source code directly)

`phones24/ep133-export-to-daw` is **AGPL-3.0**, not MIT. `ep-series-sysex`
explicitly used it only for cross-checking byte offsets, wrote its own
implementation independently from device captures, and includes no code
from it — which is why AGPL's copyleft doesn't extend to `ep-series-sysex`.
**If this project ever copies code (not just protocol knowledge) from
`ep133-export-to-daw`, AGPL-3.0's copyleft terms would apply to this
project too.** Safe pattern: use it as documentation/cross-reference like
`ep-series-sysex` did, never paste its code directly. `ep133-ppak`,
`ep133-krate`, and `gabriel-roth/knockout` are all MIT and don't carry this
concern.

## Caution on secondary AI-generated summaries

Claims sourced from another chatbot's summary of "what's out there" (rather
than a fetched primary source) should be treated as Tier 3 by default, even
if they sound specific and confident, until independently verified —
regardless of whether the underlying claim turns out correct. Two examples
encountered so far:
- `kmorrill/ep-series-sysex` and its fader-parameter table (0–11) were
  cross-checked against the actual repo and confirmed accurate — safe to
  promote to Tier 0/1 above.
- `eptoolkit.ep133-to-daw.cc` and "EP-PatchStudio" (mentioned as a
  closed-source multi-device web tool) were named but not independently
  verified by this skill — treat as unconfirmed until fetched directly.

**Do not use or recommend `github.com/heatreleasing-blueflag888/awesome-te`.**
It presents as a community TE resource archive but distributes an unsigned
`.exe` with SmartScreen-bypass instructions and carries GitHub topic tags
(`redteam`, `empire`, `automation`, `n8n-automation`) unrelated to music
hardware — consistent with a malware-distribution repo disguised as a
legitimate tool list, not a real source of KO2 protocol information.
