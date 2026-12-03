"""ANI-05 + ANI-06: Takip/bindirme ve ikincil hareket (saf Python, Blender'dan bağımsız).

ANI-05 — follow_through():
  Baş/gövde hareketinin gecikmeli kopyasını (saç, kulak, kıyafet) üretir.
  Alçak-geçişli filtre: appendage[t] = ana[t]*alpha + appendage[t-1]*(1-alpha)

ANI-06 — secondary_motion():
  Nefes (z ekseni), ağırlık kayması (lean), kafa mikro-hareketi gibi destekleyici
  katmanlar ekler; enerji seviyesiyle ölçeklenir.

Her iki fonksiyon da mevcut poz zaman çizelgesi üzerinde çalışır (ayrı kanal ekler,
var olanları ezmez). Testlenebilir; model, ağ veya GPU gerektirmez.

Kullanım:
    from motion_secondary import follow_through, secondary_motion
    frames = [{"t": i/24, "head": [0,0,0], "lean": 0, "yaw": 0, "z": 0} for i in range(72)]
    frames = follow_through(frames, fps=24)
    frames = secondary_motion(frames, fps=24, energy=1.0)
"""
from __future__ import annotations

import math
from typing import Sequence

# --- ANI-05 sabitleri ---
# Yavaşlık katsayısı: küçük alpha → daha fazla gecikme (1 = gecikme yok)
_ALPHA = {
    "hair":   0.25,   # saç: yavaş, çok sallanır
    "ear":    0.45,   # kulak: orta
    "coat":   0.18,   # kıyafet eteği/pelerini: en yavaş
    "tail":   0.20,   # kuyruk (hayvan karakteri)
}
_OVERSHOOT = {
    "hair":  0.12,    # takip aşımı: hedefe geçip geri döner
    "ear":   0.06,
    "coat":  0.08,
    "tail":  0.10,
}

# --- ANI-06 sabitleri ---
_BREATH_HZ   = 0.22   # nefes frekansı (Hz) ~13 nefes/dak
_BREATH_AMP  = 0.012  # z ekseninde gövde kalkma (normalize boy birimi)
_WEIGHT_HZ   = 0.13   # ağırlık kayması frekansı
_WEIGHT_AMP  = 0.018  # lean ekseninde
_HEAD_NOD_HZ = 0.17   # kafa mikro-sallama
_HEAD_NOD_AMP= 0.025
_HEAD_TILT_HZ= 0.11
_HEAD_TILT_AMP= 0.018


def _lpf(signal: list[float], alpha: float, overshoot: float = 0.0) -> list[float]:
    """Tek kutuplu alçak-geçiş filtresi (opsiyonel aşım ile)."""
    out = []
    prev = signal[0] if signal else 0.0
    for val in signal:
        filtered = prev + alpha * (val - prev)
        if overshoot > 0.0:
            filtered += overshoot * (filtered - prev)
        prev = filtered
        out.append(filtered)
    return out


def follow_through(
    frames: Sequence[dict],
    *,
    fps: float = 24.0,
    appendages: tuple[str, ...] = ("hair", "ear", "coat"),
) -> list[dict]:
    """ANI-05: Her kareye gecikmiş ek bölüm kanalları ekler.

    Yeni kanallar:
      hair_yaw   : saç yaw gecikmesi (baş yaw'ından)
      hair_lean  : saç lean gecikmesi (gövde lean'inden)
      ear_yaw    : kulak yaw gecikmesi
      coat_lean  : kıyafet lean gecikmesi
      tail_yaw   : kuyruk yaw (varsa)

    Mevcut 'head', 'lean', 'yaw' kanalları değişmez.
    Çerçeveler listesi dönüştürülür (kopya değil yerinde değiştirilir).
    """
    if not frames:
        return list(frames)

    result = [dict(f) for f in frames]

    # Kaynak sinyalleri topla
    head_yaw  = [f.get("head", [0, 0, 0])[2] if isinstance(f.get("head"), (list, tuple)) else 0.0 for f in result]
    head_lean = [f.get("head", [0, 0, 0])[0] if isinstance(f.get("head"), (list, tuple)) else 0.0 for f in result]
    body_lean = [float(f.get("lean", 0.0)) for f in result]
    body_yaw  = [float(f.get("yaw", 0.0)) for f in result]

    for appd in appendages:
        alpha = _ALPHA.get(appd, 0.3)
        over  = _OVERSHOOT.get(appd, 0.0)

        if appd == "hair":
            yaw_lag  = _lpf(head_yaw,  alpha, over)
            lean_lag = _lpf(head_lean, alpha, over)
            for i, f in enumerate(result):
                f["hair_yaw"]  = round(yaw_lag[i],  4)
                f["hair_lean"] = round(lean_lag[i], 4)

        elif appd == "ear":
            yaw_lag = _lpf(head_yaw, alpha, over)
            for i, f in enumerate(result):
                f["ear_yaw"] = round(yaw_lag[i], 4)

        elif appd == "coat":
            lean_lag = _lpf(body_lean, alpha, over)
            yaw_lag  = _lpf(body_yaw,  alpha, over)
            for i, f in enumerate(result):
                f["coat_lean"] = round(lean_lag[i], 4)
                f["coat_yaw"]  = round(yaw_lag[i],  4)

        elif appd == "tail":
            yaw_lag  = _lpf(body_yaw,  alpha, over)
            lean_lag = _lpf(body_lean, alpha * 0.8, over)
            for i, f in enumerate(result):
                f["tail_yaw"]  = round(yaw_lag[i],  4)
                f["tail_lean"] = round(lean_lag[i], 4)

    return result


def secondary_motion(
    frames: Sequence[dict],
    *,
    fps: float = 24.0,
    energy: float = 1.0,
    seed: int = 0,
) -> list[dict]:
    """ANI-06: Nefes, ağırlık kayması ve kafa mikro-hareketi ekler.

    Mevcut kanalları modifiye eder (toplar); mevcut hareket silinmez.
    'energy': 0 = hareketsiz, 1 = normal, >1 = coşkulu.
    """
    if not frames:
        return list(frames)

    result = [dict(f) for f in frames]
    e = max(0.0, min(2.0, energy))
    ph = seed * 0.37  # her karakter farklı fazdan başlar

    TAU = 2 * math.pi
    for i, f in enumerate(result):
        t = float(f.get("t", i / fps))

        # Nefes — z ekseni
        breath = _BREATH_AMP * e * math.sin(TAU * _BREATH_HZ * t + ph)
        f["z"] = round(float(f.get("z", 0.0)) + breath, 4)

        # Ağırlık kayması — lean
        weight = _WEIGHT_AMP * e * math.sin(TAU * _WEIGHT_HZ * t + ph + 1.1)
        f["lean"] = round(float(f.get("lean", 0.0)) + weight, 4)

        # Kafa mikro hareketi — head[0] (nod) ve head[2] (tilt)
        head = list(f.get("head", [0.0, 0.0, 0.0]))
        while len(head) < 3:
            head.append(0.0)
        head[0] = round(head[0] + _HEAD_NOD_AMP  * e * math.sin(TAU * _HEAD_NOD_HZ  * t + ph + 0.5), 4)
        head[2] = round(head[2] + _HEAD_TILT_AMP * e * math.sin(TAU * _HEAD_TILT_HZ * t + ph + 2.1), 4)
        f["head"] = head

    return result
