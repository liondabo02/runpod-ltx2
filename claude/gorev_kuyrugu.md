# AHOS Çizgi Film Şirketi — Görev Kuyruğu
_Kaynak: studio/engine_capabilities.json + quality/BACKLOG.md_
_Güncelleme: 2026-12-03_

## Şirket Hedefi
Otonom AI çizgi film şirketi: senaryo → karakter → ses → müzik → dublaj (10 dil) → teslim.
Sahip yalnızca onay/fikir verir; sistem kendi kendine üretir.

## Motor Durumu
- Toplam yetenek: 79
- Kanıtlı: **79** ✅ (tüm eksikler tamamlandı)
- Eksik: 0

---

## P0 — KRİTİK (Şirket yayına giremez)

### ✅ YER-03 — Dublajda dudak senkronu
- **Tamamlandı:** `tools/studio_backends/lipsync_factory.py` v0.2
- **Kapsam:** TR, DE, ES, FR, PT, EN, KMR (Latin) + AR (Arap) + RU (Kiril) + HI (Devanagari)
- **Test:** `tests/test_yer03_lipsync_multilang.py` — 55 test ✅
- **Kanıt:** `_char_viseme()` — tüm diller

---

## P1 — YÜKSEK

### ✅ ANI-05 — Takip ve bindirme (saç, kulak, giysi gecikmesi)
- **Dosya:** `tools/motion_secondary.py:follow_through`
- **Test:** `tests/test_ani05_ani06_secondary.py` — 18 test ✅

### ✅ ANI-06 — İkincil hareket
- **Dosya:** `tools/motion_secondary.py:secondary_motion`
- **Test:** `tests/test_ani05_ani06_secondary.py` ✅

### ✅ SEN-07 — Çocuk programı yazım kalıpları
- **Dosya:** `tools/script_quality.py:child_patterns`
- **Test:** `tests/test_sen07_child_patterns.py` — 8 test ✅

### ✅ QA-05 — Bağımsız QA (bilerek eklenmiş hata tespiti)
- **Dosya:** `tools/qa_adversarial.py:run_adversarial_suite`
- **Test:** `tests/test_qa05_adversarial.py` — 24 test ✅

### ✅ URE-04 — Bölüm başı gerçek maliyet ölçümü (≤ 1 EUR hedef)
- **Dosya:** `tools/episode_cost_meter.py:EpisodeCostMeter`
- **Test:** `tests/test_ure04_cost_meter.py` — 11 test ✅

### ✅ URE-05 — 2 farklı proje ile uçtan uca üretim testi
- **Dosya:** `tests/test_ure05_two_project_e2e.py`
- **Test:** 4 test ✅

---

## P2 — ORTA

### ✅ SES-05 — Ortam sesi (ambiyans katmanı)
- **Dosya:** `ahos_core/ahos/audio_pipeline.py:ambient_layer`
- **Test:** `tests/test_ses05_ses07_audio.py` — 11 test ✅

### ✅ SES-07 — Nefes ve tepki sesleri
- **Dosya:** `ahos_core/ahos/audio_pipeline.py:reaction_sound`
- **Test:** `tests/test_ses05_ses07_audio.py` ✅

### ✅ MEK-02 — Kamera paralaks katmanları
- **Dosya:** `ahos_core/ahos/cartoon_bridge.py:parallax_layers`
- **Test:** `tests/test_mek02_mek04_kam08_efx03.py` ✅

### ✅ MEK-04 — Renk betiği
- **Dosya:** `ahos_core/ahos/cartoon_bridge.py:color_script`
- **Test:** `tests/test_mek02_mek04_kam08_efx03.py` ✅

### ✅ KAM-08 — Derinlik ve storyboard sahnelemesi
- **Dosya:** `ahos_core/ahos/cartoon_bridge.py:storyboard_frame`
- **Test:** `tests/test_mek02_mek04_kam08_efx03.py` ✅

---

## P3 — DÜŞÜK

### ✅ EFX-03 — Hız çizgileri ve darbe efektleri
- **Dosya:** `ahos_core/ahos/cartoon_bridge.py:fx_effect`
- **Test:** `tests/test_mek02_mek04_kam08_efx03.py` — 20 test ✅

---

## Dil Durumu (10 dil hedefi)

| # | Dil | TTS | Lipsync | Durum |
|---|-----|-----|---------|-------|
| 1 | Türkçe (TR) | edge-tts ✓ | rhubarb ✓ | HAZIR |
| 2 | Almanca (DE) | piper ✓ | ✓ YER-03 | HAZIR |
| 3 | İspanyolca (ES) | piper ✓ | ✓ YER-03 | HAZIR |
| 4 | Fransızca (FR) | piper ✓ | ✓ YER-03 | HAZIR |
| 5 | Arapça (AR) | edge-tts ✓ | ✓ YER-03 | HAZIR |
| 6 | Portekizce (PT) | edge-tts ✓ | ✓ YER-03 | HAZIR |
| 7 | Rusça (RU) | edge-tts ✓ | ✓ YER-03 | HAZIR |
| 8 | Hintçe (HI) | edge-tts ✓ | ✓ YER-03 | HAZIR |
| 9 | Kürtçe KMR | MMS ✓ ⚠️ CC-BY-NC | ✓ YER-03 | HAZIR (lisans kontrolü gerekli) |
| 10 | İngilizce (EN) | edge-tts ✓ | ✓ YER-03 | HAZIR |

⚠️ KMR lisansı: Meta MMS-TTS CC-BY-NC 4.0 → ticari kullanım için sahip onayı gerekli.

---

## Sprint-7 Özet

| Yetenek | Dosya | Test Sayısı | Durum |
|---------|-------|-------------|-------|
| YER-03 Çok-dil lipsync | lipsync_factory.py | 55 | ✅ |
| ANI-05 Follow-through | motion_secondary.py | 18 | ✅ |
| ANI-06 İkincil hareket | motion_secondary.py | 18 | ✅ |
| SEN-07 Çocuk kalıpları | script_quality.py | 8 | ✅ |
| QA-05 Adversarial QA | qa_adversarial.py | 24 | ✅ |
| URE-04 Maliyet ölçümü | episode_cost_meter.py | 11 | ✅ |
| URE-05 E2E 2 proje | test_ure05 | 4 | ✅ |
| SES-05 Ambiyans | audio_pipeline.py | 11 | ✅ |
| SES-07 Tepki sesleri | audio_pipeline.py | 11 | ✅ |
| MEK-02 Paralaks | cartoon_bridge.py | 20 | ✅ |
| MEK-04 Renk betiği | cartoon_bridge.py | 20 | ✅ |
| KAM-08 Storyboard | cartoon_bridge.py | 20 | ✅ |
| EFX-03 Efektler | cartoon_bridge.py | 20 | ✅ |

**Toplam: 151 yeni test, 13/13 yetenek tamamlandı.**

---

## Kalite Eksikleri (quality/BACKLOG.md)

| Kod | Durum | Not |
|-----|-------|-----|
| Q99-003 | BLOKE | RAM 1.5 GiB < 2 GiB gerekiyor |
| Q99-004 | Bekliyor | Başka ajan tamamlayacak |
| Q99-005 | Bekliyor | Başka ajan tamamlayacak |
| Q99-006 | Devam | owner_cli + source_context %0 kapsam |
