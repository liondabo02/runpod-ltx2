import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import action_staging
import action_trace
import object_state


class HandoffBinding(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        Path(self.temp.name, "action_cues.json").write_text(json.dumps({"give": ["uzatır"]}))
        self.cast = {"a": {"name": "Ana"}, "b": {"name": "Ben"}}
        self.sheet = {"beats": [
            {"characters": ["a", "b"], "action": "Ana uçurtmayı Ben’e uzatır.", "dialogue": "",
             "scene_id": "garden", "location": "garden", "t_start": 0, "t_end": 8},
            {"characters": ["a", "b"], "action": "Ana uçurtmayı yakalar ve Ben’e yeniden uzatır.",
             "dialogue": "a: Here it is.", "scene_id": "garden", "location": "garden", "t_start": 8, "t_end": 15},
        ]}

    def test_roundtrip_handoffs_use_existing_object_events_and_preserve_script(self):
        def read(payload):
            return {"prop": "kite", "holders": ["b", "a", "b"] if payload["previous_holders"] else ["a", "b"]}
        out = action_staging.bind_handoffs(self.sheet, self.temp.name, self.cast, read)
        self.assertEqual(action_trace.check(out, self.temp.name)["problems"], [])
        a, b = [item["choreo"]["objects"][0]["track"] for item in out["beats"]]
        self.assertEqual(a[-1]["holder"], b[0]["holder"])
        self.assertEqual([(x["by"], x["to"]) for x in object_state.events(b)], [("b", "a"), ("a", "b")])
        self.assertEqual(out["beats"][1]["dialogue"], self.sheet["beats"][1]["dialogue"])
        self.assertNotIn("choreo", self.sheet["beats"][0])

    def test_no_invented_prop_or_identity_or_teleport(self):
        for bad in [
            {"prop": "lantern", "holders": ["a", "b"]},
            {"prop": "kite", "holders": ["a", "unlisted"]},
            {"prop": "kite", "holders": ["a", "a"]},
            {"prop": "kite", "holders": ["a", "b"]},  # valid initially, then wrong continuity
        ]:
            out = action_staging.bind_handoffs(self.sheet, self.temp.name, self.cast, lambda _: bad)
            self.assertNotIn("choreo", out["beats"][1])
            self.assertIn("METIN_EYLEMI_IZSIZ", [x["rule"] for x in action_trace.check(out, self.temp.name)["problems"]])

    def test_reacquisition_requires_verbatim_action_evidence(self):
        def read(payload):
            return {"prop": "kite", "holders": ["a", "b"], "reacquire_quote": "uçurtmayı yakalar"}
        out = action_staging.bind_handoffs(self.sheet, self.temp.name, self.cast, read)
        self.assertEqual(action_trace.check(out, self.temp.name)["problems"], [])
        self.sheet["beats"][1]["action"] = "Ana uçurtmayı arar ve Ben’e yeniden uzatır."
        out = action_staging.bind_handoffs(self.sheet, self.temp.name, self.cast, read)
        self.assertNotIn("choreo", out["beats"][1])

    def test_explicit_tracks_are_never_overwritten(self):
        self.sheet["beats"] = self.sheet["beats"][:1]
        self.sheet["beats"][0]["choreo"] = {"objects": [{"prop": "kite", "track": [
            {"t": 0, "holder": "a"}, {"t": 2, "holder": "b"}]}]}
        def forbidden(_):
            self.fail("explicit author choreography must not call the writer")
        self.assertEqual(action_staging.bind_handoffs(self.sheet, self.temp.name, self.cast, forbidden), self.sheet)


if __name__ == "__main__":
    unittest.main()
