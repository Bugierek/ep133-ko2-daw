#!/usr/bin/env python3
"""Restore a .ppak (project + samples) to a device -- the composition
scripts/backup_project.py's docstring said was missing: both primitives
(write_project, upload_sound) are hardware-verified individually; this
just drives them from an unpacked .ppak in one pass.

For each /sounds/NNN name.wav entry in the archive: reads it back to raw
PCM, uploads to slot NNN (skipping already-occupied slots unless
--allow-overwrite, same safety default as upload_sound itself). Then writes
the /projects/PNN.tar to the target project number (refusing the device's
active slot unless --allow-active-slot, same as write_project).

Order matters: samples are uploaded BEFORE the project is written, so that
by the time the project activates, every pad it assigns already has real
audio behind it -- writing the project first would leave pads pointing at
not-yet-uploaded slots for however long the sample uploads take.

Usage:
    python3 scripts/restore_ppak.py <ppak_path> <target_project_number> \
        [--allow-active-slot] [--allow-overwrite] [--skip-samples]
"""
from __future__ import annotations

import base64
import io
import json
import subprocess
import sys
import wave
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
ROOT = Path(__file__).resolve().parent.parent

from rpc_test_client import RpcClient  # noqa: E402


def _extract_slot_and_name(sound_entry_name):
    """'/sounds/151 kick.wav' -> (151, 'kick')."""
    base = sound_entry_name.rsplit("/", 1)[-1]
    stem = base[:-4] if base.lower().endswith(".wav") else base
    slot_str, _, name = stem.partition(" ")
    return int(slot_str), name


def _wav_bytes_to_pcm(wav_bytes):
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        if wf.getsampwidth() != 2:
            raise ValueError(f"{wf.getsampwidth()*8}-bit WAV, device wants 16-bit PCM")
        return wf.readframes(wf.getnframes()), wf.getframerate(), wf.getnchannels()


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 1
    ppak_path = Path(argv[0])
    project_number = int(argv[1])
    flags = argv[2:]
    allow_active_slot = "--allow-active-slot" in flags
    allow_overwrite = "--allow-overwrite" in flags
    skip_samples = "--skip-samples" in flags

    with zipfile.ZipFile(ppak_path) as zf:
        meta = json.loads(zf.read("/meta.json"))
        print(f"opening {ppak_path.name}: {meta.get('pak_type', '?')} pak, "
              f"generated {meta.get('generated_at', '?')}")

        project_entries = [n for n in zf.namelist() if n.startswith("/projects/") and n.endswith(".tar")]
        if not project_entries:
            print("error: no /projects/*.tar entry found in this .ppak")
            return 1
        tar_bytes = zf.read(project_entries[0])
        print(f"project archive: {project_entries[0]} ({len(tar_bytes)} bytes)")

        sound_entries = [n for n in zf.namelist() if n.startswith("/sounds/") and n.lower().endswith(".wav")]
        print(f"referenced samples: {len(sound_entries)}")

        process = subprocess.Popen(
            [sys.executable, "-m", "sidecar"],
            cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        client = RpcClient(process)
        try:
            if not skip_samples:
                occupied = {int(n["id"]) for n in client.call("list_sounds")}
                for entry_name in sound_entries:
                    slot, name = _extract_slot_and_name(entry_name)
                    if slot in occupied and not allow_overwrite:
                        print(f"  slot {slot} ({name}): SKIPPED, already occupied "
                              f"(pass --allow-overwrite to replace)")
                        continue
                    pcm_bytes, samplerate, channels = _wav_bytes_to_pcm(zf.read(entry_name))
                    result = client.call(
                        "upload_sound", slot=slot,
                        pcm_base64=base64.b64encode(pcm_bytes).decode("ascii"),
                        acknowledge=f"UPLOAD SOUND {slot}",
                        name=name, samplerate=samplerate, channels=channels,
                        allow_overwrite=allow_overwrite,
                    )
                    print(f"  slot {slot} ({name}): uploaded, {result['bytes']} bytes PCM")
            else:
                print("  --skip-samples: not touching /sounds, assuming they already exist on the device")

            print(f"writing project archive to slot {project_number}...")
            result = client.call(
                "write_project", project_number=project_number,
                tar_base64=base64.b64encode(tar_bytes).decode("ascii"),
                acknowledge=f"WRITE PROJECT {project_number}",
                allow_active_slot=allow_active_slot,
            )
            print(json.dumps(result, indent=2))
        finally:
            process.stdin.close()
            process.terminate()
            process.wait(timeout=5)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
