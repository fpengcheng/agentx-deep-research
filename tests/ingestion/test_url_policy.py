from open_deep_research.ingestion.url_policy import decide_fetch_action


def test_youtube_goes_to_snippet_fallback():
    decision = decide_fetch_action("https://www.youtube.com/watch?v=abc")
    assert decision.action == "snippet_fallback"
    assert decision.reason == "social_or_video_domain"


def test_linkedin_goes_to_snippet_fallback():
    decision = decide_fetch_action("https://www.linkedin.com/posts/example")
    assert decision.action == "snippet_fallback"
    assert decision.reason == "social_or_video_domain"


def test_medium_is_fetch_direct_first():
    decision = decide_fetch_action("https://medium.com/example-post")
    assert decision.action == "fetch_direct_first"
    assert decision.reason == "proxy_candidate_domain"


def test_anthropic_is_direct_preferred():
    decision = decide_fetch_action("https://www.anthropic.com/news")
    assert decision.action == "fetch_direct_first"
    assert decision.reason == "direct_preferred_domain"


def test_login_path_is_snippet_fallback():
    decision = decide_fetch_action("https://example.com/account/login")
    assert decision.action == "snippet_fallback"
    assert decision.reason == "login_or_auth_path"


def test_pdf_sets_pdf_hint():
    decision = decide_fetch_action("https://example.com/spec.pdf")
    assert decision.content_type_hint == "pdf"
