import json, os, sys, tempfile, unittest
from unittest.mock import patch
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import showrunner as sr, writers_room as wr
from test_writers_room import Fake

BIBLE_RAW = {"title": "Deneme Dizisi", "tone": "sıcak", "age_band": "3-6", "visual_style": {"look": "yumuşak"},
             "characters": [{"id": "a", "name": "A", "age": 5, "role": "x", "voice_hint": "kız çocuk"},
                            {"id": "b", "name": "B", "age": 4, "role": "y", "voice_hint": "erkek çocuk"}],
             "locations": [{"id": "park", "name": "Park"}]}


class Mgr(Fake):
    def __call__(self, system, user, temperature=0.7):
        if "yaratıcı direktör" in system:
            return json.dumps(BIBLE_RAW)
        return Fake.__call__(self, system, user, temperature)


class T(unittest.TestCase):
    def setUp(self):
        self._vr, self._ll, self._sl, self._ar = sr.vw.run, wr.llm_call, wr.time.sleep, sr.aw.run
        sr.aw.run = lambda out: {'status': 'PASSED', 'duration_s': 480, 'voiced_lines': 3}
        self._rr = sr.rw.run; sr.rw.run = lambda *a, **k: {'status': 'BLOCKED', 'error': 'FAKE'}; self._cr = sr.cw.run; sr.cw.run = lambda d, b, **kwargs: {'status': 'PASSED', 'characters': [], 'approximations': []}

    def tearDown(self):
        sr.vw.run, wr.llm_call, wr.time.sleep, sr.aw.run = self._vr, self._ll, self._sl, self._ar
        sr.cw.run = self._cr; sr.rw.run = self._rr

    def test_new_series_then_next_episode(self):
        wr.llm_call = Mgr(); wr.time.sleep = lambda *_: None
        sr.vw.run = lambda out, bible: {'status': 'PASSED', 'lines': 3, 'problems': []}
        with tempfile.TemporaryDirectory() as d:
            r1 = sr.run("a ve b parkta", None, 480, d)
            self.assertEqual(r1["series_id"], "deneme-dizisi"); self.assertEqual(r1["episode"], "e001")
            r2 = sr.run("ikinci bölüm", "deneme-dizisi", 480, d)
            self.assertEqual(r2["episode"], "e002")
            self.assertEqual(r2["steps"][0]["status"], "REUSED")   # karakterler korundu
            led = open(os.path.join(d, "deneme-dizisi", "ledger.jsonl"), encoding="utf-8").read()
            self.assertIn("NOT_CONNECTED", led)
            self.assertIn('"worker": "voice"', led)
            self.assertIn("sha256", led)

    def test_voice_engine_missing_is_blocked_not_crash(self):
        wr.llm_call = Mgr(); wr.time.sleep = lambda *_: None
        def boom(out, bible): raise ImportError('edge_tts yok')
        sr.vw.run = boom
        with tempfile.TemporaryDirectory() as d:
            r = sr.run('x', None, 480, d)
            self.assertIn('BLOCKED', [s['status'] for s in r['steps']])

    def test_structured_topic_writer_passes_handoff_to_production(self):
        import action_staging
        from test_writers_room import good_beats
        fake_sheet = {"beats": good_beats(0, 30)}
        staged = dict(fake_sheet, beats=[dict(b, staged_test=True) for b in fake_sheet["beats"]])
        wr.llm_call = Mgr()
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {"AHOS_WRITER_STRUCTURED_JSON": "1"}), \
                patch.object(sr, "director_make_bible", return_value=BIBLE_RAW), \
                patch.object(wr, "run", return_value=(fake_sheet, [{"score": 0, "validator_errors": []}])), \
                patch.object(action_staging, "bind_handoffs", return_value=staged) as bind:
            from pathlib import Path
            def voice(out, bible):
                sheet = json.loads(Path(out, "beat_sheet.json").read_text())
                self.assertTrue(sheet["beats"][0]["staged_test"])
                return {"status": "PASSED", "lines": 2, "problems": []}
            sr.vw.run = voice
            report = sr.run("yeni fikir", None, 30, d, render_seconds=0)
            bind.assert_called_once()
            self.assertTrue(any(x["worker"] == "action_staging" for x in report["steps"]))

    def test_bad_bible_fails_closed(self):
        bad = dict(BIBLE_RAW); bad["characters"] = []
        class Bad(Fake):
            def __call__(s, system, user, temperature=0.7): return json.dumps(bad)
        wr.llm_call = Bad(); wr.time.sleep = lambda *_: None
        with tempfile.TemporaryDirectory() as d:
            r = sr.run("x", None, 480, d)
            self.assertEqual(r["steps"][0]["status"], "FAILED")

    def test_normalize_bible_fixes_ids(self):
        raw = sr.normalize_bible({"characters": [{"id": "bulut_kız_id", "name": "B", "age": 6, "relationships": {"bulut_kız_id": "x"}}, {"id": "Kaan ID", "age": 4}],
                                  "locations": [{"id": "bulut_bahçe_id"}]})
        self.assertEqual([c["id"] for c in raw["characters"]], ["bulut_kiz", "kaan"])
        self.assertEqual(raw["locations"][0]["id"], "bulut_bahce")
        self.assertEqual(sr.check_bible(raw), [])

    def test_slug(self):
        self.assertEqual(sr.slug("Bulut Bahçesi!"), "bulut-bahcesi")


if __name__ == "__main__":
    unittest.main()


def test_full_render_cli_reports_failed_delivery_to_caller(monkeypatch, capsys):
    report = {"series_id": "test", "episode": "e001", "steps": [
        {"worker": "render", "status": "DONE_DRAFT"},
        {"worker": "distribution", "status": "BLOCKED"}]}
    monkeypatch.setattr(sr, "run", lambda *a, **k: report)
    monkeypatch.setattr(sys, "argv", ["showrunner.py", "--command", "test", "--render-seconds", "-1"])
    assert sr.main() == 1
    assert "distribution: BLOCKED" in capsys.readouterr().out


def test_full_render_cli_requires_explicit_delivered_package(monkeypatch):
    report = {"series_id": "test", "episode": "e001", "steps": [
        {"worker": "render", "status": "DONE_DRAFT"}]}
    monkeypatch.setattr(sr, "run", lambda *a, **k: report)
    monkeypatch.setattr(sys, "argv", ["showrunner.py", "--command", "test", "--render-seconds", "-1"])
    assert sr.main() == 1
    report["steps"].append({"worker": "distribution", "status": "DONE_DRAFT"})
    assert sr.main() == 1
    report["steps"].append({"worker": "qa(video)", "status": "PASS"})
    assert sr.main() == 0
    report["steps"][0]["status"] = "BLOCKED"
    assert sr.main() == 1


def test_preview_cli_keeps_diagnostic_exit_behavior(monkeypatch):
    report = {"series_id": "test", "episode": "e001", "steps": [
        {"worker": "distribution", "status": "BLOCKED"}]}
    monkeypatch.setattr(sr, "run", lambda *a, **k: report)
    monkeypatch.setattr(sys, "argv", ["showrunner.py", "--command", "test", "--render-seconds", "12"])
    assert sr.main() in (None, 0)


def test_full_render_skips_visual_workers_when_voice_fails(monkeypatch, tmp_path):
    from test_writers_room import good_beats

    sheet = {"beats": good_beats(0, 30)}
    monkeypatch.setattr(sr, "director_make_bible", lambda *a: BIBLE_RAW)
    monkeypatch.setattr(wr, "run", lambda *a, **k: (sheet, [{"score": 0, "validator_errors": []}]))
    monkeypatch.setattr(sr.vw, "run", lambda *a, **k: {"status": "NEEDS_REVISION", "lines": 0, "problems": ["missing model"]})
    def unexpected(*a, **k):
        raise AssertionError("visual worker ran after failed voice")
    for worker in (sr.aw, sr.cw, sr.rw):
        monkeypatch.setattr(worker, "run", unexpected)
    report = sr.run("yeni fikir", None, 30, str(tmp_path), render_seconds=-1)
    steps = {step["worker"]: step for step in report["steps"]}
    assert "edit(animatic)" not in steps and "character_model" not in steps
    assert steps["render"]["status"] == steps["distribution"]["status"] == "BLOCKED"
    assert not list(tmp_path.rglob("film.mp4"))


def _full_story_fixture(*, flat=False):
    from test_writers_room import good_beats
    beats = good_beats(0, 30) + good_beats(30, 60)
    actions = [
        "A parkta sarı bir uçurtma ve bulut desenini fark eder.",
        "B yürüyüşe çıkan ördeklere el sallar.",
        "A uzaktaki salıncağa doğru iki adım yürür.",
        "B başını kaldırır ve bir rüzgâr sesi duyar.",
        "A şaşkınlıkla geri çekilir ve B'ye bakar.",
        "B ellerini açıp gülümser.",
        "A sarı şapkayı gölgede görünce eğilir.",
        "B bulut desenli uçurtmayı görünce göz kırpar.",
    ]
    dialogue = [
        "a: Şu desene bak! | b: Ben de gördüm.",
        "a: Nereye gidiyorlar? | b: Göle doğru.",
        "a: Buradan dönelim. | b: Olur, geliyorum.",
        "a: Bu ses ne? | b: Galiba rüzgâr.",
        "a: Bir an korktum. | b: Yanındayım.",
        "a: Ah, geçti. | b: Hadi elimi tut.",
        "a: Boncuğu gördün mü? | b: Yok, şapka var!",
        "a: Demek oradaymış. | b: Birlikte gördük!",
    ]
    for i, b in enumerate(beats):
        b.update(action=actions[i], dialogue=dialogue[i])
        b["emotion"] = {"valence": .6 if flat else (.15 if i == 4 else .75),
                        "arousal": .8 if i == 4 else .35, "intensity": .5}
    return {"title": "Bulut deseni", "logline": "VERIFIED_STORY_FACT", "total_seconds": 60, "beats": beats}


def test_story_failure_blocks_full_render_even_with_passing_voice(monkeypatch, tmp_path):
    sheet = _full_story_fixture(flat=True)
    assert sr.validate(sheet, BIBLE_RAW, 60)[0] == []
    assert wr.quality_check(sheet["beats"], BIBLE_RAW)[0]["failed"] == ["duygu_egrisi"]
    monkeypatch.delenv("AHOS_WRITER_STRUCTURED_JSON", raising=False)
    monkeypatch.setattr(sr, "director_make_bible", lambda *a: BIBLE_RAW)
    # A high writer score cannot replace the independent verdict on its actual selected draft.
    monkeypatch.setattr(wr, "run", lambda *a, **k: (sheet, [{"score": 99, "validator_errors": []}]))
    monkeypatch.setattr(sr.vw, "run", lambda *a, **k: {"status": "PASSED", "lines": 16, "problems": []})
    called = []
    for worker in (sr.aw, sr.cw, sr.rw):
        monkeypatch.setattr(worker, "run", lambda *a, **k: called.append(a) or {"status": "BLOCKED"})
    report = sr.run("kalite testi", None, 60, str(tmp_path), render_seconds=-1)
    steps = {step["worker"]: step for step in report["steps"]}
    assert steps["voice+lipsync"]["status"] == "DONE_DRAFT"
    assert steps["qa"]["errors"] == 0 and steps["qa"]["story_failed"] == ["duygu_egrisi"]
    assert steps["render"]["status"] == steps["distribution"]["status"] == "BLOCKED"
    assert not called and not list(tmp_path.rglob("film.mp4"))


def test_blocked_attempt_facts_never_enter_next_writer_input(monkeypatch, tmp_path):
    from copy import deepcopy
    from pathlib import Path
    sheet = _full_story_fixture()
    assert wr.quality_check(sheet["beats"], BIBLE_RAW)[0]["verdict"] == "OLCULEBILIR_ESIKLER_GECTI"
    drafts = [deepcopy(sheet), deepcopy(sheet)]
    drafts[0]["logline"] = "DRAFT_ONLY_LOGLINE"
    drafts[0]["beats"][-1]["action"] += " DRAFT_ONLY_ENDING"
    writer_input = []
    def writer(bible, idea, *a):
        writer_input.append(idea)
        return drafts[len(writer_input)-1], [{"score": 85, "validator_errors": []}]
    monkeypatch.delenv("AHOS_WRITER_STRUCTURED_JSON", raising=False)
    monkeypatch.setattr(sr, "director_make_bible", lambda *a: BIBLE_RAW)
    monkeypatch.setattr(wr, "run", writer)
    monkeypatch.setattr(sr.vw, "run", lambda *a, **k: {"status": "NEEDS_REVISION", "lines": 0, "problems": ["missing"]})
    first = sr.run("ilk konu", None, 60, str(tmp_path), render_seconds=-1)
    second = sr.run("bağımsız ikinci konu", first["series_id"], 60, str(tmp_path), render_seconds=-1)
    assert [first["episode"], second["episode"]] == ["e001", "e002"]
    assert writer_input[1] == "bağımsız ikinci konu"
    sdir = Path(tmp_path, first["series_id"])
    bible = json.loads((sdir / "series-bible.json").read_text(encoding="utf-8"))
    memory = sr.sm.load(sdir)
    assert not bible["continuity"]["episodes"] and not bible["continuity"]["running_facts"]
    assert not memory["episodes"] and not memory["threads"] and not memory["objects"]
    assert "DRAFT_ONLY_LOGLINE" in (sdir / "episodes/e001/beat_sheet.json").read_text(encoding="utf-8")


def test_only_completed_draft_enters_continuity_and_recording_is_idempotent(monkeypatch, tmp_path):
    from copy import deepcopy
    from pathlib import Path
    sheet = _full_story_fixture()
    recorded = []
    def writer(bible, idea, *a):
        recorded.append(idea)
        return deepcopy(sheet), [{"score": 90, "validator_errors": []}]
    monkeypatch.delenv("AHOS_WRITER_STRUCTURED_JSON", raising=False)
    monkeypatch.setattr(sr, "director_make_bible", lambda *a: BIBLE_RAW)
    monkeypatch.setattr(wr, "run", writer)
    monkeypatch.setattr(sr.vw, "run", lambda *a: {"status": "PASSED", "lines": 16, "problems": []})
    monkeypatch.setattr(sr.aw, "run", lambda *a: {"status": "PASSED", "duration_s": 60, "voiced_lines": 16})
    monkeypatch.setattr(sr.cw, "run", lambda *a, **k: {"status": "PASSED", "characters": [], "approximations": []})
    monkeypatch.setattr(sr.rw, "run", lambda *a: {"status": "PASSED", "frames": 720, "clip": "fake fixture"})
    monkeypatch.setattr(sr.vqa, "check", lambda *a: {"verdict": "PASS", "problems": []})
    monkeypatch.setattr(sr.dw, "run", lambda *a: {"status": "PASSED", "problems": []})
    first = sr.run("ilk konu", None, 60, str(tmp_path), render_seconds=-1)
    assert any(step["status"] == "RECORDED_TECHNICAL_DRAFT" for step in first["steps"])
    sdir = Path(tmp_path, first["series_id"])
    bp = sdir / "series-bible.json"
    bible = json.loads(bp.read_text(encoding="utf-8"))
    sr._record_completed_draft(sdir, bp, bible, first["episode"], sheet)
    memory = sr.sm.load(sdir)
    assert [ep["id"] for ep in memory["episodes"]] == ["e001"]
    assert memory["objects"]["kite"] == ["e001"]
    assert [fact for fact in bible["continuity"]["running_facts"] if "VERIFIED_STORY_FACT" in fact] == ["e001: VERIFIED_STORY_FACT"]
    sr.run("ikinci konu", first["series_id"], 60, str(tmp_path), render_seconds=0)
    assert "VERIFIED_STORY_FACT" in recorded[1]
    assert len(sr.sm.load(sdir)["episodes"]) == 1
