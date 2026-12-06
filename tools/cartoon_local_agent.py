"""Optional offline code-review proposal from local Ollama.

Only a readable proposal is produced: no code patch, Git, model download,
external network, or direct filesystem mutation in a worker worktree.
Runtime will fail closed under low available RAM.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from cartoon_worker_farm import PARENT, WORKERS, inspect_worker, model_budget


def memory_available() -> int:
    import psutil
    return int(psutil.virtual_memory().available)


def make_proposal(worker: str, *, free_bytes: int | None = None,
                  model: str = "qwen2.5-coder:1.5b",
                  url: str = "http://127.0.0.1:11434/api/generate",
                  opener=None) -> dict:
    if worker not in WORKERS:
        raise ValueError(f"UNKNOWN_SPECIALIST:{worker}")
    budget = model_budget(memory_available() if free_bytes is None else free_bytes,
                          required_gib=3.0)
    if budget["status"] != "READY":
        return {"worker": worker, "status": "BLOCKED",
                "reason": budget["reason"], "budget": budget}
    # Refuse any model endpoint outside loopback; no upload or SaaS.
    if url != "http://127.0.0.1:11434/api/generate":
        raise ValueError("NONLOCAL_MODEL_ENDPOINT_REJECTED")
    profile = inspect_worker(worker)
    source = Path(profile["source"])
    excerpt = source.read_text(encoding="utf-8")[:8500]
    prompt = (
        "You are a specialist software reviewer for a universal animation studio. "
        f"Role: {worker}. Tasks: {','.join(profile['task_ids'])}. "
        "Find ONE specific, actionable defect in the supplied Python source. "
        "Do not fabricate test results, do not claim changes made. "
        "Return a concise plain-text proposal with tests required.\\n"
        "Source:\\n" + excerpt
    )
    request = urllib.request.Request(
        url, data=json.dumps({
            "model": model, "prompt": prompt, "stream": False,
            "options": {"num_predict": 350, "temperature": 0.1},
            "keep_alive": "0s",
        }).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        with (opener or urllib.request.urlopen)(request, timeout=180) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (OSError, ValueError, urllib.error.URLError) as exc:
        return {"worker": worker, "status": "BLOCKED", "reason": "LOCAL_MODEL_UNAVAILABLE",
                "detail": str(exc)[:200]}
    answer = str(payload.get("response") or "").strip()
    if not answer:
        return {"worker": worker, "status": "FAILED", "reason": "MODEL_RESPONSE_EMPTY"}
    return {"schema": "ahos.cartoon-local-proposal.v1", "worker": worker,
            "status": "PROPOSAL_ONLY", "created_at": datetime.now(timezone.utc).isoformat(),
            "branch": profile["branch"], "source_sha256": profile["source_sha256"],
            "model": model, "proposal": answer[:6000],
            "qa": "UNVERIFIED", "code_applied": False, "committed": False}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--worker", required=True, choices=sorted(WORKERS))
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = make_proposal(args.worker)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, indent=2, ensure_ascii=True), encoding="utf-8")
    print(json.dumps(result, indent=2, ensure_ascii=True))
    return 0 if result["status"] == "PROPOSAL_ONLY" else 2


if __name__ == "__main__":
    raise SystemExit(main())
