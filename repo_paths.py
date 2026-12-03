"""Repo-relative path helpers for metadata written into sheet artifacts."""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent


def repo_rel(path: str | Path | None) -> str | None:
    """Return a portable path relative to the repo root when possible."""
    if path is None:
        return None
    p = Path(path)
    try:
        return p.resolve().relative_to(ROOT).as_posix()
    except (ValueError, OSError):
        pass
    posix = p.as_posix()
    lower = posix.lower()
    for marker in ("sources/", "book/", "results/"):
        idx = lower.find(marker)
        if idx >= 0:
            return posix[idx:]
    return p.name
