"""Report generation service for report_review context."""

from __future__ import annotations

import json
import logging
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from open_deep_research_app.core.errors import AppError
from open_deep_research_app.deep_research_contracts.application.artifact_contract_service import (
    ArtifactContractService,
)
from open_deep_research_app.deep_research_contracts.application.baseline_snapshot_service import (
    BaselineSnapshotService,
)
from open_deep_research_app.deep_research_contracts.application.citation_graph_builder import (
    CitationGraphBuilder,
)
from open_deep_research_app.deep_research_contracts.application.claim_graph_builder import (
    ClaimGraphBuilder,
)
from open_deep_research_app.model_routes.workspace import resolve_workspace_model_route
from open_deep_research_app.report_review.domain.errors import (
    REPORT_GENERATION_FAILED,
    REPORT_VERSION_NOT_FOUND,
)
from open_deep_research_app.report_review.domain.models import (
    CompositeCitationMap,
    CompositeReportCitation,
    ReportVersion,
)
from open_deep_research_app.report_review.infrastructure.composite_report_writer_adapter import (
    CompositeReportWriterAdapter,
)
from open_deep_research_app.report_review.infrastructure.repositories import (
    ReportVersionArtifactRepository,
    ReportVersionRepository,
    ReportVersionSourceRepository,
)
from open_deep_research_app.research_runs.infrastructure.repositories import (
    ResearchArtifactRepository,
    ResearchAttemptRepository,
)

logger = logging.getLogger(__name__)


class ReportGenerationService:
    def __init__(
        self,
        rv_repo: ReportVersionRepository,
        writer_adapter: CompositeReportWriterAdapter,
        rv_source_repo: ReportVersionSourceRepository | None = None,
        rv_artifact_repo: ReportVersionArtifactRepository | None = None,
        attempt_repo: ResearchAttemptRepository | None = None,
        artifact_repo: ResearchArtifactRepository | None = None,
        db_path: str | Path | None = None,
    ):
        inferred_db_path = (
            db_path if db_path is not None else getattr(rv_repo, "_db_path", None)
        )
        self._rv_repo = rv_repo
        self._writer_adapter = writer_adapter
        self._db_path = inferred_db_path
        self._rv_source_repo = rv_source_repo or ReportVersionSourceRepository(inferred_db_path)
        self._rv_artifact_repo = rv_artifact_repo or ReportVersionArtifactRepository(inferred_db_path)
        self._attempt_repo = attempt_repo or ResearchAttemptRepository(inferred_db_path)
        self._artifact_repo = artifact_repo or ResearchArtifactRepository(inferred_db_path)
        self._artifact_contract_service = ArtifactContractService(inferred_db_path)
        self._baseline_snapshot_service = BaselineSnapshotService(inferred_db_path)
        self._claim_graph_builder = ClaimGraphBuilder(inferred_db_path)
        self._citation_graph_builder = CitationGraphBuilder(inferred_db_path)

    async def generate_report(
        self,
        report_version_id: str,
    ) -> ReportVersion:
        rv = self._rv_repo.get(report_version_id)
        if rv is None:
            raise AppError(
                code=REPORT_VERSION_NOT_FOUND,
                message="Report version not found.",
                status_code=404,
            )

        try:
            return await self._materialize_report(report_version_id)
        except Exception as exc:
            logger.exception("Report generation failed for %s", report_version_id)
            self._rv_repo.mark_failed(
                report_version_id=report_version_id,
                error_code=REPORT_GENERATION_FAILED,
                error_message=str(exc),
            )
            raise AppError(
                code=REPORT_GENERATION_FAILED,
                message=f"Report generation failed: {exc}",
                status_code=500,
            ) from exc

    async def _materialize_report(
        self,
        report_version_id: str,
    ) -> ReportVersion:
        rv = self._rv_repo.get(report_version_id)
        if rv is None:
            raise AppError(
                code=REPORT_VERSION_NOT_FOUND,
                message="Report version not found.",
                status_code=404,
            )

        composite_coverage = self._build_composite_coverage(report_version_id)
        coverage_artifact = self._writer_adapter.save_artifact(
            report_version_id=report_version_id,
            artifact_type="composite_coverage",
            content=composite_coverage,
        )

        evidence_index = self._build_composite_evidence_index(report_version_id)
        evidence_artifact = self._writer_adapter.save_artifact(
            report_version_id=report_version_id,
            artifact_type="evidence_index",
            content=evidence_index,
        )

        content = self._read_root_run_final_report(rv)
        if not content:
            content = await self._build_report_content(rv)
        final_report_artifact = self._writer_adapter.write_report_artifact(
            report_version_id=report_version_id,
            content_text=content,
        )

        citation_map = self._build_citation_map(report_version_id, content)
        citation_map_artifact = self._writer_adapter.save_artifact(
            report_version_id=report_version_id,
            artifact_type="citation_map",
            content=citation_map.model_dump(mode="json"),
        )
        contract = self._build_agentx_contract(rv)
        if contract:
            self._writer_adapter.save_artifact(
                report_version_id=report_version_id,
                artifact_type="agentx_contract",
                content=contract,
            )

        completed_at = datetime.now(UTC).isoformat()
        content_hash = final_report_artifact.checksum or ""

        self._rv_repo.mark_completed(
            report_version_id=report_version_id,
            completed_at=completed_at,
            report_checksum=content_hash,
            final_report_artifact_id=final_report_artifact.artifact_id,
            composite_coverage_artifact_id=coverage_artifact.artifact_id,
            evidence_index_artifact_id=evidence_artifact.artifact_id,
            citation_map_artifact_id=citation_map_artifact.artifact_id,
        )

        try:
            self._build_deep_research_contracts(rv)
        except Exception:
            logger.warning(
                "Failed to build deep research contracts for report %s",
                report_version_id,
                exc_info=True,
            )

        return self._rv_repo.get(report_version_id)

    def _build_deep_research_contracts(self, rv: ReportVersion) -> None:
        sources = self._rv_source_repo.list_by_report_version(rv.report_version_id)
        attempts = [
            attempt
            for src in sources
            for attempt in [self._attempt_repo.get(src.attempt_id)]
            if attempt is not None
        ]
        if attempts:
            attempt = sorted(
                attempts,
                key=lambda item: item.attempt_number,
                reverse=True,
            )[0]
            self._artifact_contract_service.build_for_run(
                workspace_id=rv.workspace_id,
                research_run_id=rv.root_run_id,
                attempt_id=attempt.attempt_id,
                trace_dir=attempt.trace_dir,
                artifact_dir=attempt.artifact_dir,
                report_version_id=rv.report_version_id,
            )
        self._baseline_snapshot_service.build_for_report(rv.report_version_id)
        self._claim_graph_builder.build_for_report(rv.report_version_id)
        self._citation_graph_builder.build_for_report(rv.report_version_id)

    def _build_agentx_contract(self, rv: ReportVersion) -> dict[str, Any]:
        attempts = [
            attempt
            for src in self._rv_source_repo.list_by_report_version(
                rv.report_version_id
            )
            if src.research_run_id == rv.root_run_id
            for attempt in [self._attempt_repo.get(src.attempt_id)]
            if attempt is not None
        ]
        if not attempts:
            return {}
        attempt = sorted(
            attempts,
            key=lambda item: item.attempt_number,
            reverse=True,
        )[0]
        trace_dir = Path(attempt.trace_dir) if attempt.trace_dir else None
        artifact_dir = Path(attempt.artifact_dir) if attempt.artifact_dir else None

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

        resolved_payload = read_json("resolved_model_matrix.json") or {}
        resolved_model_matrix = resolved_payload.get("resolved_model_matrix")
        run_manifest = read_json("run_manifest.json") or {}
        canonical_effective_config = read_json("canonical_effective_config.json")
        if canonical_effective_config is None:
            manifest_config = run_manifest.get("canonical_effective_config")
            if isinstance(manifest_config, dict):
                canonical_effective_config = manifest_config
            else:
                config_snapshot = run_manifest.get("config_snapshot")
                canonical_effective_config = (
                    config_snapshot if isinstance(config_snapshot, dict) else {}
                )
        if not resolved_model_matrix:
            manifest_matrix = run_manifest.get("resolved_model_matrix")
            if isinstance(manifest_matrix, dict):
                resolved_model_matrix = manifest_matrix
        return {
            "schema_version": "agentx_report_contract_v1",
            "report_version_id": rv.report_version_id,
            "root_run_id": rv.root_run_id,
            "attempt_id": attempt.attempt_id,
            "canonical_effective_config": canonical_effective_config or {},
            "resolved_model_matrix": resolved_model_matrix or {},
            "run_manifest": {
                key: run_manifest.get(key)
                for key in (
                    "schema_version",
                    "run_id",
                    "rag_profile",
                    "red_blue_mode",
                    "agentx_capability_version",
                )
                if key in run_manifest
            },
        }

    def _build_composite_coverage(
        self,
        report_version_id: str,
    ) -> dict[str, Any]:
        sources = self._rv_source_repo.list_by_report_version(report_version_id)

        coverage_status: dict[str, dict[str, Any]] = {}
        dependency_graph: dict[str, Any] = {}

        for src in sources:
            if not src.include_trace:
                continue

            attempt = self._attempt_repo.get(src.attempt_id)
            if attempt is None:
                continue

            artifacts = self._artifact_repo.list_by_run(src.research_run_id)
            for artifact in artifacts:
                if (
                    artifact.attempt_id != src.attempt_id
                    or artifact.artifact_type.value != "coverage_trace"
                ):
                    continue
                if artifact.content_json:
                    try:
                        trace_data = json.loads(artifact.content_json)
                    except (json.JSONDecodeError, TypeError):
                        continue
                    items = trace_data.get("items") or []
                    if isinstance(items, list):
                        for item in items:
                            cov_id = item.get("coverage_item_id") or item.get(
                                "coverage_id", ""
                            )
                            if not cov_id:
                                continue
                            item_status = item.get("status", "pending")
                            evidence_count = item.get("evidence_count", 0)
                            if cov_id not in coverage_status:
                                coverage_status[cov_id] = {
                                    "coverage_item_id": cov_id,
                                    "item_key": item.get("item_key", cov_id),
                                    "title": item.get("title", ""),
                                    "description": item.get("description", ""),
                                    "category": item.get("category", "general"),
                                    "priority": item.get("priority", "medium"),
                                    "status": "pending",
                                    "evidence_count": 0,
                                    "source_run_ids": [],
                                    "parent_item_keys": item.get(
                                        "dependencies", []
                                    ),
                                }
                            entry = coverage_status[cov_id]
                            entry["source_run_ids"].append(src.research_run_id)
                            entry["evidence_count"] = max(
                                entry["evidence_count"], evidence_count
                            )
                            effective = entry["status"]
                            if item_status == "covered" and effective != "covered":
                                entry["status"] = "covered"
                            elif (
                                item_status == "weak"
                                and effective not in ("covered",)
                            ):
                                entry["status"] = "weak"
                            elif (
                                item_status == "contradicted"
                                and effective not in ("covered", "weak")
                            ):
                                entry["status"] = "contradicted"
                            elif (
                                item_status == "missing"
                                and effective == "pending"
                            ):
                                entry["status"] = "missing"

        items = list(coverage_status.values())
        covered = sum(1 for i in items if i["status"] == "covered")
        weak = sum(1 for i in items if i["status"] == "weak")
        missing = sum(1 for i in items if i["status"] == "missing")
        pending = sum(1 for i in items if i["status"] == "pending")
        coverage_summary = {
            "total": len(items),
            "covered": covered,
            "weak": weak,
            "missing": missing,
            "pending": pending,
            "coverage_ratio": round(covered / max(len(items), 1), 3),
        }

        return {
            "report_version_id": report_version_id,
            "composite_coverage_artifact_id": None,
            "items": items,
            "dependency_graph": dependency_graph,
            "coverage_summary": coverage_summary,
        }

    def _build_composite_evidence_index(
        self,
        report_version_id: str,
    ) -> dict[str, Any]:
        sources = self._rv_source_repo.list_by_report_version(report_version_id)

        entries: list[dict[str, Any]] = []
        canonical_id_map: dict[str, str] = {}
        excluded_external: list[dict[str, Any]] = []

        workspace_only = self._is_workspace_only_report(report_version_id)

        for src in sources:
            if not src.include_evidence:
                continue

            attempt = self._attempt_repo.get(src.attempt_id)
            if attempt is None:
                continue

            evidence_db_path = attempt.evidence_store_path
            if not evidence_db_path:
                continue

            try:
                conn = sqlite3.connect(evidence_db_path)
                conn.row_factory = sqlite3.Row
                rows = conn.execute(
                    "SELECT * FROM evidence ORDER BY id ASC"
                ).fetchall()
                conn.close()
            except Exception:
                logger.warning(
                    "Failed to read evidence db %s for run %s",
                    evidence_db_path,
                    src.research_run_id,
                    exc_info=True,
                )
                continue

            for row in rows:
                row_keys = row.keys()
                evidence_id = str(row["id"])
                metadata_raw = row["metadata"] if "metadata" in row_keys else None
                metadata: dict[str, Any] = {}
                if metadata_raw:
                    try:
                        metadata = json.loads(metadata_raw) if isinstance(metadata_raw, str) else dict(metadata_raw)
                    except (json.JSONDecodeError, TypeError):
                        metadata = {}

                citation_anchor = metadata.get("citation_anchor")
                if not isinstance(citation_anchor, dict):
                    citation_anchor = {}
                chunk_id = str(
                    row["chunk_id"]
                    if "chunk_id" in row_keys and row["chunk_id"]
                    else metadata.get("chunk_id")
                    or metadata.get("citation_chunk_id")
                    or citation_anchor.get("chunk_id")
                    or ""
                ).strip()
                text_snapshot = (
                    str(row["chunk_text"] if "chunk_text" in row_keys
                        else row["summary"] if "summary" in row_keys else "")
                )
                global_ref = (
                    f"evref://{src.research_run_id}/{src.attempt_id}/{evidence_id}"
                )
                canonical_id_map[global_ref] = evidence_id

                search_provider = str(row["search_provider"]) if "search_provider" in row_keys else "unknown"
                is_external = int(row["is_external_source"]) if "is_external_source" in row_keys else 0

                origin = metadata.get("origin", "")
                source_family = metadata.get("source_family", "")
                document_id = str(
                    row["document_id"]
                    if "document_id" in row_keys and row["document_id"]
                    else metadata.get("document_id")
                    or citation_anchor.get("document_id")
                    or ""
                ).strip()
                workspace_source_id = metadata.get("workspace_source_id", "")
                source_url = str(row["source_url"] if "source_url" in row_keys else "").strip()
                title = str(row["title"] if "title" in row_keys else "").strip()
                coverage_ids = metadata.get("coverage_ids")
                if not isinstance(coverage_ids, list):
                    coverage_ids = []
                selected_for_writer = bool(
                    row["selected_for_writer"]
                    if "selected_for_writer" in row_keys
                    else metadata.get("selected_for_writer", False)
                )
                citation_safe = metadata.get("citation_safe")
                if citation_safe is None:
                    citation_safe = bool(chunk_id)
                claim_bindable = metadata.get("claim_bindable")
                if claim_bindable is None:
                    claim_bindable = bool(chunk_id) or not bool(is_external)
                source_refs = []
                if source_url or title or document_id:
                    source_refs.append(
                        {
                            "url": source_url or citation_anchor.get("url"),
                            "title": title or citation_anchor.get("title"),
                            "source_family": source_family,
                            "source_type": source_family or search_provider,
                            "provider": search_provider,
                            "document_id": document_id,
                            "workspace_source_id": workspace_source_id,
                        }
                    )

                entry = {
                    "evidence_id": evidence_id,
                    "global_ref": global_ref,
                    "global_evidence_ref": global_ref,
                    "source_run_id": src.research_run_id,
                    "attempt_id": src.attempt_id,
                    "chunk_id": chunk_id,
                    "document_id": document_id,
                    "text_snapshot": text_snapshot[:500],
                    "score": 0.0,
                    "citation_index": None,
                    "coverage_item_keys": [str(item) for item in coverage_ids if str(item)],
                    "search_provider": search_provider,
                    "is_external_source": is_external,
                    "origin": origin,
                    "source_family": source_family,
                    "workspace_source_id": workspace_source_id,
                    "title": title,
                    "source_url": source_url,
                    "source_refs": source_refs,
                    "citation_anchor": citation_anchor,
                    "selected_for_writer": selected_for_writer,
                    "citation_safe": bool(citation_safe),
                    "claim_bindable": bool(claim_bindable),
                    "selected_stage": str(row["selected_stage"] if "selected_stage" in row_keys else ""),
                    "evidence_quality": str(row["evidence_quality"] if "evidence_quality" in row_keys else ""),
                    "retrieval_status": str(row["retrieval_status"] if "retrieval_status" in row_keys else ""),
                }

                if workspace_only and is_external:
                    excluded_external.append({
                        "evidence_id": evidence_id,
                        "source_run_id": src.research_run_id,
                        "search_provider": search_provider,
                    })
                    logger.warning(
                        "source_policy_violation: excluding external evidence %s from workspace_only composite index (provider=%s)",
                        evidence_id,
                        search_provider,
                    )
                    continue

                entries.append(entry)

        if excluded_external:
            logger.warning(
                "source_policy_violation summary: %d external evidence entries excluded from workspace_only composite index",
                len(excluded_external),
            )

        return {
            "report_version_id": report_version_id,
            "evidence_index_artifact_id": None,
            "entries": entries,
            "canonical_id_map": canonical_id_map,
            "excluded_external_count": len(excluded_external),
        }

    def _is_workspace_only_report(self, report_version_id: str) -> bool:
        """Determine if a report version should be treated as workspace_only."""
        try:
            from open_deep_research_app.db.app_db import get_connection
            conn = get_connection(self._db_path)
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                """SELECT rr.snapshot_id
                   FROM report_versions rv
                   JOIN research_runs rr ON rr.research_run_id = rv.root_run_id
                   WHERE rv.report_version_id = ?""",
                (report_version_id,),
            ).fetchone()
            conn.close()
            if row is None:
                return False
            snapshot_id = row["snapshot_id"]
            conn2 = get_connection(self._db_path)
            conn2.row_factory = sqlite3.Row
            snap_row = conn2.execute(
                "SELECT source_scope_json, source_policy_json FROM research_input_snapshots WHERE snapshot_id = ?",
                (snapshot_id,),
            ).fetchone()
            conn2.close()
            if snap_row is None:
                return False
            source_policy_json = snap_row["source_policy_json"]
            if source_policy_json:
                sp = json.loads(source_policy_json)
                return sp.get("retrieval_mode") == "workspace_only"
            source_scope = json.loads(snap_row["source_scope_json"])
            return source_scope.get("mode") == "workspace_only"  # backward compat
        except Exception as exc:
            logger.debug("Failed to determine workspace_only for report %s: %s", report_version_id, exc)
            return False

    def _get_artifact(self, report_version_id: str, artifact_type: str) -> Any | None:
        artifacts = self._rv_artifact_repo.list_by_report_version(report_version_id)
        for a in artifacts:
            if a.artifact_type == artifact_type:
                return a
        return None

    def _read_root_run_final_report(self, rv: ReportVersion) -> str | None:
        """Prefer the completed AgentX run report over regenerating a lighter report."""
        artifacts = self._artifact_repo.list_by_run(rv.root_run_id)
        candidates = []
        if rv.root_run_id:
            root_sources = [
                src
                for src in self._rv_source_repo.list_by_report_version(
                    rv.report_version_id
                )
                if src.research_run_id == rv.root_run_id
            ]
            root_attempt_ids = {src.attempt_id for src in root_sources if src.attempt_id}
        else:
            root_attempt_ids = set()

        for artifact in artifacts:
            if artifact.artifact_type.value != "final_report":
                continue
            score = 1 if artifact.attempt_id in root_attempt_ids else 0
            candidates.append((score, artifact.created_at, artifact))

        for _score, _created_at, artifact in sorted(
            candidates, key=lambda item: (item[0], item[1]), reverse=True
        ):
            if artifact.content_text:
                return artifact.content_text
            if artifact.file_path:
                try:
                    path = Path(artifact.file_path)
                    if path.exists():
                        text = path.read_text(encoding="utf-8")
                        if text.strip():
                            return text
                except OSError:
                    logger.warning(
                        "Failed to read root run final_report artifact %s",
                        artifact.artifact_id,
                        exc_info=True,
                    )
        return None

    def _build_citation_map(
        self, report_version_id: str, report_text: str
    ) -> CompositeCitationMap:
        """Build citation map from report text and evidence index."""
        import re

        artifacts = self._rv_artifact_repo.list_by_report_version(report_version_id)

        # Determine root run (parent) from report version sources
        sources = self._rv_source_repo.list_by_report_version(report_version_id)
        root_run_id = ""
        child_run_ids: set[str] = set()
        for src in sources:
            if src.source_role.value == "parent" or not root_run_id:
                root_run_id = src.research_run_id
            else:
                child_run_ids.add(src.research_run_id)

        # Load evidence index to resolve refs
        evidence_index: dict[str, dict] = {}
        for a in artifacts:
            if a.artifact_type == "evidence_index" and a.content_json:
                try:
                    data = json.loads(a.content_json)
                    for entry in data.get("entries", []):
                        ref = entry.get("global_ref", "") or entry.get("evidence_id", "")
                        if ref:
                            evidence_index[ref] = entry
                except (json.JSONDecodeError, TypeError):
                    pass

        def _role(entry: dict | None) -> str:
            if not entry:
                return "parent"
            rid = entry.get("source_run_id", "")
            if child_run_ids and rid in child_run_ids:
                return "child"
            return "parent"

        def _is_formal_citation_entry(entry: dict | None) -> bool:
            if not entry:
                return False
            if entry.get("citation_safe") is False:
                return False
            if entry.get("claim_bindable") is False:
                return False
            return bool(entry.get("chunk_id") or entry.get("document_id"))

        # Extract citation refs from report text
        citations: list[CompositeReportCitation] = []
        seen_refs: set[str] = set()
        evref_pattern = re.compile(r"evref://([^\s\]\)\"]+)")
        for ref_suffix in evref_pattern.findall(report_text):
            full_ref = f"evref://{ref_suffix}"
            if full_ref in seen_refs:
                continue
            entry = evidence_index.get(full_ref, {})
            if not _is_formal_citation_entry(entry):
                continue
            seen_refs.add(full_ref)
            citations.append(CompositeReportCitation(
                marker=f"[C{len(citations)+1}]",
                global_evidence_ref=full_ref,
                coverage_id=entry.get("coverage_item_keys", [None])[0] if entry.get("coverage_item_keys") else None,
                source_run_role=_role(entry),
            ))

        # If no evref:// found in text, build from evidence index (best-effort)
        if not citations:
            for ref, entry in evidence_index.items():
                if len(citations) >= 30:
                    break
                if not _is_formal_citation_entry(entry):
                    continue
                citations.append(CompositeReportCitation(
                    marker=f"[C{len(citations)+1}]",
                    global_evidence_ref=ref,
                    coverage_id=entry.get("coverage_item_keys", [None])[0] if entry.get("coverage_item_keys") else None,
                    source_run_role=_role(entry),
                ))

        parent_count = sum(1 for c in citations if c.source_run_role == "parent")
        child_count = sum(1 for c in citations if c.source_run_role == "child")

        return CompositeCitationMap(
            report_version_id=report_version_id,
            citations=citations,
            citation_count=len(citations),
            parent_citation_count=parent_count,
            child_citation_count=child_count,
            unresolved_count=0,
        )

    def _parse_writer_output(self, raw: str) -> str:
        """Parse potentially JSON-wrapped Writer output into clean report text."""
        import re
        text = raw.strip()

        # Handle markdown code-block-wrapped JSON
        m = re.search(r"```(?:json)?\s*\n?(.*?)\n?```", text, re.DOTALL)
        json_text = None
        if m:
            json_text = m.group(1).strip()
            # Extract what follows the code block too
            after = text[m.end():].strip()
            if after:
                return after
        elif text.startswith("{"):
            json_text = text

        if json_text:
            try:
                data = json.loads(json_text)
                if isinstance(data, dict):
                    # Try common report field names
                    for key in ("report", "answer", "content", "final_report"):
                        val = data.get(key, "")
                        if isinstance(val, str) and len(val) > 200:
                            return val
                    # Try overview.summary or reconstruct from sections
                    overview = data.get("overview", {})
                    if isinstance(overview, dict):
                        summary = overview.get("summary", "")
                        if summary:
                            return summary
            except (json.JSONDecodeError, TypeError):
                pass

        return text

    async def _build_report_content(self, rv: ReportVersion) -> str:
        """Generate V2 composite report using Phase 5 standalone Writer."""
        evidence_artifact = self._get_artifact(rv.report_version_id, "evidence_index")
        _coverage_artifact = self._get_artifact(rv.report_version_id, "composite_coverage")

        if evidence_artifact is None:
            return f"# Report v{rv.version_number}\n\nEvidence index not yet available.\n"

        evidence_data = json.loads(evidence_artifact.content_json or "{}")
        entries = evidence_data.get("entries", [])
        if not entries:
            return (
                f"# Report v{rv.version_number}\n\n"
                "No evidence entries were available for report materialization.\n"
            )
        findings = []
        for e in entries[:80]:  # limit context
            title = e.get("title", "")
            text = e.get("text_snapshot", e.get("content", ""))[:400]
            ref = e.get("global_ref", "")
            findings.append(f"[{ref}] {title}\n{text}")

        findings_text = "\n\n".join(findings)

        try:
            from open_deep_research.configuration import Configuration
            from open_deep_research.deep_researcher import generate_final_report_standalone

            model = resolve_workspace_model_route(
                workspace_id=rv.workspace_id,
                route="final_writer",
            )
            configurable = Configuration(
                research_model=model,
                research_model_max_tokens=16000,
            )
            configurable.final_report_model = model
            configurable.final_report_max_tokens = 16000

            config = {"configurable": configurable.model_dump()}

            report = await generate_final_report_standalone(
                configurable=configurable,
                config=config,
                research_brief=f"Project analysis for root run {rv.root_run_id}",
                findings=findings_text,
            )

            result = self._parse_writer_output(str(report) if report else "")
            if len(result) > 200:
                return result
        except Exception as e:
            logger.error("V2 Writer failed: %s", e)

        # Fallback: return placeholder with evidence summary
        return f"# Report v{rv.version_number}\n\nComposite report from {len(entries)} evidence entries.\n\nEvidence source distribution:\n" + "\n".join(findings[:20])

    def read_report(self, report_version_id: str) -> str | None:
        return self._writer_adapter.read_report_content(report_version_id)
