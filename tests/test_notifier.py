"""Tests for the live-event push path: protocol.Notifier and
sidecar/notifier.py's bridge from core.live_midi's event log to JSON-RPC
notifications. No device, no subprocess -- notifier.py polls
live_midi.get_events(), which works against the module's in-memory event
deque regardless of whether a real MIDI port is open.
"""
import io
import json
import sys
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import live_midi as lm  # noqa: E402
from sidecar import notifier as notifier_module  # noqa: E402
from sidecar.protocol import Notifier  # noqa: E402


class NotifierTest(unittest.TestCase):
    def test_notify_writes_one_json_line_with_no_id(self):
        out = io.StringIO()
        notifier = Notifier(out, threading.Lock())
        notifier.notify("device_event", {"type": "note_on", "note": 60})

        line = out.getvalue().strip()
        message = json.loads(line)
        self.assertEqual(message["jsonrpc"], "2.0")
        self.assertEqual(message["method"], "device_event")
        self.assertEqual(message["params"], {"type": "note_on", "note": 60})
        self.assertNotIn("id", message)  # notification, not a request/response

    def test_concurrent_notify_calls_never_interleave_a_line(self):
        out = io.StringIO()
        lock = threading.Lock()
        notifier = Notifier(out, lock)

        def hammer(n):
            for i in range(50):
                notifier.notify("device_event", {"thread": n, "i": i})

        threads = [threading.Thread(target=hammer, args=(n,)) for n in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        lines = out.getvalue().splitlines()
        self.assertEqual(len(lines), 200)
        for line in lines:
            json.loads(line)  # raises if any line is a corrupted/interleaved fragment


class NotifierBridgeTest(unittest.TestCase):
    def setUp(self):
        lm._events.clear()
        lm._event_seq = 0

    def test_polling_thread_forwards_recorded_events_as_notifications(self):
        out = io.StringIO()
        notifier = Notifier(out, threading.Lock())
        stop_event = notifier_module.start(notifier)
        try:
            lm._record_event("note_on", note=60, group="A", archivePad=8, physicalLabel="2", source="playback")
            # Poll interval is 30ms; give it a few cycles of headroom.
            deadline = time.monotonic() + 1.0
            while time.monotonic() < deadline and not out.getvalue():
                time.sleep(0.02)
        finally:
            stop_event.set()

        lines = [ln for ln in out.getvalue().splitlines() if ln]
        self.assertGreaterEqual(len(lines), 1)
        message = json.loads(lines[0])
        self.assertEqual(message["method"], "device_event")
        self.assertEqual(message["params"]["type"], "note_on")
        self.assertEqual(message["params"]["physicalLabel"], "2")


if __name__ == "__main__":
    unittest.main()
