"""Hashing, timestamps, raw-snapshot storage and atomic JSON writes."""

from __future__ import annotations

import hashlib
import os
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from pydantic import BaseModel

from . import __version__
from .config import RAW_DIR, REPO_ROOT, repo_relative


class PipelineError(RuntimeError):
    """A loud, intentional failure. The verified dataset is left untouched."""


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def git_commit() -> str | None:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True, check=True, timeout=10
        )
    except (OSError, subprocess.SubprocessError):
        return None
    sha = out.stdout.strip()
    return sha or None


def pipeline_version() -> str:
    return __version__


def raw_target(data: bytes, dataset: str, retrieved_at: datetime, ext: str) -> tuple[Path, str]:
    """Where a raw snapshot will be stored (nothing is written)."""
    digest = sha256_bytes(data)
    stamp = retrieved_at.strftime("%Y%m%dT%H%M%SZ")
    return RAW_DIR / dataset / f"{stamp}_{digest[:12]}.{ext.lstrip('.')}", digest


def save_raw(data: bytes, dataset: str, retrieved_at: datetime, ext: str) -> tuple[str, str]:
    """Store a raw snapshot immutably; returns (repo-relative path, sha256)."""
    path, digest = raw_target(data, dataset, retrieved_at, ext)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_bytes(data)
    elif sha256_file(path) != digest:
        raise PipelineError(f"refusing to overwrite differing raw snapshot {path}")
    return repo_relative(path), digest


def write_json_atomic(path: Path, model: BaseModel) -> None:
    """Serialise a validated model and atomically replace ``path``."""
    payload = model.model_dump_json(indent=2) + "\n"
    # Round-trip check: what we write must re-validate.
    type(model).model_validate_json(payload)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(payload)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
