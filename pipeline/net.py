"""Minimal HTTP client. Every request goes through the confirmation gate."""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import requests

from .config import SourceConfig, http_settings
from .provenance import PipelineError, sha256_bytes, utc_now

RETRY_STATUSES = {429, 500, 502, 503, 504}


@dataclass(frozen=True)
class FetchResult:
    requested_url: str
    final_url: str
    status: int
    content: bytes
    content_type: str
    retrieved_at: datetime
    sha256: str


def fetch(source: SourceConfig, url: str, params: dict[str, Any] | None = None, attempts: int = 3) -> FetchResult:
    source.require_confirmed()
    user_agent, timeout = http_settings()
    headers = {"User-Agent": user_agent, "Accept-Encoding": "gzip, deflate"}
    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            resp = requests.get(url, params=params, headers=headers, timeout=timeout)
            if resp.status_code in RETRY_STATUSES and attempt < attempts:
                time.sleep(2 ** attempt)
                continue
            if resp.status_code != 200:
                raise PipelineError(f"{url} returned HTTP {resp.status_code}")
            if not resp.content:
                raise PipelineError(f"{url} returned an empty body")
            return FetchResult(
                requested_url=url,
                final_url=resp.url,
                status=resp.status_code,
                content=resp.content,
                content_type=resp.headers.get("Content-Type", ""),
                retrieved_at=utc_now(),
                sha256=sha256_bytes(resp.content),
            )
        except requests.RequestException as exc:
            last_error = exc
            if attempt < attempts:
                time.sleep(2 ** attempt)
    raise PipelineError(f"failed to fetch {url}: {last_error}")
