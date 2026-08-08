"""JSON-RPC method implementations -- the adapter layer between the wire
protocol and core/device.py, core/decode.py, and epsysex's compiler.

PROJECT_PLAN.md Phase 3 scope: identity, read_project, list_sounds, compile
(pure), and now write_project -- the plan's first device-mutating method.
Written 2026-08-08 but deliberately NOT exercised against real hardware in
this session: it's built to the same checkpoint/verify discipline
live-deployment.md describes (read_project first as your own recovery copy;
write_project refuses to target the currently active project slot unless
explicitly told to), and it reuses epsysex's own write_project_archive_and_
reload (which already does an activation readback-verify internally) rather
than reimplementing that dance. But "written carefully" isn't "hardware-
verified" -- treat it as unverified until it's actually been run against a
scratch slot with someone watching. upload_sound/delete_sound remain
unimplemented.

All params/results are plain JSON-compatible dicts (no custom types) --
that's the actual "adapter" job: e.g. compile()/read_project() shuttle raw
bytes as base64 since JSON has no binary type.
"""
from __future__ import annotations

import base64
import sys
from pathlib import Path

from core import device

from .protocol import INTERNAL_ERROR, INVALID_PARAMS, RpcError

_ROOT = Path(__file__).resolve().parent.parent
_REFERENCE_REPO = _ROOT / "references" / "repos" / "ep-series-sysex"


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
    return device.get_identity(port_hint=port_hint) if port_hint else device.get_identity()


def read_project(project_number, port_hint=None, product="ep133"):
    kwargs = {"project_number": project_number, "product": product}
    if port_hint:
        kwargs["port_hint"] = port_hint
    return device.read_project(**kwargs)


def list_sounds(port_hint=None, product="ep133"):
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
    "identity": identity,
    "read_project": read_project,
    "list_sounds": list_sounds,
    "compile": compile,
    "write_project": write_project,
}
