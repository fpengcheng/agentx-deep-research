"""Research Input Compiler — deterministic compilation of research inputs."""

from __future__ import annotations

import hashlib
import logging
from datetime import UTC, datetime

from open_deep_research.retrieval.source_policy import load_named_source_policy
from open_deep_research_app.core.errors import AppError
from open_deep_research_app.core.request_context import request_log_extra
from open_deep_research_app.research_control.domain.canonical import canonical_json
from open_deep_research_app.research_control.domain.errors import (
    PLAN_COVERAGE_VERSION_MISMATCH,
    PLAN_VERSION_NOT_CONFIRMED,
    RESEARCH_INPUT_COMPILE_FAILED,
)
from open_deep_research_app.research_control.domain.models import (
    CompileDiagnostic,
    ResearchInputSnapshot,
    ResearchPlanVersion,
    SourcePolicy,
    SourcePolicySnapshot,
)
from open_deep_research_app.research_control.domain.validators import (
    PLAN_VALIDATOR,
    CoverageValidator,
)
from open_deep_research_app.research_control.infrastructure.agentx_coverage_adapter import (
    AgentXCoverageAdapter,
)
from open_deep_research_app.research_control.infrastructure.repositories import (
    CoveragePlanRepository,
    ResearchPlanRepository,
    SnapshotRepository,
)
from open_deep_research_app.research_control.infrastructure.source_scope_resolver import (
    SourceScopeResolver,
)
from open_deep_research_app.workspace.domain.settings import WorkspaceSettingsPayload
from open_deep_research_app.workspace.infrastructure.ids import uuid7_str

logger = logging.getLogger(__name__)


def _resolve_source_policy_name(
    *,
    settings_payload: WorkspaceSettingsPayload | None,
    retrieval_mode: str,
) -> str | None:
    configured = None
    if settings_payload is not None:
        configured = settings_payload.research_defaults.source_policy_name
    if configured and configured != "auto":
        return configured
    if retrieval_mode in {"external_allowed", "web_for_gaps", "hybrid"}:
        return "web_research"
    return None


def _load_policy_payload(policy_name: str | None) -> dict[str, object]:
    if not policy_name:
        return {}
    try:
        policy = load_named_source_policy(policy_name)
    except Exception:
        logger.warning("Failed to load source policy %s", policy_name, exc_info=True)
        return {}
    return policy.to_dict()


def render_research_brief(version: ResearchPlanVersion) -> str:
    content = version.content
    lines = []

    lines.append("# Research Question")
    lines.append(content.research_question)
    lines.append("")

    lines.append("# Objective")
    lines.append(content.objective)
    lines.append("")

    if content.background:
        lines.append("# Background")
        lines.append(content.background)
        lines.append("")

    lines.append("# Scope")
    if content.scope.time_range:
        lines.append(f"## Time Range\n{content.scope.time_range}\n")
    if content.scope.geographic_scope:
        lines.append(
            "## Geographic Scope\n" + ", ".join(content.scope.geographic_scope) + "\n"
        )
    if content.scope.target_entities:
        lines.append(
            "## Target Entities\n" + ", ".join(content.scope.target_entities) + "\n"
        )
    if content.scope.included_topics:
        lines.append(
            "## Included Topics\n" + ", ".join(content.scope.included_topics) + "\n"
        )
    lines.append(f"## Depth\n{content.scope.depth}\n")

    if content.exclusions:
        lines.append("# Exclusions")
        for exc in content.exclusions:
            lines.append(f"- {exc}")
        lines.append("")

    lines.append("# Key Research Questions")
    for kq in content.key_questions:
        prefix = f"[{kq.priority.value.upper()}]"
        lines.append(f"## {kq.key} {prefix}")
        lines.append(kq.question)
        if kq.rationale:
            lines.append(f"*Rationale: {kq.rationale}*")
        lines.append("")

    lines.append("# Research Constraints")
    constraints = content.constraints
    if constraints.languages:
        lines.append(f"Languages: {', '.join(constraints.languages)}")
    if constraints.publication_date_from:
        lines.append(f"Publication date from: {constraints.publication_date_from}")
    if constraints.publication_date_to:
        lines.append(f"Publication date to: {constraints.publication_date_to}")
    if constraints.excluded_domains:
        lines.append(
            f"Excluded domains: {', '.join(constraints.excluded_domains)}"
        )
    if constraints.methodological_constraints:
        for mc in constraints.methodological_constraints:
            lines.append(f"- {mc}")
    lines.append("")

    lines.append("# Source Policy")
    sp = content.source_policy
    if sp.preferred_source_families:
        lines.append(
            f"Preferred source families: {', '.join(sp.preferred_source_families)}"
        )
    if sp.required_source_families:
        lines.append(
            f"Required source families: {', '.join(sp.required_source_families)}"
        )
    if sp.allowed_source_families:
        lines.append(
            f"Allowed source families: {', '.join(sp.allowed_source_families)}"
        )
    if sp.excluded_source_families:
        lines.append(
            f"Excluded source families: {', '.join(sp.excluded_source_families)}"
        )
    lines.append("")

    lines.append("# Output Requirements")
    or_eq = content.output_requirements
    lines.append(f"Language: {or_eq.language}")
    lines.append(f"Format: {or_eq.format}")
    if or_eq.required_sections:
        lines.append(f"Required sections: {', '.join(or_eq.required_sections)}")
    lines.append("")

    if content.assumptions:
        lines.append("# Assumptions")
        for a in content.assumptions:
            lines.append(f"- {a}")
        lines.append("")

    return "\n".join(lines)


class ResearchInputCompiler:
    SCHEMA_VERSION = "1.0"
    COMPILER_VERSION = "phase4-compiler-v1"

    def __init__(
        self,
        plan_repo: ResearchPlanRepository,
        coverage_repo: CoveragePlanRepository,
        snapshot_repo: SnapshotRepository,
        settings_repo=None,
        source_repo=None,
    ):
        self._plan_repo = plan_repo
        self._coverage_repo = coverage_repo
        self._snapshot_repo = snapshot_repo
        self._settings_repo = settings_repo
        self._adapter = AgentXCoverageAdapter()
        self._source_resolver = SourceScopeResolver(source_repo)
        self._coverage_validator = CoverageValidator()

    def compile(
        self,
        workspace_id: str,
        plan_version_id: str,
        coverage_version_id: str,
        settings_version_id: str,
        source_scope_mode: str = "all_ready",
        explicit_source_ids: list[str] | None = None,
    ) -> ResearchInputSnapshot:
        diagnostics: list[CompileDiagnostic] = []

        plan = self._plan_repo.get_version(workspace_id, plan_version_id)
        if plan is None:
            raise AppError(
                code=PLAN_VERSION_NOT_CONFIRMED,
                message="Plan version not found.",
                status_code=404,
            )
        if plan.status.value != "confirmed":
            diagnostics.append(CompileDiagnostic(
                code="PLAN_NOT_CONFIRMED",
                severity="error",
                object_type="plan_version",
                object_id=plan_version_id,
                message="Plan must be confirmed before compiling.",
            ))

        coverage = self._coverage_repo.get_version(workspace_id, coverage_version_id)
        if coverage is None:
            raise AppError(
                code=PLAN_COVERAGE_VERSION_MISMATCH,
                message="Coverage version not found.",
                status_code=404,
            )
        if coverage.status.value not in ("confirmed", "draft"):
            if coverage.status.value == "stale":
                diagnostics.append(CompileDiagnostic(
                    code="COVERAGE_STALE",
                    severity="error",
                    object_type="coverage_version",
                    object_id=coverage_version_id,
                    message="Stale coverage cannot be compiled.",
                ))
            else:
                diagnostics.append(CompileDiagnostic(
                    code="COVERAGE_NOT_CONFIRMED",
                    severity="error",
                    object_type="coverage_version",
                    object_id=coverage_version_id,
                    message="Coverage must be confirmed or draft.",
                ))

        if coverage.plan_version_id != plan_version_id:
            diagnostics.append(CompileDiagnostic(
                code="PLAN_COVERAGE_VERSION_MISMATCH",
                severity="error",
                object_type="coverage_version",
                object_id=coverage_version_id,
                message="Coverage version does not reference the target plan version.",
            ))

        settings_payload: WorkspaceSettingsPayload | None = None
        if self._settings_repo:
            settings = self._settings_repo.get_by_id(settings_version_id)
            if settings is None:
                diagnostics.append(CompileDiagnostic(
                    code="SETTINGS_VERSION_NOT_FOUND",
                    severity="warning",
                    object_type="settings_version",
                    object_id=settings_version_id,
                    message="Settings version not found.",
                ))
            else:
                try:
                    settings_payload = WorkspaceSettingsPayload(
                        **(settings.get("settings") or {})
                    )
                except Exception:
                    diagnostics.append(CompileDiagnostic(
                        code="SETTINGS_VERSION_INVALID",
                        severity="warning",
                        object_type="settings_version",
                        object_id=settings_version_id,
                        message="Settings version could not be parsed; falling back to plan source policy.",
                    ))

        if source_scope_mode == "explicit":
            source_scope = self._source_resolver.resolve_explicit(
                workspace_id, explicit_source_ids or []
            )
        else:
            source_scope = self._source_resolver.resolve_all_ready(workspace_id)

        if source_scope.mode == "explicit" and not source_scope.sources:
            diagnostics.append(CompileDiagnostic(
                code="SOURCE_NOT_READY",
                severity="warning",
                object_type="source_scope",
                object_id="",
                message="No ready sources found for the requested scope.",
            ))
        for src in source_scope.sources:
            if not src.document_id:
                diagnostics.append(CompileDiagnostic(
                    code="SOURCE_DOCUMENT_MISSING",
                    severity="warning",
                    object_type="source",
                    object_id=src.workspace_source_id,
                    message=f"Source {src.workspace_source_id} has no document_id.",
                ))

        plan_content = plan.content
        sp = plan_content.source_policy if plan_content else SourcePolicy()
        if settings_payload is not None:
            settings_source_scope = settings_payload.research_defaults.source_scope
            if settings_source_scope == "workspace_only":
                retrieval_mode = "workspace_only"
                allow_external_search = False
            elif settings_source_scope == "workspace_web":
                retrieval_mode = "external_allowed"
                allow_external_search = True
            else:
                retrieval_mode = "web_for_gaps"
                allow_external_search = True
        else:
            retrieval_mode = "workspace_only" if not sp.allow_external_search else "hybrid"
            allow_external_search = sp.allow_external_search
        policy_name = _resolve_source_policy_name(
            settings_payload=settings_payload,
            retrieval_mode=retrieval_mode,
        )
        policy_payload = _load_policy_payload(policy_name)
        allowed_families = list(sp.allowed_source_families) or list(
            policy_payload.get("allowed_source_families") or []
        )
        excluded_families = list(sp.excluded_source_families) or list(
            policy_payload.get("blocked_source_families") or []
        )
        source_policy_snapshot = SourcePolicySnapshot(
            retrieval_mode=retrieval_mode,
            policy_name=policy_name,
            allow_external_search=allow_external_search,
            allow_workspace_sources=sp.allow_workspace_sources,
            preferred_source_families=list(sp.preferred_source_families),
            required_source_families=list(sp.required_source_families),
            allowed_source_families=allowed_families,
            excluded_source_families=excluded_families,
            min_source_constraint_score=policy_payload.get(
                "min_source_constraint_score"
            ),
            fallback_policy=dict(policy_payload.get("fallback_policy") or {}),
            preferred_languages=list(sp.preferred_languages),
            recency_requirement=sp.recency_requirement,
        )

        plan_diagnostics = PLAN_VALIDATOR.validate_for_confirmation(plan)
        for d in plan_diagnostics:
            if d.severity == "error":
                diagnostics.append(CompileDiagnostic(
                    code=d.code,
                    severity="error",
                    object_type="plan_version",
                    object_id=plan_version_id,
                    field_path=d.field_path,
                    message=d.message,
                ))

        coverage_validation = self._coverage_validator.validate_for_confirmation(
            coverage, plan
        )
        dep_order = coverage_validation.dependency_result.ordered_item_keys
        for d in coverage_validation.diagnostics:
            if d.severity == "error":
                diagnostics.append(CompileDiagnostic(
                    code=d.code,
                    severity="error",
                    object_type="coverage_version",
                    object_id=coverage_version_id,
                    field_path=d.field_path,
                    message=d.message,
                ))
        for d in coverage_validation.dependency_result.diagnostics:
            if d.severity == "error":
                diagnostics.append(CompileDiagnostic(
                    code=d.code,
                    severity="error",
                    object_type="coverage_version",
                    object_id=coverage_version_id,
                    field_path=d.field_path,
                    message=d.message,
                ))

        errors = [d for d in diagnostics if d.severity == "error"]
        if errors:
            raise AppError(
                code=RESEARCH_INPUT_COMPILE_FAILED,
                message="Compilation failed with errors.",
                status_code=422,
                details={
                    "diagnostics": [e.model_dump(mode="json") for e in errors],
                },
            )

        research_brief = render_research_brief(plan)

        core_plan, adapter_diagnostics, coverage_id_map = self._adapter.compile(coverage)
        diagnostics.extend(adapter_diagnostics)

        core_errors = [d for d in adapter_diagnostics if d.severity == "error"]
        if core_errors:
            raise AppError(
                code=RESEARCH_INPUT_COMPILE_FAILED,
                message="AgentX coverage adapter compilation failed.",
                status_code=422,
                details={
                    "diagnostics": [e.model_dump(mode="json") for e in core_errors],
                },
            )

        coverage_plan_override = core_plan.model_dump(mode="json")
        coverage_plan_override.pop("research_brief", None)
        coverage_plan_override["coverage_id_map"] = coverage_id_map

        checksum_payload = {
            "schema_version": self.SCHEMA_VERSION,
            "compiler_version": self.COMPILER_VERSION,
            "workspace_id": workspace_id,
            "plan_version_id": plan_version_id,
            "plan_content_hash": plan.content_hash,
            "coverage_version_id": coverage_version_id,
            "coverage_content_hash": coverage.content_hash,
            "settings_version_id": settings_version_id,
            "source_scope": source_scope.model_dump(mode="json"),
            "source_policy": source_policy_snapshot.model_dump(mode="json"),
            "research_brief_override": research_brief,
            "coverage_plan_override": coverage_plan_override,
            "coverage_dependency_order": dep_order,
            "coverage_id_map": coverage_id_map,
        }
        checksum = hashlib.sha256(
            canonical_json(checksum_payload).encode("utf-8")
        ).hexdigest()

        existing = self._snapshot_repo.get_by_checksum(workspace_id, checksum)
        if existing:
            logger.info(
                "research_input_snapshot_reused",
                extra=request_log_extra(
                    workspace_id=workspace_id,
                    snapshot_id=existing.snapshot_id,
                    checksum=checksum,
                ),
            )
            return existing

        snapshot = ResearchInputSnapshot(
            snapshot_id=uuid7_str(),
            schema_version=self.SCHEMA_VERSION,
            compiler_version=self.COMPILER_VERSION,
            workspace_id=workspace_id,
            research_plan_id=plan.research_plan_id,
            plan_version_id=plan_version_id,
            plan_content_hash=plan.content_hash,
            coverage_plan_id=coverage.coverage_plan_id,
            coverage_version_id=coverage_version_id,
            coverage_content_hash=coverage.content_hash,
            settings_version_id=settings_version_id,
            source_scope=source_scope,
            source_policy=source_policy_snapshot,
            research_brief_override=research_brief,
            coverage_plan_override=coverage_plan_override,
            coverage_dependency_order=dep_order,
            compile_diagnostics=diagnostics,
            checksum=checksum,
            created_at=datetime.now(UTC),
        )

        self._snapshot_repo.create(snapshot)
        logger.info(
            "research_input_snapshot_created",
            extra=request_log_extra(
                workspace_id=workspace_id,
                snapshot_id=snapshot.snapshot_id,
                checksum=checksum,
            ),
        )
        return snapshot
