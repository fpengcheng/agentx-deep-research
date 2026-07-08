from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from open_deep_research.evidence.evidence_store import EvidenceStore
from open_deep_research_app.core.errors import AppError
from open_deep_research_app.qa.api.schemas import (
    EvidenceDetailResponse,
    QAResponsePayload,
    QAResponseRequest,
    RetrievalTestRequest,
    RetrievalTestResponse,
)
from open_deep_research_app.qa.application.citation_service import CitationService
from open_deep_research_app.qa.application.context_assembler import ContextAssembler
from open_deep_research_app.qa.application.context_ref_resolver import (
    ContextRefResolver,
)
from open_deep_research_app.qa.application.evidence_pack_builder import (
    EvidencePackBuilder,
)
from open_deep_research_app.qa.application.parent_context_expander import (
    ParentContextExpander,
)
from open_deep_research_app.qa.application.qa_service import WorkspaceQAService
from open_deep_research_app.qa.application.query_resolver import (
    ConversationalQueryResolver,
)
from open_deep_research_app.qa.application.retrieval_test_service import (
    RetrievalTestService,
)
from open_deep_research_app.qa.domain.errors import (
    SOURCE_DOCUMENT_MAPPING_MISSING,
)
from open_deep_research_app.qa.infrastructure.llm_gateway import WorkspaceQALLMGateway
from open_deep_research_app.qa.infrastructure.repositories import (
    MessageCitationRepository,
    QARunRepository,
)
from open_deep_research_app.qa.infrastructure.workspace_retrieval_adapter import (
    WorkspaceRetrievalAdapter,
)
from open_deep_research_app.storage.paths import get_app_db_path, get_data_dir
from open_deep_research_app.workspace.application.access_guard import (
    WorkspaceAccessGuard,
)
from open_deep_research_app.workspace.application.context import WorkspaceContext
from open_deep_research_app.workspace.application.conversation_service import (
    ConversationService,
)
from open_deep_research_app.workspace.application.source_service import (
    WorkspaceSourceService,
)
from open_deep_research_app.workspace.domain.settings import WorkspaceQaPolicy
from open_deep_research_app.workspace.infrastructure.evidence_store_factory import (
    WorkspaceEvidenceStoreFactory,
)
from open_deep_research_app.workspace.infrastructure.path_resolver import (
    WorkspacePathResolver,
)
from open_deep_research_app.workspace.infrastructure.repositories import (
    ConversationAttachmentRepository,
    ConversationRepository,
    IngestionEventRepository,
    IngestionJobRepository,
    MessageRepository,
    SourceAssetRepository,
    WorkspaceRepository,
    WorkspaceSettingsVersionRepository,
    WorkspaceSourceRepository,
)
from open_deep_research_app.workspace.infrastructure.storage import LocalStorageAdapter

router = APIRouter(tags=["qa"])


def _workspace_context(workspace_id: str) -> WorkspaceContext:
    workspace_repo = WorkspaceRepository(get_app_db_path())
    access_guard = WorkspaceAccessGuard(workspace_repo=workspace_repo)
    path_resolver = WorkspacePathResolver()
    workspace = access_guard.require_workspace(workspace_id)
    return WorkspaceContext(
        workspace_id=workspace["workspace_id"],
        evidence_store_key=path_resolver.workspace_evidence_store_key(
            workspace["workspace_id"]
        ),
        source_root_key=path_resolver.workspace_source_root_key(
            workspace["workspace_id"]
        ),
        run_root_key=path_resolver.workspace_run_root_key(workspace["workspace_id"]),
        active_settings_version_id=workspace["active_settings_version_id"],
    )


def _retrieval_test_service() -> RetrievalTestService:
    workspace_repo = WorkspaceRepository(get_app_db_path())
    access_guard = WorkspaceAccessGuard(workspace_repo=workspace_repo)
    source_repo = WorkspaceSourceRepository(get_app_db_path())
    conversation_repo = ConversationRepository(get_app_db_path())
    message_repo = MessageRepository(get_app_db_path())
    attachment_repo = ConversationAttachmentRepository(get_app_db_path())
    context_ref_resolver = ContextRefResolver(
        access_guard=access_guard,
        source_repo=source_repo,
        conversation_repo=conversation_repo,
        message_repo=message_repo,
        attachment_repo=attachment_repo,
    )
    retrieval_adapter = WorkspaceRetrievalAdapter(
        storage=LocalStorageAdapter(get_data_dir()),
        path_resolver=WorkspacePathResolver(),
        source_repo=source_repo,
    )
    return RetrievalTestService(
        context_ref_resolver=context_ref_resolver,
        retrieval_adapter=retrieval_adapter,
    )


def _qa_service() -> WorkspaceQAService:
    workspace_repo = WorkspaceRepository(get_app_db_path())
    access_guard = WorkspaceAccessGuard(workspace_repo=workspace_repo)
    source_repo = WorkspaceSourceRepository(get_app_db_path())
    conversation_repo = ConversationRepository(get_app_db_path())
    message_repo = MessageRepository(get_app_db_path())
    attachment_repo = ConversationAttachmentRepository(get_app_db_path())
    path_resolver = WorkspacePathResolver()
    context_ref_resolver = ContextRefResolver(
        access_guard=access_guard,
        source_repo=source_repo,
        conversation_repo=conversation_repo,
        message_repo=message_repo,
        attachment_repo=attachment_repo,
    )
    workspace_adapter = WorkspaceRetrievalAdapter(
        storage=LocalStorageAdapter(get_data_dir()),
        path_resolver=path_resolver,
        source_repo=source_repo,
    )
    from open_deep_research_app.report_review.infrastructure.run_scoped_retrieval_adapter import (
        RunScopedRetrievalAdapter,
    )
    run_scoped_adapter = RunScopedRetrievalAdapter()
    from open_deep_research_app.qa.infrastructure.retrieval_router import QARetrievalAdapterRouter
    retrieval_adapter = QARetrievalAdapterRouter(
        workspace_adapter=workspace_adapter,
        run_scoped_adapter=run_scoped_adapter,
    )
    source_service = WorkspaceSourceService(
        access_guard=access_guard,
        settings_repo=WorkspaceSettingsVersionRepository(get_app_db_path()),
        source_repo=source_repo,
        asset_repo=SourceAssetRepository(get_app_db_path()),
        job_repo=IngestionJobRepository(get_app_db_path()),
        event_repo=IngestionEventRepository(get_app_db_path()),
        storage=LocalStorageAdapter(get_data_dir()),
        path_resolver=path_resolver,
        evidence_factory=WorkspaceEvidenceStoreFactory(
            storage=LocalStorageAdapter(get_data_dir()),
            path_resolver=path_resolver,
        ),
    )
    conversation_service = ConversationService(
        access_guard=access_guard,
        conversation_repo=conversation_repo,
        message_repo=message_repo,
        attachment_repo=attachment_repo,
        asset_repo=SourceAssetRepository(get_app_db_path()),
        source_service=source_service,
        path_resolver=path_resolver,
    )
    return WorkspaceQAService(
        conversation_service=conversation_service,
        context_ref_resolver=context_ref_resolver,
        query_resolver=ConversationalQueryResolver(),
        retrieval_adapter=retrieval_adapter,
        evidence_pack_builder=EvidencePackBuilder(
            parent_context_expander=ParentContextExpander()
        ),
        context_assembler=ContextAssembler(),
        llm_gateway=WorkspaceQALLMGateway(),
        citation_service=CitationService(),
        qa_run_repo=QARunRepository(get_app_db_path()),
        message_citation_repo=MessageCitationRepository(get_app_db_path()),
        db_path=get_app_db_path(),
    )


@router.post(
    "/workspaces/{workspace_id}/retrieval-tests",
    response_model=RetrievalTestResponse,
)
def retrieval_test(
    workspace_id: str,
    request: RetrievalTestRequest,
    service: Annotated[RetrievalTestService, Depends(_retrieval_test_service)],
) -> RetrievalTestResponse:
    workspace_context = _workspace_context(workspace_id)
    settings_repo = WorkspaceSettingsVersionRepository(get_app_db_path())
    settings_row = settings_repo.get_active_for_workspace(workspace_context.workspace_id)
    if settings_row is None:
        raise AppError(
            code=SOURCE_DOCUMENT_MAPPING_MISSING,
            message="Workspace settings are unavailable.",
            status_code=500,
        )
    result = service.run(
        workspace_context=workspace_context,
        conversation_id="__retrieval_test__",
        query=request.query,
        workspace_source_ids=request.workspace_source_ids,
        context_refs=request.context_refs,
        profile=request.profile,
        top_k=request.top_k,
        rerank=request.rerank,
        qa_settings=WorkspaceQaPolicy.model_validate(
            settings_row["settings"]["qa_policy"]
        ),
    )
    return RetrievalTestResponse.model_validate(result.model_dump(mode="json"))


@router.get(
    "/workspaces/{workspace_id}/evidence/{chunk_id}",
    response_model=EvidenceDetailResponse,
)
def evidence_detail(workspace_id: str, chunk_id: str) -> EvidenceDetailResponse:
    workspace_context = _workspace_context(workspace_id)
    storage = LocalStorageAdapter(get_data_dir())
    source_repo = WorkspaceSourceRepository(get_app_db_path())
    asset_repo = SourceAssetRepository(get_app_db_path())
    store = EvidenceStore(str(storage.resolve_path(workspace_context.evidence_store_key)))
    chunk = store.get_chunk(chunk_id)
    if chunk is None:
        raise AppError(
            code=SOURCE_DOCUMENT_MAPPING_MISSING,
            message="Evidence chunk was not found.",
            status_code=404,
        )
    document = store.get_document(chunk.document_id)
    assert document is not None
    workspace_source_id = str(
        chunk.metadata.get("workspace_source_id")
        or document.metadata.get("workspace_source_id")
        or ""
    )
    source = source_repo.get_by_id(workspace_source_id)
    if source is None or source["workspace_id"] != workspace_context.workspace_id:
        raise AppError(
            code=SOURCE_DOCUMENT_MAPPING_MISSING,
            message="Evidence chunk does not belong to this workspace.",
            status_code=404,
        )
    asset = (
        asset_repo.get_by_id(source["current_asset_id"])
        if source.get("current_asset_id")
        else None
    )
    parent_chunk = store.get_parent_chunk(chunk)
    return EvidenceDetailResponse(
        chunk_id=chunk.chunk_id,
        document_id=document.document_id,
        workspace_source_id=workspace_source_id,
        source_title=document.title,
        source_type=source["source_type"],
        source_url=document.canonical_url or document.original_url,
        storage_key=asset["storage_key"] if asset else None,
        page_num=chunk.page_num,
        section_title=chunk.section_title,
        text=chunk.text,
        parent_chunk_id=chunk.metadata.get("parent_chunk_id"),
        parent_context=parent_chunk.text if parent_chunk else None,
        citation_safe=document.citation_safe,
    )


@router.post(
    "/workspaces/{workspace_id}/conversations/{conversation_id}/responses",
    response_model=QAResponsePayload,
)
async def respond(
    workspace_id: str,
    conversation_id: str,
    request: QAResponseRequest,
    service: Annotated[WorkspaceQAService, Depends(_qa_service)],
) -> QAResponsePayload:
    workspace_context = _workspace_context(workspace_id)
    settings_repo = WorkspaceSettingsVersionRepository(get_app_db_path())
    settings_row = settings_repo.get_active_for_workspace(workspace_context.workspace_id)
    if settings_row is None:
        raise AppError(
            code=SOURCE_DOCUMENT_MAPPING_MISSING,
            message="Workspace settings are unavailable.",
            status_code=500,
        )
    result = await service.answer(
        workspace_context=workspace_context,
        conversation_id=conversation_id,
        user_message_id=request.user_message_id,
        mode=request.mode,
        qa_settings=WorkspaceQaPolicy.model_validate(
            settings_row["settings"]["qa_policy"]
        ),
    )
    return QAResponsePayload.model_validate(result.model_dump(mode="json"))


@router.get(
    "/workspaces/{workspace_id}/qa-runs",
)
def list_qa_runs(workspace_id: str):
    repo = QARunRepository(get_app_db_path())
    _workspace_context(workspace_id)
    return {"items": [run.model_dump(mode="json") for run in repo.list_for_workspace(workspace_id)]}


@router.get(
    "/workspaces/{workspace_id}/qa-runs/{qa_run_id}",
)
def get_qa_run(workspace_id: str, qa_run_id: str):
    _workspace_context(workspace_id)
    repo = QARunRepository(get_app_db_path())
    run = repo.get(qa_run_id)
    if run is None or run.workspace_id != workspace_id:
        raise AppError(
            code="QA_RUN_NOT_FOUND",
            message="QA run was not found.",
            status_code=404,
        )
    return run.model_dump(mode="json")


@router.get(
    "/workspaces/{workspace_id}/conversations/{conversation_id}/messages/{message_id}/citations",
)
def list_message_citations(workspace_id: str, conversation_id: str, message_id: str):
    _workspace_context(workspace_id)
    conversation = ConversationRepository(get_app_db_path()).get_by_id(conversation_id)
    if conversation is None or conversation["workspace_id"] != workspace_id:
        raise AppError(
            code="CONVERSATION_NOT_FOUND",
            message="Conversation was not found.",
            status_code=404,
        )
    message = MessageRepository(get_app_db_path()).get_by_id(message_id)
    if message is None or message["conversation_id"] != conversation_id:
        raise AppError(
            code="MESSAGE_NOT_FOUND",
            message="Message was not found.",
            status_code=404,
        )
    repo = MessageCitationRepository(get_app_db_path())
    return {
        "items": [
            citation.model_dump(mode="json")
            for citation in repo.list_by_message(message_id)
        ]
    }
