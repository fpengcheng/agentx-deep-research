"""Persistent bad URL cache for ingestion reliability."""

from __future__ import annotations

import json
import time
from pathlib import Path


class BadUrlCache:
    """Track repeatedly failing URLs and skip them temporarily."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._data = self._load()

    def _load(self) -> dict[str, dict]:
        if not self.path.exists():
            return {}
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
            return payload if isinstance(payload, dict) else {}
        except json.JSONDecodeError:
            return {}

    def _save(self) -> None:
        self.path.write_text(
            json.dumps(self._data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def should_skip(self, url: str) -> bool:
        entry = self._data.get(url)
        if not entry:
            return False
        skip_until = int(entry.get("skip_until") or 0)
        return skip_until > int(time.time())

    def record_failure(self, url: str, reason: str) -> None:
        now = int(time.time())
        entry = dict(self._data.get(url) or {})
        fail_count = int(entry.get("fail_count") or 0) + 1
        ttl_seconds = 0
        lowered = reason.lower()
        if "451" in lowered:
            ttl_seconds = 30 * 24 * 60 * 60
        elif "403" in lowered or "401" in lowered:
            ttl_seconds = 7 * 24 * 60 * 60
        elif "5xx" in lowered or "500" in lowered or "502" in lowered or "503" in lowered:
            ttl_seconds = 24 * 60 * 60
        elif fail_count >= 2:
            ttl_seconds = 7 * 24 * 60 * 60
        entry.update(
            {
                "fail_count": fail_count,
                "last_reason": reason,
                "last_failed_at": now,
                "skip_until": now + ttl_seconds if ttl_seconds > 0 else 0,
            }
        )
        self._data[url] = entry
        self._save()

    def record_success(self, url: str) -> None:
        if url in self._data:
            self._data.pop(url, None)
            self._save()
