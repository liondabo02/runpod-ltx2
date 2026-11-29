"""AHOS parça sürekliliği ölçüsü (diziden bağımsız): parçalı üretimin birleşik videosu parça sınırlarında kopuk olamaz.

Süresi tutan birleşik video 'sürekli' demek değildir: her parça ayrı kodlanıp ses kopyalanarak eklenirse kodlayıcının
baş dolgusu her sınırda sessiz boşluk ve BİRİKEN dudak kayması bırakır; ses parça başına seviyelenirse yükseklik sınırda zıplar.
Ölçüler:
  görüntü: her parçada tam kare sayısı (süre toleransı birkaç eksik kareyi saklar), birleşikte kare atlanmaz/çiftlenmez
           ve kareler sırasıyla parça kareleriyle aynıdır;
  ses    : birleşik videonun sesi, aynı ses kaynağının TEK seferde seviyelenip kodlanmış hâliyle karşılaştırılır:
           gecikme (mutlak ve zaman içinde sıçrama), seviye farkı ve sessiz boşluk.
Yalnız teknik süreklilik ölçülür; sesin 'iyi' duyulduğu kararı insanındır."""
import os
import shutil
import subprocess
import tempfile

import numpy as np

RATE = 44100
THUMB = (160, 90)
DEFAULTS = {
    "frame_diff_max": 3.0,        # birleşik kare ile parçadaki karşılığı (0-255 ortalama mutlak fark)
    "audio_window_s": 0.5,        # gecikme ve seviye ölçüm penceresi
    "audio_lag_max_ms": 45.0,     # beklenen sese göre en büyük kayma (24 karede bir kare; dudak senkronu sınırı)
    "audio_lag_step_ms": 15.0,    # ardışık ölçülebilir pencereler arasında kayma sıçraması
    "audio_gain_max_db": 2.0,     # beklenen sese göre seviye farkı
    "audio_floor_rms": 120.0,     # bunun altı (16 bit, yaklaşık -49 dBFS) sessiz sayılır, ölçülmez
    "audio_gap_ms": 10.0,         # boşluk arama penceresi
    "audio_gap_ratio": 0.15,      # kaynakta ses varken çıktı bunun altındaysa boşluk
}


def _ffmpeg():
    return shutil.which("ffmpeg") or "ffmpeg"


def frames(path):
    """Videonun bütün kareleri (küçültülmüş gri); kare atlamadan/çiftlemeden çözülür."""
    raw = subprocess.run([_ffmpeg(), "-loglevel", "error", "-i", path, "-an", "-vsync", "0", "-vf", "scale=%d:%d,format=gray" % THUMB,
                          "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, THUMB[1], THUMB[0])


def pcm(path):
    """Ses -> mono float (16 bit ölçeğinde)."""
    raw = subprocess.run([_ffmpeg(), "-loglevel", "error", "-i", path, "-vn", "-ac", "1", "-ar", str(RATE),
                          "-f", "s16le", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, "<i2").astype(np.float64)


def expected_pcm(source_wav, t0, seconds, encode_args):
    """Tek parça üretimin sesi: aynı kaynak, aynı pencere, teslimdeki seviyeleme ve kodlama seçenekleriyle TEK seferde kodlanır.
    Kodlayıcının kendi kaybı (gürültülü seste tiz kaybı, kanal açma) iki tarafta da aynıdır; fark yalnız birleştirmeden gelir."""
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, "beklenen.mp4")
        subprocess.run([_ffmpeg(), "-y", "-loglevel", "error", "-ss", str(t0), "-i", source_wav, "-t", str(seconds), "-vn"]
                       + list(encode_args or ()) + [out], check=True)
        return pcm(out)


def _rms(x):
    return float(np.sqrt(np.mean(x * x))) if len(x) else 0.0


def _lag(ref, out, start, size, reach):
    """out'un [start, start+size) kaynağa göre gecikmesi (örnek). Pozitif: çıktı geç. Normalleştirilmiş çapraz ilinti."""
    seg = ref[start:start + size]
    lo = max(0, start - reach)
    area = out[lo:start + size + reach]
    if len(area) < len(seg):
        return None
    n = len(area) + len(seg)
    cc = np.fft.irfft(np.fft.rfft(area, n) * np.conj(np.fft.rfft(seg, n)), n)[:len(area) - len(seg) + 1]
    energy = np.concatenate(([0.0], np.cumsum(area * area)))
    norm = np.sqrt(np.maximum(energy[len(seg):] - energy[:-len(seg)], 1e-9))[:len(cc)]
    score = cc / norm
    zero = start - lo
    best = int(np.argmax(score))
    if zero < len(score) and score[zero] >= score[best] * 0.999:      # periyodik seste eşit tepeler: kayma uydurma
        return 0
    return best - zero


def audio_report(expected, actual, boundaries, cfg=None):
    """boundaries: pencere başına göre parça sınırları (sn). Dönüş: {windows, gaps, problems}."""
    c = dict(DEFAULTS, **(cfg or {}))
    size, reach = int(c["audio_window_s"] * RATE), int(0.12 * RATE)
    windows, problems = [], []

    def near(t):
        b = min(boundaries, key=lambda x: abs(x - t), default=None)
        return "" if b is None or abs(b - t) > 1.0 else " (%.2f sn parça sınırının yanında)" % b

    if len(actual) < len(expected) - int(0.05 * RATE):
        problems.append({"rule": "AUDIO_SHORT", "t": round(len(actual) / RATE, 3),
                         "why": "ses beklenenden %.0f ms kısa" % ((len(expected) - len(actual)) * 1000 / RATE)})
    for start in range(0, len(expected) - size + 1, size):
        ref = expected[start:start + size]
        if _rms(ref) < c["audio_floor_rms"]:
            continue
        lag = _lag(expected, actual, start, size, reach)
        if lag is None:
            continue
        shifted = actual[max(0, start + lag):max(0, start + lag) + size]
        gain = 20.0 * float(np.log10((_rms(shifted) + 1e-6) / _rms(ref)))
        windows.append({"t": round(start / RATE, 3), "lag_ms": round(lag * 1000.0 / RATE, 2), "gain_db": round(gain, 2)})

    def first(rule, bad, why):
        if bad:
            w = bad[0]
            problems.append({"rule": rule, "t": w["t"], "count": len(bad), "why": why(w) + near(w["t"])})

    first("AUDIO_LAG", [w for w in windows if abs(w["lag_ms"]) > c["audio_lag_max_ms"]],
          lambda w: "%.2f sn'de ses %.0f ms kaymış (sınır %.0f ms)" % (w["t"], w["lag_ms"], c["audio_lag_max_ms"]))
    steps = [dict(b, step=b["lag_ms"] - a["lag_ms"]) for a, b in zip(windows, windows[1:])
             if abs(b["lag_ms"] - a["lag_ms"]) > c["audio_lag_step_ms"]]
    first("AUDIO_LAG_STEP", steps, lambda w: "%.2f sn'de ses zamanlaması %.0f ms sıçrıyor" % (w["t"], w["step"]))
    first("AUDIO_LEVEL_JUMP", [w for w in windows if abs(w["gain_db"]) > c["audio_gain_max_db"]],
          lambda w: "%.2f sn'de ses seviyesi tek parça üretimden %.1f dB farklı" % (w["t"], w["gain_db"]))
    gaps = []
    g = int(c["audio_gap_ms"] * RATE / 1000.0)
    for b in boundaries:                                            # boşluk: parça sınırının çevresinde ince tarama
        for start in range(max(0, int((b - 0.25) * RATE)), min(len(expected), int((b + 0.25) * RATE)) - g + 1, g):
            ref = expected[start:start + g]
            if _rms(ref) >= c["audio_floor_rms"] and _rms(actual[start:start + g]) < c["audio_gap_ratio"] * _rms(ref):
                gaps.append({"t": round(start / RATE, 3), "boundary": round(b, 3)})
    first("AUDIO_GAP", gaps, lambda w: "%.2f sn'de kaynakta ses varken çıktıda sessiz boşluk" % w["t"])
    return {"windows": windows, "gaps": gaps, "problems": problems}


def video_report(assembled, parts, spans, fps, cfg=None):
    """parts: parça klipleri; spans: [(a, b)] saniye (kare ızgarasında). Dönüş: {expected, got, boundaries, problems}."""
    c = dict(DEFAULTS, **(cfg or {}))
    problems, joined = [], []
    for path, (a, b) in zip(parts, spans):
        got = frames(path)
        want = int(round(b * fps)) - int(round(a * fps))
        if len(got) != want:
            problems.append({"rule": "CHUNK_FRAMES", "t": round(a, 3), "why": "%.2f-%.2f sn parçasında %d kare var, %d olmalı" % (a, b, len(got), want)})
        joined.append(got)
    ref = np.concatenate(joined) if joined else np.zeros((0, THUMB[1], THUMB[0]), np.uint8)
    out = frames(assembled)
    want = int(round(spans[-1][1] * fps)) - int(round(spans[0][0] * fps))
    if len(out) != want:
        problems.append({"rule": "ASSEMBLY_FRAMES", "t": round(spans[0][0], 3), "why": "birleşik videoda %d kare var, %d olmalı" % (len(out), want)})
    n = min(len(out), len(ref))
    diff = np.array([float(np.mean(np.abs(out[i].astype(np.int16) - ref[i]))) for i in range(n)])
    bad = np.nonzero(diff > c["frame_diff_max"])[0]
    if len(bad):
        problems.append({"rule": "ASSEMBLY_FRAME_ORDER", "t": round(spans[0][0] + float(bad[0]) / fps, 3), "count": int(len(bad)),
                         "why": "birleşik videonun %d. karesi parçalardaki karşılığından farklı (atlanan/çiftlenen kare)" % int(bad[0])})
    return {"expected": want, "got": int(len(out)), "max_diff": round(float(diff.max()), 2) if n else None, "problems": problems}


def check(assembled, parts, spans, fps, source_wav=None, encode_args=None, cfg=None):
    """Birleşik videonun süreklilik raporu. source_wav yoksa (sessiz üretim) ses 'ölçülmedi' yazılır, geçti sayılmaz."""
    video = video_report(assembled, parts, spans, fps, cfg)
    boundaries = [a - spans[0][0] for a, _b in spans[1:]]
    if source_wav:
        want = expected_pcm(source_wav, spans[0][0], spans[-1][1] - spans[0][0], encode_args)
        audio = audio_report(want, pcm(assembled), boundaries, cfg)
        audio["status"] = "MEASURED"
    else:
        audio = {"status": "NOT_MEASURED", "problems": []}
    problems = [dict(p, engine="montaj") for p in video["problems"] + audio["problems"]]
    return {"boundaries": [round(x, 3) for x in boundaries], "video": video, "audio": audio, "problems": problems,
            "thresholds": dict(DEFAULTS, **(cfg or {}))}


def messages(report):
    return ["[%s] %s t=%s: %s" % (p["engine"], p["rule"], p["t"], p["why"]) for p in report["problems"]]
