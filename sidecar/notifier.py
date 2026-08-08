"""Bridges core.live_midi's event log to JSON-RPC notifications (server ->
client pushes, see protocol.Notifier), so a UI gets live pad/transport
events without polling. Polls live_midi.get_events() in a background thread
-- harmless before `connect` has been called (the event log is just empty).
"""
from __future__ import annotations

import threading
import time

from core import live_midi

POLL_INTERVAL_SECONDS = 0.03  # ~33Hz; well under perceptible input latency


def _poll_loop(notifier, stop_event):
    since = 0
    while not stop_event.is_set():
        events, latest = live_midi.get_events(since)
        since = latest
        for event in events:
            notifier.notify("device_event", event)
        stop_event.wait(POLL_INTERVAL_SECONDS)


def start(notifier):
    stop_event = threading.Event()
    thread = threading.Thread(target=_poll_loop, args=(notifier, stop_event), daemon=True)
    thread.start()
    return stop_event
