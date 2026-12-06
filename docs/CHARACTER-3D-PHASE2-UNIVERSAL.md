# AHOS Universal Character Factory — Phase 2 (evrensel sözleşme + süreklilik)

Dal: `feature/cline-character-3d-v1` · Worktree: `AHOS-CLINE-CHARACTER-3D`
Taban: `31e0ef09` · Blender: **kurulu değil** (10 yol arandı, `BLENDER_NOT_FOUND`)

## 1) Evrensel sözleşme (yeni modüller)
| Modül | İçerik |
|---|---|
`ahos_core/ahos/character_contract.py` | `UniverseBible`, `CharacterIdentity`, `CharacterAppearance`, `CharacterRig`, `CharacterPerformance`, `CharacterVoice`, `CharacterState`, `CharacterContinuity`, `CharacterRecord`; `build_character_record()` üretici girişi |
`ahos_core/ahos/character_library.py` | **Mevcut `ProductionRegistry`** üzerine kurulu kalıcı kütüphane: `save`, `register_recall`, `recall`, `add_state`, `continuity`, `verify_appearance`, `assert_not_swapped` |
`tools/character3d/capabilities.py` | Karakter türü → motor yetenek matrisi (kanıt alanlarıyla) |
`tools/character3d/design_flow.py` | Senaryo → ihtiyaç analizi → geri çağırma / yeni taslak / BLOCKED |
`tools/character3d/factory_cli.py` | `capabilities` ve `demo` komutları (gerçek kanıt üretir) |

**Kimlik ≠ durum:** `IDENTITY_FIELDS` (universe, id, tür, kanonik hash, yüz çapaları)
`STATE_FIELDS` (episode, sahne, kıyafet, duygu, poz, prop) ile kesişmez;
`validate_state_payload()` kimlik alanı taşıyan isteği reddeder.

## 2) Desteklenen karakter türleri matrisi (bu makine)
| Tür | Durum | Motor |
|---|---|---|
`humanoid_2d` | **ACTIVE** | rig2d (23 kontrol) + rig_render + ffmpeg |
`humanoid_3d` | **ENGINE_READY_BLENDER_MISSING** | rig_factory (24 kemik) + verify_rig + GLB denetleyici |
`quadruped` | **BLOCKED_NO_ENGINE** | dört ayak iskeleti yok |
`creature` | **BLOCKED_NO_ENGINE** | yaratık iskeleti yok |
`robot` | **BLOCKED_NO_ENGINE** | parça hiyerarşisi motoru yok |
`prop` | **BLOCKED_NO_ENGINE** | nesne rig'i yok |
`narrator` | **BLOCKED_VOICE_LICENSE** | onaylı ticari ses bankası yok |
Hiçbir satır `READY` değildir.

## 3) Gerçek üretim kanıtı
- **Desteklenen tür (humanoid_2d) gerçek zincir** (`test_humanoid_2d_chain_…`): rig2d iskeleti
  → `walk` aksiyonu → 8 PNG (240×320, PIL ile yeniden açıldı) → ffmpeg `walk.mp4` (>0 byte).
  `visible_motion > 0` ölçüldü.
- **3D zincir (model → armature → action → export → reopen): BLOCKED.**
  `blender_runner.reopen_blend(aden .blend)` → `BLOCKED / BLENDER_NOT_FOUND` (10 yoklama,
  `artifacts/character3d/blender-probe.json`). Aden `.glb` ayrıca **0 skin / 0 animation**.

## 4) Kimlik, sürüm, süreklilik (test kanıtı)
| Test | Sonuç |
|---|---|
`save → recall → v2` (kıyafet değişti) | kimlik parmak izi **aynı**, sürüm zinciri 1→2 |
kimlik alanı değişince `save` | `IDENTITY_DRIFT` ile **reddedildi** |
`ep1 / ep2 / ep10` kıyafet+duygu değişimi | `verdict=CONSISTENT`, `episodes=[ep1, ep2, ep10]`, 3 farklı kıyafet |
kurcalanmış state satırı | `verdict=DRIFT` |
aynı `character_id`, iki evren | farklı parmak izi/varlık SHA; ad alanı izolasyonu |
başka karakterin varlığı | `SWAP_DETECTED` + `ASSET_BELONGS_TO_OTHER_CHARACTER` |
kanonik aden kaydı (`studio/characters/aden/character.json`) | `RECALL_ONLY`, SHA eşleşiyor, `IDENTITY_VERIFIED` (kopya üretilmedi) |

## 5) Senaryo → ihtiyaç analizi (demo çıktısı)
```
@lina  → EXISTING (humanoid_2d, kayıtlı kimlik)   @robo → NEW (rig2d şablonu)
@dodo  → BLOCKED_ENGINE (quadruped: motor yok)     tür ipucu yok → NEEDS_REVIEW
producible=[lina, robo] · blocked=[dodo]
```
`artifacts/character3d/factory-demo.json` (continuity + design + identity doğrulaması).

## 6) Test / exit code
```
pytest tests/test_character_factory.py tests/test_character3d.py  → 30 passed · 0 failed · exit 0
  character_factory(15): sözleşme, state ayrımı, rig/voice reddi, sürüm, evren izolasyonu,
                         takas, ep1/2/10 süreklilik, DRIFT, kanon geri çağırma,
                         yetenek matrisi, tasarım akışı, 2D gerçek zincir, demo
  character3d(15): GLB denetimi pozitif/negatif, Blender yokluğu, aden/kaan regresyonu, 16'lı matris
python -m compileall tools/character3d ahos_core/ahos → exit 0
```

## 7) Kalan engeller
| # | Engel | Not |
|---|---|---|
B1 | Blender yok | 3D model/armature/action/export/reopen **BLOCKED** (kurulum sahip onayı ister) |
B2 | quadruped/creature/robot/prop | iskelet + ağırlık kuralları yazılmalı (rig_factory insan benzeri) |
B3 | narrator | ticari ses lisansı yok |
B4 | 16 karakterin çoğu | `studio/assets/character-library/<id>` yok; yalnız aden/kaan v1 var (mesh-only) |
B5 | 3D kimlik doğrulama | Blender reopen olmadan yalnız GLB düzeyinde doğrulanabiliyor |

## 8) Dürüst sonuç
Evrensel **sözleşme + kütüphane + süreklilik + senaryo analizi + yetenek matrisi** gerçek
kodla ve testle hazır. **Gerçek 3D karakter üretilmedi** çünkü Blender yok; 3D için
`ENGINE_READY_BLENDER_MISSING` durumu ve Blender geldiğinde izlenecek zincir kayıtlı.
