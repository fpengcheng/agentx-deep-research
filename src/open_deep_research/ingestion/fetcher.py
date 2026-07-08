"""Document fetching with local artifact capture and dual-channel proxy support."""

from __future__ import annotations

import hashlib
import os
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

import requests

from open_deep_research.ingestion.canonicalize import canonicalize_url


@dataclass
class FetchResult:
    """Result of one fetch attempt."""

    url: str
    final_url: str | None
    status_code: int | None
    content_type: str | None
    raw_bytes_path: str | None
    raw_text: str | None
    fetched_at: str
    error: str | None = None
    raw_size_bytes: int | None = None
    fetch_time_ms: int | None = None
    cache_hit: bool = False
    timeout: bool = False
    retry_count: int = 0
    oversized_document: bool = False
    max_size_bytes: int | None = None
    fetch_channel: str = "direct"
    error_type: str | None = None


class DocumentFetcher:
    """Fetch URL content with dual-channel direct+proxy fallback."""

    def __init__(
        self,
        *,
        artifact_dir: str | Path,
        connect_timeout: float = 12.0,
        read_timeout: float = 120.0,
        max_content_size_bytes: int = 30_000_000,
        max_retries: int = 0,
        user_agent: str = "OpenDeepResearch-AgentX-RAG/0.1",
        proxy_url: str | None = None,
        enable_proxy_fallback: bool = True,
    ) -> None:
        self.artifact_dir = Path(artifact_dir)
        self.raw_dir = self.artifact_dir / "raw"
        self.raw_dir.mkdir(parents=True, exist_ok=True)
        self.connect_timeout = connect_timeout
        self.read_timeout = read_timeout
        self.max_content_size_bytes = max(1, max_content_size_bytes)
        self.max_retries = max(0, max_retries)
        self.user_agent = user_agent
        self.proxy_url = proxy_url or os.getenv("FETCH_PROXY_URL") or None
        self.enable_proxy_fallback = enable_proxy_fallback
        self.timeout_seconds = read_timeout

    CONNECT_FAILURE_KEYWORDS = (
        "connect timeout",
        "connection timed out",
        "connectionrefused",
        "connection refused",
        "name or service not known",
        "no route to host",
        "connection reset",
        "connection aborted",
        "max retries exceeded",
        "proxyerror",
        "newconnectionerror",
    )

    def fetch(self, url: str) -> FetchResult:
        """Fetch a URL via direct connection first, then proxy fallback.

        Each channel gets ``connect_timeout`` seconds to establish TCP.
        Direct is tried first; if it fails with a connect-level error,
        the proxy is tried.  This avoids wasting 120s on blocked hosts
        while still reaching hosts that are only accessible via proxy.
        """
        fetched_at = datetime.now(UTC).isoformat()

        # Channel 1: direct
        result = self._try_fetch(url, fetched_at, proxy=None)
        if not self._is_connect_failure(result):
            return result

        # Channel 2: proxy (only if proxy is configured and host is not in no-proxy list)
        if self.enable_proxy_fallback and self.proxy_url and not self._is_no_proxy(url):
            proxy_result = self._try_fetch(url, fetched_at, proxy=self.proxy_url)
            if not self._is_connect_failure(proxy_result):
                return proxy_result
            # Both failed — return the one with the most useful error
            if proxy_result.error and "connect" not in str(proxy_result.error).lower():
                return proxy_result

        return result

    def _try_fetch(
        self, url: str, fetched_at: str, *, proxy: str | None = None
    ) -> FetchResult:
        """Single-channel fetch attempt with connect+read timeout split."""
        proxies = {"http": proxy, "https": proxy} if proxy else None
        proxy_tag = "proxy" if proxy else "direct"

        started = time.perf_counter()
        try:
            response = requests.get(
                url,
                timeout=(self.connect_timeout, self.read_timeout),
                headers={"User-Agent": self.user_agent},
                allow_redirects=True,
                proxies=proxies,
            )
            fetch_time_ms = int(round((time.perf_counter() - started) * 1000))
            content = response.content
            content_type = response.headers.get("content-type")
            final_url = canonicalize_url(response.url) or response.url
            raw_size_bytes = len(content)

            if raw_size_bytes > self.max_content_size_bytes:
                return FetchResult(
                    url=url, final_url=final_url,
                    status_code=response.status_code, content_type=content_type,
                    raw_bytes_path=None, raw_text=None, fetched_at=fetched_at,
                    error=f"oversized_document:{raw_size_bytes}>{self.max_content_size_bytes}",
                    raw_size_bytes=raw_size_bytes, fetch_time_ms=fetch_time_ms,
                    cache_hit=False, retry_count=0,
                    oversized_document=True, max_size_bytes=self.max_content_size_bytes,
                    fetch_channel=proxy_tag,
                    error_type="oversized_document",
                )

            raw_path = self._write_raw_bytes(final_url or url, content)
            text = self._decode_text(content, response.encoding)
            error = f"HTTP {response.status_code}" if response.status_code >= 400 else None
            if error:
                error = f"{proxy_tag}:http_{response.status_code}"
            return FetchResult(
                url=url, final_url=final_url,
                status_code=response.status_code, content_type=content_type,
                raw_bytes_path=str(raw_path), raw_text=text, fetched_at=fetched_at,
                error=error, raw_size_bytes=raw_size_bytes, fetch_time_ms=fetch_time_ms,
                cache_hit=False, retry_count=0, max_size_bytes=self.max_content_size_bytes,
                fetch_channel=proxy_tag,
                error_type=(f"http_{response.status_code}" if response.status_code >= 400 else None),
            )

        except requests.RequestException as exc:
            fetch_time_ms = int(round((time.perf_counter() - started) * 1000))
            exc_str = str(exc).lower()
            error_type = (
                "connect_timeout"
                if any(keyword in exc_str for keyword in self.CONNECT_FAILURE_KEYWORDS)
                else "request_error"
            )
            return FetchResult(
                url=url, final_url=None, status_code=None, content_type=None,
                raw_bytes_path=None, raw_text=None, fetched_at=fetched_at,
                error=f"{proxy_tag}:{exc}",
                raw_size_bytes=None, fetch_time_ms=fetch_time_ms,
                cache_hit=False, timeout="timeout" in exc_str,
                retry_count=0, max_size_bytes=self.max_content_size_bytes,
                fetch_channel=proxy_tag,
                error_type=error_type,
            )

    @staticmethod
    def _is_connect_failure(result: FetchResult) -> bool:
        """Return True when a fetch result indicates a connect-level failure."""
        if result.error is None:
            return False
        err = str(result.error).lower()
        return any(keyword in err for keyword in DocumentFetcher.CONNECT_FAILURE_KEYWORDS)

    @staticmethod
    def _is_no_proxy(url: str) -> bool:
        """Check whether a host should bypass the proxy (NO_PROXY env)."""
        no_proxy = os.getenv("NO_PROXY", "").strip()
        if not no_proxy:
            return False
        if no_proxy == "*":
            return True
        host = urlparse(url).netloc.lower().split(":")[0]
        for pattern in no_proxy.split(","):
            pattern = pattern.strip().lower()
            if pattern and (host == pattern or host.endswith("." + pattern)):
                return True
        return False

    def _write_raw_bytes(self, url: str, content: bytes) -> Path:
        digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:20]
        path = self.raw_dir / f"{digest}.bin"
        path.write_bytes(content)
        return path

    @staticmethod
    def _decode_text(content: bytes, encoding: str | None) -> str | None:
        if not content:
            return ""
        try:
            return content.decode(encoding or "utf-8", errors="replace")
        except LookupError:
            return content.decode("utf-8", errors="replace")
