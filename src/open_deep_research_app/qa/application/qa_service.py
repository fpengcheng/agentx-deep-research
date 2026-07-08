"""Phase 3 workspace QA orchestration."""

from __future__ import annotations

import uuid

from open_deep_research_app.core.errors import AppError
from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.model_routes.workspace import resolve_workspace_model_route
from open_deep_research_app.qa.domain.enums import QAMode, QARunStatus
from open_deep_research_app.qa.domain.errors import (
    CITATION_INVALID,
    CITATION_NOT_IN_EVIDENCE_PACK,
    CITATION_REPAIR_FAILED,
    CITATION_UNSAFE,
    LLM_GENERATION_FAILED,
    MESSAGE_NOT_USER_ROLE,
    QA_MODE_UNSUPPORTED,
    QA_RUN_ALREADY_RUNNING,
    QA_RUN_NOT_FOUND,
)
from open_deep_research_app.qa.domain.models import QAResult, QARunRecord
from open_deep_research_app.report_review.infrastructure.repositories import (
    ReportFollowupContextRepository,
)
from open_deep_research_app.workspace.application.context import WorkspaceContext


class WorkspaceQAService:
    def __init__(
        self,
        *,
        conversation_service,
        context_ref_resolver,
        query_resolver,
        retrieval_adapter,
        evidence_pack_builder,
        context_assembler,
        llm_gateway,
        citation_service,
        qa_run_repo,
        message_citation_repo,
        db_path,
    ) -> None:
        self.conversation_service = conversation_service
        self.context_ref_resolver = context_ref_resolver
        self.query_resolver = query_resolver
        self.retrieval_adapter = retrieval_adapter
        self.evidence_pack_builder = evidence_pack_builder
        self.context_assembler = context_assembler
        self.llm_gateway = llm_gateway
        self.citation_service = citation_service
        self.qa_run_repo = qa_run_repo
        self.message_citation_repo = message_citation_repo
        self.db_path = db_path

    async def answer(
        self,
        *,
        workspace_context: WorkspaceContext,
        conversation_id: str,
        user_message_id: str,
        mode: str,
        qa_settings,
        workflow_context: str | None = None,
    ) -> QAResult:
        if mode != QAMode.WORKSPACE_QA.value:
            raise AppError(
                code=QA_MODE_UNSUPPORTED,
                message="Unsupported QA mode.",
                status_code=400,
            )

        existing = self.qa_run_repo.get_by_user_message(user_message_id)
        if existing is not None:
            if existing.status == QARunStatus.SUCCEEDED:
                return self._result_from_existing(existing)
            if existing.status not in {QARunStatus.FAILED}:
                raise AppError(
                    code=QA_RUN_ALREADY_RUNNING,
                    message="This user message is already being answered.",
                    status_code=409,
                    details={"qa_run_id": existing.qa_run_id},
                )
            raise AppError(
                code=existing.error_code or QA_RUN_NOT_FOUND,
                message=existing.error_message or "Previous QA run failed.",
                status_code=409,
                details={"qa_run_id": existing.qa_run_id},
            )

        conversation = self.conversation_service.get_conversation(
            workspace_context.workspace_id,
            conversation_id,
        )
        if conversation["status"] != "active":
            raise AppError(
                code="CONVERSATION_ARCHIVED",
                message="Conversation is archived.",
                status_code=409,
            )
        user_message = self.conversation_service.message_repo.get_by_id(user_message_id)
        if (
            user_message is None
            or user_message["conversation_id"] != conversation["conversation_id"]
        ):
            raise AppError(
                code=QA_RUN_NOT_FOUND,
                message="User message was not found for this conversation.",
                status_code=404,
            )
        if user_message["role"] != "user":
            raise AppError(
                code=MESSAGE_NOT_USER_ROLE,
                message="Only user messages can be answered.",
                status_code=409,
            )

        retrieval_scope_mode = "workspace"
        report_version_id = None
        followup_repo = ReportFollowupContextRepository(self.db_path)
        followup_ctx = followup_repo.get_by_conversation(conversation_id)
        if (
            followup_ctx is not None
            and getattr(followup_ctx, "scope_mode", None) == "strict_report"
        ):
            retrieval_scope_mode = "strict_report"
            report_version_id = getattr(followup_ctx, "report_version_id", None)

        model_route = (
            "report_followup_qa"
            if retrieval_scope_mode == "strict_report"
            else "workspace_qa"
        )
        resolved_model = resolve_workspace_model_route(
            workspace_id=workspace_context.workspace_id,
            route=model_route,
            db_path=self.db_path,
            fallback_model=qa_settings.model,
        )
        qa_settings = qa_settings.model_copy(update={"model": resolved_model})

        qa_run = QARunRecord(
            qa_run_id=f"qa_{uuid.uuid4().hex[:16]}",
            workspace_id=workspace_context.workspace_id,
            conversation_id=conversation_id,
            user_message_id=user_message_id,
            status=QARunStatus.PENDING,
            original_query=user_message["content"],
            source_scope_json={},
            retrieval_profile=qa_settings.retrieval_profile,
            model_name=resolved_model,
            created_at=user_message["created_at"],
            updated_at=user_message["created_at"],
        )
        self.qa_run_repo.create(qa_run)

        resolved_context = self.context_ref_resolver.resolve(
            workspace_id=workspace_context.workspace_id,
            conversation_id=conversation_id,
            context_refs=user_message["context_refs"],
            explicit_workspace_source_ids=[],
        )
        self.qa_run_repo.transition(
            qa_run.qa_run_id,
            from_statuses={QARunStatus.PENDING},
            to_status=QARunStatus.RESOLVING_CONTEXT,
            updated_at=user_message["created_at"],
            source_scope_json=resolved_context.source_scope.model_dump(mode="json"),
        )

        recent_history = self.conversation_service.list_messages(
            workspace_context.workspace_id,
            conversation_id,
        )
        resolved_query = self.query_resolver.resolve(
            user_message["content"],
            recent_history[:-1],
        )
        self.qa_run_repo.transition(
            qa_run.qa_run_id,
            from_statuses={QARunStatus.RESOLVING_CONTEXT},
            to_status=QARunStatus.REWRITING_QUERY,
            updated_at=user_message["updated_at"],
            retrieval_query=resolved_query.retrieval_query,
        )

        # Check for active report follow-up context
        if retrieval_scope_mode == "strict_report":
            # Persist scope immediately so it survives even if later steps fail
            self.qa_run_repo.transition(
                qa_run.qa_run_id,
                from_statuses={QARunStatus.REWRITING_QUERY},
                to_status=QARunStatus.REWRITING_QUERY,
                updated_at=user_message["updated_at"],
                retrieval_scope_mode=retrieval_scope_mode,
                report_version_id=report_version_id,
            )

        retrieval = self.retrieval_adapter.retrieve(
            workspace_context=workspace_context,
            query=resolved_query.retrieval_query,
            source_scope=resolved_context.source_scope,
            settings=qa_settings,
            profile_override=qa_settings.retrieval_profile,
            top_k=qa_settings.fusion_top_k,
            rerank_override=qa_settings.rerank_enabled,
            retrieval_scope_mode=retrieval_scope_mode,
            report_version_id=report_version_id,
        )
        self.qa_run_repo.transition(
            qa_run.qa_run_id,
            from_statuses={QARunStatus.REWRITING_QUERY},
            to_status=QARunStatus.RETRIEVING,
            updated_at=user_message["updated_at"],
            retrieval_trace_json=retrieval["trace"].model_dump(mode="json"),
            retrieval_scope_mode=retrieval_scope_mode,
            report_version_id=report_version_id,
        )

        store = self.retrieval_adapter._build_store(workspace_context)
        evidence_pack = self.evidence_pack_builder.build(
            qa_run_id=qa_run.qa_run_id,
            workspace_id=workspace_context.workspace_id,
            conversation_id=conversation_id,
            original_query=user_message["content"],
            retrieval_query=resolved_query.retrieval_query,
            source_scope=resolved_context.source_scope,
            retrieval_result=retrieval,
            settings=qa_settings,
            store=store,
        )
        self.qa_run_repo.transition(
            qa_run.qa_run_id,
            from_statuses={QARunStatus.RETRIEVING},
            to_status=QARunStatus.ASSEMBLING,
            updated_at=user_message["updated_at"],
            evidence_pack_json=evidence_pack.model_dump(mode="json"),
            insufficient_evidence=not bool(evidence_pack.selected_chunks),
        )

        explicit_messages = [
            self.conversation_service.message_repo.get_by_id(message_id)
            for message_id in resolved_context.explicit_message_ids
        ]
        explicit_messages = [msg for msg in explicit_messages if msg]
        assembly = self.context_assembler.assemble(
            question=user_message["content"],
            resolved_query=resolved_query,
            recent_history=recent_history[:-1],
            explicit_messages=explicit_messages,
            evidence_pack=evidence_pack,
            settings=qa_settings,
            workflow_context=workflow_context,
        )
        self.qa_run_repo.transition(
            qa_run.qa_run_id,
            from_statuses={QARunStatus.ASSEMBLING},
            to_status=QARunStatus.GENERATING,
            updated_at=user_message["updated_at"],
        )

        try:
            draft = await self.llm_gateway.generate(
                context=assembly,
                settings=qa_settings,
            )
            if not evidence_pack.selected_chunks:
                draft.insufficient_evidence = True
        except Exception as exc:
            failed = self.qa_run_repo.mark_failed(
                qa_run.qa_run_id,
                from_statuses={QARunStatus.GENERATING},
                error_code=LLM_GENERATION_FAILED,
                error_message=str(exc),
                updated_at=user_message["updated_at"],
                completed_at=user_message["updated_at"],
            )
            raise AppError(
                code=failed.error_code or LLM_GENERATION_FAILED,
                message=failed.error_message or "QA generation failed.",
                status_code=500,
                details={"qa_run_id": failed.qa_run_id},
            ) from exc

        self.qa_run_repo.transition(
            qa_run.qa_run_id,
            from_statuses={QARunStatus.GENERATING},
            to_status=QARunStatus.VALIDATING,
            updated_at=user_message["updated_at"],
        )

        assistant_message_id = f"msg_{uuid.uuid4().hex[:16]}"
        warnings = list(evidence_pack.warnings)
        try:
            rendered_content, references, citations = self.citation_service.validate_and_render(
                answer_markdown=draft.answer_markdown,
                evidence_pack=evidence_pack,
                assistant_message_id=assistant_message_id,
                created_at=user_message["updated_at"],
            )
        except AppError as exc:
            if exc.code not in {
                CITATION_INVALID,
                CITATION_NOT_IN_EVIDENCE_PACK,
                CITATION_UNSAFE,
            }:
                raise
            repaired_draft = self.citation_service.repair_once(evidence_pack=evidence_pack)
            warnings.append("CITATION_REPAIRED")
            try:
                rendered_content, references, citations = self.citation_service.validate_and_render(
                    answer_markdown=repaired_draft.answer_markdown,
                    evidence_pack=evidence_pack,
                    assistant_message_id=assistant_message_id,
                    created_at=user_message["updated_at"],
                )
            except AppError as repair_exc:
                failed = self.qa_run_repo.mark_failed(
                    qa_run.qa_run_id,
                    from_statuses={QARunStatus.VALIDATING},
                    error_code=CITATION_REPAIR_FAILED,
                    error_message=str(repair_exc),
                    updated_at=user_message["updated_at"],
                    completed_at=user_message["updated_at"],
                )
                raise AppError(
                    code=CITATION_REPAIR_FAILED,
                    message="Citation repair failed.",
                    status_code=500,
                    details={"qa_run_id": failed.qa_run_id},
                ) from repair_exc
            draft = repaired_draft

        with get_connection(self.db_path) as conn:
            assistant_message = self.conversation_service.message_repo.create(
                message_id=assistant_message_id,
                conversation_id=conversation_id,
                role="assistant",
                content=rendered_content,
                citations=references,
                context_refs=[],
                model_metadata={"qa_run_id": qa_run.qa_run_id},
                created_at=user_message["updated_at"],
                updated_at=user_message["updated_at"],
                conn=conn,
            )
            self.message_citation_repo.create_many(citations, conn=conn)
            final_run = self.qa_run_repo.transition(
                qa_run.qa_run_id,
                from_statuses={QARunStatus.VALIDATING},
                to_status=QARunStatus.SUCCEEDED,
                updated_at=user_message["updated_at"],
                assistant_message_id=assistant_message_id,
                insufficient_evidence=draft.insufficient_evidence,
                completed_at=user_message["updated_at"],
                conn=conn,
            )
            conn.commit()

        return QAResult(
            qa_run_id=final_run.qa_run_id,
            status=final_run.status,
            assistant_message=assistant_message,
            citations=references,
            warnings=warnings,
            insufficient_evidence=final_run.insufficient_evidence,
        )

    def _result_from_existing(self, existing: QARunRecord) -> QAResult:
        assistant_message = (
            self.conversation_service.message_repo.get_by_id(existing.assistant_message_id)
            if existing.assistant_message_id
            else None
        )
        citations = (
            [citation.model_dump(mode="json") for citation in self.message_citation_repo.list_by_message(existing.assistant_message_id)]
            if existing.assistant_message_id
            else []
        )
        return QAResult(
            qa_run_id=existing.qa_run_id,
            status=existing.status,
            assistant_message=assistant_message,
            citations=citations,
            warnings=[],
            insufficient_evidence=existing.insufficient_evidence,
        )
