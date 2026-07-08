"""Build app-level source lifecycle events from run source read models."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from typing import Any

from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.deep_research_contracts.domain.models import (
    SourceLifecycleEvent,
)
from open_deep_research_app.deep_research_contracts.infrastructure.repositories import (
    SourceLifecycleEventRepository,
)
from open_deep_research_app.ui_read_models.application.research_run_view_service import (
    ResearchRunViewService,
)
from open_deep_research_app.ui_read_models.domain.models import (
    DiscoverySourceItemView,
    RunSourceItemView,
)


class SourceLifecycleSyncService:
    """Rebuild lifecycle event rows for historical or already-completed runs."""

    def __init__(self, db_path=None) -> None:
        self._db_path = db_path
        self._repo = SourceLifecycleEventRepository(db_path)

    def rebuild_for_run(
        self,
        *,
        workspace_id: str,
        research_run_id: str,
    ) -> list[SourceLifecycleEvent]:
        view = ResearchRunViewService(self._db_path).build_detail(
            workspace_id,
            research_run_id,
        )
        attempt_id = self._latest_attempt_id(research_run_id)
        now = datetime.now(UTC)
        events: list[SourceLifecycleEvent] = []

        for item in view.discovery_items:
            events.extend(
                self._events_from_discovery_item(
                    workspace_id=workspace_id,
                    research_run_id=research_run_id,
                    attempt_id=attempt_id,
                    item=item,
                    now=now,
                )
            )

        for source in view.source_items:
            events.extend(
                self._events_from_run_source(
                    workspace_id=workspace_id,
                    research_run_id=research_run_id,
                    attempt_id=attempt_id,
                    source=source,
                    now=now,
                )
            )

        if not events:
            events.append(
                self._event(
                    workspace_id=workspace_id,
                    research_run_id=research_run_id,
                    attempt_id=attempt_id,
                    event_stage="source_lifecycle",
                    event_type="lifecycle_unavailable",
                    event_status="missing",
                    reason_code="no_source_lifecycle_inputs",
                    message=(
                        "No discovered or run evidence sources were available for "
                        "source lifecycle rebuild."
                    ),
                    payload={
                        "sync_source": "read_model_rebuild",
                        "discovery_count": 0,
                        "run_source_count": 0,
                    },
                    now=now,
                )
            )

        return self._repo.replace_for_run(
            workspace_id=workspace_id,
            research_run_id=research_run_id,
            events=events,
        )

    def _latest_attempt_id(self, research_run_id: str) -> str | None:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """SELECT attempt_id
                   FROM research_attempts
                   WHERE research_run_id = ?
                   ORDER BY attempt_number DESC
                   LIMIT 1""",
                (research_run_id,),
            ).fetchone()
        return str(row["attempt_id"]) if row else None

    def _events_from_discovery_item(
        self,
        *,
        workspace_id: str,
        research_run_id: str,
        attempt_id: str | None,
        item: DiscoverySourceItemView,
        now: datetime,
    ) -> list[SourceLifecycleEvent]:
        payload = {
            "sync_source": "read_model_rebuild",
            "metadata": item.metadata,
            "rank": item.rank,
            "score": item.score,
            "source_family_hint": item.source_family_hint,
        }
        events = [
            self._event(
                workspace_id=workspace_id,
                research_run_id=research_run_id,
                attempt_id=attempt_id,
                candidate_source_id=item.candidate_source_id,
                run_source_id=item.run_source_id,
                event_stage=item.discovery_stage,
                event_type="discovered",
                event_status="observed",
                source_origin=item.source_origin,
                source_family=item.source_family_hint,
                provider=item.provider,
                query=item.query,
                url=item.url,
                domain=item.domain,
                title=item.title,
                task_id=item.task_id,
                coverage_ids=item.coverage_ids,
                claim_id=item.claim_id,
                message="Candidate source was discovered by the run.",
                payload=payload,
                now=now,
            )
        ]
        decision = item.decision or "accepted"
        events.append(
            self._event(
                workspace_id=workspace_id,
                research_run_id=research_run_id,
                attempt_id=attempt_id,
                candidate_source_id=item.candidate_source_id,
                run_source_id=item.run_source_id,
                event_stage=item.discovery_stage,
                event_type=decision,
                event_status=decision,
                source_origin=item.source_origin,
                source_family=item.source_family_hint,
                provider=item.provider,
                query=item.query,
                url=item.url,
                domain=item.domain,
                title=item.title,
                task_id=item.task_id,
                coverage_ids=item.coverage_ids,
                claim_id=item.claim_id,
                reason_code=item.decision_reason,
                message=item.decision_reason,
                payload={**payload, "fetch_status": item.fetch_status},
                now=now,
            )
        )
        return events

    def _events_from_run_source(
        self,
        *,
        workspace_id: str,
        research_run_id: str,
        attempt_id: str | None,
        source: RunSourceItemView,
        now: datetime,
    ) -> list[SourceLifecycleEvent]:
        base = {
            "sync_source": "read_model_rebuild",
            "metadata": source.metadata,
            "task_ids": source.task_ids,
            "coverage_ids": source.coverage_ids,
            "evidence_count": source.evidence_count,
            "citation_count": source.citation_count,
            "verified_claim_ids": source.verified_claim_ids,
            "verified_chunk_ids": source.verified_chunk_ids,
            "promotion_status": source.promotion_status,
        }
        event_specs: list[tuple[str, str, str | None, str | None]] = [
            ("fetched", source.fetch_status or "unknown", None, None),
            ("parsed", source.parse_status or "unknown", None, None),
        ]
        if source.chunk_count > 0:
            event_specs.append(("chunked", "complete", None, None))
        if source.evidence_count > 0:
            event_specs.append(("selected_as_evidence", "selected", None, None))
        if source.citation_count > 0:
            event_specs.append(("cited", "cited", None, None))
        if source.verified_claim_ids:
            event_specs.append(
                ("claim_supported", "supported", source.verified_claim_ids[0], None)
            )
        if source.verified:
            event_specs.append(("verified", "verified", None, None))
        if source.promotion_status == "promoted":
            event_specs.append(("promoted", "promoted", None, None))

        return [
            self._event(
                workspace_id=workspace_id,
                research_run_id=research_run_id,
                attempt_id=attempt_id,
                run_source_id=source.run_source_id,
                event_stage="run_evidence",
                event_type=event_type,
                event_status=status,
                source_origin=source.source_origin,
                source_family=source.source_family,
                provider=source.provider,
                url=source.url,
                canonical_url=source.canonical_url,
                domain=source.domain,
                title=source.title,
                document_id=source.document_id,
                chunk_id=source.verified_chunk_ids[0]
                if source.verified_chunk_ids
                else None,
                claim_id=claim_id,
                task_id=source.task_ids[0] if source.task_ids else None,
                coverage_ids=source.coverage_ids,
                message=message,
                payload=base,
                now=now,
            )
            for event_type, status, claim_id, message in event_specs
        ]

    def _event(
        self,
        *,
        workspace_id: str,
        research_run_id: str,
        attempt_id: str | None,
        event_stage: str,
        event_type: str,
        event_status: str,
        now: datetime,
        candidate_source_id: str | None = None,
        run_source_id: str | None = None,
        source_origin: str | None = None,
        source_family: str | None = None,
        provider: str | None = None,
        query: str | None = None,
        url: str | None = None,
        canonical_url: str | None = None,
        domain: str | None = None,
        title: str | None = None,
        document_id: str | None = None,
        chunk_id: str | None = None,
        claim_id: str | None = None,
        citation_key: str | None = None,
        task_id: str | None = None,
        coverage_ids: list[str] | None = None,
        reason_code: str | None = None,
        message: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> SourceLifecycleEvent:
        key = "|".join(
            [
                workspace_id,
                research_run_id,
                attempt_id or "",
                candidate_source_id or "",
                run_source_id or "",
                event_stage,
                event_type,
                event_status,
                url or "",
                document_id or "",
                chunk_id or "",
                claim_id or "",
                citation_key or "",
                task_id or "",
                ",".join(coverage_ids or []),
            ]
        )
        event_id = "sle:" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:24]
        return SourceLifecycleEvent(
            event_id=event_id,
            workspace_id=workspace_id,
            research_run_id=research_run_id,
            attempt_id=attempt_id,
            candidate_source_id=candidate_source_id,
            run_source_id=run_source_id,
            event_stage=event_stage,
            event_type=event_type,
            event_status=event_status,
            source_origin=source_origin,
            source_family=source_family,
            provider=provider,
            query=query,
            url=url,
            canonical_url=canonical_url,
            domain=domain,
            title=title,
            document_id=document_id,
            chunk_id=chunk_id,
            claim_id=claim_id,
            citation_key=citation_key,
            task_id=task_id,
            coverage_ids=coverage_ids or [],
            reason_code=reason_code,
            message=message,
            payload=payload or {},
            created_at=now,
        )
