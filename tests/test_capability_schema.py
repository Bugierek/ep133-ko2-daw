"""Phase 1 acceptance test (PROJECT_PLAN.md): the generated capability schema
covers pads, patterns, scenes, song, the 12 fader parameters, and the 6 FX
types with correct ranges -- and the JSON on disk matches what the generator
script would produce right now (catches hand-edits drifting from source)."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import generate_capability_schema as gen  # noqa: E402

SCHEMA_PATH = ROOT / "schema" / "ep133-capabilities.json"


class CapabilitySchemaTest(unittest.TestCase):
    def setUp(self):
        self.schema = json.loads(SCHEMA_PATH.read_text())

    def test_pads_covered(self):
        fields = self.schema["pad_record_fields"]
        for name in ("sample_slot", "midi_channel", "pitch", "pan", "root_note", "play_mode"):
            self.assertIn(name, fields)

    def test_patterns_covered(self):
        fields = self.schema["pattern_note_event_fields"]
        for name in ("position", "pad", "note", "velocity", "duration"):
            self.assertIn(name, fields)

    def test_scenes_covered(self):
        fields = self.schema["scenes_member_fields"]
        for name in ("group_patterns", "time_signature"):
            self.assertIn(name, fields)

    def test_song_covered(self):
        fields = self.schema["song_fields"]
        for name in ("song_list_length", "song_entries"):
            self.assertIn(name, fields)

    def test_all_twelve_fader_parameters_present_with_correct_range(self):
        params = self.schema["fader_parameters"]
        indices = {k for k in params if not k.startswith("_")}
        self.assertEqual(indices, {str(i) for i in range(12)})
        for idx in indices:
            self.assertEqual(params[idx]["range"], [0, 32767])

    def test_all_six_fx_types_present(self):
        types = self.schema["fx_types"]
        indices = {k for k in types if not k.startswith("_")}
        self.assertEqual(indices, {str(i) for i in range(7)})  # 0=off + 6 real types
        names = {types[idx]["name"] for idx in indices}
        self.assertEqual(names, {"off", "delay", "reverb", "distortion", "chorus", "filter", "compressor"})

    def test_confidence_values_are_from_the_documented_vocabulary(self):
        allowed = set(self.schema["_meta"]["confidence_vocabulary"])
        for section_name in ("pad_record_fields", "pattern_note_event_fields",
                              "pattern_automation_record_fields", "scenes_member_fields", "song_fields"):
            for field_name, spec in self.schema[section_name].items():
                if field_name.startswith("_"):
                    continue
                if "confidence" in spec:
                    self.assertIn(spec["confidence"], allowed,
                                   f"{section_name}.{field_name} has an undocumented confidence value")

    def test_disk_json_matches_regenerated_output(self):
        """Catches hand-edits to the JSON that the script would clobber --
        every section is script-owned now; edit the script's constants, not
        the JSON directly, then re-run it."""
        self.assertEqual(self.schema, gen.build_schema(),
                          "schema/ep133-capabilities.json is out of sync with "
                          "scripts/generate_capability_schema.py -- re-run the generator")


if __name__ == "__main__":
    unittest.main()
