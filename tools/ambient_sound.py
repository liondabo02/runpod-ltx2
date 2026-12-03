"""SES-05 ortam sesi profilleri + SES-07 tepki sesi katalogu."""
from __future__ import annotations

AMBIENT_PROFILES: dict[str, dict] = {
    "okul": {
        "label": "Okul",
        "layers": ["kalem_kağıt", "sandalye_gıcırtı", "uğultu_koridoru"],
        "base_db": -24,
        "reverb": "küçük_oda",
    },
    "park": {
        "label": "Park",
        "layers": ["kuş_sesleri", "yaprak_hışırtı", "uzak_trafik"],
        "base_db": -18,
        "reverb": "açık_alan",
    },
    "ev": {
        "label": "Ev",
        "layers": ["saat_tik_tak", "uzak_tv", "buzdolabı_vızıltı"],
        "base_db": -30,
        "reverb": "küçük_oda",
    },
    "kafe": {
        "label": "Kafe",
        "layers": ["fıncan_ses", "uğultu_kalabalık", "kahve_makinesi"],
        "base_db": -20,
        "reverb": "orta_mekan",
    },
    "orman": {
        "label": "Orman",
        "layers": ["yaprak_hışırtı", "böcek_sesleri", "uzak_dere"],
        "base_db": -22,
        "reverb": "açık_alan",
    },
    "sokak": {
        "label": "Sokak",
        "layers": ["trafik", "yayaların_adımları", "uzak_müzik"],
        "base_db": -16,
        "reverb": "açık_alan",
    },
    "sahne": {
        "label": "Sahne / Tiyatro",
        "layers": ["seyirci_beklenti_uğultusu"],
        "base_db": -28,
        "reverb": "büyük_salon",
    },
    "default": {
        "label": "Genel",
        "layers": [],
        "base_db": -30,
        "reverb": "küçük_oda",
    },
}

REACTION_SOUNDS: dict[str, dict] = {
    "gulme": {
        "label": "Gülme",
        "file_hint": "laugh_child_01.wav",
        "duration_s": 1.2,
        "pitch_shift": 0,
    },
    "ic_cekme": {
        "label": "İç çekme / nefes alma",
        "file_hint": "gasp_01.wav",
        "duration_s": 0.6,
        "pitch_shift": 0,
    },
    "sasirma": {
        "label": "Şaşırma",
        "file_hint": "surprise_01.wav",
        "duration_s": 0.5,
        "pitch_shift": 2,
    },
    "nefes": {
        "label": "Nefes",
        "file_hint": "breath_01.wav",
        "duration_s": 0.8,
        "pitch_shift": 0,
    },
    "agiz_ac": {
        "label": "Ağız açma / beklenti",
        "file_hint": "mouth_open_01.wav",
        "duration_s": 0.3,
        "pitch_shift": 1,
    },
    "fisilti": {
        "label": "Fısıltı",
        "file_hint": "whisper_01.wav",
        "duration_s": 0.9,
        "pitch_shift": -2,
    },
}


def get_ambient_profile(location: str) -> dict:
    """Lokasyon adına göre ortam sesi profilini döner; bilinmiyorsa 'default'."""
    return AMBIENT_PROFILES.get(location, AMBIENT_PROFILES["default"])


def get_reaction_sound(reaction: str) -> dict | None:
    """Tepki adına göre ses tanımını döner; bilinmiyorsa None."""
    return REACTION_SOUNDS.get(reaction)


def build_ambient_cue(location: str, start_s: float, end_s: float) -> dict:
    """Belirli zaman aralığı için ortam sesi cue'su üretir."""
    if end_s <= start_s:
        raise ValueError(f"end_s ({end_s}) > start_s ({start_s}) olmalı")
    profile = get_ambient_profile(location)
    return {
        "schema": "ahos.ambient_cue.v1",
        "location": location,
        "start_s": start_s,
        "end_s": end_s,
        "duration_s": round(end_s - start_s, 3),
        "layers": list(profile["layers"]),
        "base_db": profile["base_db"],
        "reverb": profile["reverb"],
    }


def build_reaction_cues(reactions: list[str], timeline_s: list[float]) -> list[dict]:
    """Her tepki-zaman çifti için cue listesi üretir."""
    if len(reactions) != len(timeline_s):
        raise ValueError("reactions ve timeline_s aynı uzunlukta olmalı")
    cues = []
    for reaction, t in zip(reactions, timeline_s):
        sound = get_reaction_sound(reaction)
        if sound is None:
            continue
        cues.append({
            "schema": "ahos.reaction_cue.v1",
            "reaction": reaction,
            "start_s": t,
            "end_s": round(t + sound["duration_s"], 3),
            "file_hint": sound["file_hint"],
            "pitch_shift": sound["pitch_shift"],
        })
    return cues
