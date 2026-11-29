"""Senaryonun oyunculuk notu (vuruşun 'acting' alanı) -> animasyon verisi (ANI-14). Diziden bağımsız, saf Python.

Not serbest metindir: "Su gülümser ve öne eğilir; Ata şaşkın şaşkın Su'ya bakar, sonra başını eğer."
Okunan kanallar: yüz (motorun çizebildiği duygular), beden duruşu (öne eğilme, geri çekilme, omuz düşmesi, dikleşme, baş
aşağı / yukarı), göz kapatma, bakış (adı geçen oyuncuya, kameraya, kaçırma) ve tempo (jest genliği). "sonra / ardından" yeni
evre açar; evreler vuruşu eşit böler, duruş kayarak geçer. Özne, büyük harfle yazılmış karakter adıdır ("su:" biçimi de olur);
adsız parça önceki öznenin devamıdır; tek oyunculu vuruşta özne gerekmez.

Anlaşılmayan, öznesi belirsiz ya da olumsuz ("gülümsemez", "üzgün değil") parça TAHMİN EDİLMEZ: 'unmatched' listesinde döner ve
render raporuna yazılır. Sözlük Türkçe (az sayıda İngilizce karşılık); bu bir anlam çözümleyici değil, kalıp eşleştiricidir.
Mimik inceliği ve oyunculuk kalitesi ölçülmez; görünüm onayı sahiptedir."""
import re

PHASE_RAMP_S = 0.40          # evre değişiminde duruş bu sürede kayar (tek karede atlamaz)
APOS = "'’"

# yüz: (duygu, kök deseni). Sözcük başından eşleşir.
FACES = (
    ("laugh", r"kahkaha|laughs"),
    ("happy", r"gülümse|neşe|sevin|mutlu|keyif|coşku|sırıt|güler|gülerek|güldü|gülüyor|gülüş|happy|smil|cheerful"),
    ("sad", r"üzgün|üzül|üzüntü|hüzün|hüzn|mahzun|kederli|somurt|sad\b|sadly|upset"),
    ("surprise", r"şaşır|şaşkın|şaşakal|hayret|surpris|astonish"),
    ("scared", r"kork|ürk|tedirgin|endişe|kaygı|scared|afraid|worried"),
    ("angry", r"kızgın|kızıp|sinirlen|sinirli|öfke|angry|furious"),
    ("curious", r"merak|dikkatle|düşünceli|düşünür|şüphe|curious|thoughtful"),
    ("sly", r"sinsi|kurnaz|muzip|yaramazca|sly|mischiev"),
)
# duruş: (ad, desen, kanallar). Sıra önemlidir: eşleşen metin tüketilir ("başını yana eğer" baş eğme sayılmaz).
BODIES = (
    ("brows_angry", r"kaşlarını çat\w*", {"face": "angry"}),
    ("eyes_shine", r"gözleri\w* (?:parl|ışıl)\w*", {"face": "happy"}),
    ("eyes_wide", r"gözleri\w* (?:büyü|açıl|fal taşı)\w*", {"face": "surprise"}),
    ("eyes_closed", r"gözlerini (?:\w+ )?(?:kapat|kapar|kapıyor|yum)\w*|closes (?:\w+ )?eyes", {"eyes": "closed"}),
    ("gaze_away", r"(?:gözlerini|bakışlarını|bakışını) kaçır\w*|looks away", {"gaze": "away", "nod": 0.8}),
    ("lean_in", r"öne (?:doğru )?(?:eğil|uzan)\w*|leans (?:in|forward)", {"lean": 0.34, "nod": 0.7, "sq": 0.97, "bow": 1.0}),
    ("recoil", r"geri çekil\w*|geriler|geriye (?:kaykıl|çekil)\w*|irkil\w*|leans back|recoils", {"lean": -0.30, "nod": -0.8, "sq": 1.03}),
    ("slump", r"omuzları\w* (?:\w+ )?(?:düş|çök)\w*|boynu\w* bük\w*|slumps?", {"lean": 0.08, "nod": 1.4, "sq": 0.92}),
    ("upright", r"dikleş\w*|dimdik|göğsünü kabart\w*|stands tall", {"lean": -0.08, "nod": -0.7, "sq": 1.05}),
    ("head_tilt", r"(?:başını|kafasını) (?:hafifçe |yavaşça )?yana (?:eğ|yatır)\w*|tilts? (?:\w+ )?head", {"roll": 1.0}),
    ("head_down", r"(?:başını|kafasını) (?:hafifçe |yavaşça )?(?:öne )?(?:eğ|indir)\w*|(?:yere|önüne|ayaklarına) bak\w*|looks down",
     {"nod": 1.7}),
    ("head_up", r"(?:başını|kafasını) (?:hafifçe |yavaşça )?(?:yukarı )?kaldır\w*|(?:yukarı|yukarıya|göğe|gökyüzüne|tavana) bak\w*|looks up",
     {"nod": -1.5}),
    ("to_camera", r"(?:kameraya|seyirciye|izleyiciye) (?:doğru )?(?:bak|dön)\w*|looks at (?:the )?camera", {"gaze": "camera"}),
)
# anlaşılan ama çizim motorunun görünür biçimde oynayamadığı ipuçları: uygulanmış sayılmaz, gerekçesiyle raporlanır
UNSUPPORTED = ()
SIDE_HIDDEN = "profilde baş yana eğme görünmez (eğim izleyiciye doğru): bu vuruşta oyuncu hiç önden görünmüyor"
# tempo: konuşma vurgusu ve boştaki kıpırtı genliğinin çarpanı
TEMPOS = (
    (0.0, r"kıpırdamadan|kıpırtısız|hareketsiz|donakal|donup kal|taş kesil|freezes|motionless"),
    (0.5, r"yavaş|sakin|ağır ağır|usul|slowly|calm"),
    (1.5, r"telaş|heyecan|coşku|hızlı|aceley|sabırsız|excited|eagerly|quickly"),
)
NEGATION = re.compile(r"mez|maz|meden|madan|miyor|mıyor|muyor|müyor")
PHASE_MARK = re.compile(r"\b(?:sonra|ardından|sonunda|derken|then)\b")
EVERYONE = re.compile(r"\b(?:herkes|hepsi|ikisi|üçü|ikisi de|everyone|both)\b")
EACH_OTHER = re.compile(r"\bbirbirine\w* (?:\w+ )?bak\w*|look at each other")


def _fold(text):
    return str(text or "").replace("İ", "i").replace("I", "ı").casefold()


def _aliases(cast, names):
    """[(takma ad, kimlik)] uzun olan önce: kimlik, görünen ad ve adın ilk sözcüğü. İki oyuncunun paylaştığı ad kullanılmaz."""
    owners = {}
    for cid in cast:
        full = str((names or {}).get(cid) or cid)
        for a in {cid, full, full.split()[0] if full.split() else cid}:
            owners.setdefault(_fold(a), set()).add(cid)
    return sorted(((a, next(iter(c))) for a, c in owners.items() if len(c) == 1 and a), key=lambda kv: -len(kv[0]))


def _mark_names(text, cast, names):
    """Metindeki karakter adlarını '§n' (özne / iyelik) ve '→n' (yönelme: bakış hedefi) işaretine çevirir.
    Adla aynı yazılan sıradan sözcük karışmasın diye ad büyük harfle başlamalı ya da ardından ':' gelmeli ya da kimliğin
    kendisi '_' / rakam içermeli."""
    out = str(text or "")
    order = list(cast)
    for alias, cid in _aliases(cast, names):
        pat = re.compile(r"(?<![\w§→])(%s)(?:[%s](\w+))?(?![\w])" % (r"\s+".join(map(re.escape, alias.split())), APOS), re.I)
        folded = _fold(out)
        if len(folded) != len(out):
            folded = out.lower()
        pieces, last = [], 0
        for m in re.finditer(pat.pattern, folded):
            raw = out[m.start(1):m.end(1)]
            proper = raw[:1] != raw[:1].lower() or out[m.end():m.end() + 1] == ":" or bool(re.search(r"[_\d]", raw))
            if not proper:
                continue
            suffix = m.group(2) or ""
            dative = bool(re.fullmatch(r"(?:y|n)?[ae]", suffix))
            pieces.append(out[last:m.start()] + (" →%d " if dative else " §%d ") % order.index(cid))
            last = m.end()
        out = "".join(pieces) + out[last:]
    return _fold(out)


def _negated(seg, m):
    word_end = re.match(r"\w*", seg[m.end():]).end() + m.end()
    word = seg[m.start():word_end]
    return bool(NEGATION.search(word)) or re.match(r"\s+değil\b", seg[word_end:]) is not None


def _cues(seg, cast):
    """Parçadaki ipuçları: (kanal sözlüğü, eşleşen adlar, olumsuz mu)."""
    found, labels, negated, rest = {}, [], False, seg
    for name, pat, channels in BODIES:
        m = re.search(r"\b(?:%s)" % pat, rest)
        if not m:
            continue
        if _negated(rest, m) or NEGATION.search(m.group(0).split()[-1]):
            negated = True
        else:
            for k, v in channels.items():
                found.setdefault(k, v)
            labels.append(name)
        rest = rest[:m.start()] + " " + rest[m.end():]
    m = re.search(r"→(\d+)\s+(?:doğru\s+)?(?:\w+\s+){0,2}?(?:bak|dön|çevir)\w*", rest)
    if m:
        if NEGATION.search(m.group(0).split()[-1]):
            negated = True
        else:
            found["gaze"] = cast[int(m.group(1))]
            labels.append("gaze")
        rest = rest[:m.start()] + " " + rest[m.end():]
    for face, pat in FACES:
        m = re.search(r"\b(?:%s)" % pat, rest)
        if not m:
            continue
        if _negated(rest, m):
            negated = True
        elif "face" not in found:
            found["face"] = face
            labels.append("face:" + face)
    for energy, pat in TEMPOS:
        m = re.search(r"\b(?:%s)" % pat, rest)
        if m and not (energy and _negated(rest, m)):
            found.setdefault("energy", energy)
            labels.append("tempo:%.1f" % energy)
    return found, labels, negated


def parse(note, cast, names=None):
    """Döner: {'actors': {kimlik: {'phases': [kanal sözlüğü, ...]}}, 'applied': [...], 'unmatched': [{'text','why'}]}."""
    cast = list(cast or [])
    actors, applied, unmatched = {}, [], []
    if not str(note or "").strip() or not cast:
        return {"actors": actors, "applied": applied, "unmatched": unmatched}
    marked = _mark_names(note, cast, names)
    originals = [s for s in re.split(r"[.;!?|\n]+", str(note)) if s.strip()]
    sentences = [s for s in re.split(r"[.;!?|\n]+", marked) if s.strip()]
    phase_of, current = {c: 0 for c in cast}, []
    for si, sentence in enumerate(sentences):
        shown = originals[si].strip() if len(originals) == len(sentences) else sentence.strip()
        pending = []
        parts = [p for p in re.split(r",|\s+(?:ve|ama|fakat|iken|and|but)\s+", sentence) if p.strip()]
        for part in parts:
            subjects = [cast[int(i)] for i in re.findall(r"§(\d+)", part)]
            if EVERYONE.search(part):
                subjects = list(cast)
            each = EACH_OTHER.search(part) and len(cast) == 2
            blocked = next((why for pat, why in UNSUPPORTED if re.search(pat, part)), None)
            if blocked:
                unmatched.append({"text": shown, "why": blocked})
                for pat, _why in UNSUPPORTED:
                    part = re.sub(pat, " ", part)
            cues, labels, negated = _cues(EACH_OTHER.sub(" ", part) if each else part, cast)
            if each:
                labels.append("each_other")
            bare = not re.sub(r"[§→]\d+|\W", "", part)
            if not labels and not negated and bare:
                pending += subjects                       # "Su ve Ata gülümser": ad tek başına, ortak özne
                continue
            if subjects or pending:
                current = list(dict.fromkeys(pending + subjects))
                pending = []
            who = list(cast) if each else current or (cast if len(cast) == 1 else [])
            mark = PHASE_MARK.search(part)
            if mark:
                for c in who:
                    if c in actors:
                        phase_of[c] = len(actors[c]["phases"])
            if negated:
                unmatched.append({"text": shown, "why": "olumsuz ifade uygulanmadı"})
            if not labels:
                if not negated and not blocked:
                    unmatched.append({"text": shown, "why": "karşılığı olan oyunculuk ipucu yok"})
                continue
            if not who:
                unmatched.append({"text": shown, "why": "özne belirsiz (birden çok oyuncu var, ad yazılmamış)"})
                continue
            for c in who:
                mine = dict(cues)
                if each:
                    mine["gaze"] = next(o for o in cast if o != c)
                if mine.get("gaze") == c:
                    del mine["gaze"]
                phases = actors.setdefault(c, {"phases": []})["phases"]
                while len(phases) <= phase_of[c]:
                    phases.append({})
                for k, v in mine.items():
                    phases[phase_of[c]].setdefault(k, v)
                applied.append({"actor": c, "phase": phase_of[c], "cues": labels})
    return {"actors": actors, "applied": applied, "unmatched": unmatched}


BODY_CHANNELS = {"lean": 0.0, "nod": 0.0, "sq": 1.0, "bow": 0.0, "roll": 0.0}


def _resolved(phases):
    """Her evrenin tam durumu: yeni evrede yazılmayan kanal öncekinden sürer; yeni duruş yazılırsa duruş kanalları yenilenir."""
    out, prev = [], {}
    for ph in phases:
        cur = dict(prev)
        if any(k in ph for k in BODY_CHANNELS):
            for k in BODY_CHANNELS:
                cur.pop(k, None)
        cur.update(ph)
        out.append(cur)
        prev = cur
    return out


def _smooth(u):
    u = max(0.0, min(1.0, u))
    return u * u * (3.0 - 2.0 * u)


def state(beat, cid, lt):
    """Vuruş içi yerel zamanda oyuncunun oyunculuk durumu ya da None. Duruş kanalları evre sınırında kayarak geçer."""
    row = ((beat or {}).get("acting") or {}).get(cid)
    if not row or not row.get("phases"):
        return None
    phases = _resolved(row["phases"])
    dur = max(1e-6, float(beat["t_end"]) - float(beat["t_start"]))
    step = dur / len(phases)
    i = max(0, min(len(phases) - 1, int(lt / step)))
    cur = phases[i]
    out = {"face": cur.get("face"), "eyes": cur.get("eyes"), "gaze": cur.get("gaze"), "phase": i}
    w = _smooth((lt - i * step) / min(PHASE_RAMP_S, step)) if i else 1.0
    for k, rest in BODY_CHANNELS.items():
        before = phases[i - 1].get(k, rest) if i else rest
        out[k] = before + (cur.get(k, rest) - before) * w
    return out


def energy(beat, cid):
    """Vuruşun jest genliği çarpanı (not tempo yazmadıysa 1). Vuruş içinde sabittir: kol pozu tek karede atlamaz."""
    row = ((beat or {}).get("acting") or {}).get(cid) or {}
    return next((float(p["energy"]) for p in row.get("phases", []) if "energy" in p), 1.0)


def apply_body(pose, st):
    """Duruş kanallarını poza ekler (ayaklara dokunmaz)."""
    if not st:
        return pose
    pose["lean"] = pose.get("lean", 0.0) + st["lean"]
    pose["sq"] = pose.get("sq", 1.0) * st["sq"]
    if st.get("bow"):                      # yalnız eğilen pozda yazılır: notsuz pozlar aynı kalır
        pose["bow"] = st["bow"]
    if st.get("roll"):
        pose["roll"] = st["roll"]
    head = list(pose["head"])
    head[0] += st["nod"]
    pose["head"] = head
    return pose


def report(plan, hidden=()):
    """Render raporu: hangi notun hangi oyuncuya uygulandığı ve uygulanmayan parçalar. hidden: çizimde görünmeyen kanallar
    [(vuruş sırası, oyuncu, gerekçe)] (render2d.hidden_acting); bunlar 'uygulandı' sayılıp sessizce kaybolmaz."""
    rows = []
    for b in plan.get("beats", []):
        if b.get("acting") is None and not b.get("acting_unmatched"):
            continue
        lost = [{"text": cid, "why": why} for i, cid, why in hidden if i == b.get("i")]
        rows.append({"beat": b.get("i"), "shot": b.get("shot_id"), "actors": sorted(b.get("acting") or {}),
                     "unmatched": (b.get("acting_unmatched") or []) + lost})
    return {"beats": rows, "with_note": len(rows), "applied_beats": sum(1 for r in rows if r["actors"]),
            "unmatched": sum(len(r["unmatched"]) for r in rows), "creative_approval": "OWNER_ONLY"}
