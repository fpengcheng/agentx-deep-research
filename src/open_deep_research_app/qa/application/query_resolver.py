"""Phase 3 conversational query resolution."""

from __future__ import annotations

import re

from open_deep_research_app.qa.domain.models import ResolvedQuery

_PRONOUN_PATTERNS = (
    "它",
    "这个",
    "那个",
    "前者",
    "后者",
    "上面那个",
    "前一种",
    "this",
    "that",
    "it",
    "they",
)


class ConversationalQueryResolver:
    def resolve(
        self,
        current_query: str,
        recent_history: list[dict],
    ) -> ResolvedQuery:
        query = (current_query or "").strip()
        if not query:
            return ResolvedQuery(
                original_query=current_query,
                retrieval_query=current_query,
                rewrite_used=False,
                warnings=[],
            )
        needs_rewrite = any(token in query for token in _PRONOUN_PATTERNS)
        if not needs_rewrite or not recent_history:
            return ResolvedQuery(
                original_query=query,
                retrieval_query=query,
                rewrite_used=False,
                warnings=[],
            )
        last_user = next(
            (
                msg
                for msg in reversed(recent_history)
                if str(msg.get("role")) == "user"
                and str(msg.get("content") or "").strip()
            ),
            None,
        )
        if last_user is None:
            return ResolvedQuery(
                original_query=query,
                retrieval_query=query,
                rewrite_used=False,
                warnings=["QUERY_REWRITE_FALLBACK"],
            )
        previous = str(last_user.get("content") or "").strip()
        rewritten = f"{previous}；{query}"
        rewritten = re.sub(r"\s+", " ", rewritten).strip()
        return ResolvedQuery(
            original_query=query,
            retrieval_query=rewritten,
            rewrite_used=True,
            warnings=[],
        )
