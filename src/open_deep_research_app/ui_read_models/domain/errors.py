"""UI read model errors."""

from __future__ import annotations

from open_deep_research_app.core.errors import AppError

UI_WORKSPACE_NOT_FOUND = "UI_WORKSPACE_NOT_FOUND"
UI_WORKSPACE_DELETED = "UI_WORKSPACE_DELETED"
UI_RUN_NOT_FOUND = "UI_RUN_NOT_FOUND"
UI_REPORT_NOT_FOUND = "UI_REPORT_NOT_FOUND"
UI_CONVERSATION_NOT_FOUND = "UI_CONVERSATION_NOT_FOUND"
UI_SOURCE_NOT_FOUND = "UI_SOURCE_NOT_FOUND"
UI_SNAPSHOT_NOT_FOUND = "UI_SNAPSHOT_NOT_FOUND"
UI_VERIFICATION_NOT_FOUND = "UI_VERIFICATION_NOT_FOUND"
UI_EVIDENCE_RESOLVE_FAILED = "UI_EVIDENCE_RESOLVE_FAILED"
UI_EVIDENCE_SCOPE_VIOLATION = "UI_EVIDENCE_SCOPE_VIOLATION"
UI_CROSS_WORKSPACE_REJECTED = "UI_CROSS_WORKSPACE_REJECTED"


def workspace_not_found() -> AppError:
    return AppError(code=UI_WORKSPACE_NOT_FOUND, message="Workspace not found.", status_code=404)


def workspace_deleted() -> AppError:
    return AppError(code=UI_WORKSPACE_DELETED, message="Workspace is deleted.", status_code=404)


def run_not_found() -> AppError:
    return AppError(code=UI_RUN_NOT_FOUND, message="Research run not found.", status_code=404)


def report_not_found() -> AppError:
    return AppError(code=UI_REPORT_NOT_FOUND, message="Report version not found.", status_code=404)


def cross_workspace_rejected() -> AppError:
    return AppError(code=UI_CROSS_WORKSPACE_REJECTED, message="Resource does not belong to this workspace.", status_code=403)
