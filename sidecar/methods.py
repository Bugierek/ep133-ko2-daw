"""JSON-RPC method implementations -- the adapter layer between the wire
protocol and core/device.py, core/decode.py, and epsysex's compiler.

PROJECT_PLAN.md Phase 3 scope: identity, read_project, list_sounds, compile
(pure), and now write_project -- the plan's first device-mutating method.
write_project and upload_sound are both hardware-verified 2026-08-08:
write_project via a checkpoint/clear/restore cycle against a real project
(confirmed byte-for-byte), upload_sound via uploading a synthetic test tone
to a confirmed-empty slot (900) and reading it back (confirmed byte-for-byte
identical PCM, correct metadata echoed back). delete_sound remains
unimplemented -- there's no way yet to clean up that test tone in slot 900
except the device's own UI.

All params/results are plain JSON-compatible dicts (no custom types) --
that's the actual "adapter" job: e.g. compile()/read_project() shuttle raw
bytes as base64 since JSON has no binary type.
"""
from __future__ import annotations

import base64
import sys
from pathlib import Path

from core import device, live_midi

from .protocol import INTERNAL_ERROR, INVALID_PARAMS, RpcError

_ROOT = Path(__file__).resolve().parent.parent
_REFERENCE_REPO = _ROOT / "references" / "repos" / "ep-series-sysex"


def _refuse_if_playing():
    """Guard for every FILE-protocol (SysEx) method -- mirrors app.py's
    _refuse_if_playing exactly. Needed here for the same reason it's needed
    there: live_midi.is_playing() only becomes meaningful once something in
    this process drives transport through live_midi, which the connect/
    transport_*/pad_* methods below do -- so this sidecar can now hit the
    exact err lfs 6327 wedge (FILE subsystem is globally single-threaded,
    see file-protocol.md) that app.py was built to prevent, if this guard
    isn't applied everywhere app.py applies it too."""
    if live_midi.is_playing():
        raise RpcError(
            INVALID_PARAMS,
            "refused: transport is running. The device's FILE subsystem is "
            "single-threaded -- sending a project/identity/sound request "
            "while the sequencer is active can wedge the device. Stop playback first.",
        )


def connect(port_hint=None):
    return live_midi.connect(port_hint)


def pad_on(group, pad, velocity=100):
    live_midi.pad_on(group, pad, velocity=velocity)
    return {"note": live_midi.pad_to_note(group, pad)}


def pad_off(group, pad):
    live_midi.pad_off(group, pad)
    return {"ok": True}


def transport_start(bpm=120.0):
    live_midi.transport_start(bpm=bpm)
    return {"ok": True}


def transport_stop():
    live_midi.transport_stop()
    return {"ok": True}


def transport_continue(bpm=120.0):
    live_midi.transport_continue(bpm=bpm)
    return {"ok": True}


def send_cc(controller, value):
    live_midi.send_cc(controller, value)
    return {"ok": True}


def get_events(since=0):
    events, latest = live_midi.get_events(since)
    return {"events": events, "latest": latest}


def _epsysex_compile():
    """core.device already imports epsysex unconditionally (FileClient etc),
    so the reference clone is a hard dependency of this whole module, not
    something compile() alone lazily needs -- this just adds the clone to
    sys.path before importing epsysex.compile specifically, and turns a
    missing clone into a clean RpcError instead of a raw ImportError."""
    if str(_REFERENCE_REPO) not in sys.path:
        sys.path.insert(0, str(_REFERENCE_REPO))
    try:
        from epsysex import compile as epcompile
    except ImportError as exc:
        raise RpcError(INVALID_PARAMS, "epsysex compiler not available -- "
                        "run scripts/fetch-references.sh") from exc
    return epcompile


def identity(port_hint=None):
    _refuse_if_playing()
    return device.get_identity(port_hint=port_hint) if port_hint else device.get_identity()


def read_project(project_number, port_hint=None, product="ep133"):
    _refuse_if_playing()
    kwargs = {"project_number": project_number, "product": product}
    if port_hint:
        kwargs["port_hint"] = port_hint
    return device.read_project(**kwargs)


def list_sounds(port_hint=None, product="ep133"):
    _refuse_if_playing()
    kwargs = {"product": product}
    if port_hint:
        kwargs["port_hint"] = port_hint
    return device.list_sounds(**kwargs)


def _active_project_number(client):
    """Which project slot the device currently has loaded, or None if that
    can't be determined. epsysex has no named accessor for this -- it's the
    same PROJECTS_NODE_ID "active" metadata read reload_project() itself
    does internally, just done as a standalone lookup here."""
    from epsysex.fileclient import PROJECTS_NODE_ID, project_fid

    active_fid = client.get_metadata(PROJECTS_NODE_ID, key="active").get("active")
    if not isinstance(active_fid, int):
        return None
    for candidate in range(1, 10):
        if project_fid(candidate) == active_fid:
            return candidate
    return None


def write_project(project_number, tar_base64, acknowledge, *, allow_active_slot=False,
                   cycle=True, port_hint=None, product="ep133"):
    """Write a project archive to a device slot and reload it.

    Safety, per PROJECT_PLAN.md Phase 3 ("write_project defaults to
    requiring a non-active slot"):
    - `acknowledge` must exactly equal f"WRITE PROJECT {project_number}" --
      mirrors this project's existing destructive-action convention (see
      ep-series-sysex's sound_tool.py --acknowledge-delete), a deliberate,
      typo-resistant confirmation rather than a bare boolean flag.
    - refuses to target the project slot the device currently has loaded
      unless allow_active_slot=True is also passed explicitly.
    - does NOT checkpoint automatically -- callers should call read_project
      first and keep the result as their own recovery copy (this mirrors
      live-deployment.md's stated normal-sender default; this method is the
      lower-level primitive underneath that policy, not the policy itself).
    """
    expected = f"WRITE PROJECT {project_number}"
    if acknowledge != expected:
        raise RpcError(INVALID_PARAMS, f"acknowledge must be exactly {expected!r}")
    _refuse_if_playing()

    kwargs = {"product": product}
    if port_hint:
        kwargs["port_hint"] = port_hint
    client = device._client(**kwargs)

    if not allow_active_slot:
        active = _active_project_number(client)
        if active == project_number:
            raise RpcError(
                INVALID_PARAMS,
                f"project {project_number} is the device's currently active slot -- "
                "pass allow_active_slot=true to write it anyway (checkpoint it first)",
            )

    tar_bytes = base64.b64decode(tar_base64)
    try:
        result = client.write_project_archive_and_reload(project_number, tar_bytes, cycle=cycle)
    except Exception as exc:  # noqa: BLE001 - surface as an RPC error, not a sidecar crash
        raise RpcError(INTERNAL_ERROR, f"write_project failed: {exc}") from exc
    return {"projectNumber": project_number, "sizeBytes": len(tar_bytes), **result}


def _sound_slot_occupied(client, slot):
    return any(int(node["id"]) == slot for node in client.list_sounds())


def upload_sound(slot, pcm_base64, acknowledge, *, name=None, samplerate=46875, channels=1,
                  allow_overwrite=False, port_hint=None, product="ep133"):
    """Create/replace a sample slot from raw PCM bytes (no WAV header --
    core/pak.py's pcm_to_wav goes the other direction; a `.ppak` restore
    flow would need to strip the WAV header back off before calling this).

    Safety, mirroring write_project's pattern:
    - `acknowledge` must exactly equal f"UPLOAD SOUND {slot}".
    - refuses to overwrite an already-occupied slot unless
      allow_overwrite=True -- epsysex's own upload_sound silently replaces
      whatever's there otherwise, per its docstring ("the write replaces
      any existing slot of the same number"), which is an easy way to
      destroy an unrelated sample by picking the wrong slot number.
    """
    expected = f"UPLOAD SOUND {slot}"
    if acknowledge != expected:
        raise RpcError(INVALID_PARAMS, f"acknowledge must be exactly {expected!r}")
    _refuse_if_playing()

    kwargs = {"product": product}
    if port_hint:
        kwargs["port_hint"] = port_hint
    client = device._client(**kwargs)

    if not allow_overwrite and _sound_slot_occupied(client, slot):
        raise RpcError(
            INVALID_PARAMS,
            f"slot {slot} is already occupied -- pass allow_overwrite=true to replace it anyway",
        )

    pcm_bytes = base64.b64decode(pcm_base64)
    try:
        result = client.upload_sound(slot, pcm_bytes, name=name, samplerate=samplerate, channels=channels)
    except Exception as exc:  # noqa: BLE001 - surface as an RPC error, not a sidecar crash
        raise RpcError(INTERNAL_ERROR, f"upload_sound failed: {exc}") from exc
    return result


def compile(doc, base_archive_base64=None):  # noqa: A001 - matches the plan's method name
    """Pure: JSON project doc -> TAR bytes, base64-encoded for the wire. No
    device I/O -- base_archive_base64, if given, is patch-mode's base
    archive (also just bytes, not a live read)."""
    epcompile = _epsysex_compile()
    kwargs = {}
    if base_archive_base64 is not None:
        kwargs["base_archive"] = base64.b64decode(base_archive_base64)
    try:
        tar_bytes = epcompile.compile_project(doc, **kwargs)
    except Exception as exc:  # noqa: BLE001 - surface compiler errors as RPC errors, not a crash
        raise RpcError(INVALID_PARAMS, f"compile failed: {exc}") from exc
    return {"tarBase64": base64.b64encode(tar_bytes).decode("ascii"), "sizeBytes": len(tar_bytes)}


METHODS = {
    "connect": connect,
    "pad_on": pad_on,
    "pad_off": pad_off,
    "transport_start": transport_start,
    "transport_stop": transport_stop,
    "transport_continue": transport_continue,
    "send_cc": send_cc,
    "get_events": get_events,
    "identity": identity,
    "read_project": read_project,
    "list_sounds": list_sounds,
    "compile": compile,
    "write_project": write_project,
    "upload_sound": upload_sound,
}
