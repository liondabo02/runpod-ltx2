# AHOS Universal Art Production Factory — Phase 3

Dal: `feature/cline-universal-art-factory-p3` · Worktree: `AHOS-CLINE-ART-P3`
Kaynak commit: `18bd0eb5` (karakter fabrikası) · ChatGPT görsel dalı yalnız **okundu** (`d60c7797`).

## 1) Bulunan mevcut sistemler (yeniden yazılmadı)
`character_contract.py`, `character_library.py`, `design_flow.py`, `rig2d.py` (23 kontrol),
`rig_render.py` (`layers/1` + `Layer` + `load_layers`), `scene_builder.py`,
ChatGPT dalında `studio_sprite2d.py` (RGBA PNG katman zorunluluğu, `canonical_sha256`,
katman başına SHA, torso/head/mouth zorunlu, 3..40 katman, 24..4096 px).

## 2) Eklenen evrensel sanat sözleşmeleri
`ahos_core/ahos/art_contract.py`
`ProductionVisualBible` (stil imzası) · `CharacterArtBible` · `EnvironmentArtBible` ·
`StyleReference` · `ExpressionSheet` · `CostumeVariation` (kimlik kontrolleri kilitli) ·
`PropAsset` · `LayeredCharacterAsset` (`layers.json` üretir/doğrular) ·
`VisualContinuityRecord` · `AssetLicenseRecord`.

- Stil imzası yapım bazlıdır; karakter/ortam sözleşmesi farklı imza ile **reddedilir**.
- Kıyafet yalnız gövde/uzuv katmanlarını değiştirebilir; `head`, `eye.blink.*` kilitli.
- Lisans: `commercial_ok=True` yalnız izinli lisans + kanıt metni ile geçer (testli).

## 3) ART_PROVIDER_STATUS (gerçek ölçüm)
```
pollinations      READY (HTTP 200)   ücretsiz, anahtarsız, ağ gerekir
local_diffusers   BLOCKED_NO_MODEL   torch 2.8 CPU; model ağırlığı yok (indirilmedi)
comfyui           BLOCKED_SERVER_DOWN 127.0.0.1:8188 kapalı
```
Gerçek üretim denemesi: `PROVIDER_NOT_PNG` → **BLOCKED** (uç nokta PNG yerine başka içerik döndü).
Kayıt: `artifacts/art-factory/provider-report.json`.
**Ücretli API/hesap kullanılmadı.**

## 4) CHARACTER_ART_GENERATION / LAYER_EXTRACTION
- Üretim sağlayıcısı gerçek PNG vermediği için **karakter çizimi üretilmedi → BLOCKED**.
- Katman hattı yine de gerçek PNG'lerle **kanıtlandı** (`sprite_layers.py`):
  arka plan anahtarlama (kenardan bağlı bölge), kırpma, yerleşim, RGBA PNG yazımı,
  katman başına SHA-256, `layers.json` (`layers/1`) ve `rig_render.load_layers` ile doğrulama.
- QA: alfa kapsaması, **kenar halesi** (semi-alfa oranı > 0.35 → NEEDS_REVIEW),
  saydamlık yok/boş katman/çok küçük/tekrar hash → **FAILED**.

## 5) IDENTITY_CONTINUITY
`LayeredCharacterAsset.canonical_sha256` + katman hash'leri + `VisualContinuityRecord`
(episode, outfit, appearance SHA sürüm zinciri). Kanonik referans SHA'sı ile görsel
benzerlik **ayrı** doğrulamalardır; bu turda yalnız hash/kimlik zinciri test edildi,
görsel benzerlik QA'sı uygulanmadı (bkz. engeller).

## 6) EXPRESSION_SUPPORT
`ExpressionSheet` (≥3 ifade, her ifade için ağız dosyası, rig shape key eşlemesi:
`blink.L/R`, `smile`, `mouth_open`, `brow_up`). Kompozisyonda ağız açıklığı gerçek
yeniden boyutlandırma ile uygulanır (testli). Duyguya özel ağız **çizimleri** yok → BLOCKED.

## 7) 16_9_RENDER / 9_16_RENDER → PASS
Gerçek katmanlardan 12 kare kompozit → ffmpeg:
```
1280x720  · clip-1280.mp4 · ffprobe width/height doğrulandı
720x1280  · clip-720.mp4  · ffprobe width/height doğrulandı
kare 0 != kare 6 (gerçek hareket), dosya > 1 KB
```
Bunlar **teknik kanıt** kliplerdir; profesyonel animasyon olarak sunulmaz (TEST_ONLY).

## 8) VISUAL_QA
Nicel: çözünürlük, alfa kapsaması, semi-alfa/hale oranı, saydamlık, boş katman,
tekrar hash, kontrol kapsamı (head/torso/mouth), manifest sözleşmesi.
Öznel sanat kalitesi ve **görsel benzerlik** (sahne-arası kimlik) bu turda uygulanmadı.

## 9) RIGHTS_STATUS
`AssetLicenseRecord` + test: izinsiz lisansla `commercial_ok` **reddedilir**.
Pollinations çıktısının ticari lisansı doğrulanmadı → hiçbir üretim READY ilan edilmedi.

## 10) TEST / EXIT CODE
```
pytest tests/test_art_factory.py -q  → 9 passed · 0 failed · 0 skipped · exit 0
python -m py_compile (4 modül)       → exit 0
```

## 11) BLOCKERS
| # | Engel | Not |
|---|---|---|
B1 | Görsel sağlayıcı gerçek PNG vermiyor (`PROVIDER_NOT_PNG`) | Pollinations kota/format; yerel model yok |
B2 | Karakter/ortam çizimi | B1 çözülmeden üretilemez; sahte görsel üretilmedi |
B3 | Otomatik parçalama (segmentasyon) | Yalnız parça-bazlı üretim/anahtarlama var; tek PNG'den uzuv ayrıştırma yok |
B4 | Görsel benzerlik QA'sı | Histogram/NCC tabanlı karşılaştırma yazılmadı |
B5 | Duygu çizimleri | ağız/kaş seti yok |
B6 | Pilot hikâye (2 karakter, 2 sahne, 3 duygu, kıyafet değişimi) | B1–B5 nedeniyle **çalıştırılamadı** |

## 12) Dürüst sonuç
Evrensel **sanat sözleşmeleri + katmanlı sprite üretimi + rig uyumu + nicel görsel QA +
16:9/9:16 gerçek video çıktısı** kodla ve testle hazır. **Özgün karakter çizimi üretilmedi**
(sağlayıcı PNG vermedi); bu yüzden pilot hikâye ve profesyonel kalite iddiası yoktur.
