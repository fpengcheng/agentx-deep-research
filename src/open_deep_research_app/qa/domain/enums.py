from enum import StrEnum


class QARunStatus(StrEnum):
    PENDING = "pending"
    RESOLVING_CONTEXT = "resolving_context"
    REWRITING_QUERY = "rewriting_query"
    RETRIEVING = "retrieving"
    ASSEMBLING = "assembling"
    GENERATING = "generating"
    VALIDATING = "validating"
    REPAIRING = "repairing"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class QAMode(StrEnum):
    WORKSPACE_QA = "workspace_qa"
