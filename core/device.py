"""SysEx-dependent device operations: identity, audition, project read.

Thin wrapper over epsysex.fileclient.FileClient. Unlike live_midi.py, this
genuinely needs epsysex (packed7, FILE protocol framing) — installed as an
editable package from references/repos/ep-series-sysex (see
scripts/fetch-references.sh and the project README's setup section).

Every method here is read-only or audition-only per the skill's ground
rules (STAT/METADATA_GET/audition/identity are always safe to run against
real hardware). No write path lives in this module on purpose — see
core/decode.py's docstring and PROJECT_PLAN.md for why writes are a
separate, more deliberate step (scratch-slot-only, checkpointed).
"""
from __future__ import annotations

from epsysex.fileclient import FileClient
from epsysex.identity import identity_from_device
from epsysex.products import PROFILES

from . import decode as decode_module

DEFAULT_PRODUCT = "ep133"


def get_identity(port_hint=None, timeout=5.0):
    return identity_from_device(port_hint, timeout=timeout)


def _client(product=DEFAULT_PRODUCT, port_hint=None):
    profile = PROFILES[product]
    product_byte = 0x33 if product == "ep133" else 0x3C
    return FileClient(product_byte=product_byte, port_hint=port_hint, lock_owner="ko2-daw-mvp")


def list_sounds(product=DEFAULT_PRODUCT, port_hint=None):
    client = _client(product, port_hint)
    return client.list_sounds()


def audition_sound(slot, product=DEFAULT_PRODUCT, port_hint=None):
    client = _client(product, port_hint)
    return client.audition_sound(slot)


def read_sound(slot, product=DEFAULT_PRODUCT, port_hint=None):
    """Raw PCM bytes + metadata for a sample slot (read-only)."""
    client = _client(product, port_hint)
    pcm_bytes, meta = client.read_sound(slot)
    metadata = client.get_sample_metadata(slot)
    return {"slot": slot, "pcm_bytes": pcm_bytes, "meta": meta, "metadata": metadata}


def read_project(project_number=1, product=DEFAULT_PRODUCT, port_hint=None, decode=True):
    """Read a project archive and, by default, decode it with core.decode."""
    client = _client(product, port_hint)
    tar_bytes, meta = client.read_project_archive(project_number)
    result = {"meta": meta, "size": len(tar_bytes)}
    if decode:
        result["project"] = decode_module.decode_project(tar_bytes)
    else:
        result["tar_bytes"] = tar_bytes
    return result
