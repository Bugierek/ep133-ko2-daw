#!/usr/bin/env python3
"""Print incoming MIDI notes live, so pad numbering can be calibrated by hand.

The documented pad-numbering table (midi-reference.md) is text-derived and,
per live testing on this unit, doesn't match. This bypasses every assumption
about the physical layout: press a pad, see exactly what note number and
group the device actually sends.

Usage:
    source .venv/bin/activate
    python3 scripts/listen_notes.py

Press physical pads one at a time (group A first: notes 36-47 is one full
group). Ctrl+C to stop.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import live_midi
import mido

NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


def note_name(note):
    return f"{NOTE_NAMES[note % 12]}{note // 12 - 1}"


def group_and_offset(note):
    for group, base in live_midi.GROUP_BASE_NOTE.items():
        if base <= note <= base + 11:
            return group, note - base
    return None, None


def main():
    info = live_midi.connect()
    print(f"listening on {info['midi_in']!r} — press pads on the device (Ctrl+C to stop)\n")
    try:
        while True:
            for msg in live_midi._input.iter_pending():
                if msg.type == "note_on" and msg.velocity > 0:
                    group, offset = group_and_offset(msg.note)
                    where = f"group {group} offset +{offset}" if group else "outside pad range"
                    print(f"note {msg.note:3d} ({note_name(msg.note):>4}) velocity {msg.velocity:3d}  ->  {where}")
    except KeyboardInterrupt:
        print("\nstopped")
    finally:
        live_midi.close()


if __name__ == "__main__":
    main()
