#!/usr/bin/env python3
"""Standalone JSON-RPC test client for the sidecar (PROJECT_PLAN.md Phase 3).

Spawns `python3 -m sidecar` as a subprocess and talks newline-delimited
JSON-RPC 2.0 over its stdin/stdout -- lets you exercise every sidecar method
without the (not-yet-built) Tauri UI in the loop.

Usage:
    python3 scripts/rpc_test_client.py compile examples/minimal.json
    python3 scripts/rpc_test_client.py identity
    python3 scripts/rpc_test_client.py read_project 1
    python3 scripts/rpc_test_client.py list_sounds
    python3 scripts/rpc_test_client.py write_project <project_number> <tar_json_or_path> [--allow-active-slot]
    python3 scripts/rpc_test_client.py upload_sound <slot> <wav_path> [--name NAME] [--allow-overwrite]
    python3 scripts/rpc_test_client.py delete_sound <slot>
    python3 scripts/rpc_test_client.py backup_project <project_number>
    python3 scripts/rpc_test_client.py restore_ppak <ppak_path> <project_number> [--allow-active-slot] [--allow-overwrite]

`compile` is pure/offline and safe to run any time. `identity`,
`read_project`, and `list_sounds` talk to real hardware over MIDI -- only
run those with the device connected and, per this session's hard-won rule,
with someone actually watching it happen.

`write_project` and `upload_sound` are both hardware-verified (2026-08-08):
write_project via a checkpoint/clear/restore cycle against a real project
(confirmed byte-for-byte); upload_sound via a synthetic test tone uploaded
to a confirmed-empty slot (900) and read back (confirmed byte-for-byte
identical PCM, correct metadata echoed). Both refuse to run without an
exact acknowledgement string (built in, you don't pass it); write_project
refuses the device's active slot unless you pass --allow-active-slot,
upload_sound refuses an occupied slot unless you pass --allow-overwrite.
Read the target project first (read_project) and keep that as your own
recovery copy before using write_project.

`delete_sound` is built but NOT hardware-verified yet -- destructive, no
undo. `backup_project`/`restore_ppak` are the composite operations (project
+ every referenced sample, as a single .ppak); backup_project is
hardware-verified (produced a real, valid 5.4MB .ppak from project 9),
restore_ppak is not yet (its two primitives, upload_sound and write_project,
are each individually verified, but the composed orchestration hasn't been
run end to end against real hardware).

WAV files passed to upload_sound must be 16-bit PCM (device native rate is
46875 Hz mono, but other rates/channel counts are passed through as-is --
no resampling here).
"""
from __future__ import annotations

import base64
import json
import subprocess
import sys
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class RpcClient:
    """One request at a time, synchronous -- plenty for a test client."""

    def __init__(self, process):
        self._process = process
        self._next_id = 1

    def call(self, method, **params):
        request = {"jsonrpc": "2.0", "id": self._next_id, "method": method, "params": params}
        self._next_id += 1
        self._process.stdin.write(json.dumps(request) + "\n")
        self._process.stdin.flush()
        line = self._process.stdout.readline()
        if not line:
            stderr = self._process.stderr.read()
            raise RuntimeError(f"sidecar exited with no response; stderr:\n{stderr}")
        response = json.loads(line)
        if "error" in response:
            raise RuntimeError(f"{method} -> RPC error {response['error']['code']}: {response['error']['message']}")
        return response["result"]


def main(argv):
    if not argv:
        print(__doc__)
        return 1
    command, *rest = argv

    process = subprocess.Popen(
        [sys.executable, "-m", "sidecar"],
        cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    client = RpcClient(process)
    try:
        if command == "compile":
            doc_path = Path(rest[0]) if rest else ROOT / "examples" / "minimal.json"
            doc = json.loads(doc_path.read_text())
            result = client.call("compile", doc=doc)
            print(f"compiled {doc_path.name} -> {result['sizeBytes']} bytes "
                  f"(base64 length {len(result['tarBase64'])})")
        elif command == "identity":
            print(json.dumps(client.call("identity"), indent=2))
        elif command == "read_project":
            project_number = int(rest[0]) if rest else 1
            result = client.call("read_project", project_number=project_number)
            print(f"project {project_number}: {result['size']} bytes, "
                  f"{len(result['project']['pads'])} pad records decoded")
        elif command == "list_sounds":
            print(json.dumps(client.call("list_sounds"), indent=2))
        elif command == "write_project":
            if len(rest) < 2:
                print("usage: write_project <project_number> <tar_json_or_path> [--allow-active-slot]")
                return 1
            project_number = int(rest[0])
            allow_active_slot = "--allow-active-slot" in rest[2:]
            source_path = Path(rest[1])
            doc = json.loads(source_path.read_text())
            compiled = client.call("compile", doc=doc)
            print(f"compiled -> {compiled['sizeBytes']} bytes; writing to project {project_number}...")
            result = client.call(
                "write_project",
                project_number=project_number,
                tar_base64=compiled["tarBase64"],
                acknowledge=f"WRITE PROJECT {project_number}",
                allow_active_slot=allow_active_slot,
            )
            print(json.dumps(result, indent=2))
        elif command == "upload_sound":
            if len(rest) < 2:
                print("usage: upload_sound <slot> <wav_path> [--name NAME] [--allow-overwrite]")
                return 1
            slot = int(rest[0])
            wav_path = Path(rest[1])
            flags = rest[2:]
            allow_overwrite = "--allow-overwrite" in flags
            name = flags[flags.index("--name") + 1] if "--name" in flags else wav_path.stem[:20]

            with wave.open(str(wav_path), "rb") as wf:
                if wf.getsampwidth() != 2:
                    print(f"error: {wav_path} is {wf.getsampwidth()*8}-bit; device wants 16-bit PCM")
                    return 1
                samplerate = wf.getframerate()
                channels = wf.getnchannels()
                pcm_bytes = wf.readframes(wf.getnframes())
            print(f"{wav_path.name}: {len(pcm_bytes)} bytes PCM, {samplerate} Hz, {channels}ch, "
                  f"uploading to slot {slot} as {name!r}...")
            result = client.call(
                "upload_sound",
                slot=slot,
                pcm_base64=base64.b64encode(pcm_bytes).decode("ascii"),
                acknowledge=f"UPLOAD SOUND {slot}",
                name=name,
                samplerate=samplerate,
                channels=channels,
                allow_overwrite=allow_overwrite,
            )
            print(json.dumps(result, indent=2))
        elif command == "delete_sound":
            if not rest:
                print("usage: delete_sound <slot>")
                return 1
            slot = int(rest[0])
            result = client.call("delete_sound", slot=slot, acknowledge=f"DELETE SOUND {slot}")
            print(json.dumps(result, indent=2))
        elif command == "backup_project":
            if not rest:
                print("usage: backup_project <project_number>")
                return 1
            project_number = int(rest[0])
            print(f"backing up project {project_number} (reads every referenced sample, can take a while)...")
            result = client.call("backup_project", project_number=project_number)
            print(json.dumps(result, indent=2))
        elif command == "restore_ppak":
            if len(rest) < 2:
                print("usage: restore_ppak <ppak_path> <project_number> [--allow-active-slot] [--allow-overwrite]")
                return 1
            ppak_path = rest[0]
            project_number = int(rest[1])
            flags = rest[2:]
            result = client.call(
                "restore_ppak",
                ppak_path=ppak_path,
                project_number=project_number,
                acknowledge=f"WRITE PROJECT {project_number}",
                allow_active_slot="--allow-active-slot" in flags,
                allow_overwrite="--allow-overwrite" in flags,
            )
            print(json.dumps(result, indent=2))
        else:
            print(f"unknown command {command!r}\n\n{__doc__}")
            return 1
    finally:
        process.stdin.close()
        process.terminate()
        process.wait(timeout=2)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
