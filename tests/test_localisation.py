import json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import localisation_worker as lw


class T(unittest.TestCase):
    def test_translate_fit_and_voice(self):
        d = tempfile.mkdtemp()
        beats = [{"t_start": 0, "t_end": 10, "characters": ["a", "b"], "dialogue": "a: Burada mı? | b: Evet, burada!", "action": "x", "location": "l"}]
        json.dump({"beats": beats}, open(os.path.join(d, "beat_sheet.json"), "w"))
        bible = {"characters": [{"id": "a", "name": "Ali", "age": 5, "role": "kız"}, {"id": "b", "name": "Bo", "age": 40}]}
        calls = []

        def llm(sys_, user, temperature=0.4, need=None, tries=5):
            data = json.loads(user.split("\n", 2)[2])
            calls.append(len(data))
            # ilk turda bir satır çok uzun dönsün, kısaltma turu düzeltsin
            if len(calls) == 1:
                return {"lines": [{"i": data[0]["i"], "text": "Is it here? " * 20}, {"i": data[1]["i"], "text": "Yes, it is!"}]}
            return {"lines": [{"i": data[0]["i"], "text": "Here?"}]}
        seen = {}

        def tts(text, voice, rate, pitch, out):
            import wave
            seen[out] = voice
            with wave.open(out, "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(b"\0\0" * 16000)

        def vis(wav, vj):
            json.dump({"mouthCues": [{"start": 0, "end": 0.5, "value": "C"}]}, open(vj, "w")); return [1]
        r = lw.run(d, bible, ["en", "de"], llm=llm, tts=tts, visemes=vis)
        self.assertEqual([x["lang"] for x in r], ["en", "de"])
        sheet = json.load(open(os.path.join(d, "lang", "en", "beat_sheet.json"), encoding="utf-8"))
        self.assertIn("a: Here?", sheet["beats"][0]["dialogue"])
        self.assertTrue(any(v.startswith("en-US") for v in seen.values()))
        self.assertTrue(any(v.startswith("de-DE") for v in seen.values()))
        self.assertEqual(r[0]["untranslated"], [])
        self.assertTrue(os.path.exists(os.path.join(d, "lang", "en", "voice_manifest.json")))


if __name__ == "__main__":
    unittest.main()


class TMis(unittest.TestCase):
    def test_wrong_ids_and_dropped_lines(self):
        lines = [{"char": "a", "text": "x%d" % i} for i in range(10)]
        state = {"n": 0}

        def llm(s, u, temperature=0.4, need=None, tries=5):
            data = json.loads(u.split("\n", 2)[2]); state["n"] += 1
            if state["n"] == 1:      # yanlış numaralı ama tam
                return {"lines": [{"i": 100 + k, "text": "t%d" % k} for k in range(len(data))]}
            if state["n"] == 2:      # eksik satır
                return {"lines": [{"i": 0, "text": "t0"}]}
            return {"lines": [{"i": 0, "text": "ok"}]}
        r = lw.translate(lines, "English", [50] * 10, llm)
        self.assertEqual(sorted(r), list(range(10)))


class TKmr(unittest.TestCase):
    def test_text_only_language(self):
        import tempfile, json as _j
        d = tempfile.mkdtemp()
        _j.dump({"beats": [{"t_start": 0, "t_end": 6, "dialogue": "a: Merhaba"}]}, open(os.path.join(d, "beat_sheet.json"), "w"))
        bible = {"characters": [{"id": "a", "name": "A"}]}
        called = []
        rep = lw.build_lang_dir(d, bible, "kmr", {"name": "Kurdî", "tts": "none"}, llm=lambda s, u: _j.dumps({"items": [{"i": 0, "text": "Silav"}]}),
                                tts=lambda *a, **k: called.append(1))
        self.assertEqual(called, [])
        self.assertIn(rep["status"], ("TEXT_ONLY", "NEEDS_REVISION"))


def test_local_dub_missing_model_stays_text_only(tmp_path, monkeypatch):
    (tmp_path / "beat_sheet.json").write_text(json.dumps({"beats": [
        {"t_start": 0, "t_end": 6, "dialogue": "a: Merhaba", "characters": ["a"]},
    ]}))
    monkeypatch.setenv("AHOS_TTS", "piper")
    monkeypatch.setenv("AHOS_PIPER_DIR", str(tmp_path))
    def unexpected(*args, **kwargs):
        raise AssertionError("dub must not call the voice provider")
    result = lw.build_lang_dir(str(tmp_path), {"characters": [{"id": "a", "name": "A"}]},
                               "de", {"name": "Deutsch", "piper": {"model": "de_DE-thorsten-medium"}},
                               llm=lambda *args, **kwargs: {"lines": [{"i": 0, "text": "Hallo"}]},
                               tts=unexpected, shorten_rounds=0)
    assert result["status"] == "TEXT_ONLY" and result["tts_engine"] == "piper:blocked"
    manifest = json.loads((tmp_path / "lang/de/voice_manifest.json").read_text())
    assert manifest["items"] == [] and manifest["status"] == "NEEDS_REVISION"


def test_wrong_ids_are_not_assigned_by_position():
    items = [{"char": "a", "text": "merhaba", "max_chars": 40},
             {"char": "b", "text": "güle güle", "max_chars": 40}]
    assert lw._ask(lambda *a, **k: {"lines": [{"i": 7, "text": "Tschüss"},
                                              {"i": 6, "text": "Hallo"}]}, "Deutsch", items) == {}
    assert lw._ask(lambda *a, **k: {"lines": [{"i": 0, "text": "Tschüss"},
                                              {"i": 0, "text": "Hallo"},
                                              {"i": 1, "text": "Tschüss"}]}, "Deutsch", items) == {1: "Tschüss"}


def test_missing_or_untranslated_line_never_synthesizes_source_in_target_voice(tmp_path):
    (tmp_path / "beat_sheet.json").write_text(json.dumps({"beats": [
        {"t_start": 0, "t_end": 7, "dialogue": "a: Buraya gel! | b: Hemen geldim.", "characters": ["a", "b"]},
    ]}))
    calls = []
    def source_echo(_system, user, **kwargs):
        rows = json.loads(user.split("\n", 2)[2])
        return {"lines": [{"i": row["i"], "text": row["text"]} for row in rows]}
    report = lw.build_lang_dir(str(tmp_path), {"characters": [{"id": "a"}, {"id": "b"}]},
                               "de", {"name": "Deutsch"}, llm=source_echo,
                               tts=lambda *a, **k: calls.append(a), shorten_rounds=0)
    assert report["status"] == "NEEDS_REVISION" and report["untranslated"] == [0, 1]
    stale_barrier = json.loads((tmp_path / "lang/de/voice_manifest.json").read_text())
    assert calls == [] and stale_barrier["items"] == []


def test_required_language_contract_preserves_optional_targets():
    with open(os.path.join(lw.ROOT, "studio", "pipeline", "languages.json"), encoding="utf-8") as handle:
        cfg = json.load(handle)
    assert cfg["required_delivery_languages"] == ["tr", "kmr", "de", "ru", "uk", "fr", "en", "ar"]
    assert set(cfg["required_delivery_languages"]) <= set(cfg["languages"])
    assert [code for code, info in cfg["languages"].items() if info["enabled"]] == [
        "tr", "de", "es", "fr", "ar", "pt", "ru", "hi", "kmr", "en"
    ]


def test_explicit_blocked_targets_do_not_fall_back_or_disappear(tmp_path, monkeypatch):
    attempted = []

    def spy(_episode_dir, _bible, code, _info, **_kw):
        attempted.append(code)
        return {"lang": code, "status": "PASSED"}

    monkeypatch.setattr(lw, "build_lang_dir", spy)
    reports = lw.run(str(tmp_path), {}, ["de", "uk", "../unknown", "en"])
    assert attempted == ["de", "en"]
    assert [r["lang"] for r in reports] == ["de", "uk", "../unknown", "en"]
    unavailable, unknown = reports[1:3]
    assert unavailable["status"] == unknown["status"] == "BLOCKED"
    assert unavailable["reason_code"] == "DUB_NOT_READY"
    assert unknown["reason_code"] == "UNKNOWN_LANGUAGE"
    assert all(r["lines"] == 0 and r["dir"] is None and r["tts_engine"] == "not_run"
               for r in (unavailable, unknown))
    assert not list(tmp_path.iterdir())


def test_default_targets_exclude_source_and_not_ready_language(tmp_path, monkeypatch):
    monkeypatch.setattr(lw, "build_lang_dir", lambda _, __, code, info: code)
    assert lw.run(str(tmp_path), {}) == ["de", "es", "fr", "ar", "pt", "ru", "hi", "kmr", "en"]


def test_cli_exits_nonzero_for_unavailable_targets_without_producing_audio(tmp_path):
    import subprocess
    bible = tmp_path / "series.json"
    bible.write_text("{}", encoding="utf-8")
    episode = tmp_path / "episode"
    result = subprocess.run(
        [sys.executable, lw.__file__, "--episode-dir", str(episode), "--series",
         str(bible), "--langs", "uk, xx"], capture_output=True, text=True, encoding="utf-8"
    )
    assert result.returncode == 2, result.stderr
    assert "uk: BLOCKED" in result.stdout and "DUB_NOT_READY" in result.stdout
    assert "xx: BLOCKED" in result.stdout and "UNKNOWN_LANGUAGE" in result.stdout
    assert not episode.exists()


def _configured_piper_dub(tmp_path, monkeypatch, *, commercial, secondary_locale="de_DE"):
    import hashlib
    import wave
    import audio_qa
    import audio_polish

    (tmp_path / "beat_sheet.json").write_text(json.dumps({"beats": [
        {"t_start": 0, "t_end": 8, "dialogue": "a: Burada mı? | b: Evet!", "characters": ["a", "b"]},
    ]}), encoding="utf-8")
    models = tmp_path / "models"
    models.mkdir()
    default, explicit = "de_DE-thorsten-medium", "de_DE-kerstin-low"
    digests = {}
    for stem, locale in ((default, "de_DE"), (explicit, secondary_locale)):
        data = stem.encode()
        (models / (stem + ".onnx")).write_bytes(data)
        (models / (stem + ".onnx.json")).write_text(json.dumps({"language": {"code": locale}}), encoding="utf-8")
        digests[stem] = hashlib.sha256(data).hexdigest()

    monkeypatch.setenv("AHOS_TTS", "piper")
    monkeypatch.setenv("AHOS_PIPER_DIR", str(models))
    monkeypatch.setenv("AHOS_COMMERCIAL", "1" if commercial else "0")
    # build_lang_dir accepts the exact supplied catalog entry; do not silently
    # swap its default for a different entry looked up by the voice worker.
    monkeypatch.setattr(lw.vw, "load_languages", lambda: {"de": {"piper": {"model": "de_DE-not-present"}}})
    piper_calls = []
    def synth(_text, _voice, _rate, _pitch, out, *, model):
        piper_calls.append(os.path.basename(model).removesuffix(".onnx"))
        with wave.open(out, "wb") as w:
            w.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            w.writeframes(bytes(32000))
    def unexpected(*_args, **_kwargs):
        raise AssertionError("local dubbing must not call a cloud provider")
    monkeypatch.setattr(lw.vw, "tts_piper", synth)
    monkeypatch.setattr(lw.vw, "tts_real_edge", unexpected)
    monkeypatch.setattr(audio_qa, "read_wav", lambda _: (None, 16000))
    monkeypatch.setattr(audio_qa, "validate_speech", lambda *_: ([], {}))
    monkeypatch.setattr(audio_polish, "polish_wav", lambda _: None)
    bible = {"characters": [{"id": "a"}, {"id": "b", "voice": {"piper": {"de": explicit}}}]}
    rep = lw.build_lang_dir(
        str(tmp_path), bible, "de", {"name": "Deutsch", "piper": {"model": default}},
        llm=lambda *_args, **_kw: {"lines": [{"i": 0, "text": "Hier?"}, {"i": 1, "text": "Ja!"}]},
        visemes=lambda *_: [{}], shorten_rounds=0,
    )
    man = json.loads((tmp_path / "lang/de/voice_manifest.json").read_text(encoding="utf-8"))
    return rep, man, piper_calls, digests


def test_local_dub_routes_explicit_and_default_models_with_actual_hashes(tmp_path, monkeypatch):
    rep, man, calls, digests = _configured_piper_dub(tmp_path, monkeypatch, commercial=False)
    assert rep["status"] == "PASSED" and rep["tts_engine"] == "piper:mixed"
    assert rep["licence_status"] == "review_required" and man["lang"] == "de"
    assert calls == ["de_DE-thorsten-medium", "de_DE-kerstin-low"]
    assert [(r["char"], r["voice_model_sha256"]) for r in man["items"]] == [
        ("a", digests[calls[0]]), ("b", digests[calls[1]])
    ]
    assert rep["voice_sources"]["distinct_piper_model_count"] == 2


def test_local_dub_refuses_unverified_explicit_model_in_commercial_mode(tmp_path, monkeypatch):
    rep, man, calls, _ = _configured_piper_dub(tmp_path, monkeypatch, commercial=True)
    assert rep["status"] == "NEEDS_REVISION"
    assert calls == ["de_DE-thorsten-medium"]
    assert [r["char"] for r in man["items"]] == ["a"]
    assert any("ticari lisansı doğrulanmadı" in p for p in rep["voice_problems"])


def test_local_dub_refuses_wrong_language_explicit_model_without_fallback(tmp_path, monkeypatch):
    rep, man, calls, _ = _configured_piper_dub(tmp_path, monkeypatch, commercial=False, secondary_locale="tr_TR")
    assert rep["status"] == "NEEDS_REVISION"
    assert calls == ["de_DE-thorsten-medium"]
    assert [r["char"] for r in man["items"]] == ["a"]
    assert any("dili istenen dille eşleşmiyor" in p for p in rep["voice_problems"])
