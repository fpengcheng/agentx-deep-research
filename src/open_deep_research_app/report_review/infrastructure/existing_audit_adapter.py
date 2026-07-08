"""Existing audit adapter for report_review verifier."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from open_deep_research_app.report_review.infrastructure.repositories import (
    ReportVersionRepository,
)
from open_deep_research_app.research_runs.infrastructure.repositories import (
    ResearchAttemptRepository,
    ResearchRunRepository,
)

logger = logging.getLogger(__name__)

VERDICT_TO_FINDING_TYPE = {
    "unsupported": "unsupported_claim",
    "weakly_supported": "weak_claim_support",
    "contradicted": "contradiction",
    "refuted": "contradiction",
}

VERDICT_SEVERITY = {
    "unsupported": "error",
    "weakly_supported": "warning",
    "contradicted": "critical",
    "refuted": "critical",
}


class ExistingAuditAdapter:
    def __init__(self, db_path=None):
        self._db_path = db_path

    def load_audit_findings(
        self,
        report_version_id: str,
    ) -> list[dict[str, Any]]:
        audit = self._load_red_blue_audit(report_version_id)
        if not audit:
            return []

        findings: list[dict[str, Any]] = []
        for index, claim_audit in enumerate(audit.get("claim_audits") or [], start=1):
            if not isinstance(claim_audit, dict):
                continue
            red_verdict = claim_audit.get("red_verdict")
            if not isinstance(red_verdict, dict):
                continue
            verdict = str(red_verdict.get("verdict") or "").strip().lower()
            finding_type = VERDICT_TO_FINDING_TYPE.get(verdict)
            if finding_type is None:
                continue
            claim = claim_audit.get("claim")
            claim_id = ""
            claim_text = ""
            coverage_ids: list[str] = []
            citation_refs: list[str] = []
            if isinstance(claim, dict):
                claim_id = str(claim.get("claim_id") or "")
                claim_text = str(claim.get("claim_text") or "")
                coverage_ids = [
                    str(item)
                    for item in claim.get("coverage_ids", []) or []
                    if item is not None
                ]
                citation_refs = [
                    str(item)
                    for item in claim.get("citation_markers", []) or []
                    if item is not None
                ]
            binding = claim_audit.get("binding")
            evidence_refs = self._evidence_refs(binding)
            revision_action = claim_audit.get("revision_action")

            findings.append(
                {
                    "finding_type": finding_type,
                    "severity": VERDICT_SEVERITY.get(verdict, "warning"),
                    "subject_type": "claim",
                    "subject_ref": claim_id or f"claim:{index}",
                    "message": str(
                        red_verdict.get("reason")
                        or claim_text
                        or f"Core Red-Blue verdict: {verdict}"
                    ),
                    "confidence": float(red_verdict.get("confidence") or 0.5),
                    "coverage_ids": coverage_ids,
                    "citation_refs": citation_refs,
                    "evidence_refs": evidence_refs,
                    "suggested_action": revision_action
                    if isinstance(revision_action, dict)
                    else None,
                    "metadata": {
                        "source": "core_red_blue_audit",
                        "red_blue_mode": audit.get("red_blue_mode"),
                        "run_id": audit.get("run_id"),
                        "claim_text": claim_text,
                        "verdict": verdict,
                        "issue_type": red_verdict.get("issue_type"),
                        "active_search_used": claim_audit.get("active_search_used"),
                        "iterative_retrieval_events": claim_audit.get(
                            "iterative_retrieval_events"
                        ),
                    },
                }
            )
        return findings

    def find_prior_verifications(
        self,
        report_version_id: str,
        verifier_mode: str,
    ) -> list[dict[str, Any]]:
        return self.load_audit_findings(report_version_id)

    def load_audit_summary(self, report_version_id: str) -> dict[str, Any] | None:
        audit = self._load_red_blue_audit(report_version_id)
        if not audit:
            return None
        return {
            "source": "core_red_blue_audit",
            "schema_version": audit.get("schema_version"),
            "pipeline_version": audit.get("pipeline_version"),
            "run_id": audit.get("run_id"),
            "red_blue_mode": audit.get("red_blue_mode"),
            "status": audit.get("status"),
            "summary": audit.get("summary") or {},
            "claim_binding_summary": audit.get("claim_binding_summary") or {},
            "claim_audit_count": len(audit.get("claim_audits") or []),
        }

    def _load_red_blue_audit(self, report_version_id: str) -> dict[str, Any] | None:
        report = ReportVersionRepository(self._db_path).get(report_version_id)
        if report is None:
            return None
        root_run = ResearchRunRepository(self._db_path).get(report.root_run_id)
        if root_run is None or not root_run.current_attempt_id:
            return None
        attempt = ResearchAttemptRepository(self._db_path).get(root_run.current_attempt_id)
        if attempt is None or not attempt.trace_dir:
            return None
        path = Path(attempt.trace_dir) / "red_blue_audit.json"
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            logger.info("Core Red-Blue audit not found at %s", path)
            return None
        except json.JSONDecodeError:
            logger.warning("Invalid core Red-Blue audit JSON at %s", path, exc_info=True)
            return None
        return payload if isinstance(payload, dict) else None

    @staticmethod
    def _evidence_refs(binding: Any) -> list[str]:
        if not isinstance(binding, dict):
            return []
        refs: list[str] = []
        for item in binding.get("bound_evidence") or []:
            if not isinstance(item, dict):
                continue
            evidence_id = item.get("evidence_id") or item.get("chunk_id")
            if evidence_id:
                refs.append(str(evidence_id))
        return refs
