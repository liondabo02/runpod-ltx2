"""Teslim paketi (fail-closed): gerçek ffmpeg videosu ve video denetimiyle; zincirdeki her halka bilerek bozulur.
İki sentetik proje (iki dil). Ağ ve model yok."""
import hashlib
import json
import os
import shutil
import subprocess

import pytest

import test_pose_jumps as pj          # noqa: F401  (sys.path ayarı)
import clip_cache
import request_intake
import delivery_worker as dw
import render_worker as rw
from test_chunked_render import _mk_clip, _runner_factory  # noqa: F401

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg yok")

PROJECTS = {"tr": (("su", "ata"), "Bak, bir uçurtma!", "Kuyruğu kopmuş.", "Hadi bağlayalım.", "de"),
            "en": (("max", "ivy"), "Look at this whistle!", "Does it work?", "Shake it harder.", "es")}


def film(path, seconds):
    """Hareketli, sesli, 1280x720 gerçek video."""
    subprocess.run([shutil.which("ffmpeg"), "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=12:duration=%s" % seconds,
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=%s" % seconds, "-shortest", "-pix_fmt", "yuv420p", "-c:v", "libx264",
                    "-preset", "ultrafast", "-c:a", "aac", str(path)], check=True)


@pytest.fixture(scope="module")
def master(tmp_path_factory):
    p = tmp_path_factory.mktemp("film") / "m.mp4"
    film(p, 8)
    return p


def _w(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def record_render(series, ep, name="render_manifest.json", **over):
    clip = ep / "render" / "episode_0_8.mp4"
    man = dict({"status": "PASSED", "clip": str(clip), "t0": 0.0, "t1": 8.0, "draft": False, "clip_sha256": clip_cache.file_sha(str(clip)),
                "content": clip_cache.content_state(str(ep), str(series))}, **over)
    _w(ep / "render" / name, man)


def project(root, master, code="tr"):
    ids, a, b, c, other = PROJECTS[code]
    series = root / "series" / code; ep = series / "episodes" / "e001"
    bible = {"id": code, "characters": [{"id": i, "name": i.title()} for i in ids]}
    beats = [{"t_start": 0.0, "t_end": 4.0, "characters": list(ids), "dialogue": "%s: %s | %s: %s" % (ids[0], a, ids[1], b)},
             {"t_start": 4.0, "t_end": 8.0, "characters": list(ids), "dialogue": "%s: %s" % (ids[0], c)}]
    _w(series / "series-bible.json", bible)
    _w(series / "locations.json", {})
    _w(series / "assets" / "character_plan.json", {"characters": []})
    sheet = {"total_seconds": 8.0, "beats": beats}
    request_intake.stamp(str(ep), sheet, request_intake.record(str(ep), "%s deneme bölümü" % code, 8.0, series_id=code))
    items = [{"beat": 0, "char": ids[0], "text": a, "duration_s": 1.5, "mouth_cues": 5},
             {"beat": 0, "char": ids[1], "text": b, "duration_s": 1.2, "mouth_cues": 4},
             {"beat": 1, "char": ids[0], "text": c, "duration_s": 1.4, "mouth_cues": 4}]
    _w(ep / "voice_manifest.json", {"status": "PASSED", "items": items, "tts_engine": "x", "licence_status": "review_required"})
    _w(ep / "quality_report.json", {"verdict": "PASS"})
    (ep / "animatic.mp4").write_bytes(b"x")
    _w(ep / "animatic_manifest.json", {"status": "PASSED"})
    (ep / "audio").mkdir(parents=True, exist_ok=True)
    (ep / "audio" / "bed.wav").write_bytes(b"RIFF")
    sha = hashlib.sha1((ep / "beat_sheet.json").read_bytes()).hexdigest()
    _w(ep / "audio" / "music_manifest.json", {"status": "PASSED", "sheet_sha": sha, "seconds": 8.0})
    _w(ep / "audio" / "sfx_cues.json", {"cues": []})
    (ep / "render" / "frames").mkdir(parents=True)
    shutil.copyfile(master, ep / "render" / "episode_0_8.mp4")
    record_render(series, ep)
    return series, ep, bible, other


def translate(ep, lang, **report):
    sheet = json.loads((ep / "beat_sheet.json").read_text(encoding="utf-8"))
    for bi, beat in enumerate(sheet["beats"]):
        beat["dialogue"] = " | ".join("%s: %s-%d-%d" % (part.split(":")[0].strip(), lang, bi, k) for k, part in enumerate(beat["dialogue"].split("|")))
    sheet["language"] = lang
    _w(ep / "lang" / lang / "beat_sheet.json", sheet)
    _w(ep / "lang" / lang / "localisation_report.json", dict({"lang": lang, "status": "TEXT_ONLY", "untranslated": []}, **report))


@pytest.mark.parametrize("code", sorted(PROJECTS))
def test_a_complete_chain_produces_a_package_with_synced_subtitles(tmp_path, master, code):
    series, ep, bible, other = project(tmp_path, master, code)
    translate(ep, other)
    man = dw.run(str(ep), bible, str(series))                       # video denetimi gerçek (ffprobe / ffmpeg)
    assert man["status"] == "PASSED", man["problems"]
    assert man["owner_approval"] == "BEKLIYOR" and man["published"] is False and man["voice_licence"]["publish_cleared"] is False
    names = {f["file"] for f in man["files"]}
    assert names == {"film.mp4", "altyazi_tr.srt", "altyazi_%s.srt" % other}
    for f in man["files"]:
        assert hashlib.sha256((ep / "delivery" / f["file"]).read_bytes()).hexdigest() == f["sha256"]
    src = (ep / "delivery" / "altyazi_tr.srt").read_text(encoding="utf-8")
    # render'ın ses yerleşimiyle aynı: vuruş başı + 0,2 sn; aynı vuruşta 0,3 sn arayla
    assert "00:00:00,200 --> 00:00:01,700" in src and "00:00:02,000 --> 00:00:03,200" in src and "00:00:04,200 --> 00:00:05,600" in src
    tr = (ep / "delivery" / ("altyazi_%s.srt" % other)).read_text(encoding="utf-8")
    assert "00:00:02,000 --> 00:00:03,200\n%s-0-1" % other in tr
    assert man["languages"][0]["dubbed_video"] is False
    from production_formula import stage_status
    assert {s["id"]: s["durum"] for s in stage_status(str(ep), str(series))}["teslim"] == "VAR"


def good_qa(_clip, _seconds):
    return {"verdict": "PASS", "problems": []}


def edit_json(path, fn):
    d = json.loads(path.read_text(encoding="utf-8")); fn(d); _w(path, d)


BREAKS = {
    "ANA_VIDEO_YOK": lambda s, e: os.remove(e / "render" / "render_manifest.json"),
    "ANA_VIDEO_KISMI": lambda s, e: record_render(s, e, t1=4.0),
    "ANA_VIDEO_TASLAK": lambda s, e: record_render(s, e, draft=True),
    "ANA_VIDEO_KAYITSIZ": lambda s, e: record_render(s, e, content=None),
    "ANA_VIDEO_DEGISMIS": lambda s, e: (e / "render" / "episode_0_8.mp4").write_bytes(b"baska"),
    "ANA_VIDEO_ESKI": lambda s, e: edit_json(e / "voice_manifest.json", lambda d: d.update(note="yeni ses")),
    "ASAMA_YOK": lambda s, e: os.remove(e / "animatic.mp4"),
    "ASAMA_HATALI": lambda s, e: edit_json(e / "audio" / "music_manifest.json", lambda d: d.update(status="NEEDS_REVISION")),
    "SENARYO_DENETIMI": lambda s, e: _w(e / "quality_report.json", {"verdict": "NEEDS_REVISION"}),
    "MUZIK_SURESI": lambda s, e: edit_json(e / "audio" / "music_manifest.json", lambda d: d.update(seconds=30.0)),
    "ALTYAZI": lambda s, e: (edit_json(e / "voice_manifest.json", lambda d: d["items"][2].update(duration_s=6.0)), record_render(s, e)),
}


@pytest.mark.parametrize("code_", sorted(BREAKS))
def test_each_broken_link_blocks_and_removes_the_previous_package(tmp_path, master, code_):
    series, ep, bible, _ = project(tmp_path, master)
    assert dw.run(str(ep), bible, str(series), qa=good_qa)["status"] == "PASSED"
    BREAKS[code_](series, ep)
    man = dw.run(str(ep), bible, str(series), qa=good_qa)
    assert man["status"] == "BLOCKED" and any(p.startswith(code_) for p in man["problems"]), man["problems"]
    assert sorted(os.listdir(ep / "delivery")) == ["manifest.json"]          # eski film 'hazır' görünmez
    assert json.loads((ep / "delivery" / "manifest.json").read_text(encoding="utf-8"))["status"] == "BLOCKED"


def test_a_failing_or_crashing_video_check_blocks(tmp_path, master):
    series, ep, bible, _ = project(tmp_path, master)
    man = dw.run(str(ep), bible, str(series), qa=lambda *a: {"verdict": "NEEDS_REVISION", "problems": ["ses akışı yok"]})
    assert any("VIDEO_DENETIMI" in p and "ses akışı yok" in p for p in man["problems"])

    def boom(*a):
        raise OSError("ffprobe yok")
    assert any("VIDEO_DENETIMI: ERROR" in p for p in dw.run(str(ep), bible, str(series), qa=boom)["problems"])


def test_half_or_outdated_translations_get_no_subtitle(tmp_path, master):
    series, ep, bible, _ = project(tmp_path, master)
    translate(ep, "de", untranslated=[1])
    translate(ep, "es")
    edit_json(ep / "lang" / "es" / "beat_sheet.json", lambda d: d["beats"][1].update(t_start=3.0))
    man = dw.run(str(ep), bible, str(series), qa=good_qa)
    assert man["status"] == "PASSED", man["problems"]
    assert {f["file"] for f in man["files"]} == {"film.mp4", "altyazi_tr.srt"}
    assert all(r["subtitle"] is None and r["why"] for r in man["languages"])


def test_chunked_render_writes_a_whole_episode_record_and_a_failed_rerun_removes_it(tmp_path):
    series = tmp_path / "d"; ep = series / "episodes" / "e1"
    (ep).mkdir(parents=True); (series / "assets").mkdir()
    _w(ep / "beat_sheet.json", {"beats": [{"t_start": 0, "t_end": 4}]})
    out = rw.run_chunked(str(ep), {"id": "d"}, 0, 4, str(series), chunk_s=2, runner=_runner_factory([]), free_bytes=10 ** 12)
    assert out["status"] == "PASSED", out
    rec, problems = dw.find_master(str(ep), 4.0)
    assert not problems and rec["clip"].endswith("episode_0_4.mp4") and rec["t1"] == 4
    assert dw.master_problems(rec, str(ep), str(series))[1] == []
    _w(ep / "beat_sheet.json", {"beats": []})
    assert any(p.startswith("ANA_VIDEO_ESKI") for p in dw.master_problems(rec, str(ep), str(series))[1])
    bad = rw.run_chunked(str(ep), {"id": "d"}, 0, 4, str(series), chunk_s=2, runner=lambda *a: {"status": "BLOCKED", "error": "X"},
                         free_bytes=10 ** 12)
    assert bad["status"] == "BLOCKED" and not (ep / "render" / "episode_manifest.json").exists()


def test_skipping_the_staleness_check_is_caught(tmp_path, master, monkeypatch):
    """Bilerek bozma: içerik karşılaştırması kapatılırsa eski film yeni sesle birlikte teslim edilir."""
    series, ep, bible, _ = project(tmp_path, master)
    BREAKS["ANA_VIDEO_ESKI"](series, ep)
    state = json.loads((ep / "render" / "render_manifest.json").read_text(encoding="utf-8"))["content"]
    monkeypatch.setattr(clip_cache, "content_state", lambda *a: state)
    assert dw.run(str(ep), bible, str(series), qa=good_qa)["status"] == "PASSED"


def test_a_real_render_record_is_accepted_as_a_fresh_master(tmp_path):
    """Gerçek render işçisi (kare çizimi + ffmpeg): kaydı teslim işçisinin 'güncel ve tam' saydığı kayıttır; render kendi girdilerini bozmaz."""
    root = tmp_path / "p"; ep = root / "episodes" / "e1"; (root / "assets").mkdir(parents=True); ep.mkdir(parents=True)
    bible = {"id": "p", "characters": [{"id": "ela", "name": "ela", "age": 4}]}
    _w(root / "assets" / "ela.spec.json", {"height_m": 1.0, "hair_style": "bob"})
    _w(root / "locations.json", {}); _w(root / "series-bible.json", bible)
    _w(ep / "beat_sheet.json", {"beats": [{"t_start": 0, "t_end": 3, "scene_id": "S1", "shot_id": "p1", "location": "", "characters": ["ela"], "action": "",
                                           "camera": "orta", "choreo": {"motion": {"ela": {"kind": "idle", "x0": 0.0}}}}]})
    out = rw.run(str(ep), bible, 0, 3, str(root))
    assert out["status"] == "PASSED", out
    rec, problems = dw.find_master(str(ep), 3.0)
    assert not problems
    clip, bad = dw.master_problems(rec, str(ep), str(root))
    assert bad == [] and os.path.isfile(clip), bad


LONG = {"tr": "Dün akşam bahçede gördüğümüz o kocaman turuncu uçurtma sabah olunca ağacın en üst dalına takılmış kalmış, hem de kuyruğu kopmuş.",
        "en": "The enormous orange kite we saw in the garden yesterday evening is now stuck on the highest branch and its long tail is completely gone."}


@pytest.mark.parametrize("code", sorted(LONG))
def test_long_lines_become_two_line_screens_without_losing_or_retiming_the_dialogue(code):
    rows = [(1.0, 9.0, LONG[code]), (10.0, 11.5, "Kısa.")]
    shown = dw.screens(rows)
    first = shown[:-1]
    assert len(first) >= 2 and all(len(t.split("\n")) <= 2 and all(len(x) <= 42 for x in t.split("\n")) for _a, _z, t in first)
    assert " ".join(t.replace("\n", " ") for _a, _z, t in first) == LONG[code]                    # sözcük eksilmez, değişmez
    assert first[0][0] == 1.0 and first[-1][1] == 9.0                                              # replik süresi aynı
    assert all(abs(p[1] - n[0]) < 1e-9 and p[1] > p[0] for p, n in zip(first, first[1:]))
    assert shown[-1] == (10.0, 11.5, "Kısa.")
    rep = dw.reading_report(rows)
    assert rep["max_line_chars"] <= 42 and rep["long_lines"] == [] and rep["fast_screens"] == []


def test_too_fast_or_unbreakable_subtitles_are_reported_not_rewritten():
    word = "a" * 60
    rep = dw.reading_report([(0.0, 1.0, LONG["en"]), (2.0, 8.0, word)])
    assert rep["fast_screens"] and rep["max_chars_per_s"] > 20 and rep["long_lines"] == [word]


def test_the_package_manifest_carries_the_reading_report(tmp_path, master):
    series, ep, bible, other = project(tmp_path, master)
    translate(ep, other)
    man = dw.run(str(ep), bible, str(series), qa=good_qa)
    assert man["source_reading"]["screens"] == 3 and man["languages"][0]["reading"]["screens"] == 3


def test_unwrapped_subtitles_are_caught(monkeypatch):
    """Bilerek bozma: satır bölme kapatılırsa ölçü uzun satırı bildirir."""
    monkeypatch.setattr(dw.textwrap, "wrap", lambda text, *a, **k: [text])
    assert dw.reading_report([(0.0, 20.0, LONG["tr"])])["long_lines"]


@pytest.mark.parametrize("code", sorted(PROJECTS))
def test_a_film_whose_request_is_missing_or_not_the_scripts_own_is_not_delivered(tmp_path, master, code):
    series, ep, bible, _other = project(tmp_path, master, code)
    keep = (ep / "request.json").read_bytes()
    (ep / "request.json").unlink()
    man = dw.run(str(ep), bible, str(series), qa=good_qa)
    assert man["status"] == "BLOCKED" and any(p.startswith("ASAMA_YOK") and "(konu)" in p for p in man["problems"]), man["problems"]
    (ep / "request.json").write_bytes(keep)
    assert dw.run(str(ep), bible, str(series), qa=good_qa)["status"] == "PASSED"
    request_intake.record(str(ep), "bambaşka bir istek", 8.0, series_id=code)      # senaryo eski istekten kaldı
    man = dw.run(str(ep), bible, str(series), qa=good_qa)
    assert man["status"] == "BLOCKED" and any(p.startswith("KONU_ESKI") for p in man["problems"]), man["problems"]
