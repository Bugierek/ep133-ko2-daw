"""Build a `.ppak`-shaped backup: a project TAR plus every sample it
references, bundled the way TE's own EP Sample Tool does.

Why this exists: a project archive only stores *slot numbers* for its pads
(project-format.md's pad record, bytes 1-2) -- the actual sample audio lives
in a separate, device-wide `/sounds` library, not inside the project. So a
project-only backup (what device.read_project alone gives you) isn't
self-contained: restoring it to a *different* device, or a device where
those slots got reused, would leave pads silently silent. A `.ppak` fixes
that by carrying the referenced samples along with the project.

Byte-level container format: references/repos/ep-series-sysex/docs/
pak-container.md -- a ZIP with leading-slash entry names:
    /meta.json
    /projects/PNN.tar
    /sounds/NNN samplename.wav

This module only builds the container; scripts/backup_project.py wires it
to a live device read. Read-only end to end -- nothing here writes
anything.
"""
from __future__ import annotations

import json
import struct
import zipfile
from datetime import datetime, timezone
from io import BytesIO


def pcm_to_wav(pcm_bytes, samplerate, channels, bits_per_sample=16):
    """Wrap raw interleaved PCM (as read_sound/upload_sound use, no header)
    in a minimal, standard RIFF/fmt/data WAV. Deliberately does NOT emit the
    `smpl`/`LIST/INFO/TNGE` chunks TE's own factory WAVs carry (pak-
    container.md's documented chunk order) -- those aren't needed for this
    project's own read_sound -> upload_sound round-trip, only for perfect
    parity with a Sample-Tool-exported .ppak. Add them here if that parity
    is ever needed."""
    block_align = channels * (bits_per_sample // 8)
    byte_rate = samplerate * block_align
    fmt_chunk = struct.pack(
        "<4sIHHIIHH",
        b"fmt ", 16, 1, channels, samplerate, byte_rate, block_align, bits_per_sample,
    )
    data_chunk = struct.pack("<4sI", b"data", len(pcm_bytes)) + pcm_bytes
    riff_size = 4 + len(fmt_chunk) + len(data_chunk)
    return struct.pack("<4sI4s", b"RIFF", riff_size, b"WAVE") + fmt_chunk + data_chunk


def build_ppak(project_number, tar_bytes, samples, *, device_identity=None):
    """samples: iterable of {"slot": int, "name": str, "pcm_bytes": bytes,
    "samplerate": int, "channels": int}. Returns the .ppak file as bytes."""
    meta = {
        "info": "teenage engineering - pak file",
        "pak_version": 1,
        "pak_type": "project",
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
        "author": "ep133-ko2-daw",
    }
    if device_identity:
        meta.update({k: v for k, v in device_identity.items() if v is not None})

    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("/meta.json", json.dumps(meta, indent=2))
        zf.writestr(f"/projects/P{project_number:02d}.tar", tar_bytes)
        for sample in samples:
            wav_bytes = pcm_to_wav(sample["pcm_bytes"], sample["samplerate"], sample["channels"])
            safe_name = sample["name"].strip() or f"slot{sample['slot']}"
            for suffix in (".pcm", ".wav"):  # device-stored names sometimes already carry one
                if safe_name.lower().endswith(suffix):
                    safe_name = safe_name[: -len(suffix)]
            zf.writestr(f"/sounds/{sample['slot']:03d} {safe_name}.wav", wav_bytes)
    return buffer.getvalue()
