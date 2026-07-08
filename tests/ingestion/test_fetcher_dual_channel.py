
import requests

from open_deep_research.ingestion.fetcher import DocumentFetcher, FetchResult


class _FakeResponse:
    def __init__(self, url: str, *, status_code: int = 200, content: bytes = b"ok"):
        self.url = url
        self.status_code = status_code
        self.headers = {"content-type": "text/plain"}
        self.content = content
        self.encoding = "utf-8"


def test_is_no_proxy_false_when_env_missing(monkeypatch):
    monkeypatch.delenv("NO_PROXY", raising=False)
    assert DocumentFetcher._is_no_proxy("https://example.com") is False


def test_is_no_proxy_true_for_star(monkeypatch):
    monkeypatch.setenv("NO_PROXY", "*")
    assert DocumentFetcher._is_no_proxy("https://example.com") is True


def test_direct_success_does_not_use_proxy(tmp_path, monkeypatch):
    calls: list[dict] = []

    def fake_get(url, **kwargs):
        calls.append(kwargs)
        return _FakeResponse(url)

    monkeypatch.setattr("open_deep_research.ingestion.fetcher.requests.get", fake_get)
    fetcher = DocumentFetcher(
        artifact_dir=tmp_path / "artifacts",
        proxy_url="http://127.0.0.1:7897",
    )

    result = fetcher.fetch("https://example.com")

    assert result.error is None
    assert result.fetch_channel == "direct"
    assert len(calls) == 1
    assert calls[0]["proxies"] is None


def test_direct_connect_failure_falls_back_to_proxy(tmp_path, monkeypatch):
    calls: list[dict] = []

    def fake_get(url, **kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            raise requests.ConnectionError("connection refused")
        return _FakeResponse(url)

    monkeypatch.setattr("open_deep_research.ingestion.fetcher.requests.get", fake_get)
    fetcher = DocumentFetcher(
        artifact_dir=tmp_path / "artifacts",
        proxy_url="http://127.0.0.1:7897",
    )

    result = fetcher.fetch("https://example.com")

    assert result.error is None
    assert result.fetch_channel == "proxy"
    assert len(calls) == 2
    assert calls[1]["proxies"] == {
        "http": "http://127.0.0.1:7897",
        "https": "http://127.0.0.1:7897",
    }


def test_both_channels_fail_within_timeout_budget(tmp_path, monkeypatch):
    def fake_get(url, **kwargs):
        raise requests.ConnectTimeout("connection timed out")

    monkeypatch.setattr("open_deep_research.ingestion.fetcher.requests.get", fake_get)
    fetcher = DocumentFetcher(
        artifact_dir=tmp_path / "artifacts",
        connect_timeout=1,
        read_timeout=1,
        proxy_url="http://127.0.0.1:7897",
    )

    result = fetcher.fetch("https://example.com")

    assert result.error is not None
    assert result.fetch_channel == "direct"
    assert result.error_type == "connect_timeout"


def test_connect_failure_keyword_spelling_fixed():
    result = FetchResult(
        url="https://example.com",
        final_url=None,
        status_code=None,
        content_type=None,
        raw_bytes_path=None,
        raw_text=None,
        fetched_at="2026-06-13T00:00:00+00:00",
        error="direct:connection aborted by peer",
    )
    assert DocumentFetcher._is_connect_failure(result) is True
