#!/usr/bin/env python3
"""Proper project backup: project archive + every sample it references,
bundled as a .ppak (see core/pak.py's docstring for why the project archive
alone isn't self-contained).

Read-only end to end -- reads the project, reads each referenced sample
slot, writes a local .ppak file. Never touches the device's stored data.

Usage:
    source .venv/bin/activate
    python3 scripts/backup_project.py 9
"""
from __future__ import annotations

import base64
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import device, pak


def main(argv):
    if not argv:
        print("usage: backup_project.py <project_number>")
        return 1
    project_number = int(argv[0])

    print(f"reading project {project_number}...")
    result = device.read_project(project_number=project_number)
    tar_bytes = base64.b64decode(result["project"]["baseArchiveBase64"])
    pads = result["project"]["pads"]
    slots = sorted({pad["slot"] for pad in pads if pad["slot"] != 0})
    print(f"project is {len(tar_bytes)} bytes, references {len(slots)} distinct sample slot(s): {slots}")

    identity = None
    try:
        identity = device.get_identity()
    except Exception as exc:  # noqa: BLE001 - identity is nice-to-have metadata, not required
        print(f"(identity read failed, continuing without it: {exc})")

    samples = []
    for slot in slots:
        print(f"reading sample slot {slot}...")
        sound = device.read_sound(slot)
        name = sound["metadata"].get("name") or sound["meta"].get("name") or f"slot{slot}"
        samplerate = sound["metadata"].get("samplerate", 46875)
        channels = sound["metadata"].get("channels", 1)
        samples.append({
            "slot": slot, "name": name, "pcm_bytes": sound["pcm_bytes"],
            "samplerate": samplerate, "channels": channels,
        })
        print(f"  -> {len(sound['pcm_bytes'])} bytes, {samplerate} Hz, {channels}ch, name={name!r}")

    device_identity = None
    if identity:
        device_identity = {
            "device_sku": identity.get("sku"),
            "device_version": identity.get("device_version"),
            "base_sku": identity.get("sku"),
        }
    ppak_bytes = pak.build_ppak(project_number, tar_bytes, samples, device_identity=device_identity)

    out_dir = Path(__file__).resolve().parent.parent / "backups"
    out_dir.mkdir(exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%dT%H%M%S")
    out_path = out_dir / f"project-{project_number}-{timestamp}.ppak"
    out_path.write_bytes(ppak_bytes)
    print(f"\nwrote {out_path} ({len(ppak_bytes)} bytes): "
          f"project archive + {len(samples)} sample(s), fully self-contained")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
