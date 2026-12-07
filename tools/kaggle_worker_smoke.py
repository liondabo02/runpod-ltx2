"""AHOS Kaggle free accelerator smoke test. No paid services, auth or background loops.

Emits /kaggle/working/ahos_kaggle_worker_evidence.json on Kaggle.
TPU HBM is NOT CPU RAM. Does not claim studio tasks completed.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import sys
import time
from datetime import datetime, timezone
from pathlib import Path


def _cpu_ram_gib():
    try:
        import psutil
        return round(psutil.virtual_memory().total / (1024 ** 3), 2)
    except ImportError:
        return None


def _accelerator():
    try:
        import torch
        if torch.cuda.is_available():
            a = torch.ones((256, 256), device="cuda", dtype=torch.float32)
            start = time.monotonic()
            b = a @ a
            torch.cuda.synchronize()
            return {"backend": "NVIDIA_GPU", "devices": torch.cuda.device_count(),
                    "device_name": torch.cuda.get_device_name(0),
                    "test": "256x256 matmul", "checksum": round(float(b[0, 0].item()), 3),
                    "runtime_s": round(time.monotonic() - start, 4)}
    except Exception as exc:
        gpu_error = type(exc).__name__ + ": " + str(exc)[:120]
    else:
        gpu_error = "CUDA_NOT_AVAILABLE"
    try:
        import jax
        devices = jax.devices()
        tpus = [d for d in devices if d.platform == "tpu"]
        if tpus:
            import jax.numpy as jnp
            start = time.monotonic()
            a = jnp.ones((256, 256), dtype=jnp.float32)
            checksum = float((a @ a)[0, 0].block_until_ready())
            return {"backend": "GOOGLE_TPU", "devices": len(tpus),
                    "device_name": str(tpus[0]),
                    "test": "256x256 matmul", "checksum": round(checksum, 3),
                    "runtime_s": round(time.monotonic() - start, 4)}
    except Exception as exc:
        tpu_error = type(exc).__name__ + ": " + str(exc)[:120]
    else:
        tpu_error = "TPU_NOT_AVAILABLE"
    # Fail closed: CPU fallback is diagnostic only and never marked GPU/TPU.
    return {"backend": "CPU_ONLY", "devices": 0, "test": "none",
            "gpu_reason": gpu_error, "tpu_reason": tpu_error}


def run(out_dir: Path | None = None) -> dict:
    where = out_dir or Path("/kaggle/working" if Path("/kaggle/working").exists()
                                else "artifacts/kaggle-smoke")
    where.mkdir(parents=True, exist_ok=True)
    accelerator = _accelerator()
    data = {"schema": "ahos.kaggle.worker-smoke.v1",
            "at_utc": datetime.now(timezone.utc).isoformat(),
            "environment": "kaggle" if os.environ.get("KAGGLE_KERNEL_RUN_TYPE") else "unknown",
            "python": sys.version.split()[0], "platform": platform.platform(),
            "cpu_ram_gib": _cpu_ram_gib(),
            "accelerator": accelerator,
            "pass": accelerator.get("checksum") == 256.0,
            "studio_milestone_verified": False,
            "free_quota_checked": False,
            "notes": ["TPU high-bandwidth memory is not system RAM.",
                      "No attempt to bypass Kaggle quota or keep a notebook alive.",
                      "No model download, repository push, or paid service."]}
    path = where / "ahos_kaggle_worker_evidence.json"
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(data, ensure_ascii=False, indent=2))
    print("EVIDENCE_PATH", path)
    print("EVIDENCE_SHA256", hashlib.sha256(path.read_bytes()).hexdigest())
    return data


if __name__ == "__main__":
    run()
