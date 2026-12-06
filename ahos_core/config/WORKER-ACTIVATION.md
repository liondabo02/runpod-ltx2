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
| `ahos_core/tests/test_worker_queue_capacity.py` | 3 test (300 pending sınırı + retry/BLOCKED kurtarma + lease ertesi) |

## Kuyruk retry güvenliği (bu turda düzeltildi)
- **Kök neden:** 300 pending'te `fail()` retry'ı PENDING'e zorluyordu; DB trigger
  (`ahos_pending_update_cap`) `RAISE(ABORT)` → transaction iptal → görev RUNNING'de asılı.
  Aynı trigger `claim_next()`'in expired-lease kurtarmasını da iptal ettiği için **her claim**
  başarısız oluyordu (kuyruk kilitlenmesi).
- **Düzeltme:** `fail()` artık kapasite doluyken mevcut `BLOCKED` durumuna geçer
  (`last_error="retry_deferred_pending_capacity: …"`, attempts korunur, kira bırakılır).
  `claim_next()` ve `queue_recovery.recover()` yalnız **kalan kapasite kadar** satırı geri açar;
  `recover()` kapasite açılınca BLOCKED retry'larını yeniden kuyruğa alır (`requeued_blocked`).
  Sınır (300) değiştirilmedi; yeni durum/ikinci kuyruk yok.

## Durum matrisi
- `ACTIVE` (6): `rig`, `animation`, `render`, `finance`, `data`, `qa` — hepsi gerçek testle COMPLETED.
- `BLOCKED` (9): gerekçeleri `BINDINGS` içinde (`voice`/`lipsync` lisans, `character_model`
  armature, `scene`/`edit`/`distribution`/`security`/`research`/`director` motor yok).

## Kanıt (bu makinede çalıştırıldı)
- `animation`: 12 kare @12fps → 12 PNG + mp4; `motion_score=0.068` (eşik 0.02).
- `rig`: `layers.json` + `rig-pose.png` → görüntü QA (`png_readable`, `json_valid`,
  `style_outline_ok` ≥0.0015, `style_contrast_ok` ≥25).
- `render`: 12 karelik dizin → `render.mp4`; `motion_ok` + `duration_ok`.
- `finance`: `costs.estimate`+`guard` → `budget-report/1` (0.735 USD, cap 1.0,
  `spent_eur=0`, `estimate_only=true`); QA: şema, `numeric_valid`, `total_valid`,
  `total_matches_lines`, `within_cap`, `guard_consistent` → COMPLETED. Cap aşılırsa
  `BudgetRefusal` → COMPLETED yok.
- `data`: `failure_analytics.analyse` (sentetik jsonl) → `analytics-report/1`
  (4 görev / 2 teslim / 2 başarısız / 4 sinyal); QA: şema, sayı tutarlılığı,
  `source_hashes_match`, `source_record_counts_match` → COMPLETED. Kaynak dosya
  değişirse QA reddeder.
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

