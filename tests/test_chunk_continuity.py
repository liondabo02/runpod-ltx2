"""QA-07: parçalı üretimde ses/kare sürekliliği (tools/chunk_continuity.py + render_worker.run_chunked).

Aynı sentetik sahne tek parça ve üç parça olarak gerçekten çizilip kodlanır; sınırlarda kare ve ses karşılaştırılır.
Bilerek bozma: eski birleştirme (ses parçalardan kopyalanır), eksik kare, sessiz boşluk, kayma, seviye sıçraması."""
import json
import os
import shutil
import subprocess
import sys
import wave

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import chunk_continuity as cc  # noqa: E402
import render_worker as rw  # noqa: E402
import voice_worker as vw  # noqa: E402

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg yok")
FF = shutil.which("ffmpeg") or "ffmpeg"
SECONDS, CHUNK = 6.0, 2.0


def _w(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")


def _project(root):
    """Üç vuruş, her parçada farklı yükseklikte konuşma (parça başına seviyeleme olursa görünür) + senaryo müzik notu."""
    ep = root / "episodes" / "e1"
    (root / "assets").mkdir(parents=True)
    (ep / "audio").mkdir(parents=True)
    bible = {"id": "p", "characters": [{"id": "ela", "name": "ela", "age": 4}]}
    _w(root / "assets" / "ela.spec.json", {"height_m": 1.0, "hair_style": "bob"})
    _w(root / "locations.json", {})
    _w(root / "series-bible.json", bible)
    beats = [{"t_start": i * 2, "t_end": (i + 1) * 2, "scene_id": "S1", "shot_id": "p%d" % i, "location": "", "characters": ["ela"],
              "action": "", "camera": "orta", "dialogue": "ela: Selam.", "music": "sakin tema",
              "choreo": {"motion": {"ela": {"kind": "idle", "x0": 0.0}}}} for i in range(3)]
    _w(ep / "beat_sheet.json", {"beats": beats})
    items = []
    for i, amp in enumerate((14000, 700, 5000)):
        path = ep / "audio" / ("b%d.wav" % i)
        t = np.arange(int(16000 * 1.4)) / 16000
        data = (amp * np.sin(2 * np.pi * (180 + 40 * i) * t) * (0.55 + 0.45 * np.sin(2 * np.pi * 3 * t))).astype("<i2")
        with wave.open(str(path), "wb") as f:
            f.setnchannels(1)
            f.setsampwidth(2)
            f.setframerate(16000)
            f.writeframes(data.tobytes())
        items.append({"beat": i, "char": "ela", "text": "Selam.", "voice": "tr-TR-AhmetNeural", "wav": "audio/%s" % path.name,
                      "sha256": vw.sha(str(path)), "duration_s": 1.4, "start_s": 0.4})
    _w(ep / "voice_manifest.json", {"status": "PASSED", "lang": "tr", "items": items})
    return str(ep), bible, str(root)


@pytest.fixture(scope="module")
def renders(tmp_path_factory):
    mp = pytest.MonkeyPatch()
    mp.setenv("AHOS_FPS", "12")
    base = tmp_path_factory.mktemp("surek")
    ep1, bible, r1 = _project(base / "tek")
    whole = rw.run(ep1, bible, 0, SECONDS, r1)
    assert whole["status"] == "PASSED", whole
    ep2, bible, r2 = _project(base / "parca")
    chunked = rw.run_chunked(ep2, bible, 0, SECONDS, r2, chunk_s=CHUNK)
    yield {"whole": whole, "chunked": chunked, "ep": ep2, "root": r2, "bible": bible}
    mp.undo()


def test_chunked_film_matches_the_single_piece_film_at_every_boundary(renders):
    chunked = renders["chunked"]
    assert chunked["status"] == "PASSED", chunked
    assert chunked["continuity"] == {"video": "MEASURED", "audio": "MEASURED"} and len(chunked["chunks"]) == 3
    a, b = cc.frames(renders["whole"]["clip"]), cc.frames(chunked["clip"])
    assert len(a) == len(b) == int(SECONDS * 12)
    diff = np.mean(np.abs(a.astype(np.int16) - b), axis=(1, 2))
    for boundary in (24, 48):
        assert diff[boundary - 2:boundary + 2].max() < 3.0, diff[boundary - 2:boundary + 2]
    rep = cc.audio_report(cc.pcm(renders["whole"]["clip"]), cc.pcm(chunked["clip"]), [2.0, 4.0])
    assert rep["problems"] == [], rep["problems"]
    assert max(abs(w["lag_ms"]) for w in rep["windows"]) < 5 and max(abs(w["gain_db"]) for w in rep["windows"]) < 1.0
    assert abs(len(cc.pcm(renders["whole"]["clip"])) - len(cc.pcm(chunked["clip"]))) < 0.03 * cc.RATE


def test_copying_each_chunks_own_audio_is_blocked(renders, monkeypatch):
    """Bilerek bozma: eski birleştirme (her şey -c copy) aynı parçalarda boşluk/kayma/sıçrama bırakır ve teslime giremez."""
    def old_assemble(concat_list, out, t0, t1, wav):
        subprocess.run([FF, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", concat_list, "-c", "copy", out], check=True)

    monkeypatch.setenv("AHOS_FPS", "12")
    monkeypatch.setattr(rw, "assemble", old_assemble)
    m = rw.run_chunked(renders["ep"], renders["bible"], 0, SECONDS, renders["root"], chunk_s=CHUNK)
    assert m["status"] == "BLOCKED" and m["error"] == "PARCA_SINIRI_KOPUK", m
    text = " ".join(m["problems"])
    assert "AUDIO_LAG" in text and ("AUDIO_GAP" in text or "AUDIO_LEVEL_JUMP" in text), text
    assert not os.path.exists(os.path.join(renders["ep"], "render", "episode_manifest.json"))


def _speechlike(seconds=6.0):
    rng = np.random.default_rng(7)
    n = int(seconds * cc.RATE)
    return rng.normal(0, 2500, n) * (0.6 + 0.4 * np.sin(2 * np.pi * 2.3 * np.arange(n) / cc.RATE))


def _rules(actual, expected):
    return {p["rule"] for p in cc.audio_report(expected, actual, [2.0, 4.0])["problems"]}


def test_audio_measure_catches_gap_drift_level_jump_and_truncation():
    x = _speechlike()
    assert _rules(x.copy(), x) == set()
    gap = x.copy()
    gap[int(2.0 * cc.RATE):int(2.03 * cc.RATE)] = 0
    assert "AUDIO_GAP" in _rules(gap, x)
    late = np.concatenate((x[:2 * cc.RATE], np.zeros(int(0.03 * cc.RATE)), x[2 * cc.RATE:]))[:len(x)]
    assert "AUDIO_LAG_STEP" in _rules(late, x)
    drift = np.concatenate((np.zeros(int(0.08 * cc.RATE)), x))[:len(x)]
    assert "AUDIO_LAG" in _rules(drift, x)
    loud = x.copy()
    loud[int(2.0 * cc.RATE):int(4.0 * cc.RATE)] *= 2.0
    assert _rules(loud, x) == {"AUDIO_LEVEL_JUMP"}
    assert "AUDIO_SHORT" in _rules(x[:-cc.RATE // 2], x)


def test_silence_in_the_source_is_not_reported_as_a_gap():
    x = _speechlike()
    x[int(1.7 * cc.RATE):int(2.4 * cc.RATE)] = 0
    assert _rules(x.copy(), x) == set()


@pytest.mark.parametrize("channels", [1, 2])
def test_a_correctly_encoded_track_raises_no_alarm_for_mono_or_stereo_sources(tmp_path, channels):
    """Yanlış alarm denetimi: yataksız bölümde ses kaynağı monodur; teslim kodlaması stereodur."""
    src, out = str(tmp_path / "s.wav"), str(tmp_path / "o.m4a")
    x = np.clip(_speechlike(), -30000, 30000).astype("<i2")
    with wave.open(src, "wb") as f:
        f.setnchannels(channels)
        f.setsampwidth(2)
        f.setframerate(cc.RATE)
        f.writeframes(np.repeat(x, channels).tobytes())
    subprocess.run([FF, "-y", "-loglevel", "error", "-i", src] + rw._audio_codec_args() + [out], check=True)
    rep = cc.audio_report(cc.expected_pcm(src, 0.0, 6.0, rw._audio_codec_args()), cc.pcm(out), [2.0, 4.0])
    assert rep["problems"] == [] and rep["windows"], rep["problems"]


def _clip(path, frames):
    subprocess.run([FF, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=s=160x90:r=12", "-frames:v", str(frames),
                    "-pix_fmt", "yuv420p", path], check=True)


def test_a_chunk_missing_one_frame_is_blocked_although_its_duration_passes(tmp_path, monkeypatch):
    """Süre toleransı (0,25 sn) bir iki eksik kareyi saklar; kare sayımı saklamaz."""
    monkeypatch.setenv("AHOS_FPS", "12")

    def runner(ep, bible, a, b, sd, engine, samples):
        os.makedirs(os.path.join(ep, "render"), exist_ok=True)
        clip = os.path.join(ep, "render", "clip_%d_%d.mp4" % (a, b))
        _clip(clip, 23 if a == 2 else 24)
        return {"status": "PASSED", "clip": clip}

    m = rw.run_chunked(str(tmp_path), {}, 0, 6, str(tmp_path), chunk_s=2, runner=runner, free_bytes=10 ** 12)
    assert m["status"] == "BLOCKED" and m["error"] == "PARCA_SINIRI_KOPUK" and any("CHUNK_FRAMES" in p for p in m["problems"]), m


def test_assembly_that_drops_or_reorders_frames_is_reported(tmp_path):
    parts = []
    for i in range(2):
        parts.append(str(tmp_path / ("p%d.mp4" % i)))
        subprocess.run([FF, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=s=160x90:r=12:d=4", "-ss", str(i * 2), "-frames:v", "24",
                        "-pix_fmt", "yuv420p", "-g", "1", parts[i]], check=True)
    lst = tmp_path / "l.txt"
    lst.write_text("".join("file '%s'\n" % p.replace("\\", "/") for p in (parts[1], parts[0])), encoding="utf-8")
    out = str(tmp_path / "swapped.mp4")
    subprocess.run([FF, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", out], check=True)
    rep = cc.check(out, parts, [(0.0, 2.0), (2.0, 4.0)], 12)
    assert {p["rule"] for p in rep["problems"]} == {"ASSEMBLY_FRAME_ORDER"} and rep["audio"]["status"] == "NOT_MEASURED", rep


@pytest.mark.parametrize("t0,t1,chunk,fps", [(0.0, 10.0, 3.04, 12), (0.5, 9.25, 2.0, 24), (0.0, 480.0, 30.0, 12)])
def test_chunk_edges_stay_on_the_frame_grid_and_cover_the_window(t0, t1, chunk, fps):
    edges = rw.chunk_edges(t0, t1, chunk, fps)
    assert edges[0][0] == t0 and edges[-1][1] == t1
    assert all(a[1] == b[0] for a, b in zip(edges, edges[1:]))
    assert all(abs(a * fps - round(a * fps)) < 1e-6 for a, _b in edges)
    assert sum(round(b * fps) - round(a * fps) for a, b in edges) == round(t1 * fps) - round(t0 * fps)
