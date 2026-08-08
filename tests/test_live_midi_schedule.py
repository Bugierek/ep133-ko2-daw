"""Tests for the playback pad-attribution scheduler in core/live_midi.py.

Covers the bug history from the 2026-08-08 session: (1) note_to_pad() alone
mis-attributes playback notes because the emitted note is musical pitch, not
pad identity (see live_midi.py's module docstring); (2) the schedule-based
fix needs a live tick source, either self-driven (this app sends 'start') or
device-driven (device sends its own clock, only if it's set to clock-out);
(3) re-matching a note-off against the *current* schedule position -- rather
than reusing what its note-on already resolved to -- picks a different pad
once playback has moved on, leaving the original pad's UI state stuck "on".

No real MIDI I/O: `_listener_loop` is exercised directly against fake
`_input`/stop-event objects so this needs no device and no mido port.
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import live_midi as lm  # noqa: E402


class _FakeMsg:
    def __init__(self, type, note=0, velocity=0, channel=0):
        self.type = type
        self.note = note
        self.velocity = velocity
        self.channel = channel


class _FakeInput:
    """Each call to iter_pending() returns the next queued batch, then []."""

    def __init__(self, *batches):
        self._batches = list(batches)

    def iter_pending(self):
        return self._batches.pop(0) if self._batches else []


class _FakeStopEvent:
    """Lets the while-loop body in _listener_loop run exactly `passes` times."""

    def __init__(self, passes=1):
        self._remaining = passes

    def is_set(self):
        if self._remaining <= 0:
            return True
        self._remaining -= 1
        return False

    def wait(self, _timeout):
        pass


def _run_listener_once(msgs):
    lm._input = _FakeInput(list(msgs))
    lm._listener_loop(_FakeStopEvent(1))


ONE_BAR_4_4_DOC = {
    "currentScene": 1,
    "scenes": [{"groupPatterns": [1, 0, 0, 0], "timeSignature": [4, 4]}],
    "patterns": [{
        "id": "A01", "bars": 1,
        "events": [
            {"tick": 0, "pad": 7, "note": 60, "velocity": 100, "duration": 300},
            {"tick": 96, "pad": 3, "note": 60, "velocity": 100, "duration": 10},
        ],
        "automation": [],
    }],
}


class LiveMidiScheduleTest(unittest.TestCase):
    def setUp(self):
        # Reset every piece of module state the scheduler/listener touch --
        # these are plain module globals, not per-instance, so tests would
        # otherwise bleed into each other.
        lm._schedule = None
        lm._transport_running = False
        lm._tick_origin_known = False
        lm._transport_clock_ticks = 0
        lm._transport_bpm = 120.0
        lm._device_clock_running = False
        lm._device_tick_origin_known = False
        lm._device_clock_ticks = 0
        lm._active_note_pads = {}
        lm._events.clear()
        lm._event_seq = 0
        lm._input = None
        lm._output = None

    # --- set_project_schedule ------------------------------------------------

    def test_builds_loop_ticks_and_sorted_events_for_cursor_scene(self):
        lm.set_project_schedule(ONE_BAR_4_4_DOC)
        self.assertIn("A", lm._schedule)
        self.assertEqual(lm._schedule["A"]["loopTicks"], 384)  # 1 bar * 4 beats * 96 PPQN
        self.assertEqual([e["tick"] for e in lm._schedule["A"]["events"]], [0, 96])
        self.assertNotIn("B", lm._schedule)  # groupPatterns[1] == 0 -> no pattern for B

    def test_no_scenes_clears_schedule(self):
        lm._schedule = {"A": {"loopTicks": 1, "events": []}}
        lm.set_project_schedule({"scenes": [], "patterns": []})
        self.assertIsNone(lm._schedule)

    def test_missing_pattern_for_group_is_skipped_not_fatal(self):
        doc = {
            "currentScene": 1,
            "scenes": [{"groupPatterns": [9, 0, 0, 0], "timeSignature": [4, 4]}],
            "patterns": [],  # A09 referenced but not present
        }
        lm.set_project_schedule(doc)
        self.assertIsNone(lm._schedule)  # empty dict normalized to None

    # --- _match_scheduled_pad: self-driven (app is clock master) -------------

    def test_self_driven_match_at_tick_zero_and_one_beat(self):
        # Counts actual clock pulses sent (like _on_device_clock), not wall-
        # clock elapsed time -- see live_midi.py's module docstring on why
        # the wall-clock estimate was replaced (real drift, found live).
        lm.set_project_schedule(ONE_BAR_4_4_DOC)
        lm._transport_running = True
        lm._tick_origin_known = True

        lm._transport_clock_ticks = 0
        self.assertEqual(lm._match_scheduled_pad(60), ("A", 7, "1"))

        lm._transport_clock_ticks = 96  # 1 beat's worth of pattern ticks
        self.assertEqual(lm._match_scheduled_pad(60), ("A", 3, "9"))

    def test_self_driven_no_match_outside_tolerance_or_wrong_note(self):
        lm.set_project_schedule(ONE_BAR_4_4_DOC)
        lm._transport_running = True
        lm._tick_origin_known = True

        lm._transport_clock_ticks = 192  # between both events
        self.assertIsNone(lm._match_scheduled_pad(60))

        lm._transport_clock_ticks = 0
        self.assertIsNone(lm._match_scheduled_pad(61))  # no event has this note

    def test_unarmed_or_not_running_never_matches(self):
        lm.set_project_schedule(ONE_BAR_4_4_DOC)
        self.assertIsNone(lm._match_scheduled_pad(60))  # transport never started

        lm._schedule = None
        lm._transport_running = True
        lm._tick_origin_known = True
        lm._transport_clock_ticks = 0
        self.assertIsNone(lm._match_scheduled_pad(60))  # no schedule armed

    # --- _match_scheduled_pad: device-driven (device is clock master) --------

    def test_device_driven_clock_counting_matches_by_pulse_not_wall_time(self):
        lm.set_project_schedule(ONE_BAR_4_4_DOC)
        lm._on_device_start()
        self.assertEqual(lm._match_scheduled_pad(60), ("A", 7, "1"))

        for _ in range(24):  # 24 MIDI-clock pulses (24 PPQN) == 96 pattern ticks
            lm._on_device_clock()
        self.assertEqual(lm._match_scheduled_pad(60), ("A", 3, "9"))

    def test_device_stop_disarms_matching(self):
        lm.set_project_schedule(ONE_BAR_4_4_DOC)
        lm._on_device_start()
        lm._on_device_stop()
        self.assertIsNone(lm._match_scheduled_pad(60))

    def test_device_continue_leaves_phase_unknown(self):
        # Resume position after 'continue' is unknown -- must not guess.
        lm.set_project_schedule(ONE_BAR_4_4_DOC)
        lm._on_device_start()
        lm._on_device_stop()
        lm._on_device_continue()
        self.assertTrue(lm._device_clock_running)
        self.assertFalse(lm._device_tick_origin_known)
        self.assertIsNone(lm._match_scheduled_pad(60))

    def test_is_playing_true_for_either_source(self):
        self.assertFalse(lm.is_playing())
        lm._transport_running = True
        self.assertTrue(lm.is_playing())
        lm._transport_running = False
        lm._device_clock_running = True
        self.assertTrue(lm.is_playing())

    # --- the actual regression: note-off must reuse note-on's attribution ----

    def test_note_off_reuses_note_on_pad_even_after_schedule_moves_on(self):
        """This is the exact bug: without caching, a note-off arriving after
        playback has moved past the tolerance window re-matches (wrongly) or
        falls back to the static table, landing on a different pad than the
        note-on it's supposed to close -- so the UI never turns the original
        pad off."""
        lm.set_project_schedule(ONE_BAR_4_4_DOC)
        lm._on_device_start()

        _run_listener_once([_FakeMsg("note_on", note=60, velocity=100)])
        note_on_event = lm._events[-1]
        self.assertEqual(note_on_event["source"], "playback")
        self.assertEqual((note_on_event["group"], note_on_event["archivePad"]), ("A", 7))

        # Advance well past the tolerance window (a fresh match at this
        # position for note 60 would land on pad 3, not pad 7).
        for _ in range(24):
            lm._on_device_clock()
        self.assertEqual(lm._match_scheduled_pad(60), ("A", 3, "9"))  # confirms the trap is live

        _run_listener_once([_FakeMsg("note_off", note=60, velocity=0)])
        note_off_event = lm._events[-1]
        self.assertEqual(
            (note_off_event["group"], note_off_event["archivePad"]),
            (note_on_event["group"], note_on_event["archivePad"]),
        )
        self.assertEqual(note_off_event["source"], "playback")
        self.assertNotIn(60, lm._active_note_pads)  # cache entry consumed

    def test_retrigger_before_note_off_still_pairs_correctly(self):
        """Reproduces a real-hardware capture (2026-08-08, project 9 on an
        EP-133): a monophonic pad retriggering sends a second note-on before
        any note-off for the first (voice-steal, no explicit off in between).
        A single-value cache loses the first pending attribution when the
        second note-on overwrites it, so a later note-off finds nothing and
        wrongly falls back to the static table. Observed sequence for note 60,
        pad A/8: on, on, off, on, off, on, off, off(!), on, off -- the lone
        extra off after three clean on/off pairs is what broke."""
        lm.set_project_schedule(ONE_BAR_4_4_DOC)
        lm._on_device_start()
        # Force every note in this test onto the same schedule slot (pad 7,
        # tick 0) so the sequence is deterministic regardless of loop timing.
        lm._schedule["A"]["events"] = [{"tick": 0, "pad": 7, "note": 60, "velocity": 100, "duration": 1}]

        sequence = ["on", "on", "off", "on", "off", "on", "off", "off", "on", "off"]
        for kind in sequence:
            msg = _FakeMsg("note_on" if kind == "on" else "note_off", note=60,
                            velocity=100 if kind == "on" else 0)
            _run_listener_once([msg])

        for event in lm._events:
            self.assertEqual(event["source"], "playback", event)
            self.assertEqual((event["group"], event["archivePad"]), ("A", 7), event)
        self.assertEqual(lm._active_note_pads, {})  # fully drained, no leaks

    def test_note_off_without_prior_note_on_falls_back_normally(self):
        # No cached attribution for this note -- shouldn't crash, should
        # behave exactly like the pre-caching code path.
        _run_listener_once([_FakeMsg("note_off", note=45, velocity=0)])
        event = lm._events[-1]
        self.assertEqual((event["group"], event["archivePad"]), ("A", 1))  # static table
        self.assertEqual(event["source"], "press")

    # --- manual press path is unaffected --------------------------------------

    def test_manual_press_uses_static_table_when_nothing_scheduled(self):
        _run_listener_once([_FakeMsg("note_on", note=45, velocity=100)])
        event = lm._events[-1]
        self.assertEqual(event["source"], "press")
        self.assertEqual((event["group"], event["archivePad"], event["physicalLabel"]), ("A", 1, "7"))


if __name__ == "__main__":
    unittest.main()
