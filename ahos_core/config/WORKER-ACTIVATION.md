# AHOS — Worker Activation (roster → gerçek motor → merkezi kuyruk)

Tarih: 2026-12-06 · Dal: `feature/studio-main-integration-v2`

## Ne yapıldı
`studio/agents/studio-roster.json` içindeki 15 rolün **8'i sınırlı ve açıkça tanımlı
görevlerde** gerçek artefakt + bağımsız QA ile merkezi görevi tamamlıyor.
Bu, bütün rol sözleşmelerinin veya ticari film üretiminin tamamlandığı anlamına gelmez.
Yeni framework/kuyruk/işçi yok.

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
- `ACTIVE` (8): `rig`, `animation`, `render`, `finance`, `data`, `qa`,
  `distribution` (yalnız `delivery.package` / local staging),
  `security` (yalnız `rights.report`, otomatik telif onayı yok).
- `BLOCKED` (7): `voice`/`lipsync` lisans, `character_model` armature,
  `scene`/`edit`/`research`/`director` motor veya hak/onay eksikleri.
- `security` kanıt dosyaları ve varlık SHA-256 değerlerini kontrol eder;
  `release_permitted=false`, `owner_approval=false` ve
  `legal_review_required=true` her zaman korunur.
  Gerçek hukuki/ticari kullanım haklarının incelenmesi hâlâ ayrı engeldir.
- `distribution` **YouTube yayınlama, çoklu dil, altyazı ve telif hakkı onayı değildir**.
  Gerçek MP4 için ZIP + hash/ffprobe QA üretir; manifest `commercial_release_approved=false`.
- QA-lead ikinci imzası artık ayrı `qa-lead` merkezi görevi ve lease'i üzerinden doğrulanıyor.
- Gerçek `episode.mp4` video+ses montajı test edildi. Ses-görüntü süresi >0.25 saniye
  farklıysa montaj `ANIMATION_AUDIO_TIMELINE_MISMATCH` ile fail-closed kalır.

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
1. `scene`/`edit` profesyonel motorları henüz bağlı değil;
   `distribution` yalnız yerel paketleme yapıyor, platform yayını/çok dillilik yok.
2. `voice` lisanslı banka olmadan kapalı; sahte onay üretilmedi.
3. Ana dal (`AHOS-work-s1`) bu çalışmada **değiştirilmedi**.

