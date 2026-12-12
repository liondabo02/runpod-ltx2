import io, json, os, sys, tempfile, unittest
from unittest.mock import patch
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import writers_room as wr
from validate_beat_sheet import validate

BIBLE = {"series_id": "t", "title": "T", "age_band": "2-5",
         "characters": [{"id": "a"}, {"id": "b"}], "locations": [{"id": "park"}]}


def good_beats(t0, t1):
    out, t, i = [], t0, 0
    while t < t1:
        e = min(t + 8, t1)
        out.append({"t_start": t, "t_end": e, "scene_id": "s", "location": "park", "characters": ["a", "b"],
                    "action": f"eylem {t} yeni olay {i}", "dialogue": f"merhaba {i} arkadaş nasılsın", "emotion": {"valence": .5, "arousal": .5, "intensity": .5},
                    "camera": "orta", "sound": "müzik"})
        t, i = e, i + 1
    return out


BIBLE2 = {"characters": [{"id": "pelin", "name": "Pelin"}, {"id": "tosun", "name": "Tosun"}]}


class Fake:
    def __init__(self): self.calls = 0
    def __call__(self, system, user, temperature=0.7):
        self.calls += 1
        if "dil editörü" in system:
            return user.split("aynı yapıda döndür: ", 1)[1]
        if "eleştirmen" in system:
            return json.dumps({"scores": {"merak": 18, "yas_uygunluk": 18, "kimlik_surekliligi": 18,
                                          "eylem_cesitliligi": 13, "ses_duygu": 13, "guvenlik": 10}, "findings": []})
        if "Toplam" in user:
            return json.dumps({"title": "T", "logline": "L", "acts": [{"act": i} for i in range(1, 7)]})
        import re
        m = re.search(r"Zaman aralığı: (\d+)-(\d+)", user)
        return json.dumps({"beats": good_beats(int(m.group(1)), int(m.group(2)))})


class Flaky(Fake):
    def __call__(self, system, user, temperature=0.7):
        self.calls += 1
        if self.calls % 3 == 1:
            return "üzgünüm, JSON veremem"
        return Fake.__call__(self, system, user, temperature)


class T(unittest.TestCase):
    def setUp(self):
        self._ll, self._sl = wr.llm_call, wr.time.sleep

    def tearDown(self):
        wr.llm_call, wr.time.sleep = self._ll, self._sl

    def test_survives_garbage_responses(self):
        wr.time.sleep = lambda *_: None
        wr.llm_call = Flaky()
        with tempfile.TemporaryDirectory() as d:
            sheet, hist = wr.run(BIBLE, "fikir", 480, d)
            self.assertTrue(os.path.exists(os.path.join(d, "beat_sheet.json")))
            self.assertEqual(hist[-1]["validator_errors"], [])

    def test_structured_act_request_constrains_known_ids_and_count(self):
        seen = []
        def response(req, **_):
            payload = json.loads(req.data)
            seen.append(payload)
            body = {"choices": [{"finish_reason": "stop",
                                 "message": {"content": json.dumps({"beats": good_beats(0, 30)})}}]}
            return io.BytesIO(json.dumps(body).encode())
        with patch.dict(os.environ, {"AHOS_WRITER_STRUCTURED_JSON": "1",
                                     "AHOS_LLM_BASE": "http://127.0.0.1:20129/v1",
                                     "AHOS_LLM_MODEL": "test-local"}), patch.object(wr.urllib.request, "urlopen", response):
            out = wr.write_act(BIBLE, {"acts": [{}], "_brief": "Uçurtma ağaca takılır."}, 1, 0, 30)
        self.assertEqual(len(out), 4)
        self.assertIn("Uçurtma ağaca takılır.", seen[0]["messages"][-1]["content"])
        self.assertLess(seen[0]["max_tokens"], 2000)
        arr = seen[0]["response_format"]["json_schema"]["schema"]["properties"]["beats"]
        self.assertEqual(arr["minItems"], arr["maxItems"])
        self.assertEqual(arr["minItems"], 4)
        self.assertEqual(arr["items"]["properties"]["location"]["enum"], ["park"])
        self.assertEqual(arr["items"]["properties"]["characters"]["items"]["enum"], ["a", "b"])

    def test_local_short_writer_uses_real_handoff_inside_and_across_acts(self):
        outline = {"acts": [{"summary": "first plan"}, {"summary": "second plan"}]}
        calls = []
        def writer(bible, outline, i, a, b, notes, tail, *, segment):
            k = len(calls)
            calls.append((i, a, b, tail, segment))
            beats = good_beats(a, b)
            self.assertEqual(len(beats), 2)
            beats[-1]["action"] = f"Real action {k}"
            return beats
        env = {"AHOS_WRITER_STRUCTURED_JSON": "1", "AHOS_LLM_BASE": "http://127.0.0.1:20275/v1"}
        with patch.dict(os.environ, env), patch.object(wr, "write_act", side_effect=writer):
            result = wr.build(BIBLE, outline, 60)
        self.assertEqual([x[:3] for x in calls], [(1, 0, 15), (1, 15, 30), (2, 30, 45), (2, 45, 60)])
        self.assertEqual([x[-1] for x in calls], [(0, 4, 2), (2, 4, 2), (0, 4, 2), (2, 4, 2)])
        for k in range(1, 4):
            self.assertIn(f"Real action {k-1}", calls[k][3])
        self.assertEqual(len(result), 8)
        self.assertEqual(result[0]["t_start"], 0)
        self.assertEqual(result[-1]["t_end"], 60)
        self.assertTrue(all(a["t_end"] == b["t_start"] for a, b in zip(result, result[1:])))

    def test_missing_scene_fails_closed_without_publishing_partial_act(self):
        outline = {"acts": [{}]}
        cache = {"acts": {}}
        env = {"AHOS_WRITER_STRUCTURED_JSON": "1", "AHOS_LLM_BASE": "http://localhost:20275/v1"}
        with patch.dict(os.environ, env), patch.object(wr, "write_act", side_effect=[good_beats(0, 15), []]), \
                tempfile.TemporaryDirectory() as out:
            with self.assertRaisesRegex(RuntimeError, "sahne sayısı geçersiz"):
                wr.build(BIBLE, outline, 30, cache=cache, out_dir=out)
        self.assertEqual(cache["acts"], {})

    def test_short_segments_are_scoped_to_simple_local_autonomous_writing(self):
        with patch.dict(os.environ, {"AHOS_WRITER_STRUCTURED_JSON": "1", "AHOS_LLM_BASE": "http://localhost:1234/v1"}):
            self.assertTrue(wr._short_local_segments(BIBLE, 60))
            self.assertFalse(wr._short_local_segments(BIBLE, 480))
            self.assertFalse(wr._short_local_segments(dict(BIBLE, production={"senaryo_detayi":"tam"}), 60))
            with patch.dict(wr.SOURCE, {"text":"owner source"}):
                self.assertFalse(wr._short_local_segments(BIBLE, 60))
        with patch.dict(os.environ, {"AHOS_WRITER_STRUCTURED_JSON": "1", "AHOS_LLM_BASE": "https://example.com/v1"}):
            self.assertFalse(wr._short_local_segments(BIBLE, 60))

    def test_structured_truncation_not_accepted_as_partial_script(self):
        def response(*_a, **_kw):
            body = {"choices": [{"finish_reason": "length",
                                 "message": {"content": '{"beats": []}'}}]}
            return io.BytesIO(json.dumps(body).encode())
        with patch.dict(os.environ, {"AHOS_WRITER_STRUCTURED_JSON": "1",
                                     "AHOS_LLM_BASE": "http://127.0.0.1:20129/v1",
                                     "AHOS_LLM_MODEL": "test-local"}), patch.object(wr.urllib.request, "urlopen", response):
            wr.time.sleep = lambda *_: None
            with self.assertRaisesRegex(RuntimeError, "token sınırında kesildi"):
                wr.llm_json("system", "prompt", need=["beats"], tries=1)

    def test_draft_survives_critic_interruption(self):
        class Interrupted(BaseException):
            pass
        def critic(*_):
            raise Interrupted()
        wr.llm_call = Fake()
        with tempfile.TemporaryDirectory() as d, patch.object(wr, "critique", critic):
            with self.assertRaises(Interrupted):
                wr.run(BIBLE, "fikir", 480, d)
            with open(os.path.join(d, "beat_sheet.json"), encoding="utf-8") as f:
                sheet = json.load(f)
            with open(os.path.join(d, "writers_room_report.json"), encoding="utf-8") as f:
                report = json.load(f)
        self.assertEqual(sheet["status"], "DRAFT_FOR_OWNER_APPROVAL")
        self.assertEqual(report["history"][0]["critic"], "PENDING")
        self.assertEqual(report["final_validator_errors"], [])
        self.assertIsNone(report["final_score"])

    def test_targeted_repair_reuses_other_acts_at_rounded_cuts(self):
        outline = {"acts": [{"summary": "plan only"} for _ in range(3)]}
        initial = good_beats(0, 21) + good_beats(21, 41) + good_beats(41, 62)
        initial[2]["action"] = "The actual end of the first act"
        initial[6]["action"] = "The actual start of the next act"
        seen = []
        def writer(bible, outline, i, t0, t1, notes, tail):
            seen.append((i, t0, t1, notes, tail))
            res = good_beats(t0, t1)
            res[0]["action"] = "The scene was repaired"
            return res
        with patch.object(wr, "write_act", writer):
            result = wr.build(BIBLE, outline, 62, {2: [{"issue": "repair"}]}, previous_beats=initial)
        self.assertEqual(len(seen), 1)
        i, t0, t1, notes, tail = seen[0]
        self.assertEqual((i, t0, t1), (2, 21, 41))
        self.assertIn(initial[2]["action"], tail)
        self.assertEqual(notes[1]["next_act_opener"]["action"], initial[6]["action"])
        self.assertEqual(notes[2]["current_act"], initial[3:6])
        self.assertEqual(result[:3], initial[:3])
        self.assertEqual(result[6:], initial[6:])
        self.assertEqual(result[3]["action"], "The scene was repaired")

    def test_repair_routes_real_validator_error_and_flat_curve_to_later_act(self):
        initial = good_beats(0, 30) + good_beats(30, 60)
        q, f = wr.quality_check(initial, BIBLE)
        self.assertIn("duygu_egrisi", q["failed"])
        f = [x for x in f if x["issue"].startswith("KALITE duygu_egrisi:")]
        notes = wr._revision_notes({"findings": []}, ["beat[5]: invalid cast"], f, initial, 60, 2)
        self.assertEqual(set(notes), {2})
        self.assertEqual([x["beat"] for x in notes[2]], [4, 5])
        self.assertIn("Yalnız sayıları değiştirme", notes[2][0]["issue"])

    def test_compact_emotion_repair_only_edits_one_beat_and_keeps_production_fields(self):
        initial = good_beats(0, 30) + good_beats(30, 60)
        initial[4].update(dialogue="a: Dur! | b: Ne oldu?", camera="yakın", scene_id="shot05")
        result = {"action": "A geri çekilir, B yere düşen yaprağı işaret eder.",
                  "emotion": {"valence": -.4, "arousal": .8, "intensity": .5}}
        notes = wr._revision_notes({}, [], [{"beat": 0, "issue": "KALITE duygu_egrisi: düz"}], initial, 60, 2)
        with patch.object(wr, "llm_json", return_value=result) as model, patch.object(wr, "write_act") as full, \
                patch.object(wr, "_emotion_repair_blockers", return_value=[]) as guard:
            revised = wr.build(BIBLE, {"acts": [{}, {}]}, 60, notes, previous_beats=initial)
        full.assert_not_called()
        guard.assert_called_once()
        self.assertEqual(model.call_args.kwargs["tries"], 1)
        self.assertLessEqual(model.call_args.kwargs["max_tokens"], 180)
        self.assertEqual(revised[:4], initial[:4])
        self.assertEqual(revised[5:], initial[5:])
        self.assertEqual(revised[4], dict(initial[4], **result))
        self.assertEqual(initial[4]["dialogue"], "a: Dur! | b: Ne oldu?")

    def test_compact_emotion_repair_rejects_dialogue_in_action_and_unplayed_numbers(self):
        initial = good_beats(0, 8)
        initial[0]["dialogue"] = "a: Ne oldu?"
        good = {"action": "A geri çekilir.", "emotion": {"valence": -.4, "arousal": .8, "intensity": .5}}
        for bad in [dict(good, action="b: Ah!"), dict(good, action=initial[0]["action"]),
                    dict(good, emotion=dict(good["emotion"], arousal=12)),
                    dict(good, emotion=dict(good["emotion"], arousal=float("nan")))]:
            with self.subTest(bad=bad), patch.object(wr, "llm_json", return_value=bad):
                with self.assertRaises(RuntimeError):
                    wr._repair_emotion_beat(initial, 0, "yaprak")

    def test_emotion_repair_rejects_trade_between_passing_and_failing_measures(self):
        before = good_beats(0, 30) + good_beats(30, 60)
        after = [dict(b) for b in before]
        after[4]["emotion"] = {"valence": -.1, "arousal": .6, "intensity": .5}
        def criteria(e, callback):
            return {"criteria": {"duygu_egrisi": {"status": e}, "bag_kurma": {"status": callback}}}, []
        for result in ("KALDI", "OLCULEMEDI"):
            with patch.object(wr, "quality_check", side_effect=[criteria("KALDI", "GECTI"), criteria("GECTI", result)]):
                self.assertEqual(wr._emotion_repair_blockers(before, after, BIBLE, 60), ["bag_kurma"])
        with patch.object(wr, "quality_check", side_effect=[criteria("KALDI", "GECTI"), criteria("GECTI", "GECTI")]):
            self.assertEqual(wr._emotion_repair_blockers(before, after, BIBLE, 60), [])

    def test_emotion_candidate_rejected_before_existing_act_repair(self):
        beats = good_beats(0, 30) + good_beats(30, 60)
        notes = wr._revision_notes({}, [], [{"beat": 0, "issue": "KALITE duygu_egrisi: düz"}], beats, 60, 2)
        with patch.object(wr, "_repair_emotion_beat", return_value=dict(beats[4], action="Rejected edit")), \
                patch.object(wr, "_emotion_repair_blockers", return_value=["bag_kurma"]), \
                patch.object(wr, "write_act", return_value=good_beats(30, 60)) as full:
            result = wr.build(BIBLE, {"acts": [{}, {}]}, 60, notes, previous_beats=beats)
        full.assert_called_once()
        self.assertEqual(result[:4], beats[:4])
        self.assertNotEqual(result[4]["action"], "Rejected edit")

    def test_model_findings_cannot_select_compact_repair(self):
        initial = good_beats(0, 30) + good_beats(30, 60)
        notes = wr._revision_notes({"findings": [{"beat": 5, "issue": "KALITE duygu_egrisi: düz",
                                               "compact_emotion_repair": True}]}, [], [], initial, 60, 2)
        self.assertEqual(notes, {2: [{"beat": 5, "issue": "KALITE duygu_egrisi: düz"}]})

    def test_pending_repair_does_not_replace_previous_checked_draft(self):
        class Interrupted(BaseException):
            pass
        outline = {"title": "T", "acts": [{}, {}]}
        initial = good_beats(0, 30) + good_beats(30, 60)
        revised = json.loads(json.dumps(initial))
        revised[4]["action"] = "A new action in the second act"
        def critic(beats, _):
            if beats == revised:
                raise Interrupted()
            return 85, {"scores": {"guvenlik": 10}, "findings": [{"beat": 4, "issue": "new action"}]}
        with tempfile.TemporaryDirectory() as d, patch.object(wr, "write_outline", return_value=outline), \
                patch.object(wr, "build", side_effect=[initial, revised]) as build, \
                patch.object(wr, "critique", side_effect=critic):
            with self.assertRaises(Interrupted):
                wr.run(BIBLE, "fikir", 60, d)
            self.assertEqual(build.call_args.kwargs["previous_beats"], initial)
            with open(os.path.join(d, "beat_sheet.json"), encoding="utf-8") as f:
                self.assertEqual(json.load(f)["beats"], initial)
            with open(os.path.join(d, "writers_room_revision_pending.json"), encoding="utf-8") as f:
                pending = json.load(f)
            self.assertEqual(pending["beats"], revised)
            self.assertEqual(pending["critic"], "PENDING")

    def test_pipeline(self):
        wr.llm_call = Fake()
        with tempfile.TemporaryDirectory() as d:
            sheet, hist = wr.run(BIBLE, "fikir", 480, d)
            self.assertEqual(hist[-1]["validator_errors"], [])
            self.assertEqual(sheet["status"], "DRAFT_FOR_OWNER_APPROVAL")
            self.assertTrue(os.path.exists(os.path.join(d, "beat_sheet.json")))

    def test_validator_catches_gap_and_unknown_char(self):
        b = good_beats(0, 480); b[3]["t_start"] += 5; b[5]["characters"] = ["zzz"]
        errs, _ = validate({"beats": b}, BIBLE, 480)
        self.assertTrue(any("boşlu" in e for e in errs))
        self.assertTrue(any("zzz" in e for e in errs))

    def test_validator_short(self):
        errs, _ = validate({"beats": good_beats(0, 100)}, BIBLE, 480)
        self.assertTrue(any("hedef" in e for e in errs))

    def test_safety_requires_note(self):
        b = good_beats(0, 480); b[0]["action"] = "Kaan ipi tutuyor"
        errs, warns = validate({"beats": b}, BIBLE, 480)
        self.assertTrue(any("safety_note" in e for e in errs))

    def test_normalize_fixes_times(self):
        bad = [{"t_start": 0, "t_end": 30, "action": "a"}, {"t_start": 0, "t_end": 3, "action": "b"}, {"action": "c"}]
        out = wr.normalize_act(bad, 80, 120, 2, "park", {"park"})
        self.assertEqual(out[0]["t_start"], 80.0); self.assertEqual(out[-1]["t_end"], 120.0)
        for a, b in zip(out, out[1:]): self.assertEqual(a["t_end"], b["t_start"])
        self.assertTrue(all(x["scene_id"] and x["sound"] and x["location"] == "park" for x in out))

    def test_silent_is_error(self):
        b = good_beats(0, 480)
        for x in b: x["dialogue"] = ""
        errs, _ = validate({"beats": b}, BIBLE, 480)
        self.assertTrue(any("diyalog çok az" in e for e in errs))

    def test_near_duplicate_action(self):
        b = good_beats(0, 480); b[2]["action"] = b[1]["action"] + " ve"
        errs, _ = validate({"beats": b}, BIBLE, 480)
        self.assertTrue(any("tekrar" in e or "aynı eylem" in e for e in errs))

    def test_fix_names_and_empty_chars(self):
        b = [{"action": "Pelin ve Tosan koşar", "dialogue": "Tosan: Hadi! tosan küçük"}]
        n = wr.fix_names(b, BIBLE2)
        self.assertEqual(b[0]["action"], "Pelin ve Tosun koşar"); self.assertEqual(b[0]["dialogue"], "Tosun: Hadi! tosan küçük"); self.assertGreaterEqual(n, 2)
        g = [{"action": "Gelin buraya! Pelin geldi", "dialogue": ""}]; wr.fix_names(g, BIBLE2)
        self.assertEqual(g[0]["action"], "Gelin buraya! Pelin geldi")   # gerçek kelime bozulmamalı
        bb = good_beats(0, 480); bb[-1]["characters"] = []
        errs, _ = validate({"beats": bb}, BIBLE, 480)
        self.assertFalse(any("characters" in e for e in errs))

    def test_proofread_keeps_structure(self):
        beats = good_beats(0, 40)
        beats[0]["dialogue"] = "a: Ben de biliyor mıyım? | b: 2 taş var."
        beats[0]["choreo"] = {"objects": [{"prop": "stone", "track": [{"t": 0, "holder": "b"}]}]}
        before = json.loads(json.dumps(beats))
        def llm(system, user, temperature=0.7):
            return json.dumps({"lines": [{"i": 1, "text": "3 taş var."},
                                         {"i": 0, "text": "Ben nereden bileyim?"}]})
        wr.llm_call = llm; wr.time.sleep = lambda *_: None
        self.assertEqual(wr.proofread(beats), 1)
        self.assertEqual(beats[0]["dialogue"], "a: Ben nereden bileyim? | b: 2 taş var.")
        before[0]["dialogue"] = beats[0]["dialogue"]
        self.assertEqual(before, beats)

    def test_proofread_rejects_missing_duplicate_and_forged_speakers(self):
        original = "a: Merhaba arkadaş! | b: Selam arkadaş!"
        for lines in (
            [{"i": 0, "text": "Selam dostum!"}],
            [{"i": 0, "text": "Selam dostum!"}, {"i": 0, "text": "Selam dostum!"}],
            [{"i": 0, "text": "c: Selam dostum!"}, {"i": 1, "text": "Selam arkadaş!"}],
            [{"i": 0, "text": "Sana kocaman selam olsun!"}, {"i": 1, "text": "Selam arkadaş!"}],
        ):
            wr.llm_call = lambda *a, **k: json.dumps({"lines": lines})
            beats = [{"dialogue": original}]
            self.assertEqual(wr.proofread(beats), 0)
            self.assertEqual(beats[0]["dialogue"], original)

    def test_run_reports_unapproved_suggestions_without_replacing_production_dialogue(self):
        def edit(beats, **_):
            beats[0]["dialogue"] = "suggested copy"
            return 1
        wr.llm_call = Fake()
        with tempfile.TemporaryDirectory() as d, patch.object(wr, "proofread", edit):
            sheet, _ = wr.run(BIBLE, "fikir", 480, d)
            with open(os.path.join(d, "dialogue_review.json"), encoding="utf-8") as f:
                review = json.load(f)
        self.assertNotEqual(sheet["beats"][0]["dialogue"], "suggested copy")
        self.assertEqual(review["status"], "REVIEW_REQUIRED")
        self.assertEqual(review["changes"][0]["after"], "suggested copy")

    def test_repeat_action(self):
        b = good_beats(0, 480); b[1]["action"] = b[0]["action"]; b[1]["dialogue"] = "x y z"
        errs, _ = validate({"beats": b}, BIBLE, 480)
        self.assertTrue(any("aynı eylem" in e for e in errs))


if __name__ == "__main__":
    unittest.main()
