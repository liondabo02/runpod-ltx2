#!/usr/bin/env python3
"""Konu aşaması: sahibin isteği kayda geçer ve bölümün senaryosu bu kayda bağlanır (izlenebilirliğin kökü). Diziden bağımsız.

Eskiden istek yalnız komut satırında / yönetici raporunda yaşıyordu: bir bölüm klasöründeki senaryonun HANGİ istekten çıktığı,
sahibin hazır senaryosundaki replik, süre ve karakterlerin korunup korunmadığı denetlenemiyordu.

  <bölüm>/request.json : komut, istenen süre, kaynak (konu | sahip_senaryosu | sahip_sahne_listesi | sonradan), sahibin metninin ya da
                         vuruşlarının özeti; 'sha' kaydın kendi özetidir (elle değiştirilen kayıt geçersizdir).
  beat_sheet.json      : 'request_sha' hangi kayıttan üretildiğini söyler (stamp).

check() bağlantıyı denetler; production_formula.sync_errors bunu çağırır, teslim kapısı da oradan engeller.
Denetlemediği: senaryonun konuya ANLAMCA uyması (yazar/eleştirmen işi), sahibin onayı.

Kaydı olmayan eski bölüm için (komut o sırada yakalanmadı, 'sonradan' diye işaretlenir; senaryo dosyasına dokunulmaz):
  python tools/request_intake.py <bölüm klasörü> --command "sahibin isteği"
"""
import argparse, datetime, hashlib, json, os, re, sys

FILE = "request.json"
SCRIPT_FILE = "source_script.txt"
SCHEMA = "ahos.request.v1"
TIME_TOL_S = 0.05


def _json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def _file_sha(path):
    try:
        with open(path, "rb") as f:
            return hashlib.sha1(f.read()).hexdigest()
    except OSError:
        return None


def _seal(rec):
    body = {k: v for k, v in rec.items() if k != "sha"}
    return hashlib.sha1(json.dumps(body, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def _norm(text):
    return " ".join(str(text or "").split())


def lines_of(beat):
    """Vuruşun replikleri: [[konuşan, metin]]. Yalnız boşluk farkı yok sayılır; sözcük ve noktalama sahibindir."""
    out = []
    for part in str(beat.get("dialogue") or "").split("|"):
        if part.strip():
            who, sep, text = part.partition(":")
            out.append([who.strip(), _norm(text)] if sep else ["", _norm(who)])
    return out


def fixed_parts(beat):
    """Sahibin senaryosunda değişmeyecek olanlar: replik, süre, karakter. Kamera / oyunculuk / ses / müzik notu eklenebilir."""
    return {"lines": lines_of(beat), "seconds": round(float(beat.get("t_end", 0)) - float(beat.get("t_start", 0)), 3),
            "characters": sorted(map(str, beat.get("characters") or []))}


def record(episode_dir, command, seconds, series_id=None, format_id=None, script_text=None, owner_sheet=None):
    """İsteği bölüm klasörüne yazar ve kaydı döndürür. owner_sheet: sahibin hazır vuruş listesinin DOKUNULMAMIŞ hâli."""
    if not _norm(command):
        raise ValueError("istek boş: sahibin komutu olmadan bölüm açılmaz")
    rec = {"schema": SCHEMA, "command": str(command), "seconds": float(seconds), "series_id": series_id,
           "episode": os.path.basename(os.path.abspath(episode_dir)), "format_id": format_id,
           "source": "sahip_sahne_listesi" if owner_sheet else "sahip_senaryosu" if script_text else "konu",
           "at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")}
    os.makedirs(episode_dir, exist_ok=True)
    if script_text:
        path = os.path.join(episode_dir, SCRIPT_FILE)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(script_text)
        rec["script_sha"] = _file_sha(path)
    if owner_sheet:
        rec["owner_beats"] = [fixed_parts(b) for b in owner_sheet.get("beats", [])]
    rec["sha"] = _seal(rec)
    _write(os.path.join(episode_dir, FILE), rec)
    return rec


def stamp(episode_dir, sheet, rec):
    """Senaryoyu istek kaydına bağlar ve beat_sheet.json'a yazar. Aşağı akış (ses, müzik, render) bundan SONRA çalışmalıdır."""
    sheet = dict(sheet, request_sha=rec["sha"])
    _write(os.path.join(episode_dir, "beat_sheet.json"), sheet)
    return sheet


def adopt(episode_dir, command, series_id=None):
    """Kaydı olmayan mevcut bölüm: istek 'sonradan' yazılır ve senaryonun O ANKİ dosya özetine bağlanır. Senaryo değiştirilmez
    (render kaydı eskimez); senaryo sonra değişirse bağ kopar."""
    if os.path.exists(os.path.join(episode_dir, FILE)):
        raise ValueError("bu bölümün istek kaydı zaten var; üstüne yazılmaz")
    path = os.path.join(episode_dir, "beat_sheet.json")
    sheet = _json(path)
    if not sheet or not sheet.get("beats") or not _norm(command):
        raise ValueError("senaryo (beat_sheet.json) ve istek metni gerekli")
    seconds = float(sheet.get("total_seconds") or sheet["beats"][-1].get("t_end", 0))
    rec = {"schema": SCHEMA, "command": str(command), "seconds": seconds, "series_id": series_id,
           "episode": os.path.basename(os.path.abspath(episode_dir)), "format_id": None, "source": "sonradan",
           "sheet_sha": _file_sha(path), "at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")}
    rec["sha"] = _seal(rec)
    _write(os.path.join(episode_dir, FILE), rec)
    return rec


def _owner_errors(want, beats):
    if len(beats) != len(want):
        return ["KONU_VURUS_SAYISI: sahibin listesinde %d vuruş, senaryoda %d" % (len(want), len(beats))]
    found = {}
    for i, (w, b) in enumerate(zip(want, beats)):
        have = fixed_parts(b)
        if have["lines"] != w["lines"]:
            found.setdefault("KONU_REPLIK_DEGISTI", []).append(i)
        if abs(have["seconds"] - w["seconds"]) > TIME_TOL_S:
            found.setdefault("KONU_SURE_DEGISTI", []).append(i)
        if have["characters"] != w["characters"]:
            found.setdefault("KONU_KARAKTER_DEGISTI", []).append(i)
    return ["%s: %d vuruşta sahibin senaryosundan farklı (ilk: vuruş %d)" % (k, len(v), v[0]) for k, v in sorted(found.items())]


def check(episode_dir, sheet=None):
    """Kayıt <-> senaryo bağı. Kayıt YOKSA boş döner (eksiklik aşama durumunda 'YOK' görünür)."""
    path = os.path.join(episode_dir, FILE)
    if not os.path.exists(path):
        return []
    rec = _json(path)
    if not isinstance(rec, dict) or rec.get("schema") != SCHEMA or rec.get("sha") != _seal(rec):
        return ["KONU_KAYDI_BOZUK: request.json okunamıyor ya da yazıldıktan sonra değiştirilmiş"]
    sheet_path = os.path.join(episode_dir, "beat_sheet.json")
    sheet = sheet if sheet is not None else _json(sheet_path)
    if not sheet:
        return []                                       # senaryo henüz yok: bunu senaryo aşaması bildirir
    errs = []
    if rec["source"] == "sonradan":
        if _file_sha(sheet_path) != rec.get("sheet_sha"):
            errs.append("KONU_ESKI: senaryo, istek sonradan kaydedildiği sürümden farklı")
    elif not sheet.get("request_sha"):
        errs.append("KONU_BAGI_YOK: senaryoda hangi istekten üretildiği yazmıyor (istek kaydından sonra başka yoldan yazılmış)")
    elif sheet["request_sha"] != rec["sha"]:
        errs.append("KONU_ESKI: senaryo başka bir isteğin kaydından üretilmiş")
    if rec.get("script_sha") and _file_sha(os.path.join(episode_dir, SCRIPT_FILE)) != rec["script_sha"]:
        errs.append("KONU_METNI_DEGISTI: sahibin senaryo metni (source_script.txt) yok ya da değiştirilmiş")
    if rec.get("owner_beats"):
        errs += _owner_errors(rec["owner_beats"], sheet.get("beats", []))
    return errs


def main(argv=None):
    ap = argparse.ArgumentParser(description="Konu aşaması: kaydı olmayan bölümün isteğini sonradan kaydet ya da bağı denetle")
    ap.add_argument("episode_dir")
    ap.add_argument("--command", help="sahibin isteği (verilmezse yalnız denetlenir)")
    ap.add_argument("--series-id")
    a = ap.parse_args(argv)
    out = lambda s: print(s.encode(sys.stdout.encoding or "utf-8", "replace").decode(sys.stdout.encoding or "utf-8", "replace"))
    if a.command:
        try:
            adopt(a.episode_dir, a.command, a.series_id)
        except ValueError as e:
            out(str(e))
            return 2
    if not os.path.exists(os.path.join(a.episode_dir, FILE)):
        out("KONU_KAYDI_YOK: --command ile sahibin isteğini kaydedin")
        return 2
    errs = check(a.episode_dir)
    out("\n".join(errs) or "istek kaydı ve senaryo bağlı")
    return 2 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
