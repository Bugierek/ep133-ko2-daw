"""MVP control-surface server: buttons that trigger real EP-133 actions.

Run: source .venv/bin/activate && python3 app.py
Then open http://127.0.0.1:5000

Tier-1 (live, no FILE-protocol I/O) actions: pad on/off, transport, CC12/13.
Tier-2/3 (SysEx FILE-protocol, still read-only/audition-only in this MVP):
identity, audition, project read+decode. No write path is exposed here on
purpose — see core/device.py's docstring.
"""
from __future__ import annotations

from flask import Flask, jsonify, request, send_from_directory

from core import device, live_midi

app = Flask(__name__, static_folder="web", static_url_path="")


def _err(exc, status=400):
    return jsonify({"ok": False, "error": str(exc)}), status


def _refuse_if_playing():
    """Guard for every FILE-protocol (SysEx) call -- see live_midi.is_playing's
    docstring: overlapping a FILE session with an active sequencer reproducibly
    wedges the device (err lfs 6327), and the only recovery is a power-cycle."""
    if live_midi.is_playing():
        return _err(
            "refused: transport is running. The device's FILE subsystem is "
            "single-threaded -- sending a project/identity/audition request "
            "while the sequencer is active can wedge the device. Stop playback first.",
            409,
        )
    return None


@app.get("/")
def index():
    return send_from_directory("web", "index.html")


@app.post("/api/connect")
def api_connect():
    try:
        info = live_midi.connect(request.json.get("port") if request.is_json else None)
        return jsonify({"ok": True, **info})
    except Exception as exc:  # noqa: BLE001 - surface any connection failure to the UI
        return _err(exc)


@app.post("/api/pad/<group>/<int:pad>/on")
def api_pad_on(group, pad):
    try:
        velocity = int(request.json.get("velocity", 100)) if request.is_json else 100
        live_midi.pad_on(group, pad, velocity=velocity)
        return jsonify({"ok": True, "note": live_midi.pad_to_note(group, pad)})
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@app.post("/api/pad/<group>/<int:pad>/off")
def api_pad_off(group, pad):
    try:
        live_midi.pad_off(group, pad)
        return jsonify({"ok": True})
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@app.post("/api/transport/<action>")
def api_transport(action):
    try:
        bpm = float(request.json.get("bpm", 120.0)) if request.is_json else 120.0
        if action == "start":
            live_midi.transport_start(bpm=bpm)
        elif action == "continue":
            live_midi.transport_continue(bpm=bpm)
        elif action == "stop":
            live_midi.transport_stop()
        else:
            return _err(f"unknown transport action {action!r}", 404)
        return jsonify({"ok": True})
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@app.post("/api/cc/<int:controller>")
def api_cc(controller):
    try:
        value = int(request.json["value"])
        live_midi.send_cc(controller, value)
        return jsonify({"ok": True})
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@app.get("/api/events")
def api_events():
    try:
        since = int(request.args.get("since", 0))
        events, latest = live_midi.get_events(since)
        return jsonify({"ok": True, "events": events, "latest": latest})
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@app.get("/api/identity")
def api_identity():
    guard = _refuse_if_playing()
    if guard:
        return guard
    try:
        return jsonify({"ok": True, "identity": device.get_identity()})
    except Exception as exc:  # noqa: BLE001
        return _err(exc, 502)


@app.post("/api/audition/<int:slot>")
def api_audition(slot):
    guard = _refuse_if_playing()
    if guard:
        return guard
    try:
        result = device.audition_sound(slot)
        return jsonify({"ok": True, "result": result})
    except Exception as exc:  # noqa: BLE001
        return _err(exc, 502)


@app.get("/api/project/<int:project>")
def api_project(project):
    guard = _refuse_if_playing()
    if guard:
        return guard
    try:
        result = device.read_project(project_number=project)
        if "project" in result:
            live_midi.set_project_schedule(result["project"])
        return jsonify({"ok": True, **result})
    except Exception as exc:  # noqa: BLE001
        return _err(exc, 502)


if __name__ == "__main__":
    app.run(debug=True, port=5000, threaded=True)
