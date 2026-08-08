"""Pure-logic tests for scripts/restore_ppak.py -- no device, no subprocess."""
import io
import sys
import unittest
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import restore_ppak as rp  # noqa: E402


class ExtractSlotAndNameTest(unittest.TestCase):
    def test_typical_entry(self):
        self.assertEqual(rp._extract_slot_and_name("/sounds/151 kick.wav"), (151, "kick"))

    def test_multi_word_name(self):
        self.assertEqual(rp._extract_slot_and_name("/sounds/008 kick verb.wav"), (8, "kick verb"))

    def test_no_name_just_slot(self):
        self.assertEqual(rp._extract_slot_and_name("/sounds/900 testtone900.wav"), (900, "testtone900"))


class WavBytesToPcmTest(unittest.TestCase):
    def _make_wav(self, samplerate=46875, channels=1, sampwidth=2, pcm=b"\x01\x02\x03\x04"):
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(channels)
            wf.setsampwidth(sampwidth)
            wf.setframerate(samplerate)
            wf.writeframes(pcm)
        return buf.getvalue()

    def test_round_trips_pcm_samplerate_channels(self):
        wav_bytes = self._make_wav(samplerate=44100, channels=2, pcm=b"\x01\x02\x03\x04")
        pcm, samplerate, channels = rp._wav_bytes_to_pcm(wav_bytes)
        self.assertEqual(pcm, b"\x01\x02\x03\x04")
        self.assertEqual(samplerate, 44100)
        self.assertEqual(channels, 2)

    def test_rejects_non_16_bit(self):
        wav_bytes = self._make_wav(sampwidth=1, pcm=b"\x01\x02")
        with self.assertRaises(ValueError):
            rp._wav_bytes_to_pcm(wav_bytes)


if __name__ == "__main__":
    unittest.main()
