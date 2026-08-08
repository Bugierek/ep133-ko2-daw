"""Phase 2 (PROJECT_PLAN.md): golden-fixture round-trip suite.

Every fixture in examples/ goes JSON -> epsysex.compile_project -> TAR bytes
-> core.decode.decode_project -> JSON, and every field the fixture specified
must come back out unchanged. This is offline-only (no device I/O) -- the
device-write half of Phase 2's acceptance test is deliberately out of scope
here; it needs a human at the hardware, not an unattended test run.

Requires the reference clone (./scripts/fetch-references.sh); skips cleanly
if it isn't present, matching test_decode_roundtrip.py's convention.
"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
REFERENCE_REPO = ROOT / "references" / "repos" / "ep-series-sysex"
EXAMPLES_DIR = ROOT / "examples"

try:
    sys.path.insert(0, str(REFERENCE_REPO))
    from epsysex import compile as epcompile  # noqa: E402
    HAVE_EPSYSEX = True
except ImportError:
    HAVE_EPSYSEX = False

from core import decode  # noqa: E402

FIXTURE_NAMES = [
    "minimal", "one-pad", "one-pattern", "automation",
    "four-groups", "scenes", "song", "fx", "full-project",
]

PAD_EVENT_FIELDS = ("tick", "pad", "note", "velocity", "duration")
AUTOMATION_FIELDS = ("tick", "parameterID", "value")


def _load(name):
    return json.loads((EXAMPLES_DIR / f"{name}.json").read_text())


@unittest.skipUnless(HAVE_EPSYSEX, "reference repo not cloned — run scripts/fetch-references.sh")
class GoldenFixtureRoundTripTest(unittest.TestCase):
    def _round_trip(self, doc):
        tar_bytes = epcompile.compile_project(doc)
        return tar_bytes, decode.decode_project(tar_bytes)

    def _assert_pads_round_trip(self, doc, decoded):
        decoded_by_key = {(p["group"], p["pad"]): p for p in decoded["pads"]}
        for pad in doc.get("pads", []):
            key = (pad["group"], pad["pad"])
            self.assertIn(key, decoded_by_key, f"pad {key} missing from decode")
            actual = decoded_by_key[key]
            for field, expected in pad.items():
                if field in ("group", "pad"):
                    continue
                self.assertEqual(actual.get(field), expected, f"pad {key} field {field!r}")

    def _assert_patterns_round_trip(self, doc, decoded):
        decoded_by_id = {p["id"]: p for p in decoded["patterns"]}
        for pattern in doc.get("patterns", []):
            pid = pattern["id"]
            self.assertIn(pid, decoded_by_id, f"pattern {pid} missing from decode")
            actual = decoded_by_id[pid]
            self.assertEqual(actual["bars"], pattern["bars"], f"pattern {pid} bars")

            expected_events = pattern.get("events", [])
            self.assertEqual(len(actual["events"]), len(expected_events), f"pattern {pid} event count")
            for expected, got in zip(expected_events, actual["events"]):
                for field in PAD_EVENT_FIELDS:
                    self.assertEqual(got[field], expected[field], f"pattern {pid} event field {field!r}")

            expected_automation = pattern.get("automation", [])
            actual_automation = actual.get("automation", [])
            self.assertEqual(len(actual_automation), len(expected_automation), f"pattern {pid} automation count")
            for expected, got in zip(expected_automation, actual_automation):
                for field in AUTOMATION_FIELDS:
                    self.assertEqual(got[field], expected[field], f"pattern {pid} automation field {field!r}")

    def _assert_scenes_and_song_round_trip(self, doc, decoded):
        expected_scenes = doc.get("scenes", [])
        self.assertEqual(len(decoded["scenes"]), len(expected_scenes), "scene count")
        for expected, got in zip(expected_scenes, decoded["scenes"]):
            self.assertEqual(got["groupPatterns"], expected["groupPatterns"])
            self.assertEqual(got["timeSignature"], expected.get("timeSignature", [4, 4]))
        self.assertEqual(decoded.get("song", []), doc.get("song", []))

    def test_fixture_round_trips_cleanly(self):
        for name in FIXTURE_NAMES:
            with self.subTest(fixture=name):
                doc = _load(name)
                tar_bytes, decoded = self._round_trip(doc)
                self.assertGreater(len(tar_bytes), 0)
                self._assert_pads_round_trip(doc, decoded)
                self._assert_patterns_round_trip(doc, decoded)
                self._assert_scenes_and_song_round_trip(doc, decoded)

    def test_automation_fixture_has_no_note_events(self):
        doc = _load("automation")
        _, decoded = self._round_trip(doc)
        a01 = next(p for p in decoded["patterns"] if p["id"] == "A01")
        self.assertEqual(a01["events"], [])
        self.assertEqual(len(a01["automation"]), 3)

    def test_fx_fixture_settings_round_trip(self):
        doc = _load("fx")
        _, decoded = self._round_trip(doc)
        fx = decoded["fxSettings"]
        self.assertEqual(fx["type"], "reverb")
        self.assertAlmostEqual(fx["parameters"]["x"], 0.55, places=3)
        self.assertTrue(fx["sidechain"]["routing"]["B"]["destination"])
        self.assertEqual(fx["sidechain"]["routing"]["B"]["sourcePads"], [1, 5, 9])

    def test_full_project_fixture_settings_round_trip(self):
        doc = _load("full-project")
        _, decoded = self._round_trip(doc)
        self.assertAlmostEqual(decoded["settings"]["bpm"], 128.0, places=3)
        fader = next(f for f in decoded["settings"]["groupFaders"] if f["group"] == "A" and f["parameter"] == 5)
        self.assertAlmostEqual(fader["baseValue"], 0.75, places=3)
        self.assertEqual(decoded["fxSettings"]["type"], "delay")

    def test_all_fixture_files_are_covered_by_this_suite(self):
        """Guards against a fixture being added to examples/ and silently
        never exercised -- keep FIXTURE_NAMES in sync."""
        on_disk = {p.stem for p in EXAMPLES_DIR.glob("*.json")}
        self.assertEqual(on_disk, set(FIXTURE_NAMES))


if __name__ == "__main__":
    unittest.main()
