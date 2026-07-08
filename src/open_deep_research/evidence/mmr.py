"""Maximum marginal relevance helpers for evidence reranking."""

from __future__ import annotations

from open_deep_research.evidence.embedding import cosine_similarity


def mmr_select(
    query_embedding: list[float],
    doc_embeddings: list[list[float]],
    docs: list[dict],
    *,
    top_k: int = 10,
    lambda_param: float = 0.7,
) -> list[dict]:
    """Select diverse high-relevance docs via MMR."""

    return [
        document
        for document, _score in mmr_select_with_scores(
            query_embedding,
            doc_embeddings,
            docs,
            top_k=top_k,
            lambda_param=lambda_param,
        )
    ]


def mmr_select_with_scores(
    query_embedding: list[float],
    doc_embeddings: list[list[float]],
    docs: list[dict],
    *,
    top_k: int = 10,
    lambda_param: float = 0.7,
) -> list[tuple[dict, float]]:
    """Select diverse high-relevance docs and return their MMR scores."""

    if not docs:
        return []

    selected: list[tuple[int, float]] = []
    candidates = list(range(len(docs)))

    while candidates and len(selected) < top_k:
        scores: list[tuple[float, int]] = []
        for idx in candidates:
            relevance = cosine_similarity(query_embedding, doc_embeddings[idx])
            diversity = 0.0
            if selected:
                diversity = max(
                    cosine_similarity(doc_embeddings[idx], doc_embeddings[j])
                    for j, _score in selected
                )
            mmr_score = lambda_param * relevance - (1 - lambda_param) * diversity
            scores.append((mmr_score, idx))

        best_score, best_idx = max(scores, key=lambda item: item[0])
        selected.append((best_idx, best_score))
        candidates.remove(best_idx)

    return [(docs[index], score) for index, score in selected]
