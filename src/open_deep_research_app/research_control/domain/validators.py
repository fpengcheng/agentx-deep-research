"""Validators for research plans and coverage plans."""

from __future__ import annotations

import re

from open_deep_research_app.research_control.domain.canonical import (
    calculate_plan_content_hash,
)
from open_deep_research_app.research_control.domain.models import (
    CoverageDependencyResult,
    CoverageItem,
    CoveragePlanVersion,
    CoverageValidationResult,
    DomainDiagnostic,
    ResearchPlanVersion,
)


class PlanValidator:
    def validate_for_confirmation(
        self,
        version: ResearchPlanVersion,
    ) -> list[DomainDiagnostic]:
        diagnostics: list[DomainDiagnostic] = []

        if version.status.value not in ("draft", "confirmed"):
            diagnostics.append(DomainDiagnostic(
                code="PLAN_VERSION_NOT_DRAFT",
                severity="error",
                object_type="plan_version",
                object_id=version.plan_version_id,
                message="Plan version must be in draft or confirmed status.",
            ))

        content = version.content

        if not content.research_question.strip():
            diagnostics.append(DomainDiagnostic(
                code="MISSING_RESEARCH_QUESTION",
                severity="error",
                object_type="plan_version",
                object_id=version.plan_version_id,
                field_path="content.research_question",
                message="Research question is required.",
            ))

        if not content.objective.strip():
            diagnostics.append(DomainDiagnostic(
                code="MISSING_OBJECTIVE",
                severity="error",
                object_type="plan_version",
                object_id=version.plan_version_id,
                field_path="content.objective",
                message="Objective is required.",
            ))

        if not content.key_questions:
            diagnostics.append(DomainDiagnostic(
                code="MISSING_KEY_QUESTIONS",
                severity="error",
                object_type="plan_version",
                object_id=version.plan_version_id,
                field_path="content.key_questions",
                message="At least one key research question is required.",
            ))
        else:
            keys = [kq.key for kq in content.key_questions]
            unique_keys = set(keys)
            if len(keys) != len(unique_keys):
                diagnostics.append(DomainDiagnostic(
                    code="DUPLICATE_KEY_QUESTION_KEY",
                    severity="error",
                    object_type="plan_version",
                    object_id=version.plan_version_id,
                    field_path="content.key_questions",
                    message="Key research question keys must be unique.",
                ))
            has_required_or_high = any(
                kq.priority.value in ("required", "high")
                for kq in content.key_questions
            )
            if not has_required_or_high:
                diagnostics.append(DomainDiagnostic(
                    code="NO_HIGH_PRIORITY_QUESTIONS",
                    severity="error",
                    object_type="plan_version",
                    object_id=version.plan_version_id,
                    field_path="content.key_questions",
                    message="At least one key question must be required or high priority.",
                ))

        if content.scope.depth not in ("overview", "standard", "deep"):
            diagnostics.append(DomainDiagnostic(
                code="INVALID_SCOPE_DEPTH",
                severity="error",
                object_type="plan_version",
                object_id=version.plan_version_id,
                field_path="content.scope.depth",
                message="Scope depth must be one of: overview, standard, deep.",
            ))

        constraints = content.constraints
        date_from = constraints.publication_date_from
        date_to = constraints.publication_date_to
        date_re = re.compile(r"^\d{4}-\d{2}-\d{2}$")
        if date_from and not date_re.match(date_from):
            diagnostics.append(DomainDiagnostic(
                code="INVALID_DATE_FORMAT",
                severity="error",
                object_type="plan_version",
                object_id=version.plan_version_id,
                field_path="content.constraints.publication_date_from",
                message="Publication date from must be YYYY-MM-DD format.",
            ))
        if date_to and not date_re.match(date_to):
            diagnostics.append(DomainDiagnostic(
                code="INVALID_DATE_FORMAT",
                severity="error",
                object_type="plan_version",
                object_id=version.plan_version_id,
                field_path="content.constraints.publication_date_to",
                message="Publication date to must be YYYY-MM-DD format.",
            ))
        if date_from and date_to and date_from > date_to:
            diagnostics.append(DomainDiagnostic(
                code="DATE_RANGE_INVALID",
                severity="error",
                object_type="plan_version",
                object_id=version.plan_version_id,
                field_path="content.constraints.publication_date_from",
                message="Publication date from must not be after publication date to.",
            ))

        source_policy = content.source_policy
        for fam in source_policy.required_source_families:
            if fam in source_policy.excluded_source_families:
                diagnostics.append(DomainDiagnostic(
                    code="SOURCE_FAMILY_CONFLICT",
                    severity="error",
                    object_type="plan_version",
                    object_id=version.plan_version_id,
                    field_path="content.source_policy",
                    message=f"Source family '{fam}' is both required and excluded.",
                ))

        clarification_keys = [c.key for c in content.clarifications]
        if len(clarification_keys) != len(set(clarification_keys)):
            diagnostics.append(DomainDiagnostic(
                code="DUPLICATE_CLARIFICATION_KEY",
                severity="error",
                object_type="plan_version",
                object_id=version.plan_version_id,
                field_path="content.clarifications",
                message="Clarification keys must be unique.",
            ))

        for clarification in content.clarifications:
            if clarification.status == "open":
                diagnostics.append(DomainDiagnostic(
                    code="OPEN_CLARIFICATION",
                    severity="error",
                    object_type="plan_version",
                    object_id=version.plan_version_id,
                    field_path=f"content.clarifications.{clarification.key}",
                    message=f"Clarification '{clarification.key}' must be resolved before confirm.",
                ))
            if clarification.status == "resolved" and not clarification.resolution:
                diagnostics.append(DomainDiagnostic(
                    code="MISSING_RESOLUTION",
                    severity="error",
                    object_type="plan_version",
                    object_id=version.plan_version_id,
                    field_path=f"content.clarifications.{clarification.key}",
                    message=f"Resolved clarification '{clarification.key}' must have a resolution.",
                ))

        expected_hash = calculate_plan_content_hash(content)
        if expected_hash != version.content_hash:
            diagnostics.append(DomainDiagnostic(
                code="HASH_MISMATCH",
                severity="error",
                object_type="plan_version",
                object_id=version.plan_version_id,
                field_path="content_hash",
                message="Content hash does not match computed hash from content.",
            ))

        return diagnostics


PLAN_VALIDATOR = PlanValidator()


class CoverageValidator:
    def validate_for_confirmation(
        self,
        coverage: CoveragePlanVersion,
        plan: ResearchPlanVersion,
    ) -> CoverageValidationResult:
        diagnostics: list[DomainDiagnostic] = []
        dependency_result: CoverageDependencyResult | None = None

        if coverage.status.value not in ("draft", "confirmed"):
            diagnostics.append(DomainDiagnostic(
                code="COVERAGE_VERSION_NOT_DRAFT",
                severity="error",
                object_type="coverage_version",
                object_id=coverage.coverage_version_id,
                message="Coverage version must be in draft or confirmed status.",
            ))

        if plan.status.value != "confirmed":
            diagnostics.append(DomainDiagnostic(
                code="PLAN_NOT_CONFIRMED",
                severity="error",
                object_type="plan_version",
                object_id=plan.plan_version_id,
                message="Plan must be confirmed before coverage can be confirmed.",
            ))

        if coverage.plan_version_id != plan.plan_version_id:
            diagnostics.append(DomainDiagnostic(
                code="PLAN_COVERAGE_VERSION_MISMATCH",
                severity="error",
                object_type="coverage_version",
                object_id=coverage.coverage_version_id,
                message="Coverage version must reference the confirmed plan version.",
            ))

        if not coverage.items:
            diagnostics.append(DomainDiagnostic(
                code="NO_COVERAGE_ITEMS",
                severity="error",
                object_type="coverage_version",
                object_id=coverage.coverage_version_id,
                message="At least one coverage item is required.",
            ))
        else:
            item_keys = [item.item_key for item in coverage.items]
            if len(item_keys) != len(set(item_keys)):
                diagnostics.append(DomainDiagnostic(
                    code="DUPLICATE_ITEM_KEY",
                    severity="error",
                    object_type="coverage_version",
                    object_id=coverage.coverage_version_id,
                    message="Coverage item keys must be unique.",
                ))

            for item in coverage.items:
                if not item.acceptance_criteria:
                    diagnostics.append(DomainDiagnostic(
                        code="MISSING_ACCEPTANCE_CRITERIA",
                        severity="error",
                        object_type="coverage_item",
                        object_id=item.coverage_item_id,
                        field_path=f"items.{item.item_key}",
                        message=f"Coverage item '{item.item_key}' must have at least one acceptance criterion.",
                    ))
                if item.minimum_evidence_count < 1:
                    diagnostics.append(DomainDiagnostic(
                        code="INVALID_MINIMUM_EVIDENCE",
                        severity="error",
                        object_type="coverage_item",
                        object_id=item.coverage_item_id,
                        field_path=f"items.{item.item_key}",
                        message=f"Coverage item '{item.item_key}' minimum_evidence_count must be >= 1.",
                    ))
                for dep in item.dependencies:
                    if dep not in item_keys:
                        diagnostics.append(DomainDiagnostic(
                            code="COVERAGE_DEPENDENCY_NOT_FOUND",
                            severity="error",
                            object_type="coverage_item",
                            object_id=item.coverage_item_id,
                            field_path=f"items.{item.item_key}.dependencies",
                            message=f"Coverage item '{item.item_key}' depends on unknown item '{dep}'.",
                        ))
                    if dep == item.item_key:
                        diagnostics.append(DomainDiagnostic(
                            code="COVERAGE_SELF_DEPENDENCY",
                            severity="error",
                            object_type="coverage_item",
                            object_id=item.coverage_item_id,
                            field_path=f"items.{item.item_key}.dependencies",
                            message=f"Coverage item '{item.item_key}' cannot depend on itself.",
                        ))

                plan_kq_keys = {kq.key for kq in plan.content.key_questions}
                for rk in item.related_key_question_keys:
                    if rk not in plan_kq_keys:
                        diagnostics.append(DomainDiagnostic(
                            code="KEY_QUESTION_KEY_NOT_FOUND",
                            severity="error",
                            object_type="coverage_item",
                            object_id=item.coverage_item_id,
                            field_path=f"items.{item.item_key}.related_key_question_keys",
                            message=f"Coverage item '{item.item_key}' references unknown key question key '{rk}'.",
                        ))

            dependency_result = _compute_dependency_graph(coverage.items)

            has_cycle = any(
                d.code == "COVERAGE_DEPENDENCY_CYCLE"
                for d in dependency_result.diagnostics
            )
            if not has_cycle and not diagnostics:
                required_high_kq_keys = {
                    kq.key
                    for kq in plan.content.key_questions
                    if kq.priority.value in ("required", "high")
                }
                mapped_kq_keys = set()
                for item in coverage.items:
                    mapped_kq_keys.update(item.related_key_question_keys)
                unmapped = required_high_kq_keys - mapped_kq_keys
                if unmapped:
                    diagnostics.append(DomainDiagnostic(
                        code="COVERAGE_KEY_QUESTION_UNMAPPED",
                        severity="error",
                        object_type="coverage_version",
                        object_id=coverage.coverage_version_id,
                        message=f"Required/high key questions not mapped to any coverage item: {', '.join(sorted(unmapped))}.",
                    ))

        if dependency_result is None:
            dependency_result = CoverageDependencyResult(
                ordered_item_keys=[item.item_key for item in coverage.items],
                diagnostics=[],
            )

        diagnostics.extend(dependency_result.diagnostics)

        return CoverageValidationResult(
            diagnostics=diagnostics,
            dependency_result=dependency_result,
        )


def _compute_dependency_graph(
    items: list[CoverageItem],
) -> CoverageDependencyResult:
    """Simple Kahn's algorithm for topological sort and cycle detection."""
    item_keys = {item.item_key for item in items}
    diagnostics = []

    adj: dict[str, list[str]] = {}
    in_degree: dict[str, int] = {}
    for item in items:
        key = item.item_key
        if key not in adj:
            adj[key] = []
            in_degree[key] = 0
        for dep in item.dependencies:
            if dep not in item_keys:
                diagnostics.append(DomainDiagnostic(
                    code="COVERAGE_DEPENDENCY_NOT_FOUND",
                    severity="error",
                    object_type="coverage_item",
                    object_id=item.coverage_item_id,
                    field_path=f"items.{item.item_key}.dependencies",
                    message=f"Coverage item '{item.item_key}' depends on missing item '{dep}'.",
                ))
                continue
            adj.setdefault(dep, []).append(key)
            in_degree[key] = in_degree.get(key, 0) + 1
            in_degree.setdefault(dep, 0)

    has_error = any(d.severity == "error" for d in diagnostics)
    if has_error:
        return CoverageDependencyResult(
            ordered_item_keys=[item.item_key for item in items],
            diagnostics=diagnostics,
        )

    queue = [key for key in item_keys if in_degree.get(key, 0) == 0]
    ordered: list[str] = []

    while queue:
        node = queue.pop(0)
        ordered.append(node)
        for neighbor in adj.get(node, []):
            in_degree[neighbor] -= 1
            if in_degree[neighbor] == 0:
                queue.append(neighbor)

    if len(ordered) != len(item_keys):
        diagnostics.append(DomainDiagnostic(
            code="COVERAGE_DEPENDENCY_CYCLE",
            severity="error",
            object_type="coverage_version",
            object_id="",
            message="Coverage items contain a dependency cycle.",
        ))
        return CoverageDependencyResult(
            ordered_item_keys=[item.item_key for item in items],
            diagnostics=diagnostics,
        )

    return CoverageDependencyResult(
        ordered_item_keys=ordered,
        diagnostics=diagnostics,
    )


MINIMUM_COVERAGE_VALIDATOR = CoverageValidator()
