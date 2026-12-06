# AHOS HOLDING — ANA BITIRME PLANI
Guncelleme: 2026-12-06 | Proje: youtuber / AHOS Holding
Kaynak dal: feature/ahos-autonomous-production-p5
Son onayli baslangic commit'i: a6649e52080754e079f4e679a6ba8d6c2a79ca98

## Durum sözleşmesi
- VERIFIED: Kaynak kodu + gerekli testler + ilgili gerçek üretim/entegrasyon kanıtı mevcut.
- PARTIAL: Bazı parçalar doğrulandı; bitiş kriterlerinin tamamı sağlanmadı.
- MISSING: Gerekli işlev bu üretim hattında mevcut değil.
- UNVERIFIED: Başka modül/repo olabilir; bu turda çalıştığı kanıtlanmadı.
- BLOCKED: Açık bir bağımlılık tamamlanmadan ilerleyemez.
Modül sayısı, kod satırı, test dosyası adedi veya daha önce sunulan rapor bitiş kanıtı DEĞİLDİR.
Bir kilometre taşı ancak bağımsız kabul kriteri sağlanınca VERIFIED olur.

## Başlangıç durumu — doğrulanmış
- Kahta repo: 265 Python modülü; 308 test dosyası (dosya sayısı, kalite puanı değil).
- Çalışma dalı: feature/ahos-autonomous-production-p5
- Son küçük test grubu: 42 PASS (tüm repo testi değil).
- Gerçek pilot: artifacts/runs/universal-rig-gate-20261206/scene/scene-p4.mp4
- Pilot video: 16.000s, 24 FPS, 384 kare, 640x360, H.264 + AAC.
- Pilot QA: FAIL (ikinci konuşmacı görüntü tabanlı lip-sync).
- Shot conformance: FAIL (5 planlanan / 2 render edilen çekim).
- Rig analizi: iki karakterde PARTIAL (her birinde 5 unmapped bone).
- Her karakter için özelleştirilmiş yeni görünüm yaratma ve 8 dakika bölümü: doğrulanmadı.

## Bitirme sırası: başlıklar, kanıt ve kabul

| No | Başlık | Şimdi | Bitiş kriteri / kabul | Bağımlılık |
|---|---|---|---|---|
| 00 | Repo, kanıt ve tek kaynaklı ilerleme defteri | PARTIAL | Ana depolar/çalışan dallar/gerçek görevler envanteri; değişiklik ve kanıt bağlantısı, her tur güncelleme | — |
| 01 | Senaryodan dinamik çekim planı -> gerçek Blender çekimi | BLOCKED | 5 planlanan çekim 5 doğru kamera/özne/başlangıç/bitiş olarak render; QA conformance PASS | 00 |
| 02 | Evrensel karakter kayıt sistemi ve gerçek rig yükleme | PARTIAL | Yeni ID ve farklı iki gerçek rig, isim bazlı kod olmadan aynı pipeline'da | 01 |
| 03 | Hareket aktarımı, IK/FK, ayak kilitleme, jest ve Acting Engine | PARTIAL | Kayıtlı semantik hareketler render'a işlenir; IK/ayak/animasyon süreklilik testi geçer | 02 |
| 04 | Genel amaçlı fonem/viseme ve görünür dudak senkronu | PARTIAL | İki farklı rig + başka ağız yapısı; zaman, oklüzyon ve görünür ağız QA; fonem doğrulama | 02 |
| 05 | Otomatik yönetmen / kadraj / tepki / kamera sürekliliği | PARTIAL | Girdiye göre en az 3 farklı sahne planında otomatik doğru çekimler | 01,03 |
| 06 | Sahne, dekor, prop, ışık, Eevee profesyonel kalite | MISSING | Birden fazla gerçek ortam; tutarlı materyal, ışık, kadraj; görsel kalite kabulü | 05 |
| 07 | Evrensel yeni karakter/model/rig üretim fabrikası | MISSING | Yeni brief -> yeni model -> rig -> test -> registry; önceden hazır rig kopyalama değil | 02,03 |
| 08 | Mevcut 16 karakter kanonu ve yeni karakter uyumluluğu | UNVERIFIED | 16/16 kimlik, model, ses, rig, ifade, görsel süreklilik testleri + yeni ID kabulü | 07 |
| 09 | Senaryo, storyboard, shotlist ve süre/sahne dramaturjisi | PARTIAL | Özgün brief'ten çoklu sahne; diyalog, zamanlama ve çekim sözleşmeleri gerçek render ile tutarlı | 01 |
| 10 | Seslendirme, müzik, efekt, miks ve ses kimliği | PARTIAL | Çalışan TTS, doğal konuşma, karakter ses sürekliliği, lisans ve miks QA | 04,09 |
| 11 | Uçtan uca tek komut / checkpoint / yeniden deneme / çıktı izolasyonu | PARTIAL | Yeni bölüm ve yeni ID ile tek komut; restart/resume; eski çıktı bozulmaz | 01–05,09–10 |
| 12 | Birleşik bağımsız QA ve yayın kapısı | PARTIAL | Görüntü+rig+ses+animasyon+süre+uyumluluk PASS; negatif örneklerde kesin FAIL | 03–11 |
| 13 | Otomatik hata teşhis, sınırlı onarım, rollback | MISSING | En az 3 hata türünde isabetli tanı ve en fazla 3 güvenli onarım; kalite kötüleşirse rollback | 12 |
| 14 | Holding ajan/worker, görev kuyruğu ve departman iletişimi | UNVERIFIED | Mevcut holding queue üzerinden gerçek stüdyo işi; kanıt, idempotency, pending<=300, bütçe 0€ varsayılan | 11–13 |
| 15 | Merkezi Agent Office/Panel / izleme / acil durdurma | UNVERIFIED | Gerçek backend üzerinden işler, kalite, maliyet, sonuçlar; durdur/başlat/retry çalışır | 14 |
| 16 | Kontrollü gelişim ve öğrenme döngüsü | UNVERIFIED | Ölç -> öner -> sandbox test -> kabul/red; testler ve bütçe koruması | 12–15 |
| 17 | Çok dil, ses sürekliliği, altyazı ve dağıtım | PARTIAL | TR/DE/AR/FR/ES/Kurmancî için en az bir lisanslı gerçek örnek; kalite ve zamanlama kapısı | 10–12 |
| 18 | İlk 8 dakikalık gerçek çocuk bölümü | MISSING | 2–5 yaş senaryosu, 480s video/ses, sahneler ve kalite PASS; edit/review | 06–17 |
| 19 | Yayına hazır üretim, güvenli sürüm, operasyonel kararlılık | MISSING | 3 bağımsız bölüm üretimi, tekrar üretilebilir evidence, hata kurtarma, izleme, rollback, maliyet/izin denetimi | 18 |

## Denetim kuralı
Her başlık için zorunlu: KOD YOLU / TEST KOMUTU + EXIT / GERÇEK ARTEFAKT /
SHA256 / QA DURUMU / COMMIT + LOCAL-REMOTE EŞİTLİĞİ / BİLİNEN EKSİKLER.
Büyük dosyalar git'e zorla eklenmez. Dirty veya kullanıcı dosyaları silinmez.
Force push/reset/ana dal değişikliği yasak. Ücretli sağlayıcılar onaysız kullanılmaz.

## Yürürlükteki ilk çalışma
01 numaralı başlık. Önce script/shotlist ile gerçek Blender scene manifest'inin
çekim bazında uyuşması. Mevcut plan 5, renderer 2: FAIL; sahte PASS yasak.
Ardından 04 (ikinci karakter dudak QA) ve 03 (genel hareket uygulaması).

## Düzenli gerçek ilerleme raporu
Her tur:
- Bir başlık seç ve başlangıç durumunu yaz.
- Yalnız gerekli kodu değiştir; test et; real render gerekiyorsa yap.
- Kanıt yoksa VERIFIED verme; kalan iş ve bağımlılığı kaydet.
- Ana planın başlığını sadece kabulden sonra VERIFIED yap.
- 20 başlıktan kaçının VERIFIED olduğuna göre sayı bildir; "genel % hazır"
  gibi temelsiz ilerleme yüzdesi üretme.
