"""MUZ-S1: render'ın kurduğu müzik yatağı güncel ve dizinin kendisine aittir.
(1) replikler yeniden üretilip zamanları değişince müzik kısması yeni repliklere taşınır;
(2) tema dizi kimliğinden seçilir: series/<id>/episodes/<b> yolunda ara klasör adı ('episodes') bütün dizilere aynı temayı veremez."""
import json
import os
import sys
import wave

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import music_worker as mw  # noqa: E402
import render_worker as rw  # noqa: E402

SHEET = {"beats": [{"id": "b0", "t_start": 0, "t_end": 20, "characters": ["a"], "action": "", "location": "yer"}]}


def _episode(root, series, name="e001"):
    ep = root / "series" / series / "episodes" / name
    ep.mkdir(parents=True)
    (ep / "beat_sheet.json").write_text(json.dumps(SHEET), encoding="utf-8")
    return str(ep)


def _voice(ep, start):
    item = {"beat": 0, "char": "a", "text": "x", "duration_s": 5.0, "start_s": start}
    with open(os.path.join(ep, "voice_manifest.json"), "w", encoding="utf-8") as f:
        json.dump({"items": [item]}, f)


def _bed(ep):
    with wave.open(os.path.join(ep, "audio", "bed.wav"), "rb") as w:
        return np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(float), w.getframerate()


def _rms(bed, a, b):
    x, rate = bed
    return float(np.sqrt(np.mean(x[int(a * rate):int(b * rate)] ** 2)))


def _manifest(ep):
    with open(os.path.join(ep, "audio", "music_manifest.json"), encoding="utf-8") as f:
        return json.load(f)


def _track(ep, bible=None):
    problems = []
    rw.audio_track(ep, SHEET, problems, bible) if bible is not None else rw.audio_track(ep, SHEET, problems)
    assert not problems, problems


@pytest.mark.parametrize("series", ["bir_dizi", "baska_dizi"])
def test_music_ducking_follows_the_lines_when_the_voice_is_remade(tmp_path, series):
    ep = _episode(tmp_path, series)
    _voice(ep, 3.0)
    _track(ep, {"id": series})
    first = _bed(ep)
    _voice(ep, 12.0)                                           # aynı senaryo, yeni ses: replik 3-8 sn'den 12-17 sn'ye taşındı
    _track(ep, {"id": series})
    second = _bed(ep)
    assert _rms(second, 12.5, 16.5) < 0.75 * _rms(first, 12.5, 16.5), "müzik yeni repliğin altında kısılmadı"
    assert _rms(second, 3.5, 7.5) > 1.3 * _rms(first, 3.5, 7.5), "müzik eski repliğin yerinde kısık kaldı"


def test_unchanged_inputs_keep_the_same_bed(tmp_path):
    ep = _episode(tmp_path, "sabit")
    _voice(ep, 3.0)
    _track(ep, {"id": "sabit"})
    assert mw.needs_refresh(ep, "sabit") is False and mw.needs_refresh(ep) is False
    assert mw.needs_refresh(ep, "baska") is True


def test_each_series_gets_its_own_theme_in_the_studio_folder_layout(tmp_path):
    themes = {}
    for series, name in (("gece_bahcesi", "e001"), ("deniz_feneri", "e001"), ("gece_bahcesi", "e002")):
        ep = _episode(tmp_path, series, name)
        _voice(ep, 3.0)
        _track(ep, {"id": series})
        themes[(series, name)] = _manifest(ep)["theme"]
        assert _manifest(ep)["series_id"] == series
    assert themes[("gece_bahcesi", "e001")] == themes[("gece_bahcesi", "e002")] == json.loads(json.dumps(mw.theme("gece_bahcesi")))
    assert themes[("deniz_feneri", "e001")] != themes[("gece_bahcesi", "e001")]


def test_without_a_series_id_the_series_folder_names_the_theme(tmp_path):
    ep = _episode(tmp_path, "klasor_adi")
    assert mw.series_key(ep) == "klasor_adi" and mw.series_key(ep, {"id": "kimlik"}) == "kimlik"
    flat = tmp_path / "duz_proje" / "ep"
    flat.mkdir(parents=True)
    assert mw.series_key(str(flat)) == "duz_proje"
