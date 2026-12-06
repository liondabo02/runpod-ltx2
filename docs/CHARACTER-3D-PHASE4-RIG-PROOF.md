# Aden — GERÇEK 3D RIG KANITI (Phase 4)

Blender **kuruluydu**, önceki taramam dar kaldığı için kaçırmıştım:
```
C:\actions-runner\_work\blender-4.5.16-windows-x64\blender.exe   → Blender 4.5.16 LTS
C:\actions-runner\_work\AHOS_TOOLS\Blender52\...\blender.exe     → 5.2.3
C:\Users\esmak\Desktop\dc-test\AHOS-TOOLS\blender-4.5.17-...      → 4.5.17
```

## Üretim (bu makinede, gerçek Blender süreçleri)
1. `--mode derive` (aden-character-v1.blend) → **24 kemik, height 1.190 m** spec
2. `--mode build --render none` → armature + skinning + 5 shape key + 3 action +
   `aden-rigged.blend` + `aden-rigged.glb` + `rig-manifest.json`
3. `verify_rig.py` bağımsız süreçte yeniden açtı:
```
VERIFY_OK bones=24 meshes=60 verts=28694 keys=5 actions=3
```
4. Bağımsız GLB sözleşme denetimi (`tools/character3d/glb_inspect`):
```
status = PASS · problems = [] · skins=1 · joints=24
animations = ["blink_smile", "idle_wave", "walk_cycle"]
unweighted_vertices = 0
```

## Kimlik / dosya hash'leri
```
aden-rigged.blend  568936b9aac0e962…  (~ boyut EVIDENCE.json)
aden-rigged.glb    27c7c34a0eea2295…
```
Tam kayıt: `artifacts/character3d/aden-rig/EVIDENCE.json`
Büyük dosyalar repoya eklenmedi; yerel yol:
`C:\actions-runner\_work\AHOS-CLINE-ART-P3\artifacts\character3d\aden-rig\built\`

## Anlamı
- 3D karakter hattı **BLOCKED değil**: model → armature → ağırlık → action → GLB → reopen
  zinciri gerçek dosyalarla kanıtlandı.
- Bu, Phase 1–3'te "BLOCKED" denen 3D üretim engelinin **kalktığı** anlamına gelir;
  kalan iş render (kare/MP4), ses ve sanat üretimi.

## Sıradaki adım (bu kanıtın üstüne)
1. `aden-rigged.blend` üzerinden idle/walk/blink karelerini render et (EEVEE/Workbench, CPU).
2. Kareleri ffmpeg ile 16:9 ve 9:16 MP4'e çevir, `studio_qa` ile hareket/süre ölç.
3. Aynı `--mode derive/build` zincirini diğer karakterlere uygula (her karakterin .blend'i varsa).
