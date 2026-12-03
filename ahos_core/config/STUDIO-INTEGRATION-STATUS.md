# Studio Entegrasyon Durumu (v2)

Taban: ana AHOS `49119fa6` · Dal: `feature/studio-main-integration-v2` · Commit: `6f517c7f`

## Tek görev otoritesi

| Bileşen | Rol | Kanıt |
|---|---|---|
| `autonomous_company.PersistentMissionQueue` | **Tek canlı görev otoritesi** (`enqueue`/`claim_next`/`complete`/`fail`) | `central_bridge` yalnız bu API'yi çağırır |
| `studio_queue.py` | **Kütüphane** — canlı planlayıcı DEĞİL | Tek importer: `studio_executor.py`; `studio_runtime`/`central_bridge` import etmiyor |
| `registry.release` | Yalnız kira bırakır (görev tamamlama değil) | `central_bridge` tamamlama için kullanmıyor |

## Bağlı olan (gerçek)

- `central_bridge` → `PersistentMissionQueue.complete()` → merkezi `COMPLETED` (E2E kanıtlı).
- `scene_builder` / `studio_av` → `studio_executor.make_video` (gerçek mp4).
- `studio_qa.verify_production` → ayrı subprocess, gerçek medya; `qa-evidence/1` kanıt.
- `rig2d` / `rig_render` → gerçek PNG kare üretimi + ölçülebilir görsel güvenlik.

## Bağlı OLMAYAN (açık boşluk)

`studio_runtime.py` içinde `studio_executor`, `scene_builder`, `studio_av`, `central_bridge`
referansı **yok** (grep: 0 eşleşme). Yani **Holding'in mevcut studio_runtime hattı** yeni
motorlara yönlenmiyor; yeni motorlar yalnız kendi görev yollarıyla (central_bridge + studio_executor)
çalışıyor.

### En küçük bağlantı önerisi (henüz uygulanmadı)

`studio_runtime`'daki `animation` aşaması, `department=="studio"` ve `stage=="animation"` için:

```python
from .studio_executor import run_production_tasks
run_production_tasks(production, scene, queue_root=..., artifacts_root=..., report=...)
```

Böylece Holding görevi → mevcut kuyruk → stüdyo motoru zinciri kurulur. Bu değişiklik
`studio_runtime`'ın mevcut aşama listesini bozmadan yapılabilir; ancak **ayrı test + sahip onayı**
gerektirir (ana üretim hattını etkiler).

## İsim/bağımlılık kontrolü

- `studio_executor` ↔ `document_executor`: **çakışma yok** (karşılıklı import yok).
- Yeniden adlandırma gerekmiyor.

## Test durumu

| Koşu | Sonuç |
|---|---|
| Stüdyo testleri (18 dosya) | 90 passed, exit 0 |
| Holding+stüdyo birlikte (`-k` filtresi) | **195 passed, 1517 deselected, exit 0** |
| Ana repo `AHOS-work-s1` | 60 dirty korundu (salt okunur) |

## Ticari durum

Test puppet + kısa TTS cümlesi ile **teknik kabul** seviyesinde. Profesyonel/tickari onay YOK;
kanonik karakter kimliği (SHA-256 referans) doğrulanmadığı için `COMMERCIAL_APPROVED` üretilmedi.
