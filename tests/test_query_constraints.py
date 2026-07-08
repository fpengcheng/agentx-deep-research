from open_deep_research.evidence.schema import SearchResult
from open_deep_research.retrieval.query_constraints import (
    augment_query_for_source_constraints,
    filter_results_for_source_constraints,
    is_likely_journal_article,
    requires_peer_reviewed_journal_sources,
)


def test_peer_reviewed_journal_constraint_detection_and_query_augmentation():
    task_text = (
        "Please write a literature review that only cites high-quality "
        "English-language journal articles and peer-reviewed evidence."
    )

    assert requires_peer_reviewed_journal_sources(task_text) is True
    augmented = augment_query_for_source_constraints("AI labor market", task_text)

    assert "AI labor market" in augmented
    assert "peer-reviewed journal article" in augmented
    assert "DOI" in augmented


def test_journal_source_filter_prefers_compliant_results():
    task_text = (
        "Only cite high-quality English-language journal articles for this "
        "peer-reviewed literature review."
    )
    results = [
        SearchResult(
            title="Policy report",
            url="https://www.imf.org/example.pdf",
            snippet="A policy note.",
            provider="tavily",
        ),
        SearchResult(
            title="Full article: Skill-biased technological change in the age of AI",
            url="https://www.tandfonline.com/doi/full/10.1080/example",
            snippet="Journal article with DOI.",
            provider="tavily",
        ),
        SearchResult(
            title="ResearchGate copy",
            url="https://www.researchgate.net/publication/example",
            snippet="Uploaded manuscript.",
            provider="tavily",
        ),
        SearchResult(
            title="Frontiers article",
            url="https://www.frontiersin.org/journals/example/articles/10.3389/example/full",
            snippet="Peer-reviewed article.",
            provider="tavily",
        ),
    ]

    filtered, metadata = filter_results_for_source_constraints(
        results=results,
        task_text=task_text,
    )

    assert metadata["source_constraint"] == "peer_reviewed_journal_articles"
    assert metadata["source_constraint_filter_applied"] is True
    assert [result.url for result in filtered] == [
        "https://www.tandfonline.com/doi/full/10.1080/example",
        "https://www.frontiersin.org/journals/example/articles/10.3389/example/full",
    ]
    assert metadata["source_constraint_rejected_candidates"] == [
        {
            "title": "Policy report",
            "url": "https://www.imf.org/example.pdf",
            "provider": "tavily",
            "source_family": "unknown",
            "rejection_reason": "non_journal_domain",
        },
        {
            "title": "ResearchGate copy",
            "url": "https://www.researchgate.net/publication/example",
            "provider": "tavily",
            "source_family": "unknown",
            "rejection_reason": "non_journal_domain",
        },
    ]


def test_journal_classifier_rejects_common_policy_and_generic_sources():
    assert is_likely_journal_article(
        SearchResult(
            title="Brookings article",
            url="https://www.brookings.edu/articles/example",
            snippet="Commentary.",
            provider="tavily",
        )
    ) is False
    assert is_likely_journal_article(
        SearchResult(
            title="Journal article",
            url="https://doi.org/10.1234/example",
            snippet="An article published in an academic journal.",
            provider="tavily",
        )
    ) is True


def test_journal_source_filter_does_not_fallback_to_noncompliant_results():
    filtered, metadata = filter_results_for_source_constraints(
        results=[
            SearchResult(
                title="Policy report",
                url="https://www.imf.org/example.pdf",
                snippet="A policy note.",
                provider="tavily",
            ),
            SearchResult(
                title="Academia upload",
                url="https://www.academia.edu/example",
                snippet="Uploaded manuscript.",
                provider="tavily",
            ),
        ],
        task_text=(
            "Only cite high-quality English-language journal articles for this "
            "peer-reviewed literature review."
        ),
    )

    assert filtered == []
    assert metadata["source_constraint_filter_applied"] is True
    assert metadata["source_constraint_filtered_count"] == 2
    assert metadata["source_constraint_no_compliant_results"] is True
    assert [
        candidate["rejection_reason"]
        for candidate in metadata["source_constraint_rejected_candidates"]
    ] == ["non_journal_domain", "non_journal_domain"]
