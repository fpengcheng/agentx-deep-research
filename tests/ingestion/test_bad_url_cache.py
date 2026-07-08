import json
import time

from open_deep_research.ingestion.cache.bad_url_cache import BadUrlCache


def test_bad_url_cache_skips_after_repeated_failure(tmp_path):
    cache = BadUrlCache(tmp_path / "bad_url_cache.json")
    url = "https://medium.com/example"

    assert cache.should_skip(url) is False
    cache.record_failure(url, "direct_connect_timeout")
    assert cache.should_skip(url) is False
    cache.record_failure(url, "proxy_connect_timeout")
    assert cache.should_skip(url) is True

    payload = json.loads((tmp_path / "bad_url_cache.json").read_text())
    assert payload[url]["fail_count"] == 2
    assert "proxy_connect_timeout" in payload[url]["last_reason"]


def test_bad_url_cache_success_clears_entry(tmp_path):
    cache = BadUrlCache(tmp_path / "bad_url_cache.json")
    url = "https://example.com/a"
    cache.record_failure(url, "http_403")
    assert cache.should_skip(url) is True

    cache.record_success(url)

    assert cache.should_skip(url) is False
    payload = json.loads((tmp_path / "bad_url_cache.json").read_text())
    assert url not in payload


def test_bad_url_cache_451_has_long_ttl(tmp_path):
    cache = BadUrlCache(tmp_path / "bad_url_cache.json")
    url = "https://linkedin.com/post"
    before = int(time.time())
    cache.record_failure(url, "http_451")
    payload = json.loads((tmp_path / "bad_url_cache.json").read_text())
    ttl = int(payload[url]["skip_until"]) - before
    assert ttl >= 29 * 24 * 60 * 60
