"""Research Flow domain error codes."""

from open_deep_research_app.core.errors import AppError

RESEARCH_SESSION_NOT_FOUND = "RESEARCH_SESSION_NOT_FOUND"
ACTIVE_SESSION_EXISTS = "ACTIVE_SESSION_EXISTS"
SESSION_NOT_CANCELLABLE = "SESSION_NOT_CANCELLABLE"
SESSION_NOT_RETRYABLE = "SESSION_NOT_RETRYABLE"
INVALID_STAGE_FOR_ACTION = "INVALID_STAGE_FOR_ACTION"
COVERAGE_PLAN_GENERATION_FAILED = "COVERAGE_PLAN_GENERATION_FAILED"
DAG_PLAN_GENERATION_FAILED = "DAG_PLAN_GENERATION_FAILED"
DAG_PLAN_VALIDATION_FAILED = "DAG_PLAN_VALIDATION_FAILED"
SNAPSHOT_COMPILE_FAILED = "SNAPSHOT_COMPILE_FAILED"
RUN_START_FAILED = "RUN_START_FAILED"
REPORT_GENERATION_FAILED = "REPORT_GENERATION_FAILED"


def session_not_found(session_id: str) -> AppError:
    return AppError(RESEARCH_SESSION_NOT_FOUND, f"Research session {session_id} not found", 404)


def active_session_exists(workspace_id: str) -> AppError:
    return AppError(ACTIVE_SESSION_EXISTS, f"Workspace {workspace_id} already has an active research session", 409)


def session_not_cancellable(status: str) -> AppError:
    return AppError(SESSION_NOT_CANCELLABLE, f"Session in status '{status}' cannot be cancelled", 409)


def session_not_retryable(status: str) -> AppError:
    return AppError(SESSION_NOT_RETRYABLE, f"Session in status '{status}' cannot be retried", 409)


def invalid_stage_for_action(action: str, status: str) -> AppError:
    return AppError(INVALID_STAGE_FOR_ACTION, f"Cannot {action} in status '{status}'", 409)


def coverage_plan_generation_failed(msg: str) -> AppError:
    return AppError(COVERAGE_PLAN_GENERATION_FAILED, f"Coverage plan generation failed: {msg}", 502)


def dag_plan_generation_failed(msg: str) -> AppError:
    return AppError(DAG_PLAN_GENERATION_FAILED, f"DAG plan generation failed: {msg}", 502)


def dag_plan_validation_failed(msg: str) -> AppError:
    return AppError(DAG_PLAN_VALIDATION_FAILED, f"DAG plan validation failed: {msg}", 422)


def snapshot_compile_failed(msg: str) -> AppError:
    return AppError(SNAPSHOT_COMPILE_FAILED, f"Snapshot compile failed: {msg}", 502)


def run_start_failed(msg: str) -> AppError:
    return AppError(RUN_START_FAILED, f"Run start failed: {msg}", 502)


def report_generation_failed(msg: str) -> AppError:
    return AppError(REPORT_GENERATION_FAILED, f"Report generation failed: {msg}", 502)
