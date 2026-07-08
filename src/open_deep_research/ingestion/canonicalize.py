"""URL canonicalization helpers for document deduplication."""

from __future__ import annotations

from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

TRACKING_PARAMS = {
    "fbclid",
    "gclid",
    "mc_cid",
    "mc_eid",
    "msclkid",
    "ref",
    "spm",
}
TRACKING_PREFIXES = ("utm_",)


def canonicalize_url(url: str | None) -> str | None:
    """Return a stable URL key with common tracking noise removed."""

    if not url:
        return None
    stripped = url.strip()
    if not stripped:
        return None

    parts = urlsplit(stripped)
    scheme = (parts.scheme or "https").lower()
    netloc = parts.netloc.lower()
    if not netloc and parts.path:
        reparsed = urlsplit(f"https://{stripped}")
        scheme = reparsed.scheme.lower()
        netloc = reparsed.netloc.lower()
        parts = reparsed

    query_items = []
    for key, value in parse_qsl(parts.query, keep_blank_values=True):
        normalized_key = key.lower()
        if normalized_key in TRACKING_PARAMS:
            continue
        if any(normalized_key.startswith(prefix) for prefix in TRACKING_PREFIXES):
            continue
        query_items.append((key, value))

    path = parts.path or "/"
    if path != "/":
        path = path.rstrip("/")
    query = urlencode(query_items, doseq=True)
    return urlunsplit((scheme, netloc, path, query, ""))
