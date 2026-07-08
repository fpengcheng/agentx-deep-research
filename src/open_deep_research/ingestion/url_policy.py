"""URL policy rules for full-text ingestion reliability."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from urllib.parse import urlsplit

from open_deep_research.ingestion.canonicalize import canonicalize_url

SOCIAL_SNIPPET_ONLY_DOMAINS = {
    "youtube.com",
    "youtu.be",
    "linkedin.com",
    "facebook.com",
    "instagram.com",
    "twitter.com",
    "x.com",
    "tiktok.com",
    "pinterest.com",
}

PROXY_CANDIDATE_DOMAINS = {
    "medium.com",
    "substack.com",
}

DIRECT_PREFERRED_DOMAINS = {
    "anthropic.com",
    "modelcontextprotocol.io",
    "cloud.google.com",
    "auth0.com",
    "arxiv.org",
    "github.com",
    "developers.google.com",
}

LOGIN_PATH_KEYWORDS = {
    "login",
    "signin",
    "signup",
    "auth",
    "account",
    "accounts",
    "session",
}


@dataclass(frozen=True)
class UrlPolicyDecision:
    normalized_url: str
    action: str
    reason: str | None = None
    content_type_hint: str = "unknown"

    def to_dict(self) -> dict:
        return asdict(self)


def normalize_url(url: str) -> str:
    return canonicalize_url(url) or url


def classify_url(url: str) -> tuple[str, str]:
    normalized = normalize_url(url)
    parsed = urlsplit(normalized)
    host = parsed.netloc.lower().split(":")[0]
    path = parsed.path.lower()
    if path.endswith(".pdf"):
        return host, "pdf"
    return host, "html"


def decide_fetch_action(url: str) -> UrlPolicyDecision:
    normalized = normalize_url(url)
    host, content_type_hint = classify_url(normalized)
    path = urlsplit(normalized).path.lower()

    if any(host == domain or host.endswith(f".{domain}") for domain in SOCIAL_SNIPPET_ONLY_DOMAINS):
        return UrlPolicyDecision(
            normalized_url=normalized,
            action="snippet_fallback",
            reason="social_or_video_domain",
            content_type_hint=content_type_hint,
        )

    if any(keyword in path for keyword in LOGIN_PATH_KEYWORDS):
        return UrlPolicyDecision(
            normalized_url=normalized,
            action="snippet_fallback",
            reason="login_or_auth_path",
            content_type_hint=content_type_hint,
        )

    if any(host == domain or host.endswith(f".{domain}") for domain in DIRECT_PREFERRED_DOMAINS):
        return UrlPolicyDecision(
            normalized_url=normalized,
            action="fetch_direct_first",
            reason="direct_preferred_domain",
            content_type_hint=content_type_hint,
        )

    if any(host == domain or host.endswith(f".{domain}") for domain in PROXY_CANDIDATE_DOMAINS):
        return UrlPolicyDecision(
            normalized_url=normalized,
            action="fetch_direct_first",
            reason="proxy_candidate_domain",
            content_type_hint=content_type_hint,
        )

    return UrlPolicyDecision(
        normalized_url=normalized,
        action="fetch_direct_first",
        reason="default_direct_first",
        content_type_hint=content_type_hint,
    )
