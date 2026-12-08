import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from voice_worker import describe_voice_sources


class VoiceSourceEvidence(unittest.TestCase):
    def test_multiple_character_lines_with_same_model_are_not_distinct_voices(self):
        engine = "piper:tr_TR-dfki-medium"
        rows = [{"char": "a", "voice": engine, "pitch": 12},
                {"char": "b", "voice": engine, "pitch": 32},
                {"char": "a", "voice": engine, "pitch": 16}]
        result = describe_voice_sources(rows, engine)
        self.assertEqual(result["character_timbre"], "SHARED_PIPER_SOURCE")
        self.assertEqual(result["shared_piper_sources"], [{"source": engine, "characters": ["a", "b"]}])
        self.assertEqual(result["naturalness"], "NOT_EVALUATED")

    def test_no_claim_of_distinct_or_natural_voice_when_not_measured(self):
        one = describe_voice_sources([{"char": "a", "voice": "piper:one"}], "piper:one")
        other = describe_voice_sources([{"char": "a", "voice": "f"}, {"char": "b", "voice": "m"}], "edge-tts")
        for r in (one, other):
            self.assertEqual(r["shared_piper_sources"], [])
            self.assertEqual(r["character_timbre"], "NOT_EVALUATED")
            self.assertEqual(r["naturalness"], "NOT_EVALUATED")


if __name__ == "__main__":
    unittest.main()
