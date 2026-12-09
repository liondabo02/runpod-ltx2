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


class CharacterModelRouting(unittest.TestCase):
    def run_models(self, mapping, *, same=False, legacy=True, commercial=False,
                   secondary_code="de_DE", symlink=False):
        import hashlib, json, tempfile, wave
        from unittest.mock import patch
        import audio_qa, audio_polish, voice_worker as vw

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            models = root / "models"
            models.mkdir()
            names = {"de_DE-thorsten-medium": b"model one",
                     "de_DE-kerstin-low": b"model one" if same else b"model two"}
            for name, payload in names.items():
                model = models / (name + ".onnx")
                if symlink and name == "de_DE-kerstin-low":
                    outside = root / "outside.onnx"
                    outside.write_bytes(payload)
                    model.symlink_to(outside)
                else:
                    model.write_bytes(payload)
                code = "de_DE" if name == "de_DE-thorsten-medium" else secondary_code
                (models / (name + ".onnx.json")).write_text(json.dumps({"language": {"code": code}}))
            (root / "beat_sheet.json").write_text(json.dumps({"beats": [{"t_start": 0, "t_end": 10,
                "characters": ["a", "b"], "dialogue": "a: Hallo! | b: Guten Tag!"}]}))
            bible = {"characters": [{"id": cid, "voice": {"piper": mapping[cid]} if cid in mapping else {}}
                                     for cid in ("a", "b")]}
            calls = []

            def synth(text, voice, rate, pitch, out, *, model):
                calls.append(Path(model).stem)
                with wave.open(out, "wb") as w:
                    w.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
                    w.writeframes(bytes(32000))

            languages = {"tr": {"male": "m"}, "de": {"male": "m"}}
            if legacy:
                languages["de"]["piper"] = {"model": "de_DE-thorsten-medium"}
            env = {"AHOS_TTS": "piper", "AHOS_PIPER_DIR": str(models), "AHOS_COMMERCIAL": "1" if commercial else "0"}
            with (
                patch.dict("os.environ", env),
                patch.object(vw, "load_languages", return_value=languages),
                patch.object(vw, "tts_piper", side_effect=synth),
                patch.object(audio_qa, "read_wav", return_value=(None, 16000)),
                patch.object(audio_qa, "validate_speech", return_value=([], {})),
                patch.object(audio_polish, "polish_wav"),
                patch.object(vw, "identity_batch", side_effect=AssertionError("identity fallback")) as identity,
                patch.object(vw, "tts_real_edge", side_effect=AssertionError("cloud fallback")) as cloud,
            ):
                result = vw.run(str(root), bible, lang="de", visemes=lambda *args: [{}])
                cloud.assert_not_called()
                identity.assert_not_called()
            return result, calls, {name: hashlib.sha256(data).hexdigest() for name, data in names.items()}

    def test_distinct_explicit_models_without_default(self):
        want = ["de_DE-thorsten-medium", "de_DE-kerstin-low"]
        result, calls, digests = self.run_models({"a": {"de": want[0]}, "b": {"de": want[1]}}, legacy=False)
        self.assertEqual(result["status"], "PASSED")
        self.assertEqual(calls, want)
        self.assertEqual(result["tts_engine"], "piper:mixed")
        self.assertEqual(result["licence_status"], "review_required")
        self.assertEqual([r["voice_model_sha256"] for r in result["items"]], [digests[n] for n in want])
        self.assertEqual(result["voice_sources"]["distinct_piper_model_count"], 2)
        self.assertEqual(result["voice_sources"]["naturalness"], "NOT_EVALUATED")

    def test_duplicate_model_bytes_are_shared_even_under_two_names(self):
        result, _, digests = self.run_models({"b": {"de": "de_DE-kerstin-low"}}, same=True)
        self.assertEqual(result["voice_sources"]["distinct_piper_model_count"], 1)
        self.assertEqual(result["voice_sources"]["character_timbre"], "SHARED_PIPER_SOURCE")
        self.assertEqual(result["voice_sources"]["shared_piper_sources"][0]["model_sha256"],
                         digests["de_DE-thorsten-medium"])

    def test_explicit_unavailable_unsafe_or_wrong_language_never_falls_back(self):
        options = [
            ({"de": "de_DE-missing-low"}, {}),
            ({"de": "../de_DE-thorsten-medium"}, {}),
            ({"de": "tr_TR-dfki-medium"}, {}),
            ({"de": None}, {}),
            ({"de": "de_DE-kerstin-low"}, {"secondary_code": "tr_TR"}),
            ({"de": "de_DE-kerstin-low"}, {"commercial": True}),
            ({"de": "de_DE-kerstin-low"}, {"symlink": True}),
        ]
        for profile, kwargs in options:
            with self.subTest(profile=profile, kwargs=kwargs):
                result, calls, _ = self.run_models({"b": profile}, **kwargs)
                self.assertEqual(result["status"], "NEEDS_REVISION")
                self.assertEqual(calls, ["de_DE-thorsten-medium"])
                self.assertEqual([r["char"] for r in result["items"]], ["a"])


if __name__ == "__main__":
    unittest.main()
