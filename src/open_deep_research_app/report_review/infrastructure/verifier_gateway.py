"""Verifier gateway for report_review verifier lite execution."""

from __future__ import annotations

import json
import logging
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.report_review.domain.enums import (
    FindingSeverity,
    VerificationFindingType,
    VerificationRunStatus,
    VerifierMode,
)
from open_deep_research_app.report_review.domain.models import (
    VerificationFinding,
    VerificationRun,
    VerifierLiteResult,
)
from open_deep_research_app.report_review.infrastructure.existing_audit_adapter import (
    ExistingAuditAdapter,
)
from open_deep_research_app.report_review.infrastructure.repositories import (
    ReportVersionRepository,
    ReportVersionSourceRepository,
)
from open_deep_research_app.research_runs.infrastructure.repositories import (
    ResearchAttemptRepository,
    ResearchRunRepository,
)

logger = logging.getLogger(__name__)


class VerifierGateway:
    def __init__(self, db_path=None):
        self._db_path = db_path
        self._audit_adapter = ExistingAuditAdapter(db_path)

    def execute_verifier_lite(
        self,
        verification_run: VerificationRun,
        report_content: str,
        evidence_entries: list[dict[str, Any]],
    ) -> VerifierLiteResult:
        mode = verification_run.verifier_mode
        if not evidence_entries:
            evidence_entries = self._load_report_evidence_entries(
                verification_run.report_version_id
            )

        if mode in {VerifierMode.existing_audit, VerifierMode.standard}:
            return self._run_existing_audit(verification_run)

        if mode == VerifierMode.deterministic_lite:
            return self._run_deterministic_lite(
                verification_run, report_content, evidence_entries
            )

        if mode == VerifierMode.semantic_lite:
            return self._run_semantic_lite(
                verification_run, report_content, evidence_entries
            )

        return VerifierLiteResult(
            verification_run_id=verification_run.verification_run_id,
            report_version_id=verification_run.report_version_id,
            status=VerificationRunStatus.failed,
            findings=[],
        )

    def _load_report_evidence_entries(self, report_version_id: str) -> list[dict[str, Any]]:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """SELECT content_json, content_text FROM report_version_artifacts
                   WHERE report_version_id = ? AND artifact_type = 'evidence_index'
                   ORDER BY created_at DESC LIMIT 1""",
                (report_version_id,),
            ).fetchone()
        if row is None:
            return []
        content = row["content_json"] or row["content_text"] or ""
        try:
            payload = json.loads(content) if content else {}
        except (json.JSONDecodeError, TypeError):
            return []
        entries = payload.get("entries") if isinstance(payload, dict) else []
        return [item for item in entries or [] if isinstance(item, dict)]

    def _run_existing_audit(
        self, verification_run: VerificationRun
    ) -> VerifierLiteResult:
        prior = self._audit_adapter.find_prior_verifications(
            verification_run.report_version_id,
            verification_run.verifier_mode.value,
        )
        summary = self._audit_adapter.load_audit_summary(
            verification_run.report_version_id
        )
        contract = self._load_agentx_contract(verification_run.report_version_id)

        findings: list[VerificationFinding] = []
        for p in prior:
            f = VerificationFinding(
                finding_id=f"vf_imported_{len(findings)}",
                verification_run_id=verification_run.verification_run_id,
                finding_type=VerificationFindingType(
                    p.get("finding_type", "weak_coverage")
                ),
                severity=FindingSeverity(p.get("severity", "warning")),
                subject_type=p.get("subject_type", "report"),
                subject_ref=p.get("subject_ref", ""),
                message=p.get("message", "Imported from prior audit."),
                confidence=p.get("confidence", 0.5),
                coverage_ids_json=json.dumps(
                    p.get("coverage_ids") or [], ensure_ascii=False
                ),
                citation_refs_json=json.dumps(
                    p.get("citation_refs") or [], ensure_ascii=False
                ),
                evidence_refs_json=json.dumps(
                    p.get("evidence_refs") or [], ensure_ascii=False
                ),
                suggested_action_json=(
                    json.dumps(p.get("suggested_action"), ensure_ascii=False)
                    if p.get("suggested_action") is not None
                    else None
                ),
                metadata_json=json.dumps(
                    p.get("metadata") or {}, ensure_ascii=False
                ),
                created_at=datetime.now(UTC),
            )
            findings.append(f)

        return VerifierLiteResult(
            verification_run_id=verification_run.verification_run_id,
            report_version_id=verification_run.report_version_id,
            status=VerificationRunStatus.completed,
            summary_json=(
                json.dumps(
                    {
                        **summary,
                        "agentx_contract": contract,
                    },
                    ensure_ascii=False,
                    sort_keys=True,
                )
                if summary is not None
                else None
            ),
            findings=findings,
        )

    def _load_agentx_contract(self, report_version_id: str) -> dict[str, Any]:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """SELECT ra.attempt_id, ra.trace_dir, ra.artifact_dir, rv.root_run_id
                   FROM report_versions rv
                   LEFT JOIN report_version_sources rvs
                     ON rvs.report_version_id = rv.report_version_id
                    AND rvs.research_run_id = rv.root_run_id
                   LEFT JOIN research_attempts ra ON ra.attempt_id = rvs.attempt_id
                   WHERE rv.report_version_id = ?
                   ORDER BY rvs.selection_order ASC, ra.attempt_number DESC
                   LIMIT 1""",
                (report_version_id,),
            ).fetchone()
            if row is None or row["attempt_id"] is None:
                row = conn.execute(
                    """SELECT ra.attempt_id, ra.trace_dir, ra.artifact_dir, rv.root_run_id
                       FROM report_versions rv
                       JOIN research_runs rr ON rr.research_run_id = rv.root_run_id
                       LEFT JOIN research_attempts ra
                         ON ra.attempt_id = rr.current_attempt_id
                       WHERE rv.report_version_id = ?
                       LIMIT 1""",
                    (report_version_id,),
                ).fetchone()
        if row is None:
            return {}
        trace_dir = Path(row["trace_dir"]) if row["trace_dir"] else None
        artifact_dir = Path(row["artifact_dir"]) if row["artifact_dir"] else None

        def read_json(filename: str) -> dict[str, Any] | None:
            for base in (trace_dir, artifact_dir):
                if base is None:
                    continue
                path = base / filename
                if not path.exists():
                    continue
                try:
                    payload = json.loads(path.read_text(encoding="utf-8"))
                    return payload if isinstance(payload, dict) else None
                except (json.JSONDecodeError, OSError):
                    logger.warning("Failed to read AgentX contract artifact %s", path)
            return None

        run_manifest = read_json("run_manifest.json") or {}
        canonical = read_json("canonical_effective_config.json")
        if canonical is None:
            manifest_config = run_manifest.get("canonical_effective_config")
            canonical = manifest_config if isinstance(manifest_config, dict) else {}
        resolved_payload = read_json("resolved_model_matrix.json") or {}
        resolved = resolved_payload.get("resolved_model_matrix")
        if not resolved and isinstance(run_manifest.get("resolved_model_matrix"), dict):
            resolved = run_manifest["resolved_model_matrix"]
        return {
            "schema_version": "agentx_verification_contract_v1",
            "root_run_id": row["root_run_id"],
            "attempt_id": row["attempt_id"],
            "canonical_effective_config": canonical or {},
            "resolved_model_matrix": resolved or {},
        }

    def _run_deterministic_lite(
        self,
        verification_run: VerificationRun,
        report_content: str,
        evidence_entries: list[dict[str, Any]],
    ) -> VerifierLiteResult:
        findings: list[VerificationFinding] = []
        run_prefix = verification_run.verification_run_id[:8]
        rv_id = verification_run.report_version_id

        if not evidence_entries:
            findings.append(
                VerificationFinding(
                    finding_id=f"vf_noci_{run_prefix}",
                    verification_run_id=verification_run.verification_run_id,
                    finding_type=VerificationFindingType.weak_coverage,
                    severity=FindingSeverity.warning,
                    subject_type="coverage",
                    subject_ref=f"auto:{rv_id}",
                    message="No evidence entries found for verification.",
                    confidence=0.3,
                    created_at=datetime.now(UTC),
                )
            )

        self._check_placeholder_report(findings, verification_run, report_content, run_prefix, rv_id)
        self._check_empty_citation_map(findings, verification_run, run_prefix, rv_id)
        self._check_external_evidence_in_workspace_only(findings, verification_run, evidence_entries, run_prefix, rv_id)
        self._check_missing_child_citation(findings, verification_run, run_prefix, rv_id)

        return VerifierLiteResult(
            verification_run_id=verification_run.verification_run_id,
            report_version_id=rv_id,
            status=VerificationRunStatus.completed,
            summary_json=None,
            findings=findings,
        )

    def _fetch_final_report_text(self, report_content: str, rv_id: str) -> str:
        if report_content:
            return report_content
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """SELECT content_text FROM report_version_artifacts
                   WHERE report_version_id = ? AND artifact_type = 'final_report'
                   ORDER BY created_at DESC LIMIT 1""",
                (rv_id,),
            ).fetchone()
        if row and row["content_text"]:
            return row["content_text"]
        return ""

    def _check_placeholder_report(
        self,
        findings: list[VerificationFinding],
        verification_run: VerificationRun,
        report_content: str,
        run_prefix: str,
        rv_id: str,
    ) -> None:
        final_report_text = self._fetch_final_report_text(report_content, rv_id)
        if final_report_text and final_report_text.startswith("# Report v") and len(final_report_text) < 200:
            findings.append(
                VerificationFinding(
                    finding_id=f"vf_phr_{run_prefix}",
                    verification_run_id=verification_run.verification_run_id,
                    finding_type=VerificationFindingType.report_generation_warning,
                    severity=FindingSeverity.error,
                    subject_type="report",
                    subject_ref=f"auto:{rv_id}",
                    message="Placeholder report detected — content appears incomplete.",
                    confidence=0.9,
                    created_at=datetime.now(UTC),
                )
            )

    def _check_empty_citation_map(
        self,
        findings: list[VerificationFinding],
        verification_run: VerificationRun,
        run_prefix: str,
        rv_id: str,
    ) -> None:
        citation_content = None
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """SELECT content_json, content_text FROM report_version_artifacts
                   WHERE report_version_id = ? AND artifact_type = 'citation_map'
                   ORDER BY created_at DESC LIMIT 1""",
                (rv_id,),
            ).fetchone()
        if row is None:
            findings.append(
                VerificationFinding(
                    finding_id=f"vf_ecm_{run_prefix}",
                    verification_run_id=verification_run.verification_run_id,
                    finding_type=VerificationFindingType.citation_missing,
                    severity=FindingSeverity.error,
                    subject_type="citation_map",
                    subject_ref=f"auto:{rv_id}",
                    message="Citation map artifact is missing.",
                    confidence=0.9,
                    created_at=datetime.now(UTC),
                )
            )
            return
        citation_content = row["content_json"] or row["content_text"] or ""
        try:
            citation_data = json.loads(citation_content) if citation_content else {}
        except (json.JSONDecodeError, TypeError):
            citation_data = {}
        citation_count = (
            citation_data.get("citation_count")
            if isinstance(citation_data, dict) else len(citation_data)
        )
        if not citation_count:
            findings.append(
                VerificationFinding(
                    finding_id=f"vf_ecm_{run_prefix}",
                    verification_run_id=verification_run.verification_run_id,
                    finding_type=VerificationFindingType.citation_missing,
                    severity=FindingSeverity.error,
                    subject_type="citation_map",
                    subject_ref=f"auto:{rv_id}",
                    message="Citation map is empty.",
                    confidence=0.9,
                    created_at=datetime.now(UTC),
                )
            )

    def _check_external_evidence_in_workspace_only(
        self,
        findings: list[VerificationFinding],
        verification_run: VerificationRun,
        evidence_entries: list[dict[str, Any]],
        run_prefix: str,
        rv_id: str,
    ) -> None:
        rv_repo = ReportVersionRepository(self._db_path)
        rv = rv_repo.get(rv_id)
        if rv is None:
            return
        workspace_only = self._is_report_workspace_only(rv)
        if not workspace_only:
            return
        has_external = self._has_external_evidence(evidence_entries, rv)
        if has_external:
            findings.append(
                VerificationFinding(
                    finding_id=f"vf_eew_{run_prefix}",
                    verification_run_id=verification_run.verification_run_id,
                    finding_type=VerificationFindingType.source_constraint_violation,
                    severity=FindingSeverity.error,
                    subject_type="evidence",
                    subject_ref=f"auto:{rv_id}",
                    message="External evidence detected in workspace_only report.",
                    confidence=0.85,
                    created_at=datetime.now(UTC),
                )
            )

    def _is_report_workspace_only(self, rv) -> bool:
        run_repo = ResearchRunRepository(self._db_path)
        root_run = run_repo.get(rv.root_run_id)
        if root_run is None:
            return False
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """SELECT source_scope_json, source_policy_json FROM research_input_snapshots
                   WHERE snapshot_id = ?""",
                (root_run.snapshot_id,),
            ).fetchone()
        if row is None:
            return False
        # Prefer new source_policy_json
        if row["source_policy_json"]:
            try:
                sp = json.loads(row["source_policy_json"])
                return sp.get("retrieval_mode") == "workspace_only"
            except (json.JSONDecodeError, TypeError):
                pass
        # Fall back to old source_scope_json
        try:
            source_scope = json.loads(row["source_scope_json"])
        except (json.JSONDecodeError, TypeError):
            return False
        return source_scope.get("mode") == "workspace_only"

    def _has_external_evidence(
        self,
        evidence_entries: list[dict[str, Any]],
        rv,
    ) -> bool:
        for entry in evidence_entries:
            if entry.get("is_external_source"):
                return True
        rv_source_repo = ReportVersionSourceRepository(self._db_path)
        attempt_repo = ResearchAttemptRepository(self._db_path)
        sources = rv_source_repo.list_by_report_version(rv.report_version_id)
        for src in sources:
            if not src.include_evidence:
                continue
            attempt = attempt_repo.get(src.attempt_id)
            if attempt is None:
                continue
            evidence_db_path = attempt.evidence_store_path
            if not evidence_db_path:
                continue
            try:
                conn = sqlite3.connect(evidence_db_path)
                row = conn.execute(
                    "SELECT 1 FROM evidence WHERE is_external_source = 1 LIMIT 1"
                ).fetchone()
                conn.close()
                if row:
                    return True
            except Exception:
                logger.warning(
                    "Failed to check evidence db %s for external sources",
                    evidence_db_path,
                    exc_info=True,
                )
                continue
        return False

    def _check_missing_child_citation(
        self,
        findings: list[VerificationFinding],
        verification_run: VerificationRun,
        run_prefix: str,
        rv_id: str,
    ) -> None:
        rv_source_repo = ReportVersionSourceRepository(self._db_path)
        sources = rv_source_repo.list_by_report_version(rv_id)
        child_run_ids = {
            src.research_run_id for src in sources
            if src.source_role.value != "root"
        }
        if not child_run_ids:
            return
        citation_map = self._fetch_citation_map_dict(rv_id)
        if isinstance(citation_map, dict) and "citations" in citation_map:
            # New CompositeCitationMap format
            child_citation_count = citation_map.get("child_citation_count", 0)
            citation_list = citation_map.get("citations", [])
            cited_run_ids: set[str] = set()
            for citation_value in citation_list:
                if isinstance(citation_value, dict):
                    # Check source_run_role
                    role = citation_value.get("source_run_role", "")
                    ref = citation_value.get("global_evidence_ref", "")
                    if role == "child":
                        cited_run_ids.add(ref)
                elif isinstance(citation_value, str):
                    cited_run_ids.add(citation_value)
            has_child_citation = child_citation_count > 0 or len(cited_run_ids) > 0
        else:
            # Legacy dict format
            cited_run_ids = set()
            for citation_value in citation_map.values():
                if isinstance(citation_value, dict):
                    run_id = citation_value.get("research_run_id") or citation_value.get("run_id") or ""
                elif isinstance(citation_value, str):
                    run_id = citation_value
                else:
                    run_id = ""
                if run_id:
                    cited_run_ids.add(str(run_id))
            has_child_citation = bool(child_run_ids & cited_run_ids)
        if not has_child_citation:
            findings.append(
                VerificationFinding(
                    finding_id=f"vf_mcc_{run_prefix}",
                    verification_run_id=verification_run.verification_run_id,
                    finding_type=VerificationFindingType.citation_missing,
                    severity=FindingSeverity.warning,
                    subject_type="citation_map",
                    subject_ref=f"auto:{rv_id}",
                    message="Child run sources present but not referenced in citation map.",
                    confidence=0.75,
                    created_at=datetime.now(UTC),
                )
            )

    def _fetch_citation_map_dict(self, rv_id: str) -> dict:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """SELECT content_json, content_text FROM report_version_artifacts
                   WHERE report_version_id = ? AND artifact_type = 'citation_map'
                   ORDER BY created_at DESC LIMIT 1""",
                (rv_id,),
            ).fetchone()
        if row is None:
            return {}
        content = row["content_json"] or row["content_text"] or ""
        try:
            return json.loads(content)
        except (json.JSONDecodeError, TypeError):
            return {}

    def _run_semantic_lite(
        self,
        verification_run: VerificationRun,
        report_content: str,
        evidence_entries: list[dict[str, Any]],
    ) -> VerifierLiteResult:
        findings: list[VerificationFinding] = []

        evidence_ids = {e.get("evidence_id", "") for e in evidence_entries}
        if len(evidence_ids) < 3:
            findings.append(
                VerificationFinding(
                    finding_id=f"vf_lowe_{verification_run.verification_run_id[:8]}",
                    verification_run_id=verification_run.verification_run_id,
                    finding_type=VerificationFindingType.weak_coverage,
                    severity=FindingSeverity.warning,
                    subject_type="evidence",
                    subject_ref=f"auto:{verification_run.report_version_id}",
                    message="Low evidence count detected for semantic verification.",
                    confidence=0.4,
                    created_at=datetime.now(UTC),
                )
            )

        return VerifierLiteResult(
            verification_run_id=verification_run.verification_run_id,
            report_version_id=verification_run.report_version_id,
            status=VerificationRunStatus.completed,
            summary_json=None,
            findings=findings,
        )
