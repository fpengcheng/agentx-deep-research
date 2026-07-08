"""Tests for Phase 6 transaction atomicity."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.db.migrations import run_migrations
from open_deep_research_app.report_review.application.report_generation_service import (
    ReportGenerationService,
)
from open_deep_research_app.report_review.application.verifier_lite_service import (
    VerifierLiteService,
)
from open_deep_research_app.report_review.domain.enums import (
    VerificationRunStatus,
    VerifierMode,
)
from open_deep_research_app.report_review.domain.models import (
    ReportVersion as ReviewReportVersion,
)
from open_deep_research_app.report_review.domain.models import (
    VerificationFinding,
    VerificationRun,
)
from open_deep_research_app.report_review.infrastructure.composite_report_writer_adapter import (
    CompositeReportWriterAdapter,
)
from open_deep_research_app.report_review.infrastructure.repositories import (
    ReportVersionArtifactRepository,
    VerificationFindingRepository,
    VerificationRunRepository,
)
from open_deep_research_app.report_review.infrastructure.repositories import (
    ReportVersionRepository as ReviewReportVersionRepository,
)
from open_deep_research_app.report_review.infrastructure.repositories import (
    ReportVersionSourceRepository as ReviewReportVersionSourceRepository,
)
from open_deep_research_app.report_review.infrastructure.verifier_gateway import (
    VerifierGateway,
)
from open_deep_research_app.research_control.domain.models import (
    ResearchInputSnapshot,
    SourceScopeSnapshot,
)
from open_deep_research_app.research_control.infrastructure.repositories import (
    SnapshotRepository,
)
from open_deep_research_app.research_progression.application.child_snapshot_compiler import (
    ChildSnapshotCompiler,
)
from open_deep_research_app.research_progression.application.targeted_rerun_service import (
    TargetedRerunService,
)
from open_deep_research_app.research_progression.domain.enums import (
    ReportVersionStatus,
    SourceRole,
)
from open_deep_research_app.research_progression.domain.models import (
    ReportVersion as ProgressionReportVersion,
)
from open_deep_research_app.research_progression.domain.models import (
    ReportVersionSource,
    TargetedCoverageRequest,
)
from open_deep_research_app.research_progression.infrastructure.repositories import (
    ReportVersionRepository,
    ReportVersionSourceRepository,
    ResearchRunRelationRepository,
    SnapshotDerivationRepository,
)
from open_deep_research_app.research_runs.domain.enums import ResearchRunStatus
from open_deep_research_app.research_runs.domain.models import (
    ResearchRun,
    ResearchRunAttempt,
)
from open_deep_research_app.research_runs.infrastructure.repositories import (
    ResearchAttemptRepository,
    ResearchEventRepository,
    ResearchRunRepository,
)


def _utc_now():
    return datetime.now(UTC)


def _setup_db(tmp_path: Path):
    db_path = tmp_path / "test.db"
    run_migrations(db_path)

    with get_connection(db_path) as conn:
        conn.execute(
            "INSERT INTO workspaces (workspace_id, slug, title, status, created_at, updated_at) "
            "VALUES ('w1', 'w1', 'Test WS', 'active', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.execute(
            "INSERT INTO workspace_settings_versions "
            "(settings_version_id, workspace_id, version, general_json, ingestion_policy_json, "
            "qa_policy_json, retrieval_policy_json, research_defaults_json, storage_policy_json, "
            "created_at) "
            "VALUES ('sv-1', 'w1', 1, '{}', '{}', '{}', '{}', '{}', '{}', '2026-01-01T00:00:00')"
        )
        conn.execute(
            "INSERT INTO research_plans (research_plan_id, workspace_id, title, status, created_at, updated_at) "
            "VALUES ('rp-1', 'w1', 'Plan', 'active', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.execute(
            "INSERT INTO research_plan_versions "
            "(plan_version_id, research_plan_id, workspace_id, version_number, status, "
            "content_json, content_hash, generation_method, created_at, updated_at) "
            "VALUES ('pv-1', 'rp-1', 'w1', 1, 'confirmed', "
            "'{\"title\":\"P\",\"research_question\":\"Q?\",\"objective\":\"O\","
            "\"scope\":{\"depth\":\"standard\"},\"key_questions\":[{\"key\":\"k1\","
            "\"question\":\"Q1?\",\"priority\":\"required\"}],"
            "\"constraints\":{},\"source_policy\":{},\"output_requirements\":{},"
            "\"assumptions\":[],\"clarifications\":[]}', "
            "'abc', 'manual', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.execute(
            "INSERT INTO coverage_plans (coverage_plan_id, workspace_id, research_plan_id, status, created_at, updated_at) "
            "VALUES ('cp-1', 'w1', 'rp-1', 'active', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.execute(
            "INSERT INTO coverage_plan_versions "
            "(coverage_version_id, coverage_plan_id, workspace_id, research_plan_id, "
            "plan_version_id, version_number, status, content_hash, generation_method, "
            "created_at, updated_at) "
            "VALUES ('cv-1', 'cp-1', 'w1', 'rp-1', 'pv-1', 1, 'confirmed', "
            "'def', 'manual', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.commit()

    snapshot_repo = SnapshotRepository(db_path)
    snapshot = ResearchInputSnapshot(
        snapshot_id="snap-1",
        schema_version="1.0",
        compiler_version="v1",
        workspace_id="w1",
        research_plan_id="rp-1",
        plan_version_id="pv-1",
        plan_content_hash="abc",
        coverage_plan_id="cp-1",
        coverage_version_id="cv-1",
        coverage_content_hash="def",
        settings_version_id="sv-1",
        source_scope=SourceScopeSnapshot(mode="all_ready", sources=[]),
        research_brief_override="Test brief.",
        coverage_plan_override={},
        coverage_dependency_order=["k1"],
        compile_diagnostics=[],
        checksum="checksum-snap-1",
        created_at=_utc_now(),
    )
    snapshot_repo.create(snapshot)

    return db_path


def _make_run(repo: ResearchRunRepository, run_id="r1", ws_id="w1"):
    now = _utc_now()
    run = ResearchRun(
        research_run_id=run_id,
        workspace_id=ws_id,
        snapshot_id="snap-1",
        status=ResearchRunStatus.completed,
        current_attempt_number=1,
        created_at=now,
        updated_at=now,
    )
    repo.create(run)
    return run


def test_coverage_rerun_creates_relation_and_derivation_atomically(tmp_path, monkeypatch):
    db_path = _setup_db(tmp_path)
    import open_deep_research_app.core.config as app_config
    app_config._settings = None
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(db_path))
    snapshot_repo = SnapshotRepository(db_path)
    run_repo = ResearchRunRepository(db_path)
    relation_repo = ResearchRunRelationRepository(db_path)
    derivation_repo = SnapshotDerivationRepository(db_path)

    _make_run(run_repo, "r1")

    service = TargetedRerunService(
        run_repo=run_repo,
        relation_repo=relation_repo,
        derivation_repo=derivation_repo,
        attempt_repo=ResearchAttemptRepository(db_path),
        event_repo=ResearchEventRepository(db_path),
        snapshot_compiler=ChildSnapshotCompiler(
            run_repo=run_repo,
            snapshot_repo=snapshot_repo,
            derivation_repo=derivation_repo,
        ),
    )

    result = service.create_coverage_rerun(
        TargetedCoverageRequest(
            research_run_id="r1",
            target_coverage_ids=["cov-1"],
        )
    )

    relation = relation_repo.get(result["child_run_id"])
    assert relation is not None
    assert relation.parent_run_id == "r1"

    derivation = derivation_repo.get(result["derivation_id"])
    assert derivation is not None
    assert derivation.child_snapshot_id == result["child_snapshot_id"]


def test_report_version_source_set_atomic_creation(tmp_path):
    db_path = _setup_db(tmp_path)
    rv_repo = ReportVersionRepository(db_path)
    rv_source_repo = ReportVersionSourceRepository(db_path)

    now = _utc_now()
    rv = ProgressionReportVersion(
        report_version_id="rv-1",
        workspace_id="w1",
        root_run_id="r1",
        version_number=1,
        status=ReportVersionStatus.queued,
        source_set_checksum="checksum-abc",
        created_at=now,
        updated_at=now,
    )
    saved_rv = rv_repo.create(rv)
    assert saved_rv is not None

    src = ReportVersionSource(
        report_version_source_id="rvs-1",
        report_version_id="rv-1",
        research_run_id="r-x",
        attempt_id="a-x",
        source_role=SourceRole.root,
        selection_order=0,
        created_at=now,
    )
    saved_src = rv_source_repo.create(src)
    assert saved_src is not None
    assert saved_src.report_version_id == "rv-1"

    fetched_rv = rv_repo.get("rv-1")
    assert fetched_rv is not None
    assert fetched_rv.status == ReportVersionStatus.queued

    sources = rv_source_repo.list_by_report_version("rv-1")
    assert len(sources) == 1


def test_verification_run_plus_findings_atomic(tmp_path):
    db_path = _setup_db(tmp_path)
    vr_repo = VerificationRunRepository(db_path)
    finding_repo = VerificationFindingRepository(db_path)

    now = _utc_now()
    vr = VerificationRun(
        verification_run_id="vr-1",
        workspace_id="w1",
        report_version_id="rv-1",
        status=VerificationRunStatus.queued,
        verifier_mode=VerifierMode.deterministic_lite,
        verifier_version="1.0",
        source_contract_version="1.0",
        input_checksum="ic-abc",
        created_at=now,
        updated_at=now,
    )
    saved_vr = vr_repo.create(vr)
    assert saved_vr is not None
    assert saved_vr.status == VerificationRunStatus.queued

    from open_deep_research_app.report_review.domain.enums import (
        FindingSeverity,
        VerificationFindingType,
    )

    finding = VerificationFinding(
        finding_id="f-1",
        verification_run_id="vr-1",
        finding_type=VerificationFindingType.weak_coverage,
        severity=FindingSeverity.warning,
        subject_type="coverage",
        subject_ref="auto:rv-1",
        message="Test finding",
        confidence=0.5,
        created_at=now,
    )
    saved_finding = finding_repo.create(finding)
    assert saved_finding is not None
    assert saved_finding.verification_run_id == "vr-1"

    findings = finding_repo.list_by_verification_run("vr-1")
    assert len(findings) == 1
    assert findings[0].finding_type == VerificationFindingType.weak_coverage


def test_multiple_findings_per_verification_run(tmp_path):
    db_path = _setup_db(tmp_path)
    vr_repo = VerificationRunRepository(db_path)
    finding_repo = VerificationFindingRepository(db_path)

    now = _utc_now()
    vr = VerificationRun(
        verification_run_id="vr-2",
        workspace_id="w1",
        report_version_id="rv-2",
        status=VerificationRunStatus.queued,
        verifier_mode=VerifierMode.deterministic_lite,
        verifier_version="1.0",
        source_contract_version="1.0",
        input_checksum="ic-def",
        created_at=now,
        updated_at=now,
    )
    vr_repo.create(vr)

    from open_deep_research_app.report_review.domain.enums import (
        FindingSeverity,
        VerificationFindingType,
    )

    f1 = VerificationFinding(
        finding_id="f-1",
        verification_run_id="vr-2",
        finding_type=VerificationFindingType.weak_coverage,
        severity=FindingSeverity.warning,
        subject_type="coverage",
        subject_ref="ref-1",
        message="Finding 1",
        confidence=0.3,
        created_at=now,
    )
    f2 = VerificationFinding(
        finding_id="f-2",
        verification_run_id="vr-2",
        finding_type=VerificationFindingType.unsupported_claim,
        severity=FindingSeverity.critical,
        subject_type="claim",
        subject_ref="claim-1",
        message="Finding 2",
        confidence=0.9,
        created_at=now,
    )
    f3 = VerificationFinding(
        finding_id="f-3",
        verification_run_id="vr-2",
        finding_type=VerificationFindingType.citation_missing,
        severity=FindingSeverity.error,
        subject_type="citation",
        subject_ref="cit-1",
        message="Finding 3",
        confidence=0.7,
        created_at=now,
    )
    finding_repo.create(f1)
    finding_repo.create(f2)
    finding_repo.create(f3)

    findings = finding_repo.list_by_verification_run("vr-2")
    assert len(findings) == 3

    types = {f.finding_type for f in findings}
    assert VerificationFindingType.weak_coverage in types
    assert VerificationFindingType.unsupported_claim in types
    assert VerificationFindingType.citation_missing in types


def test_failed_verification_retry_resets_queue_and_clears_findings(tmp_path):
    db_path = _setup_db(tmp_path)
    vr_repo = VerificationRunRepository(db_path)
    finding_repo = VerificationFindingRepository(db_path)

    now = _utc_now()
    vr = VerificationRun(
        verification_run_id="vr-retry",
        workspace_id="w1",
        report_version_id="rv-retry",
        status=VerificationRunStatus.failed,
        verifier_mode=VerifierMode.deterministic_lite,
        verifier_version="1.0",
        source_contract_version="1.0",
        input_checksum="ic-retry",
        summary_json='{"status":"failed"}',
        created_at=now,
        updated_at=now,
        completed_at=now,
    )
    vr_repo.create(vr)

    from open_deep_research_app.report_review.domain.enums import (
        FindingSeverity,
        VerificationFindingType,
    )

    finding_repo.create(
        VerificationFinding(
            finding_id="f-retry",
            verification_run_id="vr-retry",
            finding_type=VerificationFindingType.weak_coverage,
            severity=FindingSeverity.warning,
            subject_type="coverage",
            subject_ref="auto:rv-retry",
            message="Stale retry finding",
            confidence=0.5,
            created_at=now,
        )
    )

    from open_deep_research_app.report_review.application.verifier_lite_service import (
        VerifierLiteService,
    )

    service = VerifierLiteService(
        vr_repo=vr_repo,
        finding_repo=finding_repo,
        rv_repo=ReportVersionRepository(db_path),
        verifier_gateway=VerifierGateway(),
    )
    reset = service.retry_failed_verification("vr-retry", workspace_id="w1")

    assert reset is not None
    assert reset.status == VerificationRunStatus.queued
    assert reset.completed_at is None
    assert reset.summary_json is None
    assert finding_repo.list_by_verification_run("vr-retry") == []


def test_existing_audit_verification_imports_core_red_blue_findings(tmp_path):
    db_path = _setup_db(tmp_path)
    trace_dir = tmp_path / "trace"
    trace_dir.mkdir()
    now = _utc_now()

    audit = {
        "schema_version": "red_blue_audit_v1",
        "pipeline_version": "v1_lite_claim_verifier",
        "run_id": "core-run-1",
        "red_blue_mode": "full",
        "status": "success",
        "summary": {
            "total_claims": 2,
            "unsupported_claims": 1,
            "iterative_retrieval_enabled": True,
            "iterative_retrieval_rounds": 2,
        },
        "claim_binding_summary": {"total_claims": 2, "bound": 2},
        "claim_audits": [
            {
                "claim": {
                    "claim_id": "C1",
                    "claim_text": "Unsupported test claim",
                    "coverage_ids": ["cov-1"],
                    "citation_markers": ["[1]"],
                },
                "binding": {
                    "bound_evidence": [{"evidence_id": "chunk-1"}],
                },
                "red_verdict": {
                    "verdict": "unsupported",
                    "issue_type": "overclaim",
                    "reason": "Evidence does not support the claim.",
                    "confidence": 0.91,
                },
                "revision_action": {
                    "claim_id": "C1",
                    "action": "DELETE",
                    "required_action": "delete_claim",
                },
                "active_search_used": True,
                "iterative_retrieval_events": [{"round_index": 1}],
            },
            {
                "claim": {"claim_id": "C2", "claim_text": "Supported claim"},
                "red_verdict": {"verdict": "supported", "confidence": 0.8},
            },
        ],
    }
    (trace_dir / "red_blue_audit.json").write_text(
        json.dumps(audit), encoding="utf-8"
    )

    run_repo = ResearchRunRepository(db_path)
    run = _make_run(run_repo, "run-core-audit")
    attempt_id = "attempt-core-audit"
    with get_connection(db_path) as conn:
        conn.execute(
            "UPDATE research_runs SET current_attempt_id = ? WHERE research_run_id = ?",
            (attempt_id, run.research_run_id),
        )
        conn.commit()

    ResearchAttemptRepository(db_path).create(
        ResearchRunAttempt(
            attempt_id=attempt_id,
            research_run_id=run.research_run_id,
            attempt_number=1,
            status="completed",
            trace_dir=str(trace_dir),
            created_at=now,
        )
    )

    ReportVersionRepository(db_path).create(
        ProgressionReportVersion(
            report_version_id="rv-core-audit",
            workspace_id="w1",
            root_run_id=run.research_run_id,
            version_number=1,
            status=ReportVersionStatus.completed,
            source_set_checksum="checksum-core-audit",
            created_at=now,
            updated_at=now,
            completed_at=now,
        )
    )

    service = VerifierLiteService(
        vr_repo=VerificationRunRepository(db_path),
        finding_repo=VerificationFindingRepository(db_path),
        rv_repo=ReviewReportVersionRepository(db_path),
        verifier_gateway=VerifierGateway(db_path),
    )
    verification = service.create_verification_run(
        workspace_id="w1",
        report_version_id="rv-core-audit",
        verifier_mode="existing_audit",
    )
    result = service.execute_verification(verification.verification_run_id)

    assert result.status == VerificationRunStatus.completed
    summary = json.loads(result.summary_json or "{}")
    assert summary["source"] == "core_red_blue_audit"
    assert summary["red_blue_mode"] == "full"
    assert summary["summary"]["iterative_retrieval_rounds"] == 2

    findings = VerificationFindingRepository(db_path).list_by_verification_run(
        verification.verification_run_id
    )
    assert len(findings) == 1
    finding = findings[0]
    assert finding.finding_type.value == "unsupported_claim"
    assert finding.severity.value == "error"
    assert finding.subject_ref == "C1"
    assert json.loads(finding.evidence_refs_json) == ["chunk-1"]
    assert json.loads(finding.suggested_action_json or "{}")["required_action"] == (
        "delete_claim"
    )


def test_existing_audit_verification_summary_includes_agentx_contract(tmp_path):
    db_path = _setup_db(tmp_path)
    trace_dir = tmp_path / "trace-contract"
    trace_dir.mkdir()
    now = _utc_now()

    (trace_dir / "red_blue_audit.json").write_text(
        json.dumps(
            {
                "schema_version": "red_blue_audit_v1",
                "pipeline_version": "v1_lite_claim_verifier",
                "run_id": "core-run-contract",
                "red_blue_mode": "full",
                "status": "success",
                "summary": {"total_claims": 1},
                "claim_audits": [],
            }
        ),
        encoding="utf-8",
    )
    (trace_dir / "canonical_effective_config.json").write_text(
        json.dumps(
            {
                "agentx_capability_version": "agentx_full_v1",
                "depth": "verified_full",
                "source_scope": "web_for_gaps",
                "red_blue_mode": "full",
            }
        ),
        encoding="utf-8",
    )
    (trace_dir / "resolved_model_matrix.json").write_text(
        json.dumps(
            {
                "resolved_model_matrix": {
                    "final_writer": {
                        "model": "deepseek:writer",
                        "source": "route_override",
                        "status": "configured",
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    run_repo = ResearchRunRepository(db_path)
    run = _make_run(run_repo, "run-core-contract")
    attempt_id = "attempt-core-contract"
    with get_connection(db_path) as conn:
        conn.execute(
            "UPDATE research_runs SET current_attempt_id = ? WHERE research_run_id = ?",
            (attempt_id, run.research_run_id),
        )
        conn.commit()

    ResearchAttemptRepository(db_path).create(
        ResearchRunAttempt(
            attempt_id=attempt_id,
            research_run_id=run.research_run_id,
            attempt_number=1,
            status="completed",
            trace_dir=str(trace_dir),
            created_at=now,
        )
    )
    ReviewReportVersionRepository(db_path).create(
        ReviewReportVersion(
            report_version_id="rv-core-contract",
            workspace_id="w1",
            root_run_id=run.research_run_id,
            version_number=1,
            status=ReportVersionStatus.completed,
            source_set_checksum="checksum-core-contract",
            created_at=now,
            updated_at=now,
            completed_at=now,
        )
    )

    service = VerifierLiteService(
        vr_repo=VerificationRunRepository(db_path),
        finding_repo=VerificationFindingRepository(db_path),
        rv_repo=ReviewReportVersionRepository(db_path),
        verifier_gateway=VerifierGateway(db_path),
    )
    verification = service.create_verification_run(
        workspace_id="w1",
        report_version_id="rv-core-contract",
        verifier_mode="existing_audit",
    )
    result = service.execute_verification(verification.verification_run_id)

    summary = json.loads(result.summary_json or "{}")
    contract = summary["agentx_contract"]
    assert contract["canonical_effective_config"]["depth"] == "verified_full"
    assert contract["canonical_effective_config"]["red_blue_mode"] == "full"
    assert (
        contract["resolved_model_matrix"]["final_writer"]["model"]
        == "deepseek:writer"
    )


def test_report_generation_saves_agentx_contract_artifact(tmp_path):
    db_path = _setup_db(tmp_path)
    trace_dir = tmp_path / "trace-report-contract"
    artifact_dir = tmp_path / "artifact-report-contract"
    evidence_db = tmp_path / "empty-evidence.db"
    trace_dir.mkdir()
    artifact_dir.mkdir()
    now = _utc_now()

    (trace_dir / "canonical_effective_config.json").write_text(
        json.dumps(
            {
                "agentx_capability_version": "agentx_full_v1",
                "depth": "verified_standard",
                "source_scope": "workspace_web",
                "red_blue_mode": "standard",
            }
        ),
        encoding="utf-8",
    )
    (trace_dir / "resolved_model_matrix.json").write_text(
        json.dumps(
            {
                "resolved_model_matrix": {
                    "final_writer": {
                        "model": "deepseek:writer-report",
                        "source": "base_model",
                        "status": "configured",
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    run_repo = ResearchRunRepository(db_path)
    run = _make_run(run_repo, "run-report-contract")
    attempt_id = "attempt-report-contract"
    ResearchAttemptRepository(db_path).create(
        ResearchRunAttempt(
            attempt_id=attempt_id,
            research_run_id=run.research_run_id,
            attempt_number=1,
            status="completed",
            evidence_store_path=str(evidence_db),
            trace_dir=str(trace_dir),
            artifact_dir=str(artifact_dir),
            created_at=now,
        )
    )
    ReviewReportVersionRepository(db_path).create(
        ReviewReportVersion(
            report_version_id="rv-report-contract",
            workspace_id="w1",
            root_run_id=run.research_run_id,
            version_number=1,
            status=ReportVersionStatus.queued,
            source_set_checksum="checksum-report-contract",
            created_at=now,
            updated_at=now,
        )
    )
    ReviewReportVersionSourceRepository(db_path).create(
        ReportVersionSource(
            report_version_source_id="rvs-report-contract",
            report_version_id="rv-report-contract",
            research_run_id=run.research_run_id,
            attempt_id=attempt_id,
            source_role=SourceRole.root,
            selection_order=0,
            include_evidence=False,
            include_trace=True,
            created_at=now,
        )
    )

    service = ReportGenerationService(
        rv_repo=ReviewReportVersionRepository(db_path),
        writer_adapter=CompositeReportWriterAdapter(db_path),
    )
    asyncio.run(service.generate_report("rv-report-contract"))

    artifacts = ReportVersionArtifactRepository(db_path).list_by_report_version(
        "rv-report-contract"
    )
    contract_artifact = next(
        artifact for artifact in artifacts if artifact.artifact_type == "agentx_contract"
    )
    payload = json.loads(contract_artifact.content_json or "{}")
    assert payload["canonical_effective_config"]["source_scope"] == "workspace_web"
    assert (
        payload["resolved_model_matrix"]["final_writer"]["model"]
        == "deepseek:writer-report"
    )
