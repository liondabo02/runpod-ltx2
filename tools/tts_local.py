"""Dil başına yerel ses motoru seçimi (Piper). Varsayılan edge-tts'tir; yerel ses yalnız AHOS_TTS=piper iken denenir.
Seçim kuralları (hiçbiri sessizce geçilmez; sonuç rapora yazılır):
  - dilin languages.json'da 'piper' girdisi yoksa -> edge-tts (başka dilin sesiyle OKUTULMAZ)
  - ses lisansı ticari teslimde kapalıysa (voice_licence.check) -> edge-tts + neden
  - model dosyası (.onnx ve .onnx.json) yoksa -> edge-tts + neden
Piper paketi GPL-3.0'dır: bu repo onu içe aktarmaz, yalnız `python -m piper` ayrı süreç olarak çağırır."""
import os

import voice_licence

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def model_dir():
    return os.environ.get("AHOS_PIPER_DIR") or os.path.join(ROOT, "models", "piper")


def enabled(env=None):
    return (env or os.environ).get("AHOS_TTS", "edge").lower() == "piper"


def resolve(code, lang_info, *, local_only=False):
    """-> {"engine": "piper"|"edge-tts", "model": yol|None, "licence_key": ..., "note": str}"""
    fallback = {"engine": "blocked" if local_only else "edge-tts", "model": None,
                "licence_key": None if local_only else "edge_tts", "note": ""}
    suffix = "; bulut sesi çağrılmadı" if local_only else "; edge-tts kullanıldı"
    if not enabled():
        return fallback
    cfg = (lang_info or {}).get("piper")
    if not cfg:
        fallback["note"] = "dil '%s' için yerel Piper sesi tanımlı değil" % code + suffix
        return fallback
    key = cfg.get("licence_key") or voice_licence.PIPER_MODEL_KEYS.get(cfg.get("model", ""), "piper_" + str(cfg.get("model")))
    ok, msg = voice_licence.check(key)
    if not ok:
        fallback["note"] = "Piper sesi kullanılamadı: " + msg + suffix
        return fallback
    base = os.path.join(model_dir(), cfg["model"])
    if not (os.path.isfile(base + ".onnx") and os.path.isfile(base + ".onnx.json")):
        fallback["note"] = "Piper model dosyası yok (%s)" % (cfg["model"] + ".onnx[.json]") + suffix
        return fallback
    return {"engine": "piper", "model": base + ".onnx", "licence_key": key, "note": msg}


def engine_info(res):
    """voice_worker.run(engine=...) için manifest alanları."""
    if res["engine"] != "piper":
        return None            # None -> voice_worker varsayılan edge-tts bilgisini yazar
    r = voice_licence.REGISTRY.get(res["licence_key"], {})
    com = r.get("commercial", "unverified")
    return {"engine": "piper:" + os.path.basename(res["model"]).replace(".onnx", ""),
            "licence_status": ("card_cc0_verified" if com == "yes" else
                               "noncommercial_only" if com == "no" else "review_required"),
            "licence_note": (r.get("voice_data", "?") + " | " + r.get("source", "")) + (" | " + res["note"] if res["note"] else "")}
