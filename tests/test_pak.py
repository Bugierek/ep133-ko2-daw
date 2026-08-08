"""Tests for core/pak.py -- pure, no device needed."""
import io
import json
import struct
import sys
import unittest
import wave
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import pak  # noqa: E402


class PcmToWavTest(unittest.TestCase):
    def test_round_trips_through_the_stdlib_wave_module(self):
        pcm = struct.pack("<4h", 100, -100, 32767, -32768)  # 4 mono 16-bit frames
        wav_bytes = pak.pcm_to_wav(pcm, samplerate=46875, channels=1)
        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            self.assertEqual(wf.getframerate(), 46875)
            self.assertEqual(wf.getnchannels(), 1)
            self.assertEqual(wf.getsampwidth(), 2)
            self.assertEqual(wf.getnframes(), 4)
            self.assertEqual(wf.readframes(4), pcm)

    def test_stereo(self):
        pcm = bytes(range(16)) * 2  # arbitrary, just needs to be block-aligned
        wav_bytes = pak.pcm_to_wav(pcm, samplerate=44100, channels=2)
        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            self.assertEqual(wf.getnchannels(), 2)
            self.assertEqual(wf.readframes(wf.getnframes()), pcm)


class BuildPpakTest(unittest.TestCase):
    def test_layout_matches_documented_pak_container_format(self):
        tar_bytes = b"fake tar bytes for this test"
        samples = [
            {"slot": 151, "name": "kick", "pcm_bytes": struct.pack("<2h", 1, 2),
             "samplerate": 46875, "channels": 1},
            {"slot": 5, "name": "  weird spacing  ", "pcm_bytes": struct.pack("<2h", 3, 4),
             "samplerate": 46875, "channels": 1},
        ]
        ppak_bytes = pak.build_ppak(9, tar_bytes, samples)

        with zipfile.ZipFile(io.BytesIO(ppak_bytes)) as zf:
            names = set(zf.namelist())
            self.assertIn("/meta.json", names)
            self.assertIn("/projects/P09.tar", names)
            self.assertIn("/sounds/151 kick.wav", names)
            self.assertIn("/sounds/005 weird spacing.wav", names)  # stripped, zero-padded to 3 digits

            self.assertEqual(zf.read("/projects/P09.tar"), tar_bytes)

            meta = json.loads(zf.read("/meta.json"))
            self.assertEqual(meta["pak_type"], "project")
            self.assertEqual(meta["pak_version"], 1)

            with wave.open(io.BytesIO(zf.read("/sounds/151 kick.wav"))) as wf:
                self.assertEqual(wf.getframerate(), 46875)

    def test_device_stored_pcm_extension_is_stripped_not_doubled(self):
        ppak_bytes = pak.build_ppak(1, b"tar", [
            {"slot": 151, "name": "151.pcm", "pcm_bytes": b"\x00\x00", "samplerate": 46875, "channels": 1},
        ])
        with zipfile.ZipFile(io.BytesIO(ppak_bytes)) as zf:
            names = zf.namelist()
            self.assertIn("/sounds/151 151.wav", names)
            self.assertNotIn("/sounds/151 151.pcm.wav", names)

    def test_empty_name_falls_back_to_slot_number(self):
        ppak_bytes = pak.build_ppak(1, b"tar", [
            {"slot": 7, "name": "   ", "pcm_bytes": b"\x00\x00", "samplerate": 46875, "channels": 1},
        ])
        with zipfile.ZipFile(io.BytesIO(ppak_bytes)) as zf:
            self.assertIn("/sounds/007 slot7.wav", zf.namelist())

    def test_device_identity_merged_into_meta(self):
        ppak_bytes = pak.build_ppak(1, b"tar", [], device_identity={
            "device_sku": "TE032AS001", "device_version": None,  # None must be dropped, not written literally
        })
        with zipfile.ZipFile(io.BytesIO(ppak_bytes)) as zf:
            meta = json.loads(zf.read("/meta.json"))
            self.assertEqual(meta["device_sku"], "TE032AS001")
            self.assertNotIn("device_version", meta)


if __name__ == "__main__":
    unittest.main()
