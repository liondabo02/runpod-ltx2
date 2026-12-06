"""Görsel üretim sağlayıcıları: yerel/ücretsiz öncelikli, yoksa dürüst BLOCKED.

Ücretli API, hesap veya anahtar kullanılmaz. Ağ çağrısı yalnız `allow_network=True`
ile ve yalnız ücretsiz uç noktalara yapılır.
"""
from __future__ import annotations

import hashlib
import json
import os
import socket
import urllib.parse
import urllib.request
from pathlib import Path

PROVIDER_ENDPOINTS = {
    "pollinations": "https://image.pollinations.ai/prompt/{prompt}",
    "comfyui": "http://127.0.0.1:8188",
}


class ProviderError(RuntimeError):
    """Sağlayıcı kullanılamıyor veya çıktı geçersiz."""


def _http(url: str, timeout: float = 90.0) -> tuple[int, bytes]:
    request = urllib.request.Request(url, headers={"User-Agent": "AHOS-ArtFactory/1.0"})
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
        return int(response.status), response.read()


def _probe(url: str, timeout: float = 6.0) -> dict:
    try:
        status, _ = _http(url, timeout=timeout)
        return {"reachable": status < 500, "status": status}
    except Exception as exc:  # noqa: BLE001 - ağ yoksa BLOCKED
        return {"reachable": False, "error": f"{type(exc).__name__}: {exc}"}


def _comfy_alive(timeout: float = 2.0) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", 8188), timeout=timeout):
            return True
    except OSError:
        return False


def local_model_dir() -> Path | None:
    value = os.environ.get("AHOS_SD_MODEL")
    if not value:
        return None
    path = Path(value)
    return path if path.is_dir() else None


def provider_status(probe_network: bool = False) -> dict:
    """Sağlayıcı matrisi; ağ testi yalnız istendiğinde yapılır."""
    import torch

    cuda = bool(getattr(torch, "cuda", None) and torch.cuda.is_available())
    model = local_model_dir()
    pollinations = ({"reachable": None, "status": "UNTESTED"} if not probe_network
                    else _probe(PROVIDER_ENDPOINTS["pollinations"].format(prompt="probe")))
    comfy = _comfy_alive()
    rows = {
        "pollinations": {
            "status": "READY" if pollinations.get("reachable") else
                      ("UNTESTED" if pollinations.get("reachable") is None
                       else "BLOCKED_NETWORK"),
            "cost": "free", "requires_key": False, "network": True,
            "evidence": pollinations,
            "limitations": ["ücretsiz topluluk uç noktası; hız/kota değişebilir",
                            "üretilen görselin ticari kullanımı ayrıca doğrulanmalı"],
        },
        "local_diffusers": {
            "status": "READY" if (model and cuda) else
                      ("BLOCKED_NO_MODEL" if not model else "BLOCKED_NO_CUDA"),
            "cost": "free", "requires_key": False, "network": False,
            "evidence": {"torch": torch.__version__, "cuda": cuda,
                         "model_dir": str(model) if model else None},
            "limitations": ["CPU'da pratik değil; model ağırlığı indirilmedi"],
        },
        "comfyui": {
            "status": "READY" if comfy else "BLOCKED_SERVER_DOWN",
            "cost": "free", "requires_key": False, "network": False,
            "evidence": {"endpoint": PROVIDER_ENDPOINTS["comfyui"], "alive": comfy},
            "limitations": ["yerel ComfyUI sunucusu gerekir"],
        },
    }
    ready = [name for name, row in rows.items() if row["status"] == "READY"]
    return {"rows": rows, "ready": ready,
            "selected": ready[0] if ready else None}


def generate_pollinations(prompt: str, *, width: int = 768, height: int = 768,
                          seed: int = 7, model: str = "flux",
                          timeout: float = 120.0, allow_network: bool = False,
                          cache_dir: str | Path | None = None) -> dict:
    """Ücretsiz uç noktadan gerçek PNG üretir; önbellek + SHA-256 döner."""
    if not allow_network:
        raise ProviderError("NETWORK_NOT_ALLOWED: allow_network=False")
    if not 256 <= width <= 1536 or not 256 <= height <= 1536:
        raise ProviderError(f"SIZE_INVALID: {width}x{height}")
    url = (PROVIDER_ENDPOINTS["pollinations"].format(
        prompt=urllib.parse.quote(prompt, safe="")) +
        f"?width={width}&height={height}&seed={seed}&model={model}&nologo=true")
    cache = Path(cache_dir) if cache_dir else None
    tag = hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]
    if cache is not None:
        cached = cache / f"{tag}.png"
        if cached.is_file() and cached.stat().st_size > 1024:
            payload = cached.read_bytes()
            return {"provider": "pollinations", "bytes": payload,
                    "sha256": hashlib.sha256(payload).hexdigest(),
                    "cached": str(cached), "url": url, "prompt": prompt,
                    "width": width, "height": height, "seed": seed, "model": model}
    try:
        status, payload = _http(url, timeout=timeout)
    except Exception as exc:  # noqa: BLE001
        raise ProviderError(f"PROVIDER_REQUEST_FAILED: {type(exc).__name__}: {exc}") from exc
    if status != 200 or len(payload) < 1024:
        raise ProviderError(f"PROVIDER_BAD_RESPONSE: status={status} bytes={len(payload)}")
    if not payload.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ProviderError("PROVIDER_NOT_PNG")
    if cache is not None:
        cache.mkdir(parents=True, exist_ok=True)
        (cache / f"{tag}.png").write_bytes(payload)
    return {"provider": "pollinations", "bytes": payload,
            "sha256": hashlib.sha256(payload).hexdigest(), "cached": None,
            "url": url, "prompt": prompt, "width": width, "height": height,
            "seed": seed, "model": model}


def write_probe_report(path: str | Path, *, probe_network: bool = False) -> dict:
    status = provider_status(probe_network=probe_network)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
    return status
