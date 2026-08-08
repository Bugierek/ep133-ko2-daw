"""Round-trip core/decode.py against the real epsysex compiler.

Proves decode_project() is a faithful inverse of compile_project(): compile a
known document, decode the resulting TAR, and check every field the compiler
wrote comes back out correctly. This is the closest thing to a hardware test
without a device attached — it's checking against the same compiler that
produces byte-exact, capture-verified device output.

Requires the reference clone (./scripts/fetch-references.sh); skips cleanly
if it isn't present, same spirit as epsysex's own device-optional tests.
"""
import base64
import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core" / ".."))  # import core.decode as a plain module
REFERENCE_REPO = ROOT / "references" / "repos" / "ep-series-sysex"

try:
    sys.path.insert(0, str(REFERENCE_REPO))
    from epsysex import compile as epcompile  # noqa: E402
    HAVE_EPSYSEX = True
except ImportError:
    HAVE_EPSYSEX = False

from core import decode  # noqa: E402

EXAMPLE_PATH = REFERENCE_REPO / "examples" / "example-project.json"


@unittest.skipUnless(HAVE_EPSYSEX, "reference repo not cloned — run scripts/fetch-references.sh")
class DecodeRoundTripTest(unittest.TestCase):
    def _compile(self, doc):
        return epcompile.compile_project(doc)

    def test_example_project_pads_patterns_scenes(self):
        doc = json.loads(EXAMPLE_PATH.read_text())
        tar_bytes = self._compile(doc)
        decoded = decode.decode_project(tar_bytes)

        pads_by_key = {(p["group"], p["pad"]): p for p in decoded["pads"]}
        self.assertEqual(pads_by_key[("A", 10)]["slot"], 421)
        self.assertEqual(pads_by_key[("A", 10)]["trimEnd"], 13699)
        self.assertEqual(pads_by_key[("A", 10)]["amplitude"], 100)
        self.assertEqual(pads_by_key[("A", 10)]["release"], 255)
        self.assertEqual(pads_by_key[("A", 10)]["rootNote"], 60)
        self.assertEqual(pads_by_key[("A", 7)]["slot"], 100)
        self.assertEqual(pads_by_key[("A", 7)]["trimEnd"], 7791)
        self.assertEqual(pads_by_key[("A", 7)]["amplitude"], 96)
        # every other pad in the 48-lattice must decode as unassigned
        untouched = [p for k, p in pads_by_key.items() if k not in (("A", 10), ("A", 7))]
        self.assertEqual(len(untouched), 46)
        self.assertTrue(all(p["slot"] == 0 for p in untouched))

        patterns_by_id = {p["id"]: p for p in decoded["patterns"]}
        a01 = patterns_by_id["A01"]
        self.assertEqual(a01["bars"], 2)
        self.assertEqual(len(a01["events"]), 4)
        self.assertEqual(a01["events"][0]["pad"], 10)
        self.assertEqual(a01["events"][0]["note"], 60)
        self.assertEqual(a01["events"][0]["velocity"], 112)
        self.assertEqual(a01["events"][0]["duration"], 36)
        self.assertEqual(a01["events"][1]["tick"], 192)
        self.assertEqual(a01["events"][1]["pad"], 7)
        self.assertEqual(len(a01["automation"]), 3)
        self.assertEqual(a01["automation"][0]["parameterID"], 0)
        self.assertEqual(a01["automation"][0]["value"], 8192)
        self.assertEqual(a01["automation"][2]["value"], 32000)
        for empty_id in ("B01", "C01", "D01"):
            self.assertEqual(patterns_by_id[empty_id]["bars"], 1)
            self.assertEqual(patterns_by_id[empty_id]["events"], [])
            self.assertEqual(patterns_by_id[empty_id]["automation"], [])

        self.assertEqual(decoded["scenes"], [{"groupPatterns": [1, 1, 1, 1], "timeSignature": [4, 4]}])
        self.assertEqual(decoded["song"], [1])
        self.assertEqual(decoded["currentScene"], 1)

        # baseArchiveBase64 must be usable directly as a patch base
        self.assertEqual(base64.b64decode(decoded["baseArchiveBase64"]), tar_bytes)

    def test_settings_and_fx_settings(self):
        doc = json.loads(EXAMPLE_PATH.read_text())
        doc["settings"] = {
            "bpm": 128.0,
            "unsafeFabricate": True,  # test-only: no real base archive to transplant from
            "groupFaders": [{"group": "B", "parameter": 4, "baseValue": 0.42}],
        }
        doc["fxSettings"] = {
            "type": "delay",
            "parameters": {"x": 0.3, "y": 0.7},
            "outputCompressor": {"drive": 0.2, "speed": 0.6},
            "sidechain": {
                "length": 0.1,
                "shape": 0.4,
                "routing": {"A": {"destination": True, "sourcePads": [1, 2, 3]}},
            },
        }
        tar_bytes = self._compile(doc)
        decoded = decode.decode_project(tar_bytes)

        self.assertAlmostEqual(decoded["settings"]["bpm"], 128.0, places=3)
        fader = next(f for f in decoded["settings"]["groupFaders"] if f["group"] == "B" and f["parameter"] == 4)
        self.assertAlmostEqual(fader["baseValue"], 0.42, places=3)
        self.assertEqual(fader["parameterName"], "highpass")

        fx = decoded["fxSettings"]
        self.assertEqual(fx["type"], "delay")
        self.assertAlmostEqual(fx["parameters"]["x"], 0.3, places=3)
        self.assertAlmostEqual(fx["parameters"]["y"], 0.7, places=3)
        self.assertAlmostEqual(fx["outputCompressor"]["drive"], 0.2, places=3)
        self.assertAlmostEqual(fx["outputCompressor"]["speed"], 0.6, places=3)
        self.assertAlmostEqual(fx["sidechain"]["length"], 0.1, places=3)
        self.assertAlmostEqual(fx["sidechain"]["shape"], 0.4, places=3)
        self.assertTrue(fx["sidechain"]["routing"]["A"]["destination"])
        self.assertEqual(fx["sidechain"]["routing"]["A"]["sourcePads"], [1, 2, 3])
        self.assertFalse(fx["sidechain"]["routing"]["B"]["destination"])
        self.assertEqual(fx["sidechain"]["routing"]["B"]["sourcePads"], [])

    def test_unknown_member_preserved_raw(self):
        doc = copy.deepcopy(json.loads(EXAMPLE_PATH.read_text()))
        doc["rawMembers"] = [{"name": "future_thing", "base64": base64.b64encode(b"mystery").decode("ascii")}]
        tar_bytes = self._compile(doc)
        decoded = decode.decode_project(tar_bytes)
        raw = next(m for m in decoded["rawMembers"] if m["name"] == "future_thing")
        self.assertEqual(base64.b64decode(raw["base64"]), b"mystery")

    def test_patch_mode_reencode_matches_original_bytes(self):
        """decode -> recompile via base_archive patch should be a byte-exact no-op
        when nothing in the doc is re-authored (proves patch mode + this decoder
        compose safely for a 'change one thing, leave everything else alone' edit)."""
        doc = json.loads(EXAMPLE_PATH.read_text())
        original = self._compile(doc)
        decoded = decode.decode_project(original)
        base = base64.b64decode(decoded["baseArchiveBase64"])
        # Author nothing new -- a pure patch over the base archive.
        recompiled = epcompile.compile_project({"product": "ep"}, base_archive=base)
        self.assertEqual(recompiled, original)


if __name__ == "__main__":
    unittest.main()
