# AHOS — Worker Activation (roster → gerçek motor → merkezi kuyruk)

Tarih: 2026-12-06 · Dal: `feature/studio-main-integration-v2`

## Ne yapıldı
`studio/agents/studio-roster.json` (15 işçi) **mevcut** motorlara bağlandı; 4 işçi gerçek
artefakt + bağımsız QA ile merkezi görevi tamamlıyor. Yeni framework/kuyruk/işçi yok.

| Dosya | Rol |
|---|---|
| `ahos_core/ahos/studio_workforce.py` | roster → motor bağı, aktivasyon matrisi, `run_worker_task`, `worker_history` |
| `ahos_core/ahos/qa_worker.py` | bağımsız QA süreci (video + görüntü profili), QA mission claim |
| `ahos_core/ahos/qa_lead.py` | QA raporunun bağımsız ikinci imzası (hash/şema/kontrol doğrulama) |
| `ahos_core/tests/test_worker_activation.py` | 9 test (3 işçi E2E + 3 negatif + yetki + hafıza) |
| `ahos_core/tests/test_worker_queue_capacity.py` | 2 test (300 pending sınırı + retry trigger) |

## Durum matrisi
- `ACTIVE` (4): `rig`, `animation`, `render`, `qa` — hepsi gerçek testle COMPLETED üretiyor.
- `BLOCKED` (11): gerekçeleri `BINDINGS` içinde. `finance` (costs.estimate/guard) ve
  `data` (failure_analytics.analyse) motoru **var** ama domain QA kapısı tanımlı olmadığı
  için bağlanmadı; `voice`/`lipsync` lisanslı ses bankası yok; `character_model` armature yok.

## Kanıt (bu makinede çalıştırıldı)
- `animation`: 12 kare @12fps → 12 PNG + mp4; `motion_score=0.068` (eşik 0.02).
- `rig`: `layers.json` + `rig-pose.png` → **görüntü profili** QA (video zorunlu değil);
  `png_readable`, `json_valid`, `style_outline_ok` (≥0.0015), `style_contrast_ok` (≥25).
- `render`: 12 karelik dizin → `render.mp4`; `motion_ok` + `duration_ok` PASS.
- QA yetkisi: QA süreci `<prod>:<scene>:<shot>:qa` görevini kuyruktan **claim** eder
  (`lease_owner=qa-01`), `qa-lead` ikinci süreç hash/şema/kontrol doğrular, QA görevi
  COMPLETED olur. PID farkı tek başına yetki sayılmaz.
- Negatif: hash bozulması → `HASH_MISMATCH`; bozuk PNG → `png_readable:…=False` →
  ikisinde de merkezi görev COMPLETED olmaz.
- Kuyruk: 300 pending'te 301. enqueue `QueueCapacityError`; görev alınınca yer açılır;
  kuyruk boşalınca kabul normale döner; sınırdayken RUNNING→PENDING retry trigger'ı engeller.

## Hafıza / öğrenme
`worker_history()` işçinin kendi `tasks.jsonl` kayıtlarını salt okunur okur (testli).
`memory_vault` / `self_learning` / `failure_analytics` **çalıştırılmadı** → ACTIVE değil.

## Bilinen sınırlar
1. `scene`/`edit`/`distribution` motorları bu hatta bağlı değil.
2. `voice` lisanslı banka olmadan kapalı; sahte onay üretilmedi.
3. Ana dal (`AHOS-work-s1`) bu çalışmada **değiştirilmedi**.

