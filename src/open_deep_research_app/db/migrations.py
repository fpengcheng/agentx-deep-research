from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.storage.paths import get_app_db_path


@dataclass(frozen=True)
class Migration:
    revision: str
    upgrade_sql: tuple[str, ...]
    downgrade_sql: tuple[str, ...] = ()


MIGRATIONS: tuple[Migration, ...] = (
    Migration(
        revision="1",
        upgrade_sql=(
            """
            CREATE TABLE IF NOT EXISTS app_metadata (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """,
        ),
        downgrade_sql=(
            "DROP TABLE IF EXISTS app_metadata",
        ),
    ),
    Migration(
        revision="2",
        upgrade_sql=(
            """
            CREATE TABLE IF NOT EXISTS workspaces (
                workspace_id TEXT PRIMARY KEY,
                slug TEXT NOT NULL UNIQUE,
                title TEXT NOT NULL,
                description TEXT NULL,
                status TEXT NOT NULL,
                active_settings_version_id TEXT NULL,
                owner_user_id TEXT NULL,
                organization_id TEXT NULL,
                visibility TEXT NOT NULL DEFAULT 'private',
                protected_at TEXT NULL,
                archived_at TEXT NULL,
                deleted_at TEXT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_workspaces_status_updated_at
            ON workspaces(status, updated_at)
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_workspaces_owner_user_id
            ON workspaces(owner_user_id)
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_workspaces_organization_id
            ON workspaces(organization_id)
            """,
            """
            CREATE TABLE IF NOT EXISTS workspace_settings_versions (
                settings_version_id TEXT PRIMARY KEY,
                workspace_id TEXT NOT NULL,
                version INTEGER NOT NULL,
                general_json TEXT NOT NULL,
                ingestion_policy_json TEXT NOT NULL,
                qa_policy_json TEXT NOT NULL,
                retrieval_policy_json TEXT NOT NULL,
                research_defaults_json TEXT NOT NULL,
                model_profile_id TEXT NULL,
                storage_policy_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                activated_at TEXT NULL,
                FOREIGN KEY(workspace_id) REFERENCES workspaces(workspace_id)
            )
            """,
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_workspace_settings_versions_unique
            ON workspace_settings_versions(workspace_id, version)
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_workspace_settings_versions_workspace
            ON workspace_settings_versions(workspace_id, activated_at)
            """,
        ),
        downgrade_sql=(
            "DROP INDEX IF EXISTS idx_workspace_settings_versions_workspace",
            "DROP INDEX IF EXISTS idx_workspace_settings_versions_unique",
            "DROP TABLE IF EXISTS workspace_settings_versions",
            "DROP INDEX IF EXISTS idx_workspaces_organization_id",
            "DROP INDEX IF EXISTS idx_workspaces_owner_user_id",
            "DROP INDEX IF EXISTS idx_workspaces_status_updated_at",
            "DROP TABLE IF EXISTS workspaces",
        ),
    ),
    Migration(
        revision="3",
        upgrade_sql=(
            """
            CREATE TABLE IF NOT EXISTS source_assets (
                asset_id TEXT PRIMARY KEY,
                source_type TEXT NOT NULL,
                content_hash TEXT NOT NULL UNIQUE,
                storage_key TEXT NOT NULL UNIQUE,
                mime_type TEXT NULL,
                size_bytes INTEGER NULL,
                original_filename TEXT NULL,
                canonical_url TEXT NULL,
                acquired_at TEXT NOT NULL,
                metadata_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS workspace_sources (
                workspace_source_id TEXT PRIMARY KEY,
                workspace_id TEXT NOT NULL,
                current_asset_id TEXT NULL,
                title TEXT NOT NULL,
                source_type TEXT NOT NULL,
                source_locator_json TEXT NOT NULL,
                ingestion_status TEXT NOT NULL,
                business_status TEXT NOT NULL,
                document_id TEXT NULL,
                chunk_count INTEGER NOT NULL DEFAULT 0,
                error_code TEXT NULL,
                error_message TEXT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(workspace_id) REFERENCES workspaces(workspace_id),
                FOREIGN KEY(current_asset_id) REFERENCES source_assets(asset_id)
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_workspace_sources_workspace
            ON workspace_sources(workspace_id, updated_at)
            """,
            """
            CREATE TABLE IF NOT EXISTS ingestion_jobs (
                ingestion_job_id TEXT PRIMARY KEY,
                workspace_source_id TEXT NOT NULL,
                asset_id TEXT NULL,
                status TEXT NOT NULL,
                current_stage TEXT NOT NULL,
                progress_current INTEGER NOT NULL DEFAULT 0,
                progress_total INTEGER NOT NULL DEFAULT 0,
                parser_version TEXT NOT NULL,
                chunker_version TEXT NOT NULL,
                embedding_profile_id TEXT NULL,
                idempotency_key TEXT NOT NULL UNIQUE,
                error_code TEXT NULL,
                error_message TEXT NULL,
                created_at TEXT NOT NULL,
                started_at TEXT NULL,
                completed_at TEXT NULL,
                FOREIGN KEY(workspace_source_id) REFERENCES workspace_sources(workspace_source_id),
                FOREIGN KEY(asset_id) REFERENCES source_assets(asset_id)
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_ingestion_jobs_workspace_source
            ON ingestion_jobs(workspace_source_id, created_at)
            """,
            """
            CREATE TABLE IF NOT EXISTS ingestion_events (
                ingestion_event_id TEXT PRIMARY KEY,
                ingestion_job_id TEXT NOT NULL,
                event_type TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(ingestion_job_id) REFERENCES ingestion_jobs(ingestion_job_id)
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_ingestion_events_job_created
            ON ingestion_events(ingestion_job_id, created_at)
            """,
            """
            CREATE TABLE IF NOT EXISTS conversations (
                conversation_id TEXT PRIMARY KEY,
                workspace_id TEXT NOT NULL,
                conversation_type TEXT NOT NULL,
                title TEXT NOT NULL,
                run_id TEXT NULL,
                report_id TEXT NULL,
                parent_conversation_id TEXT NULL,
                forked_from_message_id TEXT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(workspace_id) REFERENCES workspaces(workspace_id)
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_conversations_workspace
            ON conversations(workspace_id, updated_at)
            """,
            """
            CREATE TABLE IF NOT EXISTS messages (
                message_id TEXT PRIMARY KEY,
                conversation_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                citations_json TEXT NOT NULL,
                context_refs_json TEXT NOT NULL,
                model_metadata_json TEXT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(conversation_id) REFERENCES conversations(conversation_id)
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_messages_conversation_created
            ON messages(conversation_id, created_at)
            """,
            """
            CREATE TABLE IF NOT EXISTS conversation_attachments (
                attachment_id TEXT PRIMARY KEY,
                conversation_id TEXT NOT NULL,
                asset_id TEXT NOT NULL,
                processing_status TEXT NOT NULL,
                context_mode TEXT NOT NULL,
                expires_at TEXT NULL,
                promoted_workspace_source_id TEXT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(conversation_id) REFERENCES conversations(conversation_id),
                FOREIGN KEY(asset_id) REFERENCES source_assets(asset_id),
                FOREIGN KEY(promoted_workspace_source_id) REFERENCES workspace_sources(workspace_source_id)
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_conversation_attachments_conversation
            ON conversation_attachments(conversation_id, created_at)
            """,
        ),
        downgrade_sql=(
            "DROP INDEX IF EXISTS idx_conversation_attachments_conversation",
            "DROP TABLE IF EXISTS conversation_attachments",
            "DROP INDEX IF EXISTS idx_messages_conversation_created",
            "DROP TABLE IF EXISTS messages",
            "DROP INDEX IF EXISTS idx_conversations_workspace",
            "DROP TABLE IF EXISTS conversations",
            "DROP INDEX IF EXISTS idx_ingestion_events_job_created",
            "DROP TABLE IF EXISTS ingestion_events",
            "DROP INDEX IF EXISTS idx_ingestion_jobs_workspace_source",
            "DROP TABLE IF EXISTS ingestion_jobs",
            "DROP INDEX IF EXISTS idx_workspace_sources_workspace",
            "DROP TABLE IF EXISTS workspace_sources",
            "DROP TABLE IF EXISTS source_assets",
        ),
    ),
    Migration(
        revision="4",
        upgrade_sql=(
            """
            CREATE TABLE IF NOT EXISTS qa_runs (
                qa_run_id TEXT PRIMARY KEY,
                workspace_id TEXT NOT NULL,
                conversation_id TEXT NOT NULL,
                user_message_id TEXT NOT NULL,
                assistant_message_id TEXT,
                status TEXT NOT NULL,
                original_query TEXT NOT NULL,
                retrieval_query TEXT,
                source_scope_json TEXT NOT NULL DEFAULT '[]',
                retrieval_profile TEXT NOT NULL,
                evidence_pack_json TEXT,
                retrieval_trace_json TEXT,
                model_name TEXT,
                token_usage_json TEXT,
                latency_ms INTEGER,
                insufficient_evidence INTEGER NOT NULL DEFAULT 0,
                error_code TEXT,
                error_message TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                completed_at TEXT,
                FOREIGN KEY (workspace_id) REFERENCES workspaces(workspace_id),
                FOREIGN KEY (conversation_id) REFERENCES conversations(conversation_id),
                FOREIGN KEY (user_message_id) REFERENCES messages(message_id),
                FOREIGN KEY (assistant_message_id) REFERENCES messages(message_id)
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_qa_runs_workspace_created
            ON qa_runs(workspace_id, created_at)
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_qa_runs_conversation_created
            ON qa_runs(conversation_id, created_at)
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_qa_runs_status
            ON qa_runs(status)
            """,
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_qa_runs_user_message
            ON qa_runs(user_message_id)
            """,
            """
            CREATE TABLE IF NOT EXISTS message_citations (
                citation_id TEXT PRIMARY KEY,
                assistant_message_id TEXT NOT NULL,
                citation_index INTEGER NOT NULL,
                chunk_id TEXT NOT NULL,
                document_id TEXT NOT NULL,
                workspace_source_id TEXT NOT NULL,
                source_title TEXT,
                source_type TEXT,
                source_url TEXT,
                page_num INTEGER,
                section_title TEXT,
                text_snapshot TEXT NOT NULL,
                parent_chunk_id TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY (assistant_message_id) REFERENCES messages(message_id),
                FOREIGN KEY (workspace_source_id) REFERENCES workspace_sources(workspace_source_id),
                UNIQUE (assistant_message_id, citation_index),
                UNIQUE (assistant_message_id, chunk_id)
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_message_citations_message
            ON message_citations(assistant_message_id)
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_message_citations_chunk
            ON message_citations(chunk_id)
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_message_citations_source
            ON message_citations(workspace_source_id)
            """,
        ),
        downgrade_sql=(
            "DROP INDEX IF EXISTS idx_message_citations_source",
            "DROP INDEX IF EXISTS idx_message_citations_chunk",
            "DROP INDEX IF EXISTS idx_message_citations_message",
            "DROP TABLE IF EXISTS message_citations",
            "DROP INDEX IF EXISTS idx_qa_runs_user_message",
            "DROP INDEX IF EXISTS idx_qa_runs_status",
            "DROP INDEX IF EXISTS idx_qa_runs_conversation_created",
            "DROP INDEX IF EXISTS idx_qa_runs_workspace_created",
            "DROP TABLE IF EXISTS qa_runs",
        ),
    ),
    Migration(
        revision="5",
        upgrade_sql=(
            """
            CREATE TABLE IF NOT EXISTS research_plans (
                research_plan_id TEXT PRIMARY KEY,
                workspace_id TEXT NOT NULL,
                title TEXT NOT NULL,
                status TEXT NOT NULL,
                latest_version_id TEXT,
                current_confirmed_version_id TEXT,
                latest_version_number INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (workspace_id) REFERENCES workspaces(workspace_id)
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_research_plans_workspace
            ON research_plans(workspace_id, updated_at)
            """,
            """
            CREATE TABLE IF NOT EXISTS research_plan_versions (
                plan_version_id TEXT PRIMARY KEY,
                research_plan_id TEXT NOT NULL,
                workspace_id TEXT NOT NULL,
                version_number INTEGER NOT NULL,
                status TEXT NOT NULL,
                content_json TEXT NOT NULL,
                content_hash TEXT NOT NULL,
                based_on_version_id TEXT,
                created_from_message_id TEXT,
                generation_method TEXT NOT NULL,
                generation_metadata_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                confirmed_at TEXT,
                FOREIGN KEY (research_plan_id) REFERENCES research_plans(research_plan_id),
                FOREIGN KEY (workspace_id) REFERENCES workspaces(workspace_id),
                FOREIGN KEY (based_on_version_id) REFERENCES research_plan_versions(plan_version_id),
                FOREIGN KEY (created_from_message_id) REFERENCES messages(message_id),
                UNIQUE (research_plan_id, version_number)
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_plan_versions_plan
            ON research_plan_versions(research_plan_id, version_number)
            """,
            """
            CREATE UNIQUE INDEX IF NOT EXISTS uq_research_plan_single_draft
            ON research_plan_versions(research_plan_id)
            WHERE status = 'draft'
            """,
            """
            CREATE TABLE IF NOT EXISTS coverage_plans (
                coverage_plan_id TEXT PRIMARY KEY,
                workspace_id TEXT NOT NULL,
                research_plan_id TEXT NOT NULL UNIQUE,
                status TEXT NOT NULL,
                latest_version_id TEXT,
                current_confirmed_version_id TEXT,
                latest_version_number INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (workspace_id) REFERENCES workspaces(workspace_id),
                FOREIGN KEY (research_plan_id) REFERENCES research_plans(research_plan_id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS coverage_plan_versions (
                coverage_version_id TEXT PRIMARY KEY,
                coverage_plan_id TEXT NOT NULL,
                workspace_id TEXT NOT NULL,
                research_plan_id TEXT NOT NULL,
                plan_version_id TEXT NOT NULL,
                version_number INTEGER NOT NULL,
                status TEXT NOT NULL,
                content_hash TEXT NOT NULL,
                based_on_version_id TEXT,
                generation_method TEXT NOT NULL,
                generation_metadata_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                confirmed_at TEXT,
                FOREIGN KEY (coverage_plan_id) REFERENCES coverage_plans(coverage_plan_id),
                FOREIGN KEY (workspace_id) REFERENCES workspaces(workspace_id),
                FOREIGN KEY (research_plan_id) REFERENCES research_plans(research_plan_id),
                FOREIGN KEY (plan_version_id) REFERENCES research_plan_versions(plan_version_id),
                FOREIGN KEY (based_on_version_id) REFERENCES coverage_plan_versions(coverage_version_id),
                UNIQUE (coverage_plan_id, version_number)
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_coverage_versions_plan
            ON coverage_plan_versions(coverage_plan_id, version_number)
            """,
            """
            CREATE UNIQUE INDEX IF NOT EXISTS uq_coverage_plan_single_draft
            ON coverage_plan_versions(coverage_plan_id)
            WHERE status = 'draft'
            """,
            """
            CREATE TABLE IF NOT EXISTS coverage_items (
                coverage_item_id TEXT PRIMARY KEY,
                coverage_version_id TEXT NOT NULL,
                item_key TEXT NOT NULL,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                rationale TEXT,
                category TEXT NOT NULL,
                priority TEXT NOT NULL,
                acceptance_criteria_json TEXT NOT NULL,
                required_source_families_json TEXT NOT NULL,
                minimum_evidence_count INTEGER NOT NULL,
                dependencies_json TEXT NOT NULL,
                related_key_question_keys_json TEXT NOT NULL,
                expected_output TEXT,
                notes TEXT,
                display_order INTEGER NOT NULL,
                FOREIGN KEY (coverage_version_id) REFERENCES coverage_plan_versions(coverage_version_id) ON DELETE CASCADE,
                UNIQUE (coverage_version_id, item_key)
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_coverage_items_version_order
            ON coverage_items(coverage_version_id, display_order)
            """,
            """
            CREATE TABLE IF NOT EXISTS research_input_snapshots (
                snapshot_id TEXT PRIMARY KEY,
                schema_version TEXT NOT NULL,
                compiler_version TEXT NOT NULL,
                workspace_id TEXT NOT NULL,
                research_plan_id TEXT NOT NULL,
                plan_version_id TEXT NOT NULL,
                plan_content_hash TEXT NOT NULL,
                coverage_plan_id TEXT NOT NULL,
                coverage_version_id TEXT NOT NULL,
                coverage_content_hash TEXT NOT NULL,
                settings_version_id TEXT NOT NULL,
                source_scope_json TEXT NOT NULL,
                research_brief_override TEXT NOT NULL,
                coverage_plan_override_json TEXT NOT NULL,
                coverage_dependency_order_json TEXT NOT NULL,
                compile_diagnostics_json TEXT NOT NULL,
                checksum TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (workspace_id) REFERENCES workspaces(workspace_id),
                FOREIGN KEY (research_plan_id) REFERENCES research_plans(research_plan_id),
                FOREIGN KEY (plan_version_id) REFERENCES research_plan_versions(plan_version_id),
                FOREIGN KEY (coverage_plan_id) REFERENCES coverage_plans(coverage_plan_id),
                FOREIGN KEY (coverage_version_id) REFERENCES coverage_plan_versions(coverage_version_id),
                UNIQUE (workspace_id, checksum)
            )
            """,
        ),
        downgrade_sql=(
            "DROP TABLE IF EXISTS research_input_snapshots",
            "DROP INDEX IF EXISTS idx_coverage_items_version_order",
            "DROP TABLE IF EXISTS coverage_items",
            "DROP INDEX IF EXISTS uq_coverage_plan_single_draft",
            "DROP INDEX IF EXISTS idx_coverage_versions_plan",
            "DROP TABLE IF EXISTS coverage_plan_versions",
            "DROP TABLE IF EXISTS coverage_plans",
            "DROP INDEX IF EXISTS uq_research_plan_single_draft",
            "DROP INDEX IF EXISTS idx_plan_versions_plan",
            "DROP TABLE IF EXISTS research_plan_versions",
            "DROP INDEX IF EXISTS idx_research_plans_workspace",
            "DROP TABLE IF EXISTS research_plans",
        ),
    ),
    Migration(
        revision="6",
        upgrade_sql=(
            """
            CREATE TABLE IF NOT EXISTS research_runs (
                research_run_id TEXT PRIMARY KEY,
                workspace_id TEXT NOT NULL,
                snapshot_id TEXT NOT NULL,
                conversation_id TEXT,
                trigger_message_id TEXT,
                result_message_id TEXT,
                status TEXT NOT NULL,
                outcome TEXT,
                current_attempt_id TEXT,
                current_attempt_number INTEGER NOT NULL DEFAULT 0,
                idempotency_key TEXT,
                final_report_artifact_id TEXT,
                latest_error_code TEXT,
                latest_error_message TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                started_at TEXT,
                completed_at TEXT,
                canceled_at TEXT,
                FOREIGN KEY (workspace_id) REFERENCES workspaces(workspace_id),
                FOREIGN KEY (snapshot_id) REFERENCES research_input_snapshots(snapshot_id),
                FOREIGN KEY (conversation_id) REFERENCES conversations(conversation_id),
                FOREIGN KEY (trigger_message_id) REFERENCES messages(message_id),
                FOREIGN KEY (result_message_id) REFERENCES messages(message_id)
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_research_runs_workspace
            ON research_runs(workspace_id, created_at)
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_research_runs_status
            ON research_runs(status)
            """,
            """
            CREATE UNIQUE INDEX IF NOT EXISTS uq_research_runs_idempotency
            ON research_runs(idempotency_key)
            WHERE idempotency_key IS NOT NULL
            """,
            """
            CREATE TABLE IF NOT EXISTS research_attempts (
                attempt_id TEXT PRIMARY KEY,
                research_run_id TEXT NOT NULL,
                attempt_number INTEGER NOT NULL,
                status TEXT NOT NULL,
                worker_id TEXT,
                heartbeat_at TEXT,
                snapshot_checksum TEXT,
                snapshot_schema_version TEXT,
                compiler_version TEXT,
                engine_version TEXT,
                evidence_store_path TEXT,
                trace_dir TEXT,
                artifact_dir TEXT,
                error_code TEXT,
                error_message TEXT,
                failure_phase TEXT,
                metrics_json TEXT,
                created_at TEXT NOT NULL,
                started_at TEXT,
                finished_at TEXT,
                FOREIGN KEY (research_run_id) REFERENCES research_runs(research_run_id),
                UNIQUE (research_run_id, attempt_number)
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_research_attempts_run
            ON research_attempts(research_run_id, attempt_number)
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_research_attempts_status
            ON research_attempts(status)
            """,
            """
            CREATE TABLE IF NOT EXISTS research_run_events (
                event_id TEXT PRIMARY KEY,
                research_run_id TEXT NOT NULL,
                attempt_id TEXT NOT NULL,
                sequence_number INTEGER NOT NULL DEFAULT 0,
                event_type TEXT NOT NULL,
                phase TEXT,
                payload_json TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY (research_run_id) REFERENCES research_runs(research_run_id),
                FOREIGN KEY (attempt_id) REFERENCES research_attempts(attempt_id)
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_run_events_run_seq
            ON research_run_events(research_run_id, sequence_number)
            """,
            """
            CREATE TABLE IF NOT EXISTS research_run_artifacts (
                artifact_id TEXT PRIMARY KEY,
                research_run_id TEXT NOT NULL,
                attempt_id TEXT NOT NULL,
                artifact_type TEXT NOT NULL,
                schema_version TEXT NOT NULL DEFAULT '1.0',
                content_json TEXT,
                content_text TEXT,
                file_path TEXT,
                checksum TEXT,
                metadata_json TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY (research_run_id) REFERENCES research_runs(research_run_id),
                FOREIGN KEY (attempt_id) REFERENCES research_attempts(attempt_id)
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_run_artifacts_run
            ON research_run_artifacts(research_run_id, created_at)
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_run_artifacts_type
            ON research_run_artifacts(research_run_id, artifact_type)
            """,
        ),
        downgrade_sql=(
            "DROP INDEX IF EXISTS idx_run_artifacts_type",
            "DROP INDEX IF EXISTS idx_run_artifacts_run",
            "DROP TABLE IF EXISTS research_run_artifacts",
            "DROP INDEX IF EXISTS idx_run_events_run_seq",
            "DROP TABLE IF EXISTS research_run_events",
            "DROP INDEX IF EXISTS idx_research_attempts_status",
            "DROP INDEX IF EXISTS idx_research_attempts_run",
            "DROP TABLE IF EXISTS research_attempts",
            "DROP INDEX IF EXISTS uq_research_runs_idempotency",
            "DROP INDEX IF EXISTS idx_research_runs_status",
            "DROP INDEX IF EXISTS idx_research_runs_workspace",
            "DROP TABLE IF EXISTS research_runs",
        ),
    ),
    Migration(
        revision="7",
        upgrade_sql=(
            """
            CREATE TABLE IF NOT EXISTS research_run_relations (
                root_run_id TEXT NOT NULL,
                parent_run_id TEXT NOT NULL,
                child_run_id TEXT NOT NULL UNIQUE,
                relation_type TEXT NOT NULL,
                target_coverage_ids_json TEXT NOT NULL DEFAULT '[]',
                source_task_ids_json TEXT NOT NULL DEFAULT '[]',
                rerun_reason TEXT,
                created_at TEXT NOT NULL
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_run_relations_root
            ON research_run_relations(root_run_id, created_at)
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_run_relations_parent
            ON research_run_relations(parent_run_id, created_at)
            """,
            """
            CREATE TABLE IF NOT EXISTS research_snapshot_derivations (
                derivation_id TEXT PRIMARY KEY,
                source_run_id TEXT NOT NULL,
                parent_snapshot_id TEXT NOT NULL,
                child_snapshot_id TEXT NOT NULL UNIQUE,
                derivation_type TEXT NOT NULL,
                target_coverage_ids_json TEXT NOT NULL DEFAULT '[]',
                included_coverage_ids_json TEXT NOT NULL DEFAULT '[]',
                dependency_closure_json TEXT NOT NULL DEFAULT '[]',
                source_task_ids_json TEXT NOT NULL DEFAULT '[]',
                task_seed_json TEXT NOT NULL DEFAULT '{}',
                parent_state_summary_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_snapshot_derivations_source
            ON research_snapshot_derivations(source_run_id, created_at)
            """,
            """
            CREATE TABLE IF NOT EXISTS report_versions (
                report_version_id TEXT PRIMARY KEY,
                workspace_id TEXT NOT NULL,
                root_run_id TEXT NOT NULL,
                version_number INTEGER NOT NULL,
                parent_report_version_id TEXT,
                status TEXT NOT NULL,
                source_set_checksum TEXT NOT NULL,
                report_checksum TEXT,
                final_report_artifact_id TEXT,
                composite_coverage_artifact_id TEXT,
                evidence_index_artifact_id TEXT,
                citation_map_artifact_id TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                completed_at TEXT,
                UNIQUE(root_run_id, version_number),
                UNIQUE(root_run_id, source_set_checksum)
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_report_versions_root
            ON report_versions(root_run_id, version_number)
            """,
            """
            CREATE TABLE IF NOT EXISTS report_version_sources (
                report_version_source_id TEXT PRIMARY KEY,
                report_version_id TEXT NOT NULL,
                research_run_id TEXT NOT NULL,
                attempt_id TEXT NOT NULL,
                source_role TEXT NOT NULL,
                selection_order INTEGER NOT NULL DEFAULT 0,
                include_evidence INTEGER NOT NULL DEFAULT 1,
                include_trace INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                FOREIGN KEY(report_version_id) REFERENCES report_versions(report_version_id) ON DELETE CASCADE,
                UNIQUE(report_version_id, research_run_id)
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_rv_sources_report
            ON report_version_sources(report_version_id, selection_order)
            """,
            """
            CREATE TABLE IF NOT EXISTS report_version_artifacts (
                artifact_id TEXT PRIMARY KEY,
                report_version_id TEXT NOT NULL,
                artifact_type TEXT NOT NULL,
                schema_version TEXT NOT NULL DEFAULT '1.0',
                content_json TEXT,
                content_text TEXT,
                file_path TEXT,
                checksum TEXT,
                metadata_json TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY(report_version_id) REFERENCES report_versions(report_version_id) ON DELETE CASCADE
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_rv_artifacts_report
            ON report_version_artifacts(report_version_id, created_at)
            """,
            """
            CREATE TABLE IF NOT EXISTS report_followup_contexts (
                followup_context_id TEXT PRIMARY KEY,
                workspace_id TEXT NOT NULL,
                conversation_id TEXT NOT NULL UNIQUE,
                report_version_id TEXT NOT NULL,
                scope_checksum TEXT NOT NULL,
                allow_workspace_latest INTEGER NOT NULL DEFAULT 0,
                allow_external_search INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_followup_contexts_conversation
            ON report_followup_contexts(conversation_id)
            """,
            """
            CREATE TABLE IF NOT EXISTS verification_runs (
                verification_run_id TEXT PRIMARY KEY,
                workspace_id TEXT NOT NULL,
                report_version_id TEXT NOT NULL,
                status TEXT NOT NULL,
                verifier_mode TEXT NOT NULL,
                verifier_version TEXT NOT NULL,
                source_contract_version TEXT NOT NULL,
                input_checksum TEXT NOT NULL,
                summary_json TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                started_at TEXT,
                completed_at TEXT,
                UNIQUE(report_version_id, verifier_mode, verifier_version, input_checksum)
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_verification_runs_report
            ON verification_runs(report_version_id, created_at)
            """,
            """
            CREATE TABLE IF NOT EXISTS verification_findings (
                finding_id TEXT PRIMARY KEY,
                verification_run_id TEXT NOT NULL,
                finding_type TEXT NOT NULL,
                severity TEXT NOT NULL,
                subject_type TEXT NOT NULL,
                subject_ref TEXT NOT NULL,
                message TEXT NOT NULL,
                confidence REAL NOT NULL DEFAULT 0.0,
                coverage_ids_json TEXT NOT NULL DEFAULT '[]',
                citation_refs_json TEXT NOT NULL DEFAULT '[]',
                evidence_refs_json TEXT NOT NULL DEFAULT '[]',
                suggested_action_json TEXT,
                metadata_json TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY(verification_run_id) REFERENCES verification_runs(verification_run_id) ON DELETE CASCADE
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_verification_findings_run
            ON verification_findings(verification_run_id, created_at)
            """,
        ),
        downgrade_sql=(
            "DROP INDEX IF EXISTS idx_verification_findings_run",
            "DROP TABLE IF EXISTS verification_findings",
            "DROP INDEX IF EXISTS idx_verification_runs_report",
            "DROP TABLE IF EXISTS verification_runs",
            "DROP INDEX IF EXISTS idx_followup_contexts_conversation",
            "DROP TABLE IF EXISTS report_followup_contexts",
            "DROP INDEX IF EXISTS idx_rv_artifacts_report",
            "DROP TABLE IF EXISTS report_version_artifacts",
            "DROP INDEX IF EXISTS idx_rv_sources_report",
            "DROP TABLE IF EXISTS report_version_sources",
            "DROP INDEX IF EXISTS idx_report_versions_root",
            "DROP TABLE IF EXISTS report_versions",
            "DROP INDEX IF EXISTS idx_snapshot_derivations_source",
            "DROP TABLE IF EXISTS research_snapshot_derivations",
            "DROP INDEX IF EXISTS idx_run_relations_parent",
            "DROP INDEX IF EXISTS idx_run_relations_root",
            "DROP TABLE IF EXISTS research_run_relations",
        ),
    ),
    Migration(
        revision="8",
        upgrade_sql=(
            """
            ALTER TABLE report_followup_contexts
            ADD COLUMN scope_mode TEXT NOT NULL DEFAULT 'strict_report'
            """,
            """
            ALTER TABLE report_followup_contexts
            ADD COLUMN scope_manifest_json TEXT
            """,
            """
            ALTER TABLE report_versions
            ADD COLUMN created_by_message_id TEXT
            """,
            """
            ALTER TABLE report_versions
            ADD COLUMN error_code TEXT
            """,
            """
            ALTER TABLE report_versions
            ADD COLUMN error_message TEXT
            """,
        ),
        downgrade_sql=(
            "ALTER TABLE report_versions DROP COLUMN error_message",
            "ALTER TABLE report_versions DROP COLUMN error_code",
            "ALTER TABLE report_versions DROP COLUMN created_by_message_id",
            "ALTER TABLE report_followup_contexts DROP COLUMN scope_manifest_json",
            "ALTER TABLE report_followup_contexts DROP COLUMN scope_mode",
        ),
    ),
    Migration(
        revision="9",
        upgrade_sql=(
            """
            ALTER TABLE research_run_relations ADD COLUMN request_fingerprint TEXT NULL
            """,
            """
            CREATE UNIQUE INDEX idx_run_relations_request_fingerprint
            ON research_run_relations(parent_run_id, request_fingerprint)
            WHERE request_fingerprint IS NOT NULL
            """,
            """
            ALTER TABLE message_citations ADD COLUMN global_evidence_ref TEXT NULL
            """,
            """
            ALTER TABLE qa_runs ADD COLUMN retrieval_scope_mode TEXT NOT NULL DEFAULT 'workspace'
            """,
            """
            ALTER TABLE qa_runs ADD COLUMN retrieval_scope_checksum TEXT NULL
            """,
            """
            ALTER TABLE qa_runs ADD COLUMN report_version_id TEXT NULL
            """,
        ),
        downgrade_sql=(
            "ALTER TABLE qa_runs DROP COLUMN report_version_id",
            "ALTER TABLE qa_runs DROP COLUMN retrieval_scope_checksum",
            "ALTER TABLE qa_runs DROP COLUMN retrieval_scope_mode",
            "ALTER TABLE message_citations DROP COLUMN global_evidence_ref",
            "DROP INDEX IF EXISTS idx_run_relations_request_fingerprint",
            "ALTER TABLE research_run_relations DROP COLUMN request_fingerprint",
        ),
    ),
    Migration(
        revision="10",
        upgrade_sql=(
            """
            ALTER TABLE research_input_snapshots ADD COLUMN source_policy_json TEXT
            """,
        ),
        downgrade_sql=(
            "ALTER TABLE research_input_snapshots DROP COLUMN source_policy_json",
        ),
    ),
    Migration(
        revision="11",
        upgrade_sql=(
            """
            CREATE TABLE IF NOT EXISTS workspace_activity_events (
                workspace_activity_event_id TEXT PRIMARY KEY,
                workspace_id TEXT NOT NULL,
                event_type TEXT NOT NULL,
                item_type TEXT NOT NULL,
                item_id TEXT NOT NULL,
                parent_id TEXT NULL,
                title TEXT NOT NULL,
                status TEXT NULL,
                target_url TEXT NULL,
                metadata_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                FOREIGN KEY(workspace_id) REFERENCES workspaces(workspace_id)
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_workspace_activity_events_workspace
            ON workspace_activity_events(workspace_id, created_at)
            """,
        ),
        downgrade_sql=(
            "DROP INDEX IF EXISTS idx_workspace_activity_events_workspace",
            "DROP TABLE IF EXISTS workspace_activity_events",
        ),
    ),
    Migration(
        revision="12",
        upgrade_sql=(
            """
            CREATE TABLE IF NOT EXISTS workspace_source_promotions (
                workspace_source_promotion_id TEXT PRIMARY KEY,
                workspace_id TEXT NOT NULL,
                workspace_source_id TEXT NOT NULL,
                research_run_id TEXT NOT NULL,
                run_source_id TEXT NOT NULL,
                promoted_from_document_id TEXT NULL,
                source_url TEXT NULL,
                canonical_url TEXT NULL,
                source_origin TEXT NULL,
                source_family TEXT NULL,
                promotion_mode TEXT NOT NULL DEFAULT 'selected',
                promotion_status TEXT NOT NULL,
                reason TEXT NULL,
                citation_count INTEGER NOT NULL DEFAULT 0,
                evidence_count INTEGER NOT NULL DEFAULT 0,
                task_ids_json TEXT NOT NULL DEFAULT '[]',
                coverage_ids_json TEXT NOT NULL DEFAULT '[]',
                metadata_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(workspace_id) REFERENCES workspaces(workspace_id),
                FOREIGN KEY(workspace_source_id) REFERENCES workspace_sources(workspace_source_id)
            )
            """,
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_workspace_source_promotions_run_source
            ON workspace_source_promotions(workspace_id, research_run_id, run_source_id)
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_workspace_source_promotions_source
            ON workspace_source_promotions(workspace_id, workspace_source_id, updated_at)
            """,
        ),
        downgrade_sql=(
            "DROP INDEX IF EXISTS idx_workspace_source_promotions_source",
            "DROP INDEX IF EXISTS idx_workspace_source_promotions_run_source",
            "DROP TABLE IF EXISTS workspace_source_promotions",
        ),
    ),
    Migration(
        revision="13",
        upgrade_sql=(
            """
            CREATE TABLE IF NOT EXISTS research_run_sources (
                run_source_id TEXT NOT NULL,
                workspace_id TEXT NOT NULL,
                research_run_id TEXT NOT NULL,
                document_id TEXT NULL,
                source_origin TEXT NOT NULL,
                source_family TEXT NULL,
                url TEXT NULL,
                canonical_url TEXT NULL,
                title TEXT NULL,
                domain TEXT NULL,
                provider TEXT NULL,
                fetch_status TEXT NOT NULL DEFAULT 'unknown',
                parse_status TEXT NOT NULL DEFAULT 'unknown',
                chunk_count INTEGER NOT NULL DEFAULT 0,
                evidence_count INTEGER NOT NULL DEFAULT 0,
                citation_count INTEGER NOT NULL DEFAULT 0,
                task_ids_json TEXT NOT NULL DEFAULT '[]',
                coverage_ids_json TEXT NOT NULL DEFAULT '[]',
                quality_score REAL NULL,
                credibility_score REAL NULL,
                freshness_score REAL NULL,
                citation_safe INTEGER NOT NULL DEFAULT 0,
                promotion_status TEXT NOT NULL DEFAULT 'not_promoted',
                text_preview TEXT NULL,
                metadata_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY(workspace_id, research_run_id, run_source_id),
                FOREIGN KEY(workspace_id) REFERENCES workspaces(workspace_id),
                FOREIGN KEY(research_run_id) REFERENCES research_runs(research_run_id)
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_research_run_sources_run
            ON research_run_sources(workspace_id, research_run_id, citation_count)
            """,
            """
            CREATE TABLE IF NOT EXISTS research_candidate_sources (
                candidate_source_id TEXT NOT NULL,
                workspace_id TEXT NOT NULL,
                research_run_id TEXT NOT NULL,
                task_id TEXT NULL,
                coverage_ids_json TEXT NOT NULL DEFAULT '[]',
                query TEXT NULL,
                provider TEXT NULL,
                url TEXT NULL,
                title TEXT NULL,
                domain TEXT NULL,
                rank INTEGER NULL,
                score REAL NULL,
                source_family_hint TEXT NULL,
                source_origin TEXT NOT NULL DEFAULT 'unknown',
                decision TEXT NOT NULL DEFAULT 'accepted',
                decision_reason TEXT NULL,
                fetch_status TEXT NULL,
                run_source_id TEXT NULL,
                metadata_json TEXT NOT NULL DEFAULT '{}',
                discovered_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY(workspace_id, research_run_id, candidate_source_id),
                FOREIGN KEY(workspace_id) REFERENCES workspaces(workspace_id),
                FOREIGN KEY(research_run_id) REFERENCES research_runs(research_run_id)
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_research_candidate_sources_run
            ON research_candidate_sources(workspace_id, research_run_id, decision)
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_research_candidate_sources_run_source
            ON research_candidate_sources(workspace_id, research_run_id, run_source_id)
            """,
        ),
        downgrade_sql=(
            "DROP INDEX IF EXISTS idx_research_candidate_sources_run_source",
            "DROP INDEX IF EXISTS idx_research_candidate_sources_run",
            "DROP TABLE IF EXISTS research_candidate_sources",
            "DROP INDEX IF EXISTS idx_research_run_sources_run",
            "DROP TABLE IF EXISTS research_run_sources",
        ),
    ),
    Migration(
        revision="14",
        upgrade_sql=(
            """
            ALTER TABLE research_candidate_sources
            ADD COLUMN discovery_stage TEXT NOT NULL DEFAULT 'dag_research'
            """,
            """
            ALTER TABLE research_candidate_sources
            ADD COLUMN claim_id TEXT NULL
            """,
            """
            ALTER TABLE research_run_sources
            ADD COLUMN verified INTEGER NOT NULL DEFAULT 0
            """,
            """
            ALTER TABLE research_run_sources
            ADD COLUMN verified_claim_ids_json TEXT NOT NULL DEFAULT '[]'
            """,
            """
            ALTER TABLE research_run_sources
            ADD COLUMN verified_chunk_ids_json TEXT NOT NULL DEFAULT '[]'
            """,
            """
            ALTER TABLE research_run_sources
            ADD COLUMN trust_score REAL NULL
            """,
        ),
    ),
    Migration(
        revision="15",
        upgrade_sql=(
            """
            CREATE TABLE IF NOT EXISTS report_baseline_snapshots (
                baseline_snapshot_id TEXT PRIMARY KEY,
                workspace_id TEXT NOT NULL,
                report_version_id TEXT NOT NULL UNIQUE,
                root_run_id TEXT NOT NULL,
                source_set_checksum TEXT NOT NULL,
                baseline_status TEXT NOT NULL,
                baseline_schema_version TEXT NOT NULL DEFAULT '1.0',
                canonical_effective_config_json TEXT NOT NULL DEFAULT '{}',
                resolved_model_matrix_json TEXT NOT NULL DEFAULT '{}',
                source_summary_json TEXT NOT NULL DEFAULT '{}',
                evidence_summary_json TEXT NOT NULL DEFAULT '{}',
                claim_summary_json TEXT NOT NULL DEFAULT '{}',
                citation_summary_json TEXT NOT NULL DEFAULT '{}',
                coverage_summary_json TEXT NOT NULL DEFAULT '{}',
                verifier_summary_json TEXT NOT NULL DEFAULT '{}',
                artifact_contract_json TEXT NOT NULL DEFAULT '{}',
                run_source_ids_json TEXT NOT NULL DEFAULT '[]',
                candidate_source_ids_json TEXT NOT NULL DEFAULT '[]',
                document_ids_json TEXT NOT NULL DEFAULT '[]',
                chunk_ids_json TEXT NOT NULL DEFAULT '[]',
                claim_ids_json TEXT NOT NULL DEFAULT '[]',
                citation_keys_json TEXT NOT NULL DEFAULT '[]',
                coverage_item_ids_json TEXT NOT NULL DEFAULT '[]',
                audit_artifact_keys_json TEXT NOT NULL DEFAULT '[]',
                warnings_json TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(workspace_id) REFERENCES workspaces(workspace_id),
                FOREIGN KEY(report_version_id) REFERENCES report_versions(report_version_id),
                FOREIGN KEY(root_run_id) REFERENCES research_runs(research_run_id)
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_report_baseline_snapshots_workspace
            ON report_baseline_snapshots(workspace_id, updated_at)
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_report_baseline_snapshots_root_run
            ON report_baseline_snapshots(root_run_id, updated_at)
            """,
            """
            CREATE TABLE IF NOT EXISTS research_artifact_contracts (
                artifact_contract_id TEXT PRIMARY KEY,
                workspace_id TEXT NOT NULL,
                research_run_id TEXT NOT NULL,
                attempt_id TEXT NULL,
                report_version_id TEXT NULL,
                depth TEXT NOT NULL,
                rag_profile TEXT NOT NULL,
                red_blue_mode TEXT NOT NULL,
                contract_version TEXT NOT NULL DEFAULT '1.0',
                status TEXT NOT NULL,
                required_artifacts_json TEXT NOT NULL DEFAULT '[]',
                optional_artifacts_json TEXT NOT NULL DEFAULT '[]',
                artifact_results_json TEXT NOT NULL DEFAULT '{}',
                warnings_json TEXT NOT NULL DEFAULT '[]',
                failures_json TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(workspace_id) REFERENCES workspaces(workspace_id),
                FOREIGN KEY(research_run_id) REFERENCES research_runs(research_run_id),
                FOREIGN KEY(report_version_id) REFERENCES report_versions(report_version_id)
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_research_artifact_contracts_run
            ON research_artifact_contracts(workspace_id, research_run_id, updated_at)
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_research_artifact_contracts_report
            ON research_artifact_contracts(workspace_id, report_version_id, updated_at)
            """,
        ),
        downgrade_sql=(
            "DROP INDEX IF EXISTS idx_research_artifact_contracts_report",
            "DROP INDEX IF EXISTS idx_research_artifact_contracts_run",
            "DROP TABLE IF EXISTS research_artifact_contracts",
            "DROP INDEX IF EXISTS idx_report_baseline_snapshots_root_run",
            "DROP INDEX IF EXISTS idx_report_baseline_snapshots_workspace",
            "DROP TABLE IF EXISTS report_baseline_snapshots",
        ),
    ),
    Migration(
        revision="16",
        upgrade_sql=(
            """
            CREATE TABLE IF NOT EXISTS report_claim_graph_items (
                graph_item_id TEXT PRIMARY KEY,
                workspace_id TEXT NOT NULL,
                report_version_id TEXT NOT NULL,
                root_run_id TEXT NOT NULL,
                claim_id TEXT NOT NULL,
                claim_text TEXT NOT NULL,
                claim_kind TEXT NULL,
                report_section_id TEXT NULL,
                report_section_title TEXT NULL,
                report_anchor TEXT NULL,
                coverage_ids_json TEXT NOT NULL DEFAULT '[]',
                task_ids_json TEXT NOT NULL DEFAULT '[]',
                citation_keys_json TEXT NOT NULL DEFAULT '[]',
                supporting_chunk_ids_json TEXT NOT NULL DEFAULT '[]',
                contradicting_chunk_ids_json TEXT NOT NULL DEFAULT '[]',
                insufficient_chunk_ids_json TEXT NOT NULL DEFAULT '[]',
                supporting_run_source_ids_json TEXT NOT NULL DEFAULT '[]',
                contradicting_run_source_ids_json TEXT NOT NULL DEFAULT '[]',
                source_refs_json TEXT NOT NULL DEFAULT '[]',
                support_status TEXT NOT NULL,
                support_score REAL NULL,
                verifier_status TEXT NOT NULL DEFAULT 'not_verified',
                verifier_mode TEXT NULL,
                risk_level TEXT NULL,
                confidence TEXT NULL,
                resolution_status TEXT NOT NULL,
                resolution_source TEXT NOT NULL,
                metadata_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(workspace_id) REFERENCES workspaces(workspace_id),
                FOREIGN KEY(report_version_id) REFERENCES report_versions(report_version_id),
                FOREIGN KEY(root_run_id) REFERENCES research_runs(research_run_id)
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_report_claim_graph_report
            ON report_claim_graph_items(report_version_id, support_status)
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_report_claim_graph_run
            ON report_claim_graph_items(root_run_id, verifier_status)
            """,
            """
            CREATE TABLE IF NOT EXISTS report_citation_graph_items (
                citation_graph_item_id TEXT PRIMARY KEY,
                workspace_id TEXT NOT NULL,
                report_version_id TEXT NOT NULL,
                root_run_id TEXT NOT NULL,
                citation_key TEXT NOT NULL,
                marker TEXT NULL,
                report_anchor TEXT NULL,
                claim_ids_json TEXT NOT NULL DEFAULT '[]',
                chunk_ids_json TEXT NOT NULL DEFAULT '[]',
                document_ids_json TEXT NOT NULL DEFAULT '[]',
                run_source_ids_json TEXT NOT NULL DEFAULT '[]',
                source_refs_json TEXT NOT NULL DEFAULT '[]',
                citation_safe INTEGER NOT NULL DEFAULT 0,
                verified INTEGER NOT NULL DEFAULT 0,
                resolution_status TEXT NOT NULL,
                resolution_source TEXT NOT NULL,
                metadata_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(workspace_id) REFERENCES workspaces(workspace_id),
                FOREIGN KEY(report_version_id) REFERENCES report_versions(report_version_id),
                FOREIGN KEY(root_run_id) REFERENCES research_runs(research_run_id),
                UNIQUE(report_version_id, citation_key)
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_report_citation_graph_report
            ON report_citation_graph_items(report_version_id, resolution_status)
            """,
        ),
        downgrade_sql=(
            "DROP INDEX IF EXISTS idx_report_citation_graph_report",
            "DROP TABLE IF EXISTS report_citation_graph_items",
            "DROP INDEX IF EXISTS idx_report_claim_graph_run",
            "DROP INDEX IF EXISTS idx_report_claim_graph_report",
            "DROP TABLE IF EXISTS report_claim_graph_items",
        ),
    ),
    Migration(
        revision="17",
        upgrade_sql=(
            """
            CREATE TABLE IF NOT EXISTS source_lifecycle_events (
                event_id TEXT PRIMARY KEY,
                workspace_id TEXT NOT NULL,
                research_run_id TEXT NOT NULL,
                attempt_id TEXT NULL,
                candidate_source_id TEXT NULL,
                run_source_id TEXT NULL,
                event_stage TEXT NOT NULL,
                event_type TEXT NOT NULL,
                event_status TEXT NOT NULL,
                source_origin TEXT NULL,
                source_family TEXT NULL,
                provider TEXT NULL,
                query TEXT NULL,
                url TEXT NULL,
                canonical_url TEXT NULL,
                domain TEXT NULL,
                title TEXT NULL,
                document_id TEXT NULL,
                chunk_id TEXT NULL,
                claim_id TEXT NULL,
                citation_key TEXT NULL,
                task_id TEXT NULL,
                coverage_ids_json TEXT NOT NULL DEFAULT '[]',
                reason_code TEXT NULL,
                message TEXT NULL,
                payload_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                FOREIGN KEY(workspace_id) REFERENCES workspaces(workspace_id),
                FOREIGN KEY(research_run_id) REFERENCES research_runs(research_run_id)
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_source_lifecycle_events_run
            ON source_lifecycle_events(workspace_id, research_run_id, created_at)
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_source_lifecycle_events_source
            ON source_lifecycle_events(research_run_id, run_source_id, event_type)
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_source_lifecycle_events_candidate
            ON source_lifecycle_events(research_run_id, candidate_source_id, event_type)
            """,
        ),
        downgrade_sql=(
            "DROP INDEX IF EXISTS idx_source_lifecycle_events_candidate",
            "DROP INDEX IF EXISTS idx_source_lifecycle_events_source",
            "DROP INDEX IF EXISTS idx_source_lifecycle_events_run",
            "DROP TABLE IF EXISTS source_lifecycle_events",
        ),
    ),
    Migration(
        revision="18",
        upgrade_sql=(
            """
            CREATE TABLE IF NOT EXISTS repair_merge_summaries (
                repair_summary_id TEXT PRIMARY KEY,
                workspace_id TEXT NOT NULL,
                root_run_id TEXT NOT NULL,
                parent_run_id TEXT NOT NULL,
                child_run_id TEXT NOT NULL UNIQUE,
                relation_type TEXT NOT NULL,
                target_coverage_ids_json TEXT NOT NULL DEFAULT '[]',
                source_task_ids_json TEXT NOT NULL DEFAULT '[]',
                repair_reason TEXT NULL,
                child_status TEXT NOT NULL,
                source_delta_json TEXT NOT NULL DEFAULT '{}',
                evidence_delta_json TEXT NOT NULL DEFAULT '{}',
                coverage_delta_json TEXT NOT NULL DEFAULT '{}',
                claim_delta_json TEXT NOT NULL DEFAULT '{}',
                citation_delta_json TEXT NOT NULL DEFAULT '{}',
                report_staleness_status TEXT NOT NULL,
                verifier_rerun_recommended INTEGER NOT NULL DEFAULT 0,
                warnings_json TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(workspace_id) REFERENCES workspaces(workspace_id),
                FOREIGN KEY(root_run_id) REFERENCES research_runs(research_run_id),
                FOREIGN KEY(parent_run_id) REFERENCES research_runs(research_run_id),
                FOREIGN KEY(child_run_id) REFERENCES research_runs(research_run_id)
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_repair_merge_summaries_parent
            ON repair_merge_summaries(workspace_id, parent_run_id, updated_at)
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_repair_merge_summaries_root
            ON repair_merge_summaries(root_run_id, updated_at)
            """,
        ),
        downgrade_sql=(
            "DROP INDEX IF EXISTS idx_repair_merge_summaries_root",
            "DROP INDEX IF EXISTS idx_repair_merge_summaries_parent",
            "DROP TABLE IF EXISTS repair_merge_summaries",
        ),
    ),
)


def run_migrations(db_path: Path | None = None) -> None:
    path = db_path or get_app_db_path()
    with get_connection(path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                revision TEXT PRIMARY KEY,
                applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        applied = {
            row["revision"]
            for row in conn.execute(
                "SELECT revision FROM schema_migrations ORDER BY CAST(revision AS INTEGER)"
            ).fetchall()
        }
        for migration in MIGRATIONS:
            if migration.revision in applied:
                continue
            for statement in migration.upgrade_sql:
                conn.execute(statement)
            conn.execute(
                """
                INSERT INTO schema_migrations (revision) VALUES (?)
                """,
                (migration.revision,),
            )
            conn.execute(
                """
                INSERT OR REPLACE INTO app_metadata (key, value)
                VALUES ('schema_version', ?)
                """,
                (migration.revision,),
            )
        conn.commit()


def downgrade_migrations(target_revision: str, db_path: Path | None = None) -> None:
    """Downgrade app.db schema to a target revision by applying reverse SQL."""

    path = db_path or get_app_db_path()
    valid_revisions = {migration.revision for migration in MIGRATIONS}
    if target_revision not in valid_revisions:
        raise ValueError(f"Unknown target revision: {target_revision}")

    with get_connection(path) as conn:
        applied_rows = conn.execute(
            "SELECT revision FROM schema_migrations ORDER BY CAST(revision AS INTEGER) DESC"
        ).fetchall()
        applied = [row["revision"] for row in applied_rows]
        target_index = next(
            index
            for index, migration in enumerate(MIGRATIONS)
            if migration.revision == target_revision
        )
        keep_revisions = {migration.revision for migration in MIGRATIONS[: target_index + 1]}
        migration_by_revision = {migration.revision: migration for migration in MIGRATIONS}

        for revision in applied:
            if revision in keep_revisions:
                continue
            migration = migration_by_revision[revision]
            for statement in migration.downgrade_sql:
                conn.execute(statement)
            conn.execute(
                "DELETE FROM schema_migrations WHERE revision = ?",
                (revision,),
            )

        conn.execute(
            """
            INSERT OR REPLACE INTO app_metadata (key, value)
            VALUES ('schema_version', ?)
            """,
            (target_revision,),
        )
        conn.commit()
