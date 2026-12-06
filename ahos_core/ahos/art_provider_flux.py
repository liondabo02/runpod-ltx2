"""FLUX.1-schnell (Hugging Face Space) görsel sağlayıcısı — anahtarsız, ücretsiz.

Gerçek PNG/WebP üretir, PIL ile açar ve doğrular; boş/bozuk görseli READY saymaz.
Model lisansı Apache-2.0; üretilen içerik için sağlayıcı koşulları ayrıca kaydedilir.
"""
from __future__ import annotations

import hashlib
import io
import json
import time
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageStat

SPACE = "black-forest-labs/FLUX.1-schnell"
MODEL_LICENSE = "Apache-2.0"
MIN_BYTES = 2000
MIN_SIDE = 256
MIN_STDDEV = 6.0  # düz/boş görsel reddi


class ArtProviderError(RuntimeError):
    """Sağlayıcı çalışmadı ya da çıktı geçersiz."""


@dataclass(frozen=True)
class GeneratedImage:
    prompt: str
    png: bytes
    width: int
    height: int
    seed: int
    provider: str = SPACE
    model_license: str = MODEL_LICENSE
    seconds: float = 0.0

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.png).hexdigest()

    def save(self, path: str | Path) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(self.png)
        return target

    def meta(self) -> dict:
        return {"prompt": self.prompt, "provider": self.provider,
                "model_license": self.model_license, "width": self.width,
                "height": self.height, "seed": self.seed,
                "sha256": self.sha256, "bytes": len(self.png),
                "seconds": round(self.seconds, 2)}


def validate_image_bytes(payload: bytes, *, min_bytes: int = MIN_BYTES,
                         min_side: int = MIN_SIDE,
                         min_stddev: float = MIN_STDDEV) -> dict:
    """Başlık imzasına güvenmez: PIL ile açar, boyut ve boşluk ölçer."""
    problems: list[str] = []
    if len(payload) < min_bytes:
        problems.append(f"TOO_SMALL:{len(payload)}")
    try:
        with Image.open(io.BytesIO(payload)) as probe:
            probe.verify()
        with Image.open(io.BytesIO(payload)) as image:
            image.load()
            size = list(image.size)
            mode = image.mode
            gray = image.convert("L")
            stat = ImageStat.Stat(gray)
            stddev = round(float(stat.stddev[0]), 2)
            extrema = gray.getextrema()
    except Exception as exc:  # noqa: BLE001
        problems.append(f"UNREADABLE:{type(exc).__name__}: {exc}")
        return {"ok": False, "problems": problems, "size": None, "stddev": None}
    if min(size) < min_side:
        problems.append(f"TOO_SMALL_SIDE:{size}")
    if stddev < min_stddev:
        problems.append(f"BLANK_IMAGE:stddev={stddev}")
    if extrema[0] == extrema[1]:
        problems.append("SINGLE_COLOR")
    return {"ok": not problems, "problems": problems, "size": size, "mode": mode,
            "stddev": stddev}


def _to_png(path: str | Path) -> bytes:
    with Image.open(path) as image:
        image.load()
        rgb = image.convert("RGB")
        buffer = io.BytesIO()
        rgb.save(buffer, format="PNG")
        return buffer.getvalue()


def generate(prompt: str, *, width: int = 640, height: int = 640, seed: int = 7,
             steps: int = 4, timeout: float = 180.0, retries: int = 1) -> GeneratedImage:
    """HF Space üzerinden gerçek görsel üretir; hata varsa açık istisna.

    İçerik filtresi nesne/giysi istemlerini yanlışlıkla engelleyebilir; bir kez
    "objects only, no people" eklenmiş güvenli varyantla yeniden denenir.
    """
    from gradio_client import Client

    attempts = [prompt]
    if retries:
        attempts.append(f"{prompt}, product layout of objects only, no people")
    last_error = ""
    for attempt, text in enumerate(attempts):
        started = time.time()
        try:
            client = Client(SPACE, verbose=False)
            result = client.predict(text, seed=seed, randomize_seed=False,
                                    width=int(width), height=int(height),
                                    num_inference_steps=int(steps), api_name="/infer")
        except Exception as exc:  # noqa: BLE001
            last_error = f"{type(exc).__name__}: {exc}"
            if "content filter" in last_error.lower() and attempt + 1 < len(attempts):
                continue
            raise ArtProviderError(f"PROVIDER_FAILED: {last_error}") from exc
        raw_path = result[0] if isinstance(result, (list, tuple)) else str(result)
        if not Path(raw_path).is_file():
            raise ArtProviderError(f"PROVIDER_NO_FILE: {raw_path}")
        payload = _to_png(raw_path)
        check = validate_image_bytes(payload)
        if not check["ok"]:
            raise ArtProviderError("IMAGE_INVALID: " + "; ".join(check["problems"]))
        return GeneratedImage(prompt=text, png=payload, width=check["size"][0],
                              height=check["size"][1], seed=seed,
                              seconds=time.time() - started)
    raise ArtProviderError(f"PROVIDER_FAILED: {last_error}")


def probe(*, allow_network: bool = False) -> dict:
    """Gerçek üretim denemesi; `READY` yalnız açılabilir görsel üretildiyse."""
    if not allow_network:
        return {"status": "UNTESTED", "provider": SPACE,
                "reason": "allow_network=False"}
    try:
        image = generate("simple flat color circle on white background", width=256,
                         height=256, seed=1, steps=2, timeout=90)
    except ArtProviderError as exc:
        return {"status": "BLOCKED", "provider": SPACE, "reason": str(exc)}
    return {"status": "READY", "provider": SPACE, "model_license": MODEL_LICENSE,
            "evidence": image.meta()}


def write_probe(path: str | Path, *, allow_network: bool = False) -> dict:
    report = probe(allow_network=allow_network)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report
