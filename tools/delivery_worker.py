#!/usr/bin/env python3
"""AHOS Teslim işçisi (diziden bağımsız, fail-closed): bitmiş bölümü TEK pakete toplar; zincirde bir halka eksik ya da eskiyse
paket ÇIKMAZ ve nedeni sade dille yazılır.

Paket (<bölüm>/delivery/): film.mp4, altyazi_<dil>.srt, manifest.json (her dosyanın SHA-256'sı, süre/çözünürlük, denetim
sonuçları, dil durumları, lisans durumu). status 'PASSED' yalnız TEKNİK teslim hazırlığıdır: görünüm, ses dinleme, yaratıcı
kalite, yayın hakkı ve yayınlama kararı sahiptedir (owner_approval 'BEKLIYOR'). Hiçbir şey yayınlanmaz; ağ ve harcama yok.

Kapılar: tam bölümü kaplayan, taslak olmayan, içeriği güncel (senaryo, ses, varlık render'dan sonra değişmemiş) ana video;
videonun bağımsız denetimi burada YENİDEN çalışır; üretim formülünün zorunlu aşamaları VAR; senkron sorunu 0; altyazı zaman
çizgisi render'ın ses yerleşimiyle aynı kaynaktan.

Kullanım: python tools/delivery_worker.py <bölüm klasörü> --series series/<id>/series-bible.json
Çıkış kodu: 0 paket hazır, 2 engellendi."""
import argparse
import glob
import hashlib
import json
import os
import shutil
import sys
import textwrap

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import clip_cache                    # noqa: E402
import production_formula as pf      # noqa: E402
import shot_planner as sp            # noqa: E402
from voice_worker import parse_dialogue   # noqa: E402

SPAN_TOL_S = 0.5
SUB_LINE_CHARS = 42      # bir altyazı satırı en çok bu kadar karakter
SUB_LINES = 2            # ekranda en çok bu kadar satır
SUB_CPS_WARN = 20.0      # saniyede bundan çok karakter hızlı okumadır: yalnız raporlanır (replik ve süre değiştirilmez)


def _json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _write(path, data):
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(path + ".tmp", path)


def find_master(episode_dir, total):
    """Bütün bölümü kaplayan render kaydı: (kayıt | None, engel listesi). Parçalı üretim episode_manifest.json, tek parça
    render_manifest.json yazar; ikisi de varsa tam kaplayanların en yenisi seçilir."""
    rows = []
    for name in ("episode_manifest.json", "render_manifest.json"):
        path = os.path.join(episode_dir, "render", name)
        rec = _json(path)
        if rec and rec.get("status") == "PASSED" and rec.get("clip"):
            rows.append((os.path.getmtime(path), rec))
    if not rows:
        return None, ["ANA_VIDEO_YOK: tamamlanmış render kaydı yok"]
    full = [r for r in rows if r[1].get("t0") is not None and r[1].get("t1") is not None
            and float(r[1]["t0"]) <= SPAN_TOL_S and float(r[1]["t1"]) >= total - SPAN_TOL_S]
    if not full:
        spans = ", ".join("%s-%s sn" % (r[1].get("t0", "?"), r[1].get("t1", "?")) for r in rows)
        return None, ["ANA_VIDEO_KISMI: render bütün bölümü (0-%.1f sn) kaplamıyor (var olan: %s)" % (total, spans)]
    return max(full, key=lambda r: r[0])[1], []


def master_problems(rec, episode_dir, series_dir):
    out = []
    clip = rec["clip"]
    if not os.path.isfile(clip):
        clip = os.path.join(episode_dir, "render", os.path.basename(clip.replace("\\", "/")))      # klasör taşınmış olabilir
    if not os.path.isfile(clip):
        return None, ["ANA_VIDEO_YOK: kayıttaki klip dosyası yok"]
    if rec.get("draft"):
        out.append("ANA_VIDEO_TASLAK: tahmini süreli taslak sesle çizilmiş; teslim edilmez")
    if not rec.get("clip_sha256") or not rec.get("content"):
        out.append("ANA_VIDEO_KAYITSIZ: render kaydında klip/içerik özeti yok (eski sürüm render'ı); yeniden render gerekir")
    else:
        if rec["clip_sha256"] != clip_cache.file_sha(clip):
            out.append("ANA_VIDEO_DEGISMIS: klip dosyası render kaydından sonra değişmiş")
        now = clip_cache.content_state(episode_dir, series_dir)
        stale = sorted(k for k in set(now) | set(rec["content"]) if now.get(k) != rec["content"].get(k))
        if stale:
            out.append("ANA_VIDEO_ESKI: render'dan sonra değişen girdi: %s%s" % (", ".join(stale[:5]), " ..." if len(stale) > 5 else ""))
    return clip, out


def subtitle_rows(sheet, voice_items, chars, translated=None):
    """[(başlangıç sn, bitiş sn, metin)] film (kaynak ses) zaman çizgisinde: zamanlar render'ın kullandığı yerleşimden
    (shot_planner.assign_offsets) gelir. translated: çevrilmiş beat_sheet; vuruştaki k. replik k. ses satırına eşlenir.
    Döner: (satırlar, sorunlar)."""
    beats = sheet.get("beats", [])
    items = sp.assign_offsets([dict(it) for it in voice_items])
    rows, problems, seen = [], [], {}
    text_of = {}
    if translated is not None:
        for bi, b in enumerate(translated.get("beats", [])):
            text_of[bi] = [t for _w, t in parse_dialogue(b.get("dialogue"), list(b.get("characters") or []), chars or None)]
    for it in sorted(items, key=lambda x: (x["beat"], x["start_s"])):
        bi = it["beat"]
        if not 0 <= bi < len(beats):
            problems.append("vuruş %r yok" % bi)
            continue
        k = seen.get(bi, 0)
        seen[bi] = k + 1
        text = it.get("text")
        if translated is not None:
            lines = text_of.get(bi, [])
            if k >= len(lines):
                problems.append("vuruş %d: çeviride %d. replik yok" % (bi, k + 1))
                continue
            text = lines[k]
        a = float(beats[bi]["t_start"]) + float(it["start_s"])
        z = a + float(it["duration_s"])
        if z > float(beats[bi]["t_end"]) + 0.05:
            problems.append("vuruş %d: replik vuruşun dışına taşıyor" % bi)
        rows.append((a, z, " ".join(str(text or "").split())))
    return rows, problems


def _stamp(t):
    ms = int(round(max(0.0, t) * 1000))
    return "%02d:%02d:%02d,%03d" % (ms // 3600000, ms // 60000 % 60, ms // 1000 % 60, ms % 1000)


def screens(rows):
    """Uzun repliği en çok SUB_LINES satırlık ekranlara böler; replik süresi ekranlara karakter sayısıyla paylaştırılır.
    Sözcükler değiştirilmez ve bölünmez."""
    out = []
    for a, z, text in rows:
        lines = textwrap.wrap(text, SUB_LINE_CHARS, break_long_words=False, break_on_hyphens=False) or [text]
        parts = [lines[i:i + SUB_LINES] for i in range(0, len(lines), SUB_LINES)]
        whole = float(sum(len(" ".join(p)) for p in parts)) or 1.0
        t = a
        for i, p in enumerate(parts):
            end = z if i == len(parts) - 1 else t + (z - a) * len(" ".join(p)) / whole
            out.append((t, end, "\n".join(p)))
            t = end
    return out


def reading_report(rows):
    """Okunabilirlik ölçüsü (rapor, kapı değil): en uzun satır, sığmayan satırlar ve hızlı ekranlar."""
    shown = screens(rows)
    lines = [line for _a, _z, t in shown for line in t.split("\n")]
    speed = [(len(t.replace("\n", " ")) / max(z - a, 0.001), a) for a, z, t in shown]
    return {"screens": len(shown), "max_line_chars": max((len(x) for x in lines), default=0),
            "long_lines": [x for x in lines if len(x) > SUB_LINE_CHARS],
            "max_chars_per_s": round(max((c for c, _a in speed), default=0.0), 1),
            "fast_screens": [{"at_s": round(a, 2), "chars_per_s": round(c, 1)} for c, a in speed if c > SUB_CPS_WARN]}


def srt(rows):
    return "".join("%d\n%s --> %s\n%s\n\n" % (i + 1, _stamp(a), _stamp(z), t) for i, (a, z, t) in enumerate(screens(rows)))


def languages(episode_dir, sheet, voice_items, chars):
    """Dil sürümleri: (rapor satırları, {dil: srt metni}). Altyazı filmdeki kaynak sesin zamanındadır. Dublajlı ses ayrı videoya
    karıştırılmaz; bu yüzden hiçbir dil 'dublajlı film teslim edildi' sayılmaz."""
    report, subs = [], {}
    for rp in sorted(glob.glob(os.path.join(episode_dir, "lang", "*", "localisation_report.json"))):
        ldir = os.path.dirname(rp)
        code = os.path.basename(ldir)
        rep = _json(rp) or {}
        row = {"lang": code, "localisation_status": rep.get("status"), "dubbed_video": False, "subtitle": None,
               "native_review_required": bool(rep.get("native_review_required"))}
        other = _json(os.path.join(ldir, "beat_sheet.json"))
        if other is None:
            row["why"] = "çevrilmiş senaryo yok"
        elif rep.get("untranslated") or other.get("untranslated_beats"):
            row["why"] = "çevrilmemiş replik var; yarım altyazı teslim edilmez"
        elif len(other.get("beats", [])) != len(sheet.get("beats", [])):
            row["why"] = "çevrilmiş senaryo güncel senaryoyla aynı vuruş sayısında değil"
        else:
            rows, bad = subtitle_rows(sheet, voice_items, chars, translated=other)
            old = [i for i, (a, b) in enumerate(zip(sheet["beats"], other["beats"]))
                   if (float(a["t_start"]), float(a["t_end"])) != (float(b.get("t_start", -1)), float(b.get("t_end", -1)))
                   or len(str(a.get("dialogue") or "").split("|")) != len(str(b.get("dialogue") or "").split("|"))]
            if bad or old:
                row["why"] = "çeviri güncel senaryoyla uyuşmuyor: " + "; ".join(bad[:3] or ["vuruş %d" % old[0]])
            else:
                subs[code] = srt(rows)
                row["subtitle"] = "altyazi_%s.srt" % code
                row["reading"] = reading_report(rows)
        report.append(row)
    return report, subs


def run(episode_dir, bible, series_dir=None, qa=None, root=pf.ROOT):
    episode_dir = os.path.abspath(episode_dir)
    series_dir = series_dir or os.path.dirname(os.path.dirname(episode_dir))
    out_dir = os.path.join(episode_dir, "delivery")
    os.makedirs(out_dir, exist_ok=True)
    for old in [os.path.join(out_dir, "film.mp4")] + glob.glob(os.path.join(out_dir, "altyazi_*.srt")):
        if os.path.exists(old):                       # yalnız bu işçinin ürettiği önceki paket: engelde eski film 'hazır' görünmesin
            os.remove(old)

    def finish(status, problems, **extra):
        man = dict({"schema": "ahos.delivery.v1", "status": status, "problems": problems, "owner_approval": "BEKLIYOR",
                    "published": False, "cost_eur": 0,
                    "note": "teknik teslim hazırlığı; görünüm, ses, yaratıcı kalite, yayın hakkı ve yayınlama kararı sahiptedir"}, **extra)
        _write(os.path.join(out_dir, "manifest.json"), man)
        return man

    sheet = _json(os.path.join(episode_dir, "beat_sheet.json"))
    if not sheet or not sheet.get("beats"):
        return finish("BLOCKED", ["SENARYO_YOK: beat_sheet.json okunamadı"])
    total = float(sheet.get("total_seconds") or sheet["beats"][-1]["t_end"])
    rec, problems = find_master(episode_dir, total)
    clip = None
    if rec:
        clip, more = master_problems(rec, episode_dir, series_dir)
        problems += more
    video = None
    if clip:
        if qa is None:
            import video_qa
            qa = video_qa.check
        try:
            video = qa(clip, total)
        except Exception as e:  # noqa: BLE001 (denetlenemeyen video teslim edilmez)
            video = {"verdict": "ERROR", "problems": ["%s: %s" % (type(e).__name__, str(e)[:200])]}
        _write(os.path.join(episode_dir, "video_quality_report.json"), video)
        if video.get("verdict") != "PASS":
            problems.append("VIDEO_DENETIMI: %s %s" % (video.get("verdict"), "; ".join(video.get("problems", [])[:3])))
    stages = pf.stage_status(episode_dir, series_dir, root=root)
    required = {s["id"] for s in pf.load(root)["asamalar"] if s.get("zorunlu")}
    problems += ["ASAMA_%s: %s (%s)" % (s["durum"], s["ad"], s["id"]) for s in stages if s["id"] in required and s["durum"] != "VAR"]
    checked = _json(os.path.join(episode_dir, "quality_report.json"))
    if checked is not None and checked.get("verdict") != "PASS":
        problems.append("SENARYO_DENETIMI: sonuç %s" % checked.get("verdict"))
    problems += pf.sync_errors(episode_dir)
    voice = _json(os.path.join(episode_dir, "voice_manifest.json")) or {}
    chars = {c["id"]: c for c in (bible or {}).get("characters", []) or [] if c.get("id")}
    try:
        rows, bad = subtitle_rows(sheet, voice.get("items", []), chars)
        langs, subs = languages(episode_dir, sheet, voice.get("items", []), chars)
    except (KeyError, TypeError, ValueError) as e:
        rows, bad, langs, subs = [], ["ses listesi okunamadı (%s)" % e], [], {}
    problems += ["ALTYAZI: " + b for b in bad]
    if problems:
        return finish("BLOCKED", problems, languages=langs, stages=stages)

    cfg = _json(os.path.join(root, "studio", "pipeline", "languages.json")) or {}
    source = cfg.get("source", "tr")
    shutil.copyfile(clip, os.path.join(out_dir, "film.mp4"))
    texts = dict(subs)
    if rows:
        texts[source] = srt(rows)
    for code, text in sorted(texts.items()):
        with open(os.path.join(out_dir, "altyazi_%s.srt" % code), "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    files = []
    for name in ["film.mp4"] + ["altyazi_%s.srt" % c for c in sorted(texts)]:
        path = os.path.join(out_dir, name)
        with open(path, "rb") as f:
            files.append({"file": name, "bytes": os.path.getsize(path), "sha256": hashlib.sha256(f.read()).hexdigest()})
    if files[0]["sha256"] != rec["clip_sha256"]:
        return finish("BLOCKED", ["KOPYA_BOZUK: paketteki filmin özeti render kaydıyla aynı değil"], languages=langs, stages=stages)
    licence = voice.get("licence_status")
    return finish("PASSED", [], files=files, seconds=total, video=video, languages=langs, stages=stages, source_language=source,
                  source_reading=reading_report(rows),
                  voice_licence={"engine": voice.get("tts_engine"), "status": licence, "publish_cleared": licence == "cleared"})


def main(argv=None):
    ap = argparse.ArgumentParser(description="AHOS teslim paketi")
    ap.add_argument("episode_dir")
    ap.add_argument("--series", required=True)
    a = ap.parse_args(argv)
    bible = _json(a.series)
    if bible is None:
        print("okunamadi: %s" % a.series)
        return 2
    man = run(a.episode_dir, bible, os.path.dirname(os.path.abspath(a.series)))
    enc = sys.stdout.encoding or "utf-8"
    print("\n".join(["sonuc: %s" % man["status"]] + man["problems"]).encode(enc, "replace").decode(enc, "replace"))
    return 0 if man["status"] == "PASSED" else 2


if __name__ == "__main__":
    sys.exit(main())
