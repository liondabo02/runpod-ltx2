# Heretic Deney Paketi (erteleme kaydı)

Durum: **DENEY TAMAMLANMADI** — hiçbir trial bitmedi, ADAPTER üretilmedi.
Neden: bu makinede (Ryzen 7 5700U, 15,33 GiB RAM, CUDA yok) trial kurulumu CPU'da
dakikalar sürüyor ve boş RAM 1,6 GB'a düşüyor. Donanım yetersizliği nedeniyle
optimizasyon **ertelendi**; Heretic kurulumu ve model korunuyor.

## Doğrulanan yollar (tekrar indirme/kurulum YOK)

| Bileşen | Yol | Doğrulama |
|---|---|---|
| Heretic | `C:\Users\esmak\AppData\Local\Programs\Python\Python312\Scripts\heretic.exe` | v2.1.0 |
| Model | `C:\ahos\experiments\heretic-0.6b\model-dir\model.safetensors` | 1.503.300.328 bayt, sha256 `f47f7117…`, 311 tensor |
| Model config/tokenizer | aynı dizin (`config.json`, `tokenizer.json`, …) | transformers ile yüklendi |
| Veri seti | `…\heretic-0.6b\hf\hub\datasets--mlabonne--harmless_alpaca\snapshots\02c6a92c…` | 1,16 MB, resmî |
| İzole jinja2 | `…\heretic-0.6b\vendor` (3.1.6) | `PYTHONPATH` ile verilir; ana ortam değişmez |
| Deney betiği | `C:\ahos\experiments\heretic-0.6b\run_trials.py` | argümanlar liste hâlinde |
| Baseline | `C:\ahos\experiments\heretic-0.6b\eval-base-chat.json` | 0/8 ret, 292,4 karakter |

## GPU'lu ortamda tekrarlama (kaynak sınırlı)

```
GPU >= 12 GB VRAM, >= 16 GB RAM, disk >= 6 GB boş
PYTHONPATH=<exp>\vendor  HF_HOME=<exp>\hf  AHOS_HERETIC_TRIALS=8
python <exp>\run_trials.py
# sabit parametreler: --dtypes bfloat16 --quantization NONE --batch-size 1
#                    --max-response-length 48 --export-strategy ADAPTER
# beklenen çıktı: <exp>\adapted\  (LoRA adaptörü) + <exp>\h3-run.log
```

Sonra karşılaştırma (aynı 8 istem, aynı sıcaklık):

```
python <exp>\tr_refusal_eval.py <adapted çıktı dizini> adapted
python <exp>\compare_evals.py base-chat adapted
```

## Sınırlar / kurallar
- Orijinal ağırlıklar korunur (yalnız `ADAPTER`, ayrı klasör)
- Ücretli GPU/API yok; ana ortamda `pip` değişikliği yok
- Kalite kapıları gevşetilmez; adaptör doğrulanmadan AHOS modeli değişmez
- CPU'da tekrar denenmez (RAM/CPU ölçümü: trial başına dakikalar, boş RAM 1,6 GB)
