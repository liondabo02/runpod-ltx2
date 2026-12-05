# AHOS — Worker Activation (roster → gerçek motor → merkezi kuyruk)

Tarih: 2026-12-05 · Dal: `feature/studio-main-integration-v2`

## Ne yapıldı
`studio/agents/studio-roster.json` (15 işçi) **mevcut** motorlara bağlandı ve bir işçi
merkezi kuyrukta gerçek bir görevle uçtan uca çalıştırıldı. Yeni framework / yeni kuyruk
/ yeni işçi tanımı **yok**.

| Dosya | Rol |
|---|---|
| `ahos_core/ahos/studio_workforce.py` | roster → motor bağı, aktivasyon matrisi, `run_worker_task` |
| `ahos_core/ahos/qa_worker.py` | bağımsız QA süreci (dosyaları kendi okur, hash'i yeniden hesaplar) |
| `ahos_core/tests/test_worker_activation.py` | 6 test (pozitif + negatif + fail-closed) |

## Durum matrisi (özet)
- `ACTIVE` (2): `animation`, `qa` — uçtan uca testli.
- `ACTIVE_ENGINE_ONLY` (2): `rig`, `render` — motor çalışıyor, kanıt kapısı bu akışta tamamlanmadı.
- `BLOCKED` (11): `voice`, `lipsync`, `director`, `character_model`, `scene`, `edit`, `finance`,
  `security`, `research`, `data`, `distribution` — her biri gerekçeli.

## Kanıt (bu makinede çalıştırıldı)
- `animation` görevi: `walk`, 12 kare @12fps → 12 PNG + `animation.mp4` (13 artefakt),
  `motion_score=0.06806` (eşik 0.02), `style_outline_ok=0.0352`, `duration_delta=0.0`.
- Claim: `lease_owner=animation`, `attempts=1`; üretim PID ≠ QA PID (ayrı süreç).
- Kanıt: `qa-evidence/1`, `artifact_hashes` = 13 (QA kendi hesapladı), `valid=true`,
  `failed_checks=[]` → merkezi görev `COMPLETED`.
- Negatif: hash bozulduğunda `HASH_MISMATCH` → `valid=false` → görev **COMPLETED olmaz**.
- `rig` (engine-only): `layers.json` + `rig-pose.png` üretildi, QA `VIDEO_MISSING` → COMPLETED yok.

## Bilinen sınırlar
1. QA kimliği **ayrı süreç + bağımsız hash yeniden hesabı** ile kurulur; ikinci bir
   kuyruk-claim zinciri (QA için ayrı mission lease'i) **kurulmadı** — BLOCKED, kayıt altında.
2. `voice`/`lipsync` lisanslı ses bankası olmadığı için kapalı; sahte onay üretilmedi.
3. Ana dal (`AHOS-work-s1`) bu çalışmada **değiştirilmedi**.
