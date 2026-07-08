import pytest

from open_deep_research.evidence.schema import SearchResult
from open_deep_research.retrieval import (
    AcademicCandidateProvider,
    CodeCandidateProvider,
    OfficialDocCandidateProvider,
    QueryConstraint,
    WebCandidateProvider,
    infer_source_family,
    make_candidate_search_provider,
    search_result_to_candidate,
    select_candidate_source_family,
)


class FakeSearchProvider:
    name = "fake"

    def __init__(self):
        self.queries = []

    async def search(self, query: str, max_results: int = 5):
        self.queries.append((query, max_results))
        return [
            SearchResult(
                title="Journal article",
                url="https://www.sciencedirect.com/science/article/pii/example",
                snippet="A peer-reviewed journal article with DOI evidence.",
                provider=self.name,
                score=0.91,
                raw={"raw_content": "Full journal article text.", "score": 0.91},
            ),
            SearchResult(
                title="Preprint",
                url="https://arxiv.org/abs/1234.5678",
                snippet="A preprint, not a peer-reviewed journal article.",
                provider=self.name,
                score=0.72,
            ),
        ][:max_results]


def test_infer_source_family_is_conservative_for_academic_sources():
    assert infer_source_family(
        url="https://arxiv.org/abs/1234.5678",
        requested_source_family="academic",
    ) == "academic_preprint"
    assert infer_source_family(
        url="https://www.sciencedirect.com/science/article/pii/example",
        requested_source_family="academic",
    ) == "peer_reviewed_journal"
    assert infer_source_family(
        url="https://github.com/example/repo",
        requested_source_family="web",
    ) == "code"
    assert infer_source_family(
        url="https://www.nih.gov/news-events/example",
        requested_source_family="web",
    ) == "official_doc"


def test_search_result_to_candidate_preserves_raw_content_and_family():
    candidate = search_result_to_candidate(
        SearchResult(
            title="Journal article",
            url="https://doi.org/10.1000/example",
            snippet="Journal article DOI evidence.",
            provider="fake",
            raw={"raw_content": "Full text body.", "score": 0.8},
        ),
        source_family="academic",
    )

    assert candidate.raw_content == "Full text body."
    assert candidate.source_family_hint == "peer_reviewed_journal"
    assert candidate.metadata["source_family_hint"] == "peer_reviewed_journal"


@pytest.mark.asyncio
async def test_academic_candidate_provider_wraps_existing_search_provider(monkeypatch):
    fake_provider = FakeSearchProvider()
    monkeypatch.setattr(
        "open_deep_research.retrieval.providers.candidate.make_search_provider",
        lambda *_args, **_kwargs: fake_provider,
    )

    provider = AcademicCandidateProvider(provider_name="fake")
    candidates = await provider.search_candidates("traceable RAG", max_results=2)

    assert "academic paper DOI journal" in fake_provider.queries[0][0]
    assert [candidate.source_family_hint for candidate in candidates] == [
        "peer_reviewed_journal",
        "academic_preprint",
    ]
    assert candidates[0].raw_content == "Full journal article text."


def test_make_candidate_search_provider_selects_family_wrappers():
    assert isinstance(
        make_candidate_search_provider(source_family="web", provider_name="local_mock"),
        WebCandidateProvider,
    )
    assert isinstance(
        make_candidate_search_provider(source_family="peer_reviewed_journal", provider_name="local_mock"),
        AcademicCandidateProvider,
    )
    assert isinstance(
        make_candidate_search_provider(source_family="official_doc", provider_name="local_mock"),
        OfficialDocCandidateProvider,
    )
    assert isinstance(
        make_candidate_search_provider(source_family="code", provider_name="local_mock"),
        CodeCandidateProvider,
    )


def test_select_candidate_source_family_prefers_hard_source_constraints():
    assert select_candidate_source_family(
        preferred_source_families=["web"],
        retrieval_broker_trace={"actual_source_families": ["web"]},
        task_source_text="Use only peer-reviewed journal articles.",
    ) == "peer_reviewed_journal"


def test_select_candidate_source_family_uses_query_constraint_before_preferences():
    assert select_candidate_source_family(
        preferred_source_families=["web"],
        retrieval_broker_trace={"actual_source_families": ["web"]},
        query_constraint=QueryConstraint(
            requires_official_source=True,
            allowed_source_families=["official_doc", "company_doc"],
        ),
    ) == "official_doc"
    assert select_candidate_source_family(
        preferred_source_families=["official_doc"],
        query_constraint={"requires_code": True, "allowed_source_families": ["code"]},
    ) == "code"


def test_select_candidate_source_family_uses_task_preferences_before_broker_trace():
    assert select_candidate_source_family(
        preferred_source_families=["official_doc"],
        retrieval_broker_trace={"actual_source_families": ["web"]},
    ) == "official_doc"
    assert select_candidate_source_family(
        preferred_source_families=["code"],
        retrieval_broker_trace={"actual_source_families": ["web"]},
    ) == "code"


def test_select_candidate_source_family_skips_non_document_broker_families():
    assert select_candidate_source_family(
        preferred_source_families=[],
        retrieval_broker_trace={
            "preferred_source_families": ["memory", "mcp", "academic"],
            "actual_source_families": ["memory"],
        },
    ) == "academic"
