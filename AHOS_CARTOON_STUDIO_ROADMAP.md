# AHOS CARTOON STUDIO — TEK KAYNAKLI BİTİRME PLANI
Tarih: 2026-12-06. Kapsam: YALNIZCA ÇİZGİ FİLM STÜDYOSU.
Repo: C:\actions-runner\_work\AHOS-CLINE-SCENE-P4
Dal: feature/ahos-autonomous-production-p5
Başlangıç commit: 8ba16a78382d94a9636d1c8c4fe1193c1e0383ef

## Nasıl ilerleyeceğiz
Durumlar: VERIFIED = gerçek entegre çıktı + kabul testleri; PARTIAL = bazı işlevler gerçek, ama kabul tamam değil; MISSING = temel işlev yok; UNVERIFIED = modül/rapor var ama entegre kanıt yok; BLOCKED = bağımlılık/kanıt kapısı.
Başlıkları isim sırasına değil, aşağıdaki "öncelik" ve bağımlılıklara göre bitir. Her turda en fazla bir güvenli değişiklik/test paketi.
İlk hedef: 16 saniyelik iki karakterli testten -> en az 60 saniyelik tekrarlanabilir, anlaşılır ve denetlenebilir çizgi film pilotuna.
Bu ilk sürüm, profesyonel tüm özelliklerin tamamlandığı anlamına gelmez.

## STÜDYO BİTİRME BAŞLIKLARI
| ID | Başlık | Durum | Öncelik | Kabul koşulu |
|---|---|---|---|---|
| C00 | ✓ Git güvenliği, kanıt deposu, kabul kriterleri | VERIFIED | P0 | Tüm geliştirmeler kanıt+hash+yerel/uzak commit ile takip; geçmiş çıktılar korunur |
| C01 | Evrensel karakter kimliği, profil ve registry | PARTIAL | P1 | 3 farklı ID + 2 farklı gerçek rig; isim bazlı kod olmadan |
| C02 | Blender rig analizi, bone/shape-key eşlemesi | PARTIAL | P1 | Yeni .blend için profil ve confidence; belirsiz eşleme fail closed |
| C03 | Gerçek keyframe, retargeting ve NLA aktarımı | PARTIAL | P1 | Gerçek rig üzerinde konuşma+gövde+jest+ayak animasyonu doğrulanır |
| C04 | Tek zaman çizelgesi: ses, olay, hareket, çekim | PARTIAL | P0 | Render/timeline/cue/shotlist tutarlı; AV drift sınırda |
| C05 | Dinamik Shotlist -> Blender yönetmeni | BLOCKED | P0 | Beş planlanan çekim kamera/özne/süre olarak beş doğru çekim render; QA PASS |
| C06 | Dinamik kamera, tepki planı, kadraj ve devamlılık | PARTIAL | P1 | 3 farklı sahnede otomatik kadraj, özne ve tutarlı cut |
| C07 | Evrensel animasyon hareket repertuvarı ve IK/ayak | PARTIAL | P1 | Yürüme, koşma, oturma, işaret, etkileşim; gerçek hareket QA |
| C08 | Oyunculuk, mimik, bakış ve duygu performansı | PARTIAL | P1 | Konuşma/tepki/mimik/beden doğal ve senaryoya bağlı |
| C09 | Türkçe fonem->viseme ve görünür lip-sync | PARTIAL | P0 | 2 gerçek rig + 1 farklı ağız; görüntü/mesh QA; oklüzyon yönetimi |
| C10 | Karakter sesi ve diyalog üretimi | PARTIAL | P0 | Ses kimliği sabit; replikler senaryoyla eşleşir |
| C11 | Senaryo yazma, dramaturji ve yaş 2–5 uygunluğu | PARTIAL | P1 | Yapısal senaryo, olay/motivasyon/son; içerik-kalite onayı |
| C12 | Storyboard ve çekim planı oluşturma | PARTIAL | P1 | Çıkan shotlist doğrudan gerçek render'a bağlanır |
| C13 | Çevre, park/ev/okul gibi sahne ve dekor fabrikası | MISSING | P2 | 3 tutarlı özgün sahne seti, objeler ve kalite |
| C14 | Prop, karakter-nesne etkileşimi ve fizik kontrolü | MISSING | P2 | Tutma, bırakma, temas ve çakışma QA |
| C15 | Materyal, ışık, Eevee/render görünüm kalitesi | PARTIAL | P2 | 3 sahnede tutarlı aydınlatma, renk, gölge, referans QA |
| C16 | Sıfırdan karakter/model üretimi ve otomatik rigleme | MISSING | P3 | Yeni bir brief -> özgün model + rig + yüz kontrolleri + QA |
| C17 | Sınırsız genişletilebilir karakter evreni ve görünüş sürekliliği | UNVERIFIED | P2 | İsim/sayı sabitlemeden yeni kimlik + farklı rig ve türler; en az 3 sahnede model, ses, mimik ve kimlik sürekliliği; başlangıç karakterleri yalnız regresyon örneği |
| C18 | Ses tasarımı, efekt, müzik ve miks | PARTIAL | P2 | Hakları uygun ses katmanları, ses seviyesi ve boşluk QA |
| C19 | Montaj, altyazı, jenerik ve çıktı biçimleri | PARTIAL | P2 | Sesli MP4, temiz kesmeler, altyazı/jenerik, FFprobe |
| C20 | QA: görsel, hareket, ses, kamera, kimlik, içerik | PARTIAL | P0 | Bağımsız negatif testler ve yayın kapısı PASS/FAIL |
| C21 | Otomatik hata teşhis, sınırlı onarım ve rollback | MISSING | P2 | 3 hata sınıfında max 3 deneme; kötüleşirse rollback |
| C22 | Tek komut, checkpoint/resume, benzersiz çıktı | PARTIAL | P0 | Farklı brief/cast ile tekrarlanabilir run; eski çıktı bozulmaz |
| C23 | İlk 60–90 saniyelik hikâyeli pilot | MISSING | P0 | Yeni hikâye, 3+ çekim, ses, acting ve en az temel QA geçer |
| C24 | 8 dakikalık gerçek S01E001 bölümü | MISSING | P3 | 480 saniye özgün hikâye/sahne, kalite ve ses onayı |
| C25 | Çok dilde seslendirme ve altyazı | PARTIAL | P3 | Türkçe + en az 1 dil gerçek dubbing/sync, sonra TR/DE/AR/FR/ES/Kurmancî |
| C26 | Seri üretim, izleme, render bütçesi, yayın güveni | UNVERIFIED | P3 | 3 ayrı bölüm başarıyla; güvenli yeniden üretim, QA ve maliyet kanıtı |

## 30 GÜNLÜK HIZLANDIRMA: MVP / TEST STÜDYOSU
Hedef tanımı: Karakterlerin en az ikisi mevcut gerçek riglerden; mevcut ses/montaj altyapısı; kendi kendine 60–90 sn pilot; kalite kapısı açık. Her türden özgün 3D karakterin sıfırdan otomatik üretimi ve profesyonel 8 dakikalık bölüm bu ilk MVP kabulünün dışında; stüdyonun nihai kapsamı kesinlikle karakter sayısıyla sınırlandırılmaz.
Hafta 1: C04 + C05 + C22. Aynı senaryo/timeline, gerçekten 5 çekim, tek komut, izole çıktı.
Hafta 2: C09 + C20 + C10. İkinci karakter ağız problemi, görüntü oklüzyonu, temel ses senkronu.
Hafta 3: C07 + C08 + C06 + C23 ilk aday. Hareket/jest/kamera, 60–90 saniyelik özgün pilot.
Hafta 4: C18 + C19 + C21 temel onarım, negatif testler ve tekrar üretim; C23 kabul adayı.
Günlük kapanış: çalıştırılan komut + exit code, dosya hash'leri, kanıtlı PASS/FAIL, yapılmayanlar.
Kullanılabilir kapasite: En az bir mühendis kadar düzenli zaman ve render kaynağı. ChatGPT otomasyonu saatlik/3 saatlik aralıklarla çalışır; 7/24 kesintisiz geliştirme garantisi vermez.
30 günlük MVP mümkün olabilir, GARANTİ DEĞİL. Profesyonel tam stüdyo için 1 ay gerçekçi değil.

## Şu an kanıtlanmış örnek
- artifacts/runs/universal-rig-gate-20261206/scene/scene-p4.mp4, 16.0 saniye 24 FPS 384 kare H.264+AAC.
- 42 ilgili test + takip altyapısında 45 test, tüm repo geçilmiş değil.
- Lip-sync: ikinci karakter FAIL; kamera/shot: plan 5, render 2 -> FAIL.
- Gerçek Blender rig preflight: 2 profilde speech True, 5'er unmapped bone; PARTIAL.
- Modül varlığı VERIFIED sayılmaz. Dinamik yönetmen, 8 dakikalık bölümler ve sıfırdan karakter üretimi kabul edilmedi.

## Aşamayı kapatma kuralı
Bir satırın VERIFIED olması için: kod/dosya, test komutu ve exit 0, gerçek output, SHA256, negatif test, commit hash ve gerçek çalıştırmada kabul koşulları gerekir.
Artık Cline'a veya iki özel karakter ismine bağlı özellik yazma. Dirty dosyaları silme; reset, force push, izinsiz merge yok.
