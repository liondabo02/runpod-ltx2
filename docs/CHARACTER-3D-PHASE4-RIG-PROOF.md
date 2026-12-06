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

## Phase 5 — GERÇEK ANİMASYON + SES (bu turda üretildi)

```
render:  blender -b aden-rigged.blend --python tools/character3d/render_rig_action.py
         -- frames-walk walk_cycle 32 512   →  32 PNG (0.06 s/kare, Workbench CPU)
         RENDER_OK action=walk_cycle frames=32
mp4   :  ffmpeg 24 fps
         aden-walk-16x9.mp4        1280x720   1.33 s
         aden-walk-9x16.mp4         720x1280  1.33 s
ses   :  edge-tts 7.3.1 (tr-TR-EmelNeural)  → narration.mp3 (35.568 B)
         aden-walk-16x9-voice.mp4   1280x720 + audio   1.41 s
```
Kanıt: `artifacts/character3d/aden-rig/VIDEO-EVIDENCE.json`
(32 kare, ilk/son kare SHA-256, dosya boyutları/hash'leri)

Bunlar **teknik kanıt** klipleridir: gerçek riglenmiş karakterin gerçek aksiyon kareleri,
gerçek TTS sesi. Sanatsal kalite (ışık/kompozisyon/oyunculuk) ayrı bir iş kalemidir.

1. `aden-rigged.blend` üzerinden idle/walk/blink karelerini render et (EEVEE/Workbench, CPU).
2. Kareleri ffmpeg ile 16:9 ve 9:16 MP4'e çevir, `studio_qa` ile hareket/süre ölç.
3. Aynı `--mode derive/build` zincirini diğer karakterlere uygula (her karakterin .blend'i varsa).
