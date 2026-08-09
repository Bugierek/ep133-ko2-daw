"""JSON-RPC method implementations -- the adapter layer between the wire
protocol and core/device.py, core/decode.py, and epsysex's compiler.

PROJECT_PLAN.md Phase 3 scope: identity, read_project, list_sounds, compile
(pure), write_project, upload_sound, delete_sound, plus the composite
backup_project/restore_ppak. write_project and upload_sound are both
hardware-verified 2026-08-08: write_project via a checkpoint/clear/restore
cycle against a real project (confirmed byte-for-byte), upload_sound via
uploading a synthetic test tone to a confirmed-empty slot (900) and reading
it back (confirmed byte-for-byte identical PCM, correct metadata echoed
back). delete_sound is built the same session but NOT hardware-verified --
it would be the natural way to clean up that test tone in slot 900, which
would also double as its first real test.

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


def delete_sound(slot, acknowledge, *, port_hint=None, product="ep133"):
    """Delete a sample slot -- destructive, no undo once the device
    confirms it (epsysex's delete_file docstring calls this "destructive
    removal" for a reason). Same acknowledge-string pattern as write_project/
    upload_sound: exact match required, no bare boolean flag."""
    expected = f"DELETE SOUND {slot}"
    if acknowledge != expected:
        raise RpcError(INVALID_PARAMS, f"acknowledge must be exactly {expected!r}")
    _refuse_if_playing()

    kwargs = {"product": product}
    if port_hint:
        kwargs["port_hint"] = port_hint
    client = device._client(**kwargs)
    try:
        client.delete_sound(slot)
    except Exception as exc:  # noqa: BLE001 - surface as an RPC error, not a sidecar crash
        raise RpcError(INTERNAL_ERROR, f"delete_sound failed: {exc}") from exc
    return {"slot": slot, "deleted": True}


def backup_project(project_number, out_path=None, port_hint=None, product="ep133"):
    """Composite: read a project + every sample it references, write a
    self-contained .ppak. Same operation as scripts/backup_project.py, as
    a single RPC call so the UI doesn't need to orchestrate read_project +
    N x read_sound + zip-building itself -- reuses core/pak.py directly."""
    _refuse_if_playing()
    result = read_project(project_number, port_hint=port_hint, product=product)
    project = result["project"]
    tar_bytes = base64.b64decode(project["baseArchiveBase64"])
    slots = sorted({pad["slot"] for pad in project["pads"] if pad["slot"] != 0})

    samples = []
    for slot in slots:
        kwargs = {"product": product}
        if port_hint:
            kwargs["port_hint"] = port_hint
        sound = device.read_sound(slot, **kwargs)
        name = sound["metadata"].get("name") or sound["meta"].get("name") or f"slot{slot}"
        samples.append({
            "slot": slot, "name": name, "pcm_bytes": sound["pcm_bytes"],
            "samplerate": sound["metadata"].get("samplerate", 46875),
            "channels": sound["metadata"].get("channels", 1),
        })

    from core import pak
    ppak_bytes = pak.build_ppak(project_number, tar_bytes, samples)

    if out_path is None:
        from datetime import datetime
        out_path = str(_ROOT / "backups" / f"project-{project_number}-{datetime.now().strftime('%Y%m%dT%H%M%S')}.ppak")
    out_file = Path(out_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_bytes(ppak_bytes)
    return {"path": str(out_file), "sizeBytes": len(ppak_bytes), "sampleCount": len(samples)}


def restore_ppak(ppak_path, project_number, acknowledge, *, allow_active_slot=False,
                  allow_overwrite=False, skip_samples=False, port_hint=None, product="ep133"):
    """Composite: unpack a .ppak and restore it -- samples first (so pads
    have real audio behind them the instant the project activates, see
    scripts/restore_ppak.py's docstring for the full ordering rationale),
    then the project archive. Reuses upload_sound/write_project directly
    (as Python calls, not re-serialized through the wire) so the safety
    gates on each (acknowledge string, occupied-slot/active-slot refusal)
    still apply exactly as they do when called individually.

    Explicit _refuse_if_playing() call up front, not just inherited from
    upload_sound/write_project: the occupied-slot check below talks to the
    device directly (client.list_sounds()) before either of those ever
    runs, bypassing their guards entirely if this method didn't have its
    own -- caught on review, not from an incident."""
    _refuse_if_playing()
    import zipfile

    scripts_dir = str(_ROOT / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    from restore_ppak import _extract_slot_and_name, _wav_bytes_to_pcm  # noqa: E402

    uploaded = []
    with zipfile.ZipFile(ppak_path) as zf:
        project_entries = [n for n in zf.namelist() if n.startswith("/projects/") and n.endswith(".tar")]
        if not project_entries:
            raise RpcError(INVALID_PARAMS, f"{ppak_path}: no /projects/*.tar entry found")
        tar_bytes = zf.read(project_entries[0])

        if not skip_samples:
            sound_entries = [n for n in zf.namelist() if n.startswith("/sounds/") and n.lower().endswith(".wav")]
            # One list_sounds() call up front rather than letting each
            # upload_sound() call check occupancy itself -- avoids N
            # redundant /sounds directory listings for N samples, and
            # avoids deciding skip-vs-upload by string-matching an
            # exception message (what this looked like before review).
            kwargs = {"product": product}
            if port_hint:
                kwargs["port_hint"] = port_hint
            client = device._client(**kwargs)
            occupied = {int(node["id"]) for node in client.list_sounds()}
            for entry_name in sound_entries:
                slot, name = _extract_slot_and_name(entry_name)
                if slot in occupied and not allow_overwrite:
                    continue  # same skip-don't-fail behavior as the CLI version
                pcm_bytes, samplerate, channels = _wav_bytes_to_pcm(zf.read(entry_name))
                upload_sound(
                    slot, base64.b64encode(pcm_bytes).decode("ascii"), f"UPLOAD SOUND {slot}",
                    name=name, samplerate=samplerate, channels=channels,
                    allow_overwrite=True,  # already checked above; skip the redundant internal re-check
                    port_hint=port_hint, product=product,
                )
                uploaded.append(slot)

    result = write_project(
        project_number, base64.b64encode(tar_bytes).decode("ascii"), acknowledge,
        allow_active_slot=allow_active_slot, port_hint=port_hint, product=product,
    )
    return {"uploadedSlots": uploaded, "project": result}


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
    "delete_sound": delete_sound,
    "backup_project": backup_project,
    "restore_ppak": restore_ppak,
}
