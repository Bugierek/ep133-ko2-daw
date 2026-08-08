"""Plain MIDI control surface for a connected EP-133/EP-40.

Notes, CC, and transport are standard MIDI (per midi-reference.md, USB-MIDI
and 5-pin DIN are equivalent transports, nothing device-specific there), so
sending only needs ``mido``. Issuing FILE-protocol requests (audition, read,
identity) needs ``epsysex`` and lives in device.py instead.

This module *does* passively decode one specific unsolicited SysEx push --
METADATA_UPDATED, the event a pad press emits regardless of whether a sample
is assigned (an empty pad emits no MIDI note at all, since there's nothing to
play, but still emits this). That's the only way to reflect an empty-pad
press in a UI at all; TE's own Sample Tool works the same way. Frame
structure below was reverse-engineered live on real hardware on 2026-08-08
(not documented anywhere at the byte level -- sysex-protocol.md and
file-protocol.md only say the event exists and lists example JSON keys) and
should be folded into the skill's confirmed-protocol.md.

Ports are opened lazily and kept open for the process lifetime — reopening a
MIDI port per message adds latency for no benefit here.
"""
from __future__ import annotations

import collections
import json as json_module
import threading
import time

import mido

# --- Unsolicited METADATA_UPDATED decode (see module docstring) ------------
# Frame: <manufacturer 3B> <product> <marker 0x40> <flags> <reqidLo> <cmd=5>
# <packed7: [eventType=3, nodeFid hi, nodeFid lo, JSON bytes...]>. No status
# byte -- unlike a normal response, this frame has BIT_IS_REQUEST set and
# BIT_REQUEST_ID_AVAILABLE clear (the device is unilaterally pushing, not
# replying), so packed7 decoding starts right after the command byte.
_TE_MANUFACTURER = (0x00, 0x20, 0x76)
_NORMAL_MARKER = 0x40
_DEBUG_MARKER = 0x33
_CMD_FILE = 0x05
_METADATA_UPDATED = 0x03


def _unpack7(encoded):
    raw = []
    index = 0
    while index < len(encoded):
        flags = encoded[index]
        index += 1
        for bit in range(7):
            if index >= len(encoded):
                break
            byte = encoded[index]
            index += 1
            if flags & (1 << bit):
                byte |= 0x80
            raw.append(byte)
    return raw


def _fid_to_pad(node_fid, active_fid):
    """node_fid = a group directory's own fid (project_fid + 200 + group*100);
    active_fid = that same base + the archive pad number (1..12) per
    file-protocol.md's node tree. Returns None if the shape doesn't fit
    (e.g. the changed node isn't a group directory -- could be the projects
    node reporting a project switch instead)."""
    remainder = node_fid - 3200
    if remainder < 0 or remainder % 100 != 0:
        return None
    project_number = remainder // 1000 + 1
    group_index = (remainder % 1000) // 100
    if group_index not in (0, 1, 2, 3):
        return None
    archive_pad = active_fid - node_fid
    if not (1 <= archive_pad <= 12):
        return None
    return {
        "project": project_number,
        "group": GROUPS[group_index],
        "archivePad": archive_pad,
        "physicalLabel": ARCHIVE_TO_PHYSICAL_LABEL[archive_pad],
    }


def parse_metadata_event(data):
    """Best-effort decode of one incoming SysEx frame. Returns an event dict
    or None if it isn't a METADATA_UPDATED push we understand."""
    if len(data) < 9 or tuple(data[0:3]) != _TE_MANUFACTURER:
        return None
    if data[4] == _DEBUG_MARKER:
        return {"type": "debug_frame", "text": bytes(data[5:]).decode("utf-8", errors="replace").strip()}
    if data[4] != _NORMAL_MARKER or data[7] != _CMD_FILE:
        return None
    payload = _unpack7(data[8:])
    if len(payload) < 3 or payload[0] != _METADATA_UPDATED:
        return None
    node_fid = (payload[1] << 8) | payload[2]
    text = bytes(payload[3:]).rstrip(b"\x00 ")
    try:
        metadata = json_module.loads(text.decode("utf-8", errors="replace"))
    except ValueError:
        return {"type": "metadata_updated", "nodeFid": node_fid, "rawHex": text.hex()}
    if isinstance(metadata.get("active"), int):
        pad = _fid_to_pad(node_fid, metadata["active"])
        if pad:
            return {"type": "pad_selected", "nodeFid": node_fid, "activeFid": metadata["active"], **pad}
    return {"type": "metadata_updated", "nodeFid": node_fid, "metadata": metadata}

PORT_HINTS = ("ep-133", "ep133", "k.o", "ko ii", "koii", "ep-40", "ep40", "riddim")
CLOCK_PPQN = 24  # standard MIDI clock rate; the device's own sequencer runs 96 PPQN internally

GROUPS = "ABCD"
GROUP_BASE_NOTE = {"A": 36, "B": 48, "C": 60, "D": 72}

# Archive pad number (p01..p12, top-row-first — same numbering our decoder
# uses) -> MIDI note offset from the group base. MIDI notes run chromatically
# from the *bottom* row, so this is not a naive 1:1 mapping — live-calibrated
# table from midi-reference.md's pad map.
PAD_NOTE_OFFSET = {
    1: 9, 2: 10, 3: 11, 4: 6, 5: 7, 6: 8,
    7: 3, 8: 4, 9: 5, 10: 0, 11: 1, 12: 2,
}

# Physical key printed on the device for each archive pad number, confirmed
# against references/repos/ep_133_sample_tool/zoom_in.png's screenshot of
# TE's own Sample Tool (one shared 4x3 keypad, not per-group).
ARCHIVE_TO_PHYSICAL_LABEL = {
    1: "7", 2: "8", 3: "9", 4: "4", 5: "5", 6: "6",
    7: "1", 8: "2", 9: "3", 10: ".", 11: "0", 12: "ENTER",
}
_OFFSET_TO_ARCHIVE = {offset: pad for pad, offset in PAD_NOTE_OFFSET.items()}

_input = None
_output = None

_events = collections.deque(maxlen=500)
_event_seq = 0
_events_lock = threading.Lock()
_listener_thread = None
_listener_stop = None
# Pad attribution decided at note-on time, keyed by note number, so the
# matching note-off reuses it instead of re-matching against the schedule's
# *current* position -- by note-off time playback has moved on, so a fresh
# match misses the tolerance window and can land on a different pad,
# leaving the original pad's UI state stuck "on" forever. Value is a stack
# (list), not a single tuple: a monophonic pad retriggering emits a second
# note-on before any note-off for the first (voice-steal, no explicit off --
# confirmed live on hardware 2026-08-08), so a single cached value gets
# overwritten and a later note-off finds nothing, wrongly falling back to
# the static table. Push on note-on, pop on note-off; order between two
# genuinely different pads that collide on both note number and timing is
# unrecoverable from MIDI alone either way, so LIFO is as good as any
# ordering for that unavoidable edge case. Only used by _listener_loop,
# which is single-threaded, so no lock needed.
_active_note_pads = {}

# --- Playback pad attribution ----------------------------------------------
# During sequencer playback the device's note-on byte is the pattern event's
# musical pitch relative to the pad's root (usually 60, "unison") -- NOT a
# pad id -- per midi-reference.md's "MIDI output" section. note_to_pad()
# below only decodes the *manual-press* note map. To know which pad is
# actually sounding during playback we cross-reference the project's own
# recorded pattern data (project-format.md's per-event `pad` field -- the
# same field github.com kmorrill/ep133-export-to-daw groups its exported
# tracks by, rather than trusting emitted note numbers) against an elapsed
# MIDI-clock tick position. That position can come from either side:
#  - this app driving transport (transport_start below) -- counting the
#    clock pulses _clock_loop actually sent, same as the device-driven case
#    below (NOT wall-clock elapsed time * bpm, which this used originally:
#    real-hardware testing 2026-08-08 showed that estimate drifting out of
#    the match tolerance within single-digit seconds under normal thread
#    jitter in this same process -- literal counting has no such drift,
#    since it's exactly what got sent, not an estimate of it).
#  - the device driving transport (its own PLAY button) -- only trackable if
#    the device's MIDI clock system setting is "out" (SHIFT+ERASE code 102;
#    "off"/"in" emit nothing during on-device play, so there is no signal to
#    read at all in that case). Position is then derived by literally
#    counting received clock pulses, which needs no tempo assumption.
_schedule = None  # {group: {"loopTicks": int, "events": [pattern event dict, ...]}}
_transport_running = False
_tick_origin_known = False  # False after 'continue': resume position is unknown
_transport_bpm = 120.0
_transport_clock_ticks = 0  # pattern ticks (96 PPQN) actually sent by _clock_loop since last 'start'
_device_clock_running = False
_device_tick_origin_known = False  # False after a received 'continue'
_device_clock_ticks = 0  # pattern ticks (96 PPQN) accumulated since the last received 'start'
_SCHEDULE_TOLERANCE_TICKS = 6  # ~1/16 note at 96 PPQN; covers clock/audio jitter


def set_project_schedule(doc):
    """Arm the playback scheduler from a decoded project (core.decode output).

    Only the cursor scene's active pattern per group is scheduled (external
    MIDI start plays the cursor scene per midi-reference.md); each group
    loops its own pattern independently (polymetric), per project-format.md's
    `scenes` member.
    """
    global _schedule
    scenes = doc.get("scenes") or []
    if not scenes:
        _schedule = None
        return
    cursor = doc.get("currentScene", 1)
    scene = scenes[cursor - 1] if 1 <= cursor <= len(scenes) else scenes[0]
    patterns_by_id = {p["id"]: p for p in doc.get("patterns", [])}
    numerator, denominator = scene["timeSignature"]
    ticks_per_bar = round(96 * numerator * 4 / denominator)
    schedule = {}
    for index, group in enumerate(GROUPS):
        pattern_index = scene["groupPatterns"][index]
        if not pattern_index:
            continue
        pattern = patterns_by_id.get(f"{group}{pattern_index:02d}")
        if not pattern or not pattern["bars"]:
            continue
        schedule[group] = {
            "loopTicks": pattern["bars"] * ticks_per_bar,
            "events": sorted(pattern["events"], key=lambda e: e["tick"]),
        }
    _schedule = schedule or None


def clear_project_schedule():
    global _schedule
    _schedule = None


def _match_scheduled_pad(note):
    """Attribute an incoming playback note to (group, pad, label) using the
    armed schedule, or None if unarmed/unknown-phase/no close-enough match --
    callers fall back to the static press-note table in that case. Prefers
    the device's own reported clock (exact pulse count, no tempo assumption)
    when one is running; otherwise falls back to this app's self-driven
    transport, if that's the one running instead."""
    if not _schedule:
        return None
    if _device_clock_running and _device_tick_origin_known:
        elapsed_ticks = _device_clock_ticks
    elif _transport_running and _tick_origin_known:
        elapsed_ticks = _transport_clock_ticks
    else:
        return None
    best = None
    for group, sched in _schedule.items():
        loop_ticks = sched["loopTicks"]
        position = elapsed_ticks % loop_ticks
        for event in sched["events"]:
            if event["note"] != note:
                continue
            raw_distance = abs(event["tick"] - position)
            distance = min(raw_distance, loop_ticks - raw_distance)  # wrap loop boundary
            if distance <= _SCHEDULE_TOLERANCE_TICKS and (best is None or distance < best[0]):
                best = (distance, group, event["pad"])
    if best is None:
        return None
    _, group, pad = best
    return group, pad, ARCHIVE_TO_PHYSICAL_LABEL[pad]


def is_playing():
    """True if either this app or the device itself is currently driving
    transport. Callers must refuse any FILE-protocol request (project read,
    audition, identity) while this is true: the device's FILE subsystem is
    globally single-threaded, and overlapping it with an active sequencer
    reproducibly wedges the device into a debug loop (`err lfs 6327`) --
    see file-protocol.md's "FILE subsystem is globally single-threaded"
    warning. Recovery from that state is a power-cycle, not anything this
    app can undo."""
    return _transport_running or _device_clock_running


def _on_device_start():
    global _device_clock_ticks, _device_clock_running, _device_tick_origin_known
    _device_clock_ticks = 0
    _device_clock_running = True
    _device_tick_origin_known = True


def _on_device_continue():
    global _device_clock_running, _device_tick_origin_known
    _device_clock_running = True
    _device_tick_origin_known = False  # resume position unknown, same as transport_continue()


def _on_device_stop():
    global _device_clock_running, _device_tick_origin_known
    _device_clock_running = False
    _device_tick_origin_known = False


def _on_device_clock():
    global _device_clock_ticks
    if _device_clock_running:
        _device_clock_ticks += 4  # 24 PPQN MIDI clock -> 96 PPQN pattern ticks


def note_to_pad(note):
    """Reverse-map an incoming MIDI note to (group, archivePad, physicalLabel),
    or None if it falls outside the 4x12-pad note range (36-83)."""
    for group, base in GROUP_BASE_NOTE.items():
        offset = note - base
        if offset in _OFFSET_TO_ARCHIVE:
            archive_pad = _OFFSET_TO_ARCHIVE[offset]
            return group, archive_pad, ARCHIVE_TO_PHYSICAL_LABEL[archive_pad]
    return None


def _record_event(kind, **fields):
    global _event_seq
    with _events_lock:
        _event_seq += 1
        _events.append({"seq": _event_seq, "type": kind, "ts": time.time(), **fields})


def _listener_loop(stop_event):
    while not stop_event.is_set():
        for msg in _input.iter_pending():
            if msg.type in ("note_on", "note_off"):
                is_off = msg.type == "note_off" or msg.velocity == 0
                stack = _active_note_pads.get(msg.note) if is_off else None
                cached = stack.pop() if stack else None
                if stack is not None and not stack:
                    del _active_note_pads[msg.note]
                if cached:
                    group, archive_pad, label, source = cached
                else:
                    scheduled = _match_scheduled_pad(msg.note)
                    if scheduled:
                        group, archive_pad, label = scheduled
                        source = "playback"
                    else:
                        pad = note_to_pad(msg.note)
                        group, archive_pad, label = pad if pad else (None, None, None)
                        source = "press"
                    if not is_off:
                        _active_note_pads.setdefault(msg.note, []).append((group, archive_pad, label, source))
                _record_event(
                    "note_off" if (msg.type == "note_off" or msg.velocity == 0) else "note_on",
                    note=msg.note, velocity=msg.velocity, channel=msg.channel,
                    group=group, archivePad=archive_pad, physicalLabel=label, source=source,
                )
            elif msg.type == "control_change":
                _record_event("control_change", control=msg.control, value=msg.value, channel=msg.channel)
            elif msg.type == "start":
                _on_device_start()
                _record_event("device_transport", action="start")
            elif msg.type == "continue":
                _on_device_continue()
                _record_event("device_transport", action="continue")
            elif msg.type == "stop":
                _on_device_stop()
                _record_event("device_transport", action="stop")
            elif msg.type == "clock":
                _on_device_clock()  # not recorded individually -- 24 PPQN would flood the event log
            elif msg.type == "sysex":
                parsed = parse_metadata_event(list(msg.data))
                if parsed:
                    kind = parsed.pop("type")
                    _record_event(kind, **parsed)
                else:
                    _record_event("sysex", raw=str(msg))
            else:
                _record_event(msg.type, raw=str(msg))
        stop_event.wait(0.01)


def get_events(since=0):
    with _events_lock:
        new = [e for e in _events if e["seq"] > since]
        latest = _event_seq
    return new, latest


def _pick_port(names, hint):
    if hint:
        matches = [n for n in names if hint.lower() in n.lower()]
        if matches:
            return matches[0]
        raise ValueError(f"no MIDI port matching {hint!r} in {names}")
    matches = [n for n in names if any(h in n.lower() for h in PORT_HINTS)]
    if matches:
        return matches[0]
    raise ValueError(f"no EP-like MIDI port auto-detected in {names}")


def connect(port_hint=None):
    """Open (or reopen) the MIDI input/output ports. Call once at startup.

    Also starts a background listener that captures everything the device
    sends back (pad presses, live CC, playback note-out) into an event log
    polled via get_events() -- this is how the UI shows what's actually
    happening on the hardware, not just what we sent to it.
    """
    global _input, _output, _listener_thread, _listener_stop
    close()
    out_name = _pick_port(mido.get_output_names(), port_hint)
    in_name = _pick_port(mido.get_input_names(), port_hint)
    _output = mido.open_output(out_name)
    _input = mido.open_input(in_name)
    _listener_stop = threading.Event()
    _listener_thread = threading.Thread(target=_listener_loop, args=(_listener_stop,), daemon=True)
    _listener_thread.start()
    return {"midi_in": in_name, "midi_out": out_name}


def close():
    global _input, _output, _listener_thread, _listener_stop
    transport_stop() if _output is not None else None
    if _listener_stop is not None:
        _listener_stop.set()
    if _listener_thread is not None:
        _listener_thread.join(timeout=1.0)
    _listener_thread = None
    _listener_stop = None
    if _output is not None:
        _output.close()
        _output = None
    if _input is not None:
        _input.close()
        _input = None


def _ensure_connected():
    if _output is None:
        connect()


def pad_to_note(group, pad_number):
    group = group.upper()
    if group not in GROUPS:
        raise ValueError(f"group must be A..D, got {group!r}")
    if pad_number not in PAD_NOTE_OFFSET:
        raise ValueError(f"pad number must be 1..12, got {pad_number!r}")
    return GROUP_BASE_NOTE[group] + PAD_NOTE_OFFSET[pad_number]


def note_on(note, velocity=100, channel=0):
    _ensure_connected()
    _output.send(mido.Message("note_on", note=note, velocity=velocity, channel=channel))


def note_off(note, channel=0):
    _ensure_connected()
    _output.send(mido.Message("note_off", note=note, velocity=0, channel=channel))


def pad_on(group, pad_number, velocity=100, channel=0):
    note_on(pad_to_note(group, pad_number), velocity=velocity, channel=channel)


def pad_off(group, pad_number, channel=0):
    note_off(pad_to_note(group, pad_number), channel=channel)


def send_cc(controller, value, channel=0):
    """CC12/CC13 are the live FX knob X/Y per midi-reference.md."""
    _ensure_connected()
    if not (0 <= controller <= 127):
        raise ValueError("controller must be 0..127")
    if not (0 <= value <= 127):
        raise ValueError("value must be 0..127")
    _output.send(mido.Message("control_change", control=controller, value=value, channel=channel))


_clock_thread = None
_clock_stop = None


def _clock_loop(bpm, stop_event):
    global _transport_clock_ticks
    interval = 60.0 / (bpm * CLOCK_PPQN)
    next_tick = time.monotonic()
    while not stop_event.is_set():
        _output.send(mido.Message("clock"))
        _transport_clock_ticks += 4  # 24 PPQN MIDI clock -> 96 PPQN pattern ticks; see _match_scheduled_pad
        next_tick += interval
        delay = next_tick - time.monotonic()
        if delay > 0:
            stop_event.wait(delay)
        else:
            next_tick = time.monotonic()  # fell behind; resync instead of spinning


def transport_start(bpm=120.0):
    """Start the sequencer: requires the device set to external clock-in
    (SHIFT+ERASE code 101 per midi-reference.md) -- Start alone does nothing
    without a running clock, so this also spins up a 24 PPQN clock generator
    until transport_stop()."""
    global _clock_thread, _clock_stop, _transport_running, _tick_origin_known
    global _transport_clock_ticks, _transport_bpm
    _ensure_connected()
    transport_stop()  # clear any previous clock thread first
    _clock_stop = threading.Event()
    _clock_thread = threading.Thread(target=_clock_loop, args=(bpm, _clock_stop), daemon=True)
    _output.send(mido.Message("start"))
    # 'start' resets the sequencer to tick 0, so our clock-tick count below is
    # exact from this instant -- unlike 'continue', whose resume position we
    # don't know (see _match_scheduled_pad).
    _transport_running = True
    _tick_origin_known = True
    _transport_clock_ticks = 0
    _transport_bpm = bpm
    _clock_thread.start()


def transport_stop():
    global _clock_thread, _clock_stop, _transport_running, _tick_origin_known
    _ensure_connected()
    if _clock_stop is not None:
        _clock_stop.set()
    if _clock_thread is not None:
        _clock_thread.join(timeout=1.0)
    _clock_thread = None
    _clock_stop = None
    _transport_running = False
    _tick_origin_known = False
    _output.send(mido.Message("stop"))


def transport_continue(bpm=120.0):
    global _clock_thread, _clock_stop, _transport_running, _tick_origin_known, _transport_bpm
    _ensure_connected()
    transport_stop()
    _clock_stop = threading.Event()
    _clock_thread = threading.Thread(target=_clock_loop, args=(bpm, _clock_stop), daemon=True)
    _output.send(mido.Message("continue"))
    # Resume position is unknown (device resumes wherever it paused), so the
    # scheduler stays disarmed (_tick_origin_known=False) until a fresh
    # 'start' -- see _match_scheduled_pad, which falls back to the static
    # press-note table rather than attribute against a wrong phase.
    _transport_running = True
    _transport_bpm = bpm
    _clock_thread.start()
