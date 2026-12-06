# AHOS Character 3D Factory — Phase 1 (doğrulama katmanı)

Dal: `feature/cline-character-3d-v1` · Worktree: `AHOS-CLINE-CHARACTER-3D`
Taban: `31e0ef09783eb07a73d1340ac6b8ce8479638da2`

## Blender durumu → **BLOCKED**
```
which(blender)                     : yok
C:\Program Files\Blender*          : yok
C:\Program Files (x86)\Blender*    : yok
C:\blender*, steam, scoop          : yok
python -c "import bpy"             : ModuleNotFoundError
AppData\Local\Blender Foundation   : yalnız gl-shader-cache (kurulum değil)
```
Sistem değiştirilmedi (kurulum yapılmadı). Gerçek `.blend` reopen, armature üretimi ve
hareket testleri **BLOCKED**; yerine saf Python doğrulayıcılar tamamlandı.

## Aden gerçek varlık denetimi (GLB ikili düzeyinde)
```
blend : aden-character-v1.blend  3.904.432 B  sha 288f2c8e…22f3d  (manifest ile eşit)
glb   : aden-character-v1.glb    1.327.932 B  sha dbd4fb5c…25d1  (manifest ile eşit)
glb   : glTF 2.0 · 60 mesh · 33.073 vertex · **0 skin · 0 animation**
attrs : NORMAL, POSITION, TEXCOORD_0  → JOINTS_0 / WEIGHTS_0 YOK
spec  : rig-spec-source.json şema ahos.character-rig.v2 · **0 kemik** (24 bekleniyor)
manifest: rig_status = NOT_STARTED · identity_status = PENDING_IDENTITY_REVIEW
SONUÇ : mesh-only; armature/weighting/actions **yok** → verify FAIL (PASS değil)
```

## Kaan (karşılaştırma)
```
spec  : rig-spec.json şema ahos.character-rig-spec.v1 · **24 kemik** · 6 shape key · 3 action → sözleşme PASS
glb   : skin/animation YOK · model-manifest.json YOK
SONUÇ : PARTIAL (sözleşme hazır, export riglenmemiş)
```

## Bu turda eklenen araçlar (motor-bağımsız, gerçek dosya okur)
| Dosya | İş |
|---|---|
`tools/character3d/rig_contract.py` | 24 kemik + 6 shape key + 3 action sözleşmesi; `validate_spec()` |
`tools/character3d/glb_inspect.py` | GLB header/chunk/accessor parse; skin, joint, IBM, JOINTS_0/WEIGHTS_0, ağırlık toplamı, joint aralığı, animation süresi |
`tools/character3d/blender_runner.py` | Blender arama (env→PATH→kurulum yolları), headless koşu, yoksa `BLOCKED` + aranan yollar |
`tools/character3d/verify_character_3d.py` | manifest hash + spec + GLB + reopen → `PASS/FAIL/PARTIAL/BLOCKED` |
`tools/character3d/canon_matrix.py` | 16 kanonik referans → `READY/PARTIAL/BLOCKED` |

## 16 karakter matrisi (gerçek tarama)
```
READY    : 0
PARTIAL  : 2   (01 aden, 02 kaan)
BLOCKED  : 14  (03…16: studio/assets/character-library/<id>/v1 yok)
```
Kanonik referanslar tek tek SHA-256 ile kayıtlı (`artifacts/character3d/canon-matrix.json`).

## Testler
```
python -m pytest tests/test_character3d.py -q   → 15 passed · exit 0
içerik: sözleşme (kaan PASS / aden v2 FAIL), GLB pozitif fixture,
        negatives: skin yok, sıfır ağırlık, joint aralığı, eksik kemik,
        eksik action, bozuk GLB, hash uyuşmazlığı, Blender yokluğu,
        aden/kaan gerçek varlık regresyonu, 16 satır matris + kimlik hash tekilliği
```

## Blender geldiğinde izlenecek GERÇEK yol (sırayla)
1. `blender -b <model.blend> --factory-startup --python tools/studio_backends/rig_factory.py -- --mode derive --character aden --out specs/aden.json`
2. `--mode build --spec specs/aden.json --out out/aden` (armature + skin + shape keys + 3 action)
3. `blender -b out/aden.blend --python tools/studio_backends/verify_rig.py -- out/aden-verify.json`
   → `VERIFY_OK` beklenir (bones ≥ 10, parented == meshes, unweighted 0, keys ≥ 5, actions ≥ 3)
4. `.glb` export (skin + animasyonlar) → `tools.character3d.verify_character_3d` **PASS** vermeden
   hiçbir karakter READY sayılmaz.

## Dürüst sonuç
Phase 1'de **gerçek 3D karakter/armature ÜRETİLMEDİ** (Blender yok). Üretilen şey:
gerçek dosyaları okuyan, sahte PASS'i reddeden **doğrulama ve kabul katmanı** +
mevcut durumun kanıtı (aden mesh-only).
