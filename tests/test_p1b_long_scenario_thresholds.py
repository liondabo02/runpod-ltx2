"""P1b: SEN-06 rubrik eşiklerinin gerçek (8 dk ≈ 60 vuruş) senaryolarla kalibrasyonu.

Hedef: 8 dakikalık sentetik senaryolarda yanlış alarm oranını ölç; eşiklerin kısa
(8 vuruşluk) testlerle kalibre edilmiş değerlerinin uzun metinde sorun çıkarıp
çıkarmadığını doğrula.

Her kritik eşik ayrı test fonksiyonuyla belgelenir:
  DUP_LINE_MAX_SHARE   = 0.08  → 60 vuruşta ≤ 5 kopya satır kabul
  DUP_ACTION_MAX_SHARE = 0.10  → 60 vuruşta ≤ 6 kopya eylem kabul
  SILENT_PRESENCE      = 0.30  → vuruşların %30'unda görünüp hiç konuşmayan KALDI
  MONOPOLY_SHARE       = 0.70  → tek karakter sözcüklerin %70'inden fazlasını alırsa KALDI
  VALENCE_MIN_RANGE    = 0.35  → duygu aralığı < 0.35 ise KALDI (düz)
  PEAK_FROM            = 0.45  → doruk ikinci yarıda değilse KALDI
"""
import copy
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "tools"))
import script_quality as sq          # noqa: E402

# ---------------------------------------------------------------------------
# 60-vuruşluk senaryo üreticileri
# ---------------------------------------------------------------------------

def _beat(i, action, dialogue, valence, arousal, chars, motif=None):
    b = {
        "t_start": 8 * i, "t_end": 8 * i + 8,
        "characters": chars,
        "action": action,
        "dialogue": dialogue,
        "emotion": {"valence": valence, "arousal": arousal},
    }
    if motif:
        b["motif"] = motif
    return b


def _bible(lang="tr"):
    if lang == "tr":
        return {"id": "p", "target_age": "6-9", "characters": [
            {"id": "ali", "name": "Ali"},
            {"id": "ela", "name": "Ela"},
            {"id": "tan", "name": "Tan"},
        ]}
    return {"id": "p", "target_age": "5-8", "characters": [
        {"id": "mia", "name": "Mia"},
        {"id": "leo", "name": "Leo"},
        {"id": "zoe", "name": "Zoe"},
    ]}


def _emotion_arc(n=60):
    """60 vuruşluk duygu eğrisi: açılış 0.4 → çöküş -0.4 → doruk 0.9; doruk 2. yarıda."""
    vals, arrs = [], []
    for i in range(n):
        t = i / (n - 1)
        if t < 0.15:
            v = 0.4 + 0.1 * t / 0.15
        elif t < 0.35:
            v = 0.5 - 0.9 * (t - 0.15) / 0.20
        elif t < 0.55:
            v = -0.4 + 0.3 * (t - 0.35) / 0.20
        elif t < 0.80:
            v = -0.1 + 1.0 * (t - 0.55) / 0.25
        else:
            v = 0.9 - 0.1 * (t - 0.80) / 0.20
        a = 0.3 + 0.6 * (t ** 1.5)
        vals.append(round(v, 2))
        arrs.append(round(min(a, 1.0), 2))
    return vals, arrs


# ---------------------------------------------------------------------------
# TR uzun senaryo (Türkçe, 6-9 yaş)
# TR teması: "Kağıt Köprü" — üç çocuk köy seli sonrası kağıt köprü inşa eder.
# Geri-dönüş: ilk çeyrekte görülen "kırmızı yün" son çeyrekte geri döner.
# ---------------------------------------------------------------------------

TR_ACTIONS = [
    # 0-14 (1. çeyrek — kurulum)
    "Ali nehrin kenarında durur ve suya bakar.",            # 0
    "Ela tahtadan köprünün yıkıldığını görür.",             # 1
    "Tan çantasından kırmızı yün çıkarır.",                 # 2  ← CALLBACK KURULUM
    "Ali ve Ela nehri geçmeyi düşünür.",                    # 3
    "Tan gazete yığınını taşıra taşıra getirir.",           # 4
    "Ela katlanmış kağıdın dayanıklı olduğunu söyler.",     # 5
    "Ali nehrin genişliğini ölçer.",                        # 6
    "Ela düz bir kağıdı misket gibi kıvırır.",              # 7
    "Tan yünü bir çöpe bağlar.",                            # 8
    "Ali katmanları sayar ve sonuçtan memnun olur.",        # 9
    "Ela kağıt tüplerini yan yana dizer.",                  # 10
    "Tan tüpleri bantla sabitler.",                         # 11
    "Ali köprünün iki ucunu işaretler.",                    # 12
    "Ela köprünün ortasına bir taş koyar.",                 # 13
    "Tan taşın ağırlığını tartmaya çalışır.",               # 14
    # 15-29 (2. çeyrek — denemeler, başarısızlıklar)
    "Ali köprüyü suya doğru uzatır.",                       # 15
    "Köprünün bir ucu ıslanır ve kıvrılmaya başlar.",       # 16
    "Ela köprüyü geri çeker.",                              # 17
    "Tan yeni bir kağıt tabakası ekler.",                   # 18
    "Ali ek katmanı tutkal ile yapıştırır.",                # 19
    "Ela tutkalın kurumasını bekler.",                      # 20
    "Tan dallardan bir destek tahtası seçer.",              # 21
    "Ali desteği köprünün altına yerleştirir.",             # 22
    "Ela köprüyü tekrar suya uzatır.",                      # 23
    "Bu sefer köprünün ortası çöker.",                      # 24
    "Tan omuzlarını düşürür ama pes etmez.",                # 25
    "Ali ek çubuk arar ve iki tane bulur.",                 # 26
    "Ela çubukları köprünün altına geçirir.",               # 27
    "Tan bantla çubukları sıkıca sarar.",                   # 28
    "Ali köprünün direncini test etmek için üstüne basar.", # 29
    # 30-44 (3. çeyrek — kriz ve dönüm noktası)
    "Köprü yeniden çöker, parçalar suya düşer.",            # 30
    "Ela ellerini başına götürür ve derin nefes alır.",     # 31
    "Tan suyun altını karıştırır, kağıt parçalarını toplar.", # 32
    "Ali sırtını ağaca yaslar ve gökyüzüne bakar.",         # 33
    "Ela not defterine yeni bir plan çizer.",               # 34
    "Tan çizilen planda bir hata bulur.",                   # 35
    "Ali planı inceler ve Ela'nın haklı olduğunu söyler.",  # 36
    "Ela ortadan değil, kenarlardan bağlama fikrini önerir.", # 37
    "Tan bant yerine sicim kullanmayı önerir.",             # 38
    "Ali ilk çeyrekte görülen kırmızı yünü hatırlatır.",   # 39
    "Ela kırmızı yünü dört kez çapraz sarar.",              # 40
    "Tan yün sayesinde köprünün daha sert durduğunu fark eder.", # 41
    "Ali köprünün sağlamlığını tahta sopayla ölçer.",       # 42
    "Ela taşı yeniden ortaya koyar.",                       # 43
    "Tan bu kez taş düşmez, köprü tutunur.",                # 44
    # 45-59 (4. çeyrek — çözüm, kutlama)
    "Ali köprüyü iki kıyı arasına tek başına uzatır.",      # 45
    "Ela köprünün ucunu taşa bağlar.",                      # 46
    "Tan diğer ucu bir köke sabitler.",                     # 47
    "Ali köprünün üzerinden küçük bir taş geçirir.",        # 48
    "Taş karşı kıyıya ulaşır, köprü tutunur.",             # 49
    "Ela sevinçle zıplar ve Tan'ı kucaklar.",               # 50
    "Tan ile Ela köprünün üzerinden tek tek geçer.",        # 51
    "Ali en son geçer ve dönüp köprüye bakar.",             # 52
    "Ela ellerindeki kırmızı yünü nehre dalgalandırır.",    # 53  ← CALLBACK PAYOFF
    "Tan 'bir dahaki sefere daha büyük' der.",              # 54
    "Ali güneşin batışını izler ve gülümser.",              # 55
    "Ela not defterini kapatır.",                           # 56
    "Tan sırt çantasını omuzlar.",                          # 57
    "Ali son kez köprüye dokunur.",                         # 58
    "Üçü birlikte eve doğru yürür.",                        # 59
]

TR_DIALOGUES = [
    # 0-14
    "ali: Su çok hızlı akıyor. | ela: Dikkat et kayarsın.",        # 0
    "ela: Bak! Köprü yıkılmış. | tan: Nasıl geçeceğiz?",          # 1
    "tan: Yün buldum. | ali: Ne işe yarar ki?",                    # 2
    "ali: Belki kağıttan köprü yapabiliriz. | ela: Deneyelim.",    # 3
    "tan: Ağır bu gazeteler. | ela: Koy şuraya biraz.",            # 4
    "ela: Katman katman güçlenir. | ali: Kaç kat yapalım?",        # 5
    "ali: İki metre tam. | ela: O zaman üç bölüm lazım.",          # 6
    "ela: Böyle kıvırırsak sertleşiyor. | tan: Göster bana.",      # 7
    "tan: Yünü bağladım. | ali: Sıkı mı?",                        # 8
    "ali: Bir iki üç dört... | ela: Yeter mi?",                    # 9
    "ela: Şu tüplere bakın. | tan: Hepsi düz.",                    # 10
    "tan: Bant hazır. | ali: Yavaş yavaş.",                        # 11
    "ali: Bu uç tam buraya. | ela: Diğeri karşıya.",               # 12
    "ela: Taşı ortaya koy. | tan: Taşın ağırlığını görüyorum.",    # 13
    "tan: Hafif mi ağır mı? | ali: Tam ölçmek zor.",               # 14
    # 15-29
    "ali: Hadi uzatalım. | ela: Dikkatli ol.",                     # 15
    "ela: Islanıyor bak. | tan: Çekiyorum.",                       # 16
    "ela: Yeter, geri çekelim. | ali: Az kaldı.",                  # 17
    "tan: Bir tabaka daha? | ela: Evet denesek iyi olur.",         # 18
    "ali: Tutkal yapışık mı? | ela: Bekleyelim.",                  # 19
    "ela: Kuruyor yavaş yavaş. | tan: Ne kadar sürer?",            # 20
    "tan: Bu dal sağlam. | ali: Nasıl yerleştireceğiz?",           # 21
    "ali: Alta geçir. | ela: Tamam oldu.",                         # 22
    "ela: Tekrar deneyelim. | ali: Yavaş yavaş.",                  # 23
    "tan: Ortası çöktü yine. | ela: Neden böyle?",                 # 24
    "tan: Pes etmiyorum. | ali: Ben de.",                          # 25
    "ali: İki çubuk buldum. | ela: Mükemmel.",                     # 26
    "ela: Alttan geçir şöyle. | tan: Tamam.",                      # 27
    "tan: Sıkı sardım. | ali: Çekelim bakalım.",                   # 28
    "ali: Basıyorum yavaşça. | ela: Duruyor mu?",                  # 29
    # 30-44
    "ela: Oh hayır yine düştü. | tan: Toplayayım şunları.",        # 30
    "ela: Derin nefes al. | ali: Tamam tamam.",                    # 31
    "tan: Bazı parçalar su içinde. | ela: Çıkaralım.",             # 32
    "ali: Bir dakika düşünelim. | ela: Haklısın.",                 # 33
    "ela: Şöyle bir çizsem... | tan: Göster.",                     # 34
    "tan: Burada hata var. | ali: Nerede?",                        # 35
    "ali: Ela haklı bence. | ela: Teşekkürler.",                   # 36
    "ela: Ortadan değil kenardan bağlayalım. | ali: Anlıyorum.",   # 37
    "tan: Sicim denesek? | ela: Sicim sağlam olur.",               # 38
    "ali: Kırmızı yünü hatırlıyor musunuz? | tan: Evet var.",      # 39
    "ela: Çapraz sarayım şöyle. | ali: Dört kez.",                 # 40
    "tan: Çok daha sert şimdi. | ela: Hissediyorum.",              # 41
    "ali: Sopam var, test ediyorum. | ela: Dikkatli.",             # 42
    "ela: Yeniden koyduk taşı. | tan: Bu sefer dayanır.",          # 43
    "tan: Düşmüyor! | ali: İnanılmaz.",                            # 44
    # 45-59
    "ali: Ben uzatıyorum köprüyü. | ela: Git git!",                # 45
    "ela: Ucunu bağlıyorum. | tan: Hızlı ol.",                     # 46
    "tan: Köke sabitlendim. | ali: Süper.",                        # 47
    "ali: Şimdi taşı yolluyorum. | ela: Hadi bakalım.",            # 48
    "ela: Geçti! Köprü tuttu! | tan: Yeees!",                      # 49
    "ela: Yaptık! | tan: Muhteşem bir his.",                       # 50  ← REWARD
    "tan: Önce sen geç. | ela: Hayır sen.",                        # 51
    "ali: En son ben geçiyorum. | ela: Tamam hadi.",               # 52
    "ela: Kırmızı yünü dalgalandırıyorum. | ali: Güzel.",          # 53  ← CALLBACK
    "tan: Bir dahaki sefere daha büyük. | ali: Kesinlikle.",        # 54
    "ali: Güneş batıyor. | ela: Harika gün.",                      # 55
    "ela: Not defterim tamam. | ali: Kaydet her şeyi.",             # 56
    "tan: Çantam hazır. | ela: Hadi gidelim.",                     # 57
    "ali: Köprüye son kez dokunuyorum. | ela: Neden?",             # 58
    "ali: Çünkü biz yaptık. | tan: Hep birlikte.",                 # 59
]


def build_tr_long():
    """60 vuruşluk Türkçe uzun senaryo. Kabul eşiklerini geçmeli."""
    n = 60
    vals, arrs = _emotion_arc(n)
    chars = ["ali", "ela", "tan"]
    beats = []
    for i in range(n):
        motif = None
        if i in (0, 59):
            motif = "giris-motifi"
        elif i in (2, 53):
            motif = "kirmizi-yun"
        elif i == 50:
            motif = "odulmotif"
        b = _beat(i, TR_ACTIONS[i], TR_DIALOGUES[i], vals[i], arrs[i], chars, motif)
        beats.append(b)
    bible = _bible("tr")
    return beats, bible


# ---------------------------------------------------------------------------
# EN uzun senaryo (İngilizce, 5-8 yaş)
# EN teması: "The Seed Jar" — üç çocuk çöl bahçesi için tohum kavanozu kurtarır.
# Geri-dönüş: ilk çeyrekte görülen "blue ribbon" son çeyrekte geri döner.
# ---------------------------------------------------------------------------

EN_ACTIONS = [
    # 0-14 (first quarter — setup)
    "Mia opens the garden shed and finds a cracked jar.",          # 0
    "Leo picks up the jar and holds it carefully.",               # 1
    "Zoe sees a blue ribbon on the shelf.",                       # 2  ← CALLBACK SETUP
    "Mia shakes the jar and hears seeds rattling inside.",        # 3
    "Leo counts seven kinds of seed on the workbench.",           # 4
    "Zoe brings a bucket of water from the tap.",                 # 5
    "Mia checks the crack with a magnifying glass.",              # 6
    "Leo tries pressing the crack together with his fingers.",    # 7
    "Zoe tears a strip of cloth from an old towel.",              # 8
    "Mia wraps the cloth strip around the jar once.",             # 9
    "Leo ties the ends of the cloth in a double knot.",           # 10
    "Zoe pours a little water on the wrapped jar to test it.",    # 11
    "Mia marks the crack with chalk to track it.",               # 12
    "Leo places the jar upright on the potting table.",          # 13
    "Zoe presses her palm against the jar side gently.",         # 14
    # 15-29 (rising action — attempts)
    "Mia lifts the jar and walks toward the garden.",            # 15
    "The jar slips and Mia catches it just in time.",            # 16
    "Leo steadies Mia's arm so she can walk on.",                # 17
    "Zoe clears the pebbles from the garden path.",              # 18
    "Mia sets the jar on the soil between two plants.",          # 19
    "Leo presses the jar down so it stands firm.",               # 20
    "Zoe sprinkles the first batch of seeds into the jar.",     # 21
    "Mia watches the seeds settle at the bottom.",               # 22
    "Leo adds a second layer of damp sand over the seeds.",      # 23
    "The cloth strip loosens and slides down the jar.",          # 24
    "Zoe catches the loose cloth before it falls off.",          # 25
    "Mia ties the cloth again with a tighter knot.",             # 26
    "Leo checks the chalk mark and the crack has not grown.",    # 27
    "Zoe adds three more seeds from the workbench.",             # 28
    "Mia taps the jar side to settle the sand layer.",          # 29
    # 30-44 (crisis and turning point)
    "A strong gust blows the jar over into the soil.",           # 30
    "Seeds spill out and scatter on the garden bed.",            # 31
    "Leo kneels and gathers the seeds one by one.",              # 32
    "Mia checks the crack and it is now longer.",                # 33
    "Zoe sits on the ground and thinks quietly.",                # 34
    "Leo suggests using the blue ribbon to hold it tighter.",   # 35
    "Mia fetches the ribbon from the garden shed.",              # 36
    "Zoe wraps the ribbon in a cross shape over the cloth.",    # 37
    "Leo pulls the ribbon ends and ties a bow at the top.",     # 38
    "Mia taps the jar again and it no longer rattles.",         # 39
    "Zoe places the gathered seeds back inside the jar.",       # 40
    "Leo adds damp sand on top to keep the seeds safe.",        # 41
    "Mia puts the lid on the jar and presses it shut.",         # 42
    "Zoe sets the jar upright between two heavy stones.",       # 43
    "Leo pushes both stones closer to hold the jar steady.",    # 44
    # 45-59 (resolution and reward)
    "Mia waters the soil around the jar with a small can.",     # 45
    "Leo checks every side of the jar for new cracks.",         # 46
    "Zoe peeks through the glass and counts the seeds inside.", # 47
    "Mia says the seeds are safe and the jar will hold.",       # 48
    "Leo stands and stretches his arms wide above his head.",   # 49
    "Mia and Zoe join hands and spin in a small circle.",       # 50
    "Leo ties a small bow from the remaining ribbon pieces.",   # 51  ← CALLBACK
    "Zoe hangs the bow on the garden gate as a marker.",        # 52
    "Mia waves the blue ribbon end in the breeze.",              # 53  ← CALLBACK PAYOFF
    "Leo reads the seed label aloud to Mia and Zoe.",           # 54
    "Mia draws a quick sketch of the jar in her notebook.",     # 55
    "Zoe cleans the magnifying glass and puts it away.",        # 56
    "Leo tidies the workbench and stacks the spare cloth.",     # 57
    "Mia closes the shed door behind all three of them.",       # 58
    "The three walk home side by side through the garden.",     # 59
]

EN_DIALOGUES = [
    # 0-14
    "mia: Look at this old jar. | leo: Handle it carefully.",       # 0
    "leo: It is cracked here. | zoe: Can we fix it?",              # 1
    "zoe: There is a blue ribbon. | mia: Save it for later.",      # 2
    "mia: I can hear seeds. | leo: How many are there?",           # 3
    "leo: Seven types at least. | zoe: That is a lot.",            # 4
    "zoe: I brought water. | mia: Good thinking.",                 # 5
    "mia: The crack is thin. | leo: Maybe we can patch it.",       # 6
    "leo: I pressed it tight. | zoe: Does it hold?",              # 7
    "zoe: Old cloth will help. | mia: Good idea.",                 # 8
    "mia: Wrap it once around. | zoe: Like a bandage.",            # 9
    "leo: Double knot is better. | mia: Tie it tight.",            # 10
    "zoe: Testing with water. | leo: Hold the jar still.",         # 11
    "mia: Chalk marks the spot. | leo: Smart.",                    # 12
    "leo: Upright on the table. | zoe: Steady now.",               # 13
    "zoe: Feels firm to me. | mia: Good sign.",                    # 14
    # 15-29
    "mia: I will carry it now. | leo: Go slowly.",                 # 15
    "leo: I have you steady. | mia: Thank you.",                   # 16
    "leo: Hold my arm here. | mia: Better.",                       # 17
    "zoe: Path is clear now. | mia: Coming through.",              # 18
    "mia: Right here between plants. | zoe: Perfect spot.",        # 19
    "leo: Press it down gently. | zoe: Does it stand?",           # 20
    "zoe: First seeds are in. | mia: Watch them settle.",          # 21
    "mia: They are at the bottom. | leo: Add sand now.",           # 22
    "leo: Damp sand on top. | zoe: How much?",                     # 23
    "zoe: Cloth is coming loose. | mia: Catch it quick.",          # 24
    "zoe: I caught it. | leo: Good catch.",                        # 25
    "mia: Tying it tighter now. | zoe: Pull hard.",                # 26
    "leo: Chalk mark is the same. | mia: No new crack.",           # 27
    "zoe: Three more seeds here. | leo: Drop them in.",            # 28
    "mia: Tapping settles the sand. | leo: Good idea.",            # 29
    # 30-44
    "mia: Oh no it fell over. | zoe: Careful everyone.",           # 30
    "leo: Seeds are everywhere. | mia: Pick them up.",             # 31
    "leo: One by one. | zoe: I will help.",                        # 32
    "mia: The crack is longer. | leo: We need a new plan.",        # 33
    "zoe: Let me think. | mia: Take your time.",                   # 34
    "leo: What about the ribbon? | zoe: The blue one.",            # 35
    "mia: Fetching it right now. | zoe: Hurry please.",            # 36
    "zoe: Cross pattern like this. | leo: Show me again.",         # 37
    "leo: Bow at the top. | mia: Pull it snug.",                   # 38
    "mia: No rattling anymore. | zoe: Amazing.",                   # 39
    "zoe: Seeds are back inside. | leo: Carefully.",               # 40
    "leo: Sand covers them now. | mia: Good job.",                 # 41
    "mia: Lid pressed shut. | leo: Check the edges.",              # 42
    "zoe: Between two big stones. | leo: Push them closer.",       # 43
    "leo: Both stones in place. | mia: It will not tip.",          # 44
    # 45-59
    "mia: Watering the soil now. | zoe: Small circles.",           # 45
    "leo: Checking every side. | mia: Any cracks?",               # 46
    "zoe: I count twelve seeds. | leo: Wonderful.",                # 47  ← REWARD
    "mia: Seeds are safe inside. | leo: We made it work.",         # 48  ← REWARD
    "leo: We did it. | mia: Standing tall!",                      # 49  ← REWARD
    "mia: Spinning with joy. | zoe: Faster faster.",               # 50
    "leo: Ribbon bow is ready. | zoe: For the gate.",              # 51
    "zoe: Bow is on the gate. | mia: Everyone will see it.",       # 52
    "mia: Blue ribbon in the wind. | zoe: It is waving.",          # 53  ← CALLBACK
    "leo: Listen to the seed name. | mia: I am listening.",        # 54
    "mia: Drawing it in my book. | zoe: Good memory.",             # 55
    "zoe: Glass is clean and dry. | leo: Put it away.",            # 56
    "leo: Workbench is tidy now. | zoe: Nice work.",               # 57
    "mia: Door is closed. | leo: All done here.",                  # 58
    "leo: Walking home together. | mia: Best day.",                # 59
]


def build_en_long():
    """60-beat English long scenario. Should pass all rubric criteria."""
    n = 60
    vals, arrs = _emotion_arc(n)
    chars = ["mia", "leo", "zoe"]
    beats = []
    for i in range(n):
        motif = None
        if i in (0, 59):
            motif = "opening-motif"
        elif i in (2, 53):
            motif = "blue-ribbon"
        elif i in (47, 48, 49):
            motif = "reward-motif"
        b = _beat(i, EN_ACTIONS[i], EN_DIALOGUES[i], vals[i], arrs[i], chars, motif)
        beats.append(b)
    bible = _bible("en")
    return beats, bible


# ---------------------------------------------------------------------------
# P1b test 1: Uzun senaryolarda yanlış alarm yok
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("builder,label", [(build_tr_long, "tr"), (build_en_long, "en")])
def test_p1b_long_script_has_no_false_alarms(builder, label):
    """60-vuruşluk iyi yazılmış senaryo tüm ölçütleri geçmeli."""
    beats, bible = builder()
    rep = sq.evaluate(beats, bible)
    assert rep["verdict"] == "OLCULEBILIR_ESIKLER_GECTI", (
        f"[{label}] Uzun senaryo KALDI — yanlış alarm:\n"
        + "\n".join(f"  {k}: {v}" for k, v in rep["criteria"].items() if v.get("status") == "KALDI")
    )
    assert not rep["failed"], f"[{label}] Başarısız kriterler: {rep['failed']}"
    assert not rep["unmeasured"], f"[{label}] Ölçülemeyen: {rep['unmeasured']}"


# ---------------------------------------------------------------------------
# P1b test 2: Eşik sınırı — tekrar_eylem (%10)
# ---------------------------------------------------------------------------

def test_p1b_action_dup_threshold_at_60_beats():
    """
    60 vuruşta tekrar_eylem eşiği: en fazla 6 kopya eylem (%10) GEÇER, 7 (%11.7) KALDI olur.
    Bu test eşiğin long-script'te doğru nokta olduğunu belgeler.
    """
    beats, bible = build_tr_long()
    n = len(beats)  # 60

    # --- 6 kopya eylem (%10): GECTI beklenir ---
    beats_6 = [b.copy() for b in beats]
    # Vuruş 10..15'in eylemini vuruş 0'ın eylemine benzet (farklı sözcük ekle ki tam kopya olmasın)
    base_action = beats[0]["action"]
    for idx in range(10, 16):  # 6 vuruş kopyalanıyor (pool ~60 → share = 6/60 = 0.10)
        beats_6[idx] = dict(beats_6[idx], action=base_action + " yeniden.")
    rep6 = sq.evaluate(beats_6, bible)
    # share = 6/60 = 0.100 ≤ DUP_ACTION_MAX_SHARE (0.10) → GECTI
    te6 = rep6["criteria"]["tekrar_eylem"]
    assert te6["status"] == "GECTI", (
        f"6 kopya eylem (%10) GECTI beklendi, got: {te6['status']} why={te6['why']} share={te6['data']}"
    )

    # --- 7 kopya eylem (%11.7): KALDI beklenir ---
    beats_7 = [b.copy() for b in beats]
    for idx in range(10, 17):  # 7 vuruş
        beats_7[idx] = dict(beats_7[idx], action=base_action + " tekrar.")
    rep7 = sq.evaluate(beats_7, bible)
    te7 = rep7["criteria"]["tekrar_eylem"]
    assert te7["status"] == "KALDI", (
        f"7 kopya eylem (%11.7) KALDI beklendi, got: {te7['status']} share={te7['data']}"
    )


# ---------------------------------------------------------------------------
# P1b test 3: Eşik sınırı — tekrar_replik (%8)
# ---------------------------------------------------------------------------

def test_p1b_line_dup_threshold_at_60_beats():
    """
    60 vuruşta tekrar_replik eşiği: en fazla 4 kopya replik (%8 havuz ~50 olduğunda) GEÇER,
    6 kopya KALDI olur. Motif etiketli vuruşlar havuzdan dışlanır.
    """
    beats, bible = build_en_long()

    # Havuzu tahmin et: 60 vuruş - motif etiketli vuruşlar (0,2,47,48,49,53,59) ≈ 53 replik
    # %8 eşiği: 53 * 0.08 ≈ 4.2 → 4 kopya GEÇER, 5 KALDI

    # --- 4 kopya replik: GECTI beklenir ---
    beats_4 = [b.copy() for b in beats]
    base_line = "mia: Look at this old jar. | leo: Handle it carefully."
    # Motif olmayan vuruşlara kopyala (5..8 arası)
    for idx in [5, 6, 7, 8]:
        beats_4[idx] = dict(beats_4[idx], dialogue=base_line)
    rep4 = sq.evaluate(beats_4, bible)
    tr4 = rep4["criteria"]["tekrar_replik"]
    assert tr4["status"] == "GECTI", (
        f"4 kopya replik GECTI beklendi, got={tr4['status']} share={tr4['data']}"
    )

    # --- 6 kopya replik: KALDI beklenir ---
    beats_6 = [b.copy() for b in beats]
    for idx in [5, 6, 7, 8, 9, 10]:
        beats_6[idx] = dict(beats_6[idx], dialogue=base_line)
    rep6 = sq.evaluate(beats_6, bible)
    tr6 = rep6["criteria"]["tekrar_replik"]
    assert tr6["status"] == "KALDI", (
        f"6 kopya replik KALDI beklendi, got={tr6['status']} share={tr6['data']}"
    )


# ---------------------------------------------------------------------------
# P1b test 4: Motif etiketli vuruşların replik havuzundan dışlanması
# ---------------------------------------------------------------------------

def test_p1b_motif_beats_excluded_from_repetition_pool_in_long_script():
    """
    Uzun senaryoda tekrarlanan motif repliği (giriş/bitiş teması) yanlış alarm üretmemeli.
    """
    beats, bible = build_tr_long()
    # Motif etiketli vuruşlar 0, 2, 53, 59 → kırmızı yün diyalogu tekrar etse bile sayılmaz
    # Vuruş 0 ile 59'a aynı diyalog ata (her ikisi motif etiketli)
    beats_motif = [b.copy() for b in beats]
    base_motif_line = "ali: Nehrin kenarındayız yine. | ela: Her seferinde farklı."
    beats_motif[0] = dict(beats_motif[0], dialogue=base_motif_line)
    beats_motif[59] = dict(beats_motif[59], dialogue=base_motif_line)
    # Birkaç motif-olmayan vuruşa da farklı ama benzer replikler ekle (ama eşik altında)
    rep = sq.evaluate(beats_motif, bible)
    tr = rep["criteria"]["tekrar_replik"]
    assert tr["status"] == "GECTI", (
        f"Motif etiketli tekrarlanan replik yanlış alarm üretmemeli; got={tr['status']} share={tr['data']}"
    )


# ---------------------------------------------------------------------------
# P1b test 5: Duygusal eğri uzun senaryoda doğru ölçülür
# ---------------------------------------------------------------------------

def test_p1b_emotion_arc_measured_correctly_in_long_script():
    """Uzun senaryoda duygusal eğri ölçütü (VALENCE_MIN_RANGE, PEAK_FROM) doğru çalışır."""
    beats, bible = build_tr_long()
    rep = sq.evaluate(beats, bible)

    arc = rep["criteria"]["duygu_egrisi"]
    assert arc["status"] == "GECTI", f"Duygu eğrisi iyi senaryoda GECTI beklendi: {arc}"

    # Düz duygu → KALDI
    flat_beats = [dict(b, emotion={"valence": 0.5, "arousal": 0.5}) for b in beats]
    rep_flat = sq.evaluate(flat_beats, bible)
    assert rep_flat["criteria"]["duygu_egrisi"]["status"] == "KALDI", (
        "Düz duygu KALDI beklendi"
    )

    # Doruk başta → KALDI (arousal 2. yarıda değil)
    early_peak = []
    n = len(beats)
    vals, arrs = _emotion_arc(n)
    for i, b in enumerate(beats):
        # Arousal'ı tersine çevir: erken yüksek, geç düşük
        a = arrs[n - 1 - i]
        early_peak.append(dict(b, emotion={"valence": vals[i], "arousal": a}))
    rep_early = sq.evaluate(early_peak, bible)
    assert rep_early["criteria"]["duygu_egrisi"]["status"] == "KALDI", (
        "Erken doruk KALDI beklendi"
    )


# ---------------------------------------------------------------------------
# P1b test 6: Bağ kurma uzun senaryoda doğru çalışır (ilk çeyrek → son çeyrek)
# ---------------------------------------------------------------------------

def test_p1b_callbacks_work_at_60_beat_scale():
    """60 vuruşta bağ kurma: ilk 15 vuruşta kurulan nesne son 15 vuruşta döner."""
    beats, bible = build_tr_long()
    rep = sq.evaluate(beats, bible)
    bag = rep["criteria"]["bag_kurma"]
    assert bag["status"] == "GECTI", f"Bağ kurma iyi senaryoda GECTI beklendi: {bag}"
    # 'kirmizi' ya da 'yun' geri dönmeli
    returned = bag.get("data", {}).get("returned", [])
    # _words() casefold uygular; kırmızı → kök "kırmı" (ı harfi korunur)
    assert any("kırm" in t or "köpr" in t for t in returned), (
        f"Kırmızı / köprü geri dönüşü beklendi; returned={returned}"
    )

    # Bağ olmayan senaryo: son 15 vuruşta ilk çeyrekte geçmeyen kelimeler
    no_callback = copy.deepcopy(beats)
    for b in no_callback[45:]:
        b["action"] = "completely new unique words here xuq ylz mow"
        b["dialogue"] = "ali: xuq ylz. | ela: mow tep."
    rep_nc = sq.evaluate(no_callback, bible)
    assert rep_nc["criteria"]["bag_kurma"]["status"] == "KALDI", (
        "Bağsız senaryo KALDI beklendi"
    )


# ---------------------------------------------------------------------------
# P1b test 7: Uzun senaryoda yanlış alarm oranı raporu (informatif)
# ---------------------------------------------------------------------------

def test_p1b_false_alarm_summary_report():
    """
    Her iki uzun senaryoyu değerlendir ve kriter durumlarını yazdır.
    Bu test her zaman geçer; bulgular P1b kalibrasyonu için kayıt altına alınır.
    """
    results = {}
    for label, builder in [("TR-60", build_tr_long), ("EN-60", build_en_long)]:
        beats, bible = builder()
        rep = sq.evaluate(beats, bible)
        results[label] = {
            "verdict": rep["verdict"],
            "failed": rep["failed"],
            "unmeasured": rep["unmeasured"],
            "criteria": {k: v.get("status") for k, v in rep["criteria"].items()},
            "shares": {
                "tekrar_replik": rep["criteria"].get("tekrar_replik", {}).get("data", {}).get("share"),
                "tekrar_eylem": rep["criteria"].get("tekrar_eylem", {}).get("data", {}).get("share"),
            },
        }
    # Bu testin kendisi hep geçer; bulgular pytest -s ile görülür
    for label, r in results.items():
        print(f"\n[P1b] {label}: verdict={r['verdict']}")
        print(f"  failed={r['failed']}, unmeasured={r['unmeasured']}")
        print(f"  shares={r['shares']}")
        for k, v in r['criteria'].items():
            print(f"  {k}: {v}")
    assert True
