"""V12 (e): ses kimliği motoru bölüm ses işçisine bağlı. Gerçek model yerine sahte arka uç (aynı sözleşme: jobs.json -> wav + rapor)."""
import json, math, os, struct, sys, wave
import pytest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import voice_worker as vw
from test_voice_worker import fake_vis

BIBLE = {"characters": [{"id": "ana", "age": 33, "gender": "female"}, {"id": "cocuk", "age": 4}, {"id": "baba", "age": 40, "gender": "male"}]}


def _wav(path, f0=110.0, secs=1.2, sr=16000):
    n = int(sr * secs); fd = 800
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes(b"".join(struct.pack("<h", int(3000 * sum(math.sin(2 * math.pi * f0 * k * i / sr) / k for k in (1, 2, 3)) * min(1.0, i / fd, (n - i) / fd))) for i in range(n)))


def _ep(tmp_path):
    ep = tmp_path / "ep"; ep.mkdir()
    json.dump({"beats": [{"t_start": 0, "t_end": 8, "characters": ["ana", "cocuk"], "dialogue": "ana: Merhaba! | cocuk: Anne bak!"},
                         {"t_start": 8, "t_end": 16, "characters": ["baba"], "dialogue": "baba: Hadi gidelim."}]}, open(ep / "beat_sheet.json", "w"))
    return str(ep)


def _env(monkeypatch, tmp_path, src=True, py=True):
    s = tmp_path / "kaynak.wav"; p = tmp_path / "py"
    if src: _wav(str(s))
    if py: p.write_text("")
    monkeypatch.setenv("AHOS_TTS", "identity"); monkeypatch.setenv("AHOS_VOICE_SOURCE", str(s)); monkeypatch.setenv("AHOS_VOICE_PY", str(p))
    monkeypatch.setenv("AHOS_COMMERCIAL", "1")


def fake_backend(calls):
    def runner(cmd, **k):
        calls.append(cmd)
        jobs = json.load(open(cmd[cmd.index("--jobs") + 1], encoding="utf-8"))
        for j in jobs:
            _wav(j["out"], f0=110.0 * 2 ** (j["params"]["pitch_st"] / 12))
        json.dump({"status": "OK", "items": [{"out": j["out"], "status": "OK"} for j in jobs]}, open(cmd[cmd.index("--report") + 1], "w"))
        class R: returncode = 0; stderr = ""
        return R()
    return runner


def test_bolumun_tum_replikleri_tek_cagrida_uretilir(monkeypatch, tmp_path):
    _env(monkeypatch, tmp_path); calls = []
    orig = vw.identity_batch
    monkeypatch.setattr(vw, "identity_batch", lambda *a, **k: orig(*a, runner=fake_backend(calls), **k))
    ep = _ep(tmp_path)
    m = vw.run(ep, BIBLE, visemes=fake_vis)
    assert len(calls) == 1 and m["lines"] == 3, m["problems"]
    assert "voice_identity" in m["tts_engine"] and m["licence_status"] == "review_required"
    ids = json.load(open(os.path.join(ep, "voice_identities.json"), encoding="utf-8"))["identities"]
    assert ids["cocuk"]["pitch_st"] > ids["ana"]["pitch_st"] > ids["baba"]["pitch_st"]
    assert m["status"] == "PASSED", m["problems"]


def test_kaynak_ses_yoksa_baska_sese_dusmez(monkeypatch, tmp_path):
    _env(monkeypatch, tmp_path, src=False)
    m = vw.run(_ep(tmp_path), BIBLE, visemes=fake_vis)
    assert m["status"] == "NEEDS_REVISION" and m["lines"] == 0
    assert any("SES_KIMLIGI_KAYNAK_YOK" in p for p in m["problems"])


def test_ortam_yoksa_durur(monkeypatch, tmp_path):
    _env(monkeypatch, tmp_path, py=False)
    m = vw.run(_ep(tmp_path), BIBLE, visemes=fake_vis)
    assert any("SES_KIMLIGI_ORTAM_YOK" in p for p in m["problems"]) and m["lines"] == 0


def test_cinsiyet_eksik_karakter_bolumu_durdurur(monkeypatch, tmp_path):
    _env(monkeypatch, tmp_path); calls = []
    orig = vw.identity_batch
    monkeypatch.setattr(vw, "identity_batch", lambda *a, **k: orig(*a, runner=fake_backend(calls), **k))
    bible = {"characters": [{"id": "ana", "age": 33}, {"id": "cocuk", "age": 4}, {"id": "baba", "age": 40, "gender": "male"}]}
    m = vw.run(_ep(tmp_path), bible, visemes=fake_vis)
    assert m["status"] == "NEEDS_REVISION" and any("CINSIYET_EKSIK" in p for p in m["problems"])


def test_varsayilan_motor_degismedi(monkeypatch, tmp_path):
    """AHOS_TTS ayarlı değilse eski yol (edge) çalışır: kimlik motoru devreye girmez (bilerek bozma tersi)."""
    monkeypatch.delenv("AHOS_TTS", raising=False)
    assert vw.identity_enabled() is False
