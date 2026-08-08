# Control-surface digital twin — design

Written 2026-08-09, before scaffolding the Tauri UI, so the implementation
has a real plan behind it instead of improvised screens.

## What's actually mirrorable (the honest constraint list first)

A "digital twin" implies the UI reflects the device's real state. Per this
session's protocol findings, that's only true for *some* of the device:

**Fully mirrorable, two-way:**
- Pad assignments, patterns, scenes, song, fader bases, FX settings — all
  readable via SysEx (`device.read_project`, `list_sounds`) and writable
  (`write_project`, `upload_sound`, both hardware-verified).
- Live pad activity — manual presses *and* sequencer playback, correctly
  attributed to the right pad thanks to this session's scheduler fix
  (`core/live_midi.py`'s `set_project_schedule`/`_match_scheduled_pad`).
- Transport (start/stop/continue) — fully controllable, and the device's
  own transport state is inferable from what we last sent plus any
  `device_transport` events it echoes back (on-device Play, if the device
  is set to MIDI clock-out).

**One-way control only (cannot mirror device state back):**
- CC12/CC13 (FX knob X/Y) — we can *send* values, but there's no confirmed
  MIDI feedback when the physical knobs move. Don't build a UI that implies
  the on-screen knob position tracks the hardware knob; it doesn't.

**Not reachable at all (confirmed, not guessed):**
- Screen contents, current menu/mode.
- Every SHIFT+ERASE system-global setting (clock mode, MIDI channel, thru,
  reset-controllers, scale/key, velocity curve, LED, rec-rate) — verified
  this session: "None of the system globals are SysEx-reachable either"
  (`project-format.md` line 130). Don't build UI controls for these; they'd
  be decorative at best, misleading at worst.

**Partial / snapshot-only:**
- "Which scene is currently active" — known from a `read_project` snapshot,
  but there's no live push event for *scene changes* specifically (only
  `pad_selected` for individual pad selection). Treat scene state as
  refreshed-on-demand, not continuously live, and say so in the UI (e.g. a
  "synced 3s ago" indicator) rather than implying real-time truth.

Conclusion: build a **performance-live, structure-on-demand** twin. Pads,
transport, and activity feed are genuinely real-time. Project structure
(patterns/scenes/samples) is pulled explicitly, not polled continuously —
partly because it's the honest data-availability story, partly because
`is_playing()` already blocks FILE-protocol reads during playback, so
continuous polling would constantly fight that guard for no benefit.

## Layout

Mirrors the physical device's own layout convention (matches TE's own EP
Sample Tool, cross-referenced earlier this session: one shared 4x3 keypad,
group chosen on the side, not per-group keypads):

```
┌──────────────────────────────────────────────────────┐
│ [Connect] [Identity]      BPM [124]  [▶ Start] [■ Stop] [⏵ Continue] │
├───────────┬────────────────────────────────────────────┤
│  A  ●     │   7        8        9                      │
│  B        │  kick    snare    hat        <- pad grid,  │
│  C        │   4        5        6           physical    │
│  D        │  perc    break   crash          labels,     │
│           │   1        2        3           sample name │
│           │   .        0      ENTER         if assigned │
├───────────┴────────────────────────────────────────────┤
│  FX X ──○────────────   FX Y ──────○────── (send only, one-way -- labeled as such) │
├──────────────────────────────────────────────────────┤
│  Scene:  [1] [2] [3●] [4] [5] ...      synced 4s ago  ↻ │
├──────────────────────────────────────────────────────┤
│  Live activity  (existing feed, kept)                   │
│  pad A/"2" note-on vel 100 [playback]                   │
│  pad B/"1" note-off        [press]                       │
├──────────────────────────────────────────────────────┤
│  [Project Browser]  [Sample Browser]  [Backup / Restore] │
└──────────────────────────────────────────────────────┘
```

Pad cell: physical label large (per this session's standing feedback: talk
in physical labels, not archive numbers), archive pad number small/secondary,
assigned sample name truncated beneath if occupied, dimmed/empty state if
not. Flashes on live activity, colored by source (`playback` vs `press` --
the same distinction the event log already carries) so a user can visually
tell "the sequencer just hit this" from "someone pressed this."

## Live data flow

The sidecar (`sidecar/`) is currently purely request/response — a client
sends a line, it sends one line back. A live control surface needs the
sidecar to *push* pad/transport events as they happen, unprompted. JSON-RPC
2.0 already has a wire shape for this (a message with no `id` is a
notification), `sidecar/protocol.py`'s `handle_line` already recognizes
that shape for client→server calls -- what's missing is the server→client
direction: a background thread that runs `core.live_midi`'s existing event
capture and writes a notification line to stdout the instant something
happens, instead of the Flask MVP's current polling (`/api/events` on a
120ms timer). Lower latency, and it's what a "live" control surface needs
to not feel laggy compared to the physical device's own LEDs.

## Component plan (React + TypeScript)

- `useSidecar.ts` — request/response RPC client over Tauri's subprocess IPC.
- `useLiveEvents.ts` — subscribes to the notification stream, exposes the
  live event log + derived "what's currently lit" state.
- `PadGrid.tsx`, `GroupSelector.tsx` — the core performance surface.
- `TransportBar.tsx`, `FxKnobs.tsx` (explicitly labeled one-way).
- `SceneStrip.tsx` — refresh-on-demand, shows sync staleness.
- `ActivityFeed.tsx` — the live log, carried over from the Flask MVP's
  existing UI concept.
- `ProjectBrowser.tsx`, `SampleBrowser.tsx`, `BackupRestorePanel.tsx` — the
  read/write project & sample operations built server-side this session
  (`write_project`, `upload_sound`, `.ppak` backup/restore).

Build order: RPC plumbing first (nothing works without it), then PadGrid +
TransportBar (the actual "control surface" ask), then the browser/backup
panels (already-proven backend operations, UI is comparatively low-risk).
