"""JSON-RPC method implementations -- the adapter layer between the wire
protocol and core/device.py, core/decode.py, and epsysex's compiler.

PROJECT_PLAN.md Phase 3 scope actually implemented here: identity,
read_project, list_sounds, compile (pure). write_project/upload_sound/
delete_sound are deliberately NOT implemented yet -- they're the plan's
first device-mutating methods, and shipping them untested against real
hardware in the same pass as everything else here would be exactly the kind
of unverified device write this project got burned by once already this
session. Add them as their own reviewed, scratch-slot-tested change.

All params/results are plain JSON-compatible dicts (no custom types) --
that's the actual "adapter" job: e.g. compile()/read_project() shuttle raw
bytes as base64 since JSON has no binary type.
"""
from __future__ import annotations

import base64
import sys
from pathlib import Path

from core import device

from .protocol import INVALID_PARAMS, RpcError

_ROOT = Path(__file__).resolve().parent.parent
_REFERENCE_REPO = _ROOT / "references" / "repos" / "ep-series-sysex"


def _epsysex_compile():
    """Imported lazily (not at module load) so importing sidecar.methods
    doesn't require the reference clone -- only calling compile() does."""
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
}
