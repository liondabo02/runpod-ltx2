"""Read-only production safety audit: evidence, Git identity, preserved dirty artifacts.

Running it does NOT clean worktrees, mutate evidence or claim release readiness.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HEX = re.compile(r"^[0-9a-f]{40}$")
PROTECTED = ("artifacts/", "runtime/")


def git(repo: Path, *args: str) -> str:
    proc = subprocess.run(["git", "-C", str(repo), *args],
                          capture_output=True, text=True, timeout=30)
    if proc.returncode:
        raise RuntimeError(f"GIT_FAILED:{' '.join(args)}:{proc.stderr[-150:]}")
    # Git porcelain status uses significant leading spaces in XY columns.
    return proc.stdout.rstrip("\r\n")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def audit(repo: Path = ROOT, *, expected_branch: str | None = None,
          required_paths: tuple[str, ...] = ("AHOS_CARTOON_STUDIO_ROADMAP.md",
                                             "AHOS_CARTOON_HOURLY_TASKS.json",
                                             "tools/cartoon_hourly_dispatch.py")) -> dict:
    repo = repo.resolve()
    head = git(repo, "rev-parse", "HEAD")
    branch = git(repo, "branch", "--show-current")
    if not HEX.fullmatch(head):
        raise ValueError("COMMIT_HASH_INVALID")
    if expected_branch is not None and branch != expected_branch:
        raise ValueError("BRANCH_MISMATCH")
    remote = git(repo, "ls-remote", "origin", f"refs/heads/{branch}")
    remote_sha = remote.split()[0] if remote else None
    modified = git(repo, "status", "--porcelain", "--untracked-files=normal").splitlines()
    source_modified = []
    preserved = []
    for line in modified:
        # git porcelain v1: two status columns + whitespace + path
        path = line[3:].replace("\\", "/")
        if path.startswith(PROTECTED):
            preserved.append(path)
        else:
            source_modified.append(path)
    paths = {}
    for rel in required_paths:
        target = (repo / rel).resolve()
        if not target.is_file() or not target.is_relative_to(repo):
            raise ValueError(f"REQUIRED_EVIDENCE_SOURCE_MISSING:{rel}")
        paths[rel] = {"sha256": sha256(target), "bytes": target.stat().st_size}
    checks = {
        "branch_ok": branch.startswith("feature/"),
        "local_remote_equal": head == remote_sha,
        "tracked_source_clean": not source_modified,
        "required_paths_hashed": len(paths) == len(required_paths),
    }
    return {"schema": "ahos.cartoon-safety-audit.v1", "head": head, "remote_head": remote_sha,
            "branch": branch, "checks": checks,
            "preserved_dirty_artifacts_count": len(preserved),
            "preserved_dirty_artifacts": preserved,
            "other_dirty_paths": source_modified,
            "required_sources": paths,
            "status": "PASS" if all(checks.values()) else "FAIL",
            "policy": "READ_ONLY_NO_RESET_NO_FORCE_PUSH_NO_DELETE"}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, default=ROOT)
    parser.add_argument("--branch")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = audit(args.repo, expected_branch=args.branch)
    text = json.dumps(result, indent=2, ensure_ascii=True)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0 if result["status"] == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
