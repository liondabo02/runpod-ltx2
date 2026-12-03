# AHOS Çizgi Film Şirketi — Görev Kuyruğu
_Kaynak: studio/engine_capabilities.json + quality/BACKLOG.md_
_Güncelleme: 2026-12-03_

## Şirket Hedefi
Otonom AI çizgi film şirketi: senaryo → karakter → ses → müzik → dublaj (10 dil) → teslim.
Sahip yalnızca onay/fikir verir; sistem kendi kendine üretir.

## Motor Durumu
- Toplam yetenek: 79
- Kanıtlı: 66
- **Eksik: 13**

---

## P0 — KRİTİK (Şirket yayına giremez)

### [ ] YER-03 — Dublajda dudak senkronu
- **Neden kritik:** 10 dil dublaj hedefi var ama dudak senkronu yalnızca Türkçe için çalışıyor.
  Almanca/İspanyolca/Kürtçe vb. dublajlarda ağız hareketi Türkçe konuşmayı takip ediyor → yayınlanamaz.
- **Yapılacak:** `tools/studio_backends/lipsync_factory.py` → her dil için viseme üretimi
- **Kabul kapısı:** TR + DE + KMR için dudak testi geçmeli; `engine_capabilities.json` YER-03 kanıtı eklenecek
- **Dosyalar:** `tools/studio_backends/lipsync_factory.py`, `ahos_core/ahos/lipsync.py`

---

## P1 — YÜKSEK (Kalite ve iş hedefleri için)

### [ ] ANI-05 — Takip ve bindirme (saç, kulak, giysi gecikmesi)
- Karakter hareket edince saç/kıyafet geri kalır; şu an her şey aynı anda hareket ediyor
- **Dosya:** `ahos_core/ahos/animation_studio.py`

### [ ] ANI-06 — İkincil hareket
- El sallama / dans esnasında diğer uzuvlarda küçük destekleyici hareketler yok
- **Dosya:** `ahos_core/ahos/animation_studio.py`

### [ ] SEN-07 — Çocuk programı yazım kalıpları
- Hedef kitle çocuklar; tekrar/çağrı-cevap/ödül anı kalıpları senaryo motorunda ölçülmüyor
- **Dosya:** `tools/script_quality.py`

### [ ] QA-05 — Bağımsız QA (bilerek eklenmiş hata tespiti)
- Üretim hataları QA tarafından yakalanmıyor; sahte PASS riski var
- **Dosya:** yeni `tools/qa_adversarial.py`

### [ ] URE-04 — Bölüm başı gerçek maliyet ölçümü (≤ 1 EUR hedef)
- Üretim maliyeti takip edilmiyor; bütçe kontrolsüz
- **Dosya:** `ahos_core/ahos/costs.py`

### [ ] URE-05 — 2 farklı proje ile uçtan uca üretim testi
- Kaynak değişmeden iki farklı dizi üretimi test edilmemiş
- **Dosya:** yeni `tests/test_two_project_e2e.py`

---

## P2 — ORTA (Kalite iyileştirme)

### [ ] SES-05 — Ortam sesi (ambiyans katmanı)
- Mekâna göre arka plan sesi yok (okul, park, ev farklı duyulmuyor)
- **Dosya:** `ahos_core/ahos/audio_pipeline.py`

### [ ] SES-07 — Nefes ve tepki sesleri
- Gülme, iç çekme, şaşırma sesleri yok
- **Dosya:** `ahos_core/ahos/audio_pipeline.py`

### [ ] MEK-02 — Kamera paralaks katmanları
- Arka plan tek katman; derinlik hissi yok
- **Dosya:** `ahos_core/ahos/cartoon_bridge.py`

### [ ] MEK-04 — Renk betiği
- Sahne duygusuna göre renk tonu değişmiyor (hüzün → soğuk, neşe → sıcak)
- **Dosya:** `ahos_core/ahos/cartoon_bridge.py`

### [ ] KAM-08 — Derinlik ve storyboard sahnelemesi
- Kamera yalnız 2D hareketli; ön/arka plan derinliği yok
- **Dosya:** `ahos_core/ahos/cartoon_bridge.py`

---

## P3 — DÜŞÜK

### [ ] EFX-03 — Hız çizgileri ve darbe efektleri
- Aksiyon sahnelerinde çizgi/darbe efekti yok
- **Dosya:** `ahos_core/ahos/cartoon_bridge.py`

---

## Dil Durumu (10 dil hedefi)

| # | Dil | TTS | Lipsync | Durum |
|---|-----|-----|---------|-------|
| 1 | Türkçe (TR) | edge-tts ✓ | rhubarb ✓ | HAZIR |
| 2 | Almanca (DE) | piper ✓ | ❌ | YER-03 bekliyor |
| 3 | İspanyolca (ES) | piper ✓ | ❌ | YER-03 bekliyor |
| 4 | Fransızca (FR) | piper ✓ | ❌ | YER-03 bekliyor |
| 5 | Arapça (AR) | edge-tts ✓ | ❌ | YER-03 bekliyor |
| 6 | Portekizce (PT) | edge-tts ✓ | ❌ | YER-03 bekliyor |
| 7 | Rusça (RU) | edge-tts ✓ | ❌ | YER-03 bekliyor |
| 8 | Hintçe (HI) | edge-tts ✓ | ❌ | YER-03 bekliyor |
| 9 | Kürtçe KMR | MMS ✓ ⚠️ CC-BY-NC | ❌ | YER-03 + lisans kontrolü |
| 10 | İngilizce (EN) | edge-tts ✓ | ❌ | YER-03 bekliyor |

⚠️ KMR lisansı: Meta MMS-TTS CC-BY-NC 4.0 → ticari kullanım için sahip onayı gerekli.

---

## Kalite Eksikleri (quality/BACKLOG.md)

| Kod | Durum | Not |
|-----|-------|-----|
| Q99-003 | BLOKE | RAM 1.5 GiB < 2 GiB gerekiyor |
| Q99-004 | Bekliyor | Başka ajan tamamlayacak |
| Q99-005 | Bekliyor | Başka ajan tamamlayacak |
| Q99-006 | Devam | owner_cli + source_context %0 kapsam |

---

## Sıradaki Adım
**YER-03** — `lipsync_factory.py` tüm dilleri destekleyecek şekilde güncelle, testler yaz, kanıt ekle.
