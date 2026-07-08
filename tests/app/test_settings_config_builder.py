"""Phase 5 settings config builder tests."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.db.migrations import run_migrations
from open_deep_research_app.research_control.domain.models import (
    SourcePolicySnapshot,
)
from open_deep_research_app.research_flow.domain.models import CreateSessionRequest
from open_deep_research_app.research_runs.domain.models import (
    ResearchExecutionInput,
)
from open_deep_research_app.research_runs.infrastructure.settings_config_builder import (
    AgentXRunConfigBuilder,
)
from open_deep_research_app.workspace.domain.settings import (
    WorkspaceModelRoute,
    WorkspaceSettingsPayload,
)
from open_deep_research_app.workspace.infrastructure.repositories import (
    WorkspaceSettingsVersionRepository,
)


def _utc_now_iso():
    return datetime.now(UTC).isoformat()


def _make_execution_input(**overrides) -> ResearchExecutionInput:
    defaults = {
        "research_run_id": "r1",
        "attempt_id": "a1",
        "workspace_id": "w1",
        "snapshot_id": "snap-1",
        "snapshot_checksum": "abc",
        "snapshot_schema_version": "1.0",
        "compiler_version": "phase4-compiler-v1",
        "research_brief": "Test brief.",
        "coverage_plan": {},
        "coverage_id_map": {},
        "coverage_dependency_order": [],
        "frozen_sources": [],
        "evidence_store_path": "/tmp/evidence.db",
        "trace_dir": "/tmp/traces",
        "artifact_dir": "/tmp/artifacts",
    }
    defaults.update(overrides)
    return ResearchExecutionInput(**defaults)


class TestSettingsConfigBuilder:
    def test_builder_forces_dag_mode(self):
        settings_repo = WorkspaceSettingsVersionRepository(db_path=None)
        builder = AgentXRunConfigBuilder(settings_repo=settings_repo)
        execution_input = _make_execution_input()

        result = builder.build(
            settings_version_id="sv-any",
            execution_input=execution_input,
        )

        configurable = result["configurable"]
        assert configurable["enable_dag_research_planning"] is True

    def test_builder_disables_coverage_planner(self):
        settings_repo = WorkspaceSettingsVersionRepository(db_path=None)
        builder = AgentXRunConfigBuilder(settings_repo=settings_repo)
        execution_input = _make_execution_input()

        result = builder.build(
            settings_version_id="sv-any",
            execution_input=execution_input,
        )

        configurable = result["configurable"]
        assert configurable["enable_coverage_planner"] is False

    def test_builder_uses_input_paths(self):
        settings_repo = WorkspaceSettingsVersionRepository(db_path=None)
        builder = AgentXRunConfigBuilder(settings_repo=settings_repo)
        execution_input = _make_execution_input(
            evidence_store_path="/custom/evidence.db",
            trace_dir="/custom/traces",
        )

        result = builder.build(
            settings_version_id="sv-any",
            execution_input=execution_input,
        )

        configurable = result["configurable"]
        assert configurable["evidence_store_path"] == "/custom/evidence.db"
        assert configurable["dag_trace_dir"] == "/custom/traces"
        assert configurable["research_brief"] == "Test brief."

    @pytest.mark.parametrize(
        ("depth", "rag_profile", "enabled", "mode", "active", "iterative"),
        [
            ("deep", "dag_fulltext_claim_bound", False, "off", False, False),
            (
                "verified_lite",
                "dag_fulltext_claim_bound_verified",
                True,
                "lite",
                False,
                False,
            ),
            (
                "verified_standard",
                "dag_fulltext_claim_bound_verified",
                True,
                "standard",
                True,
                False,
            ),
            (
                "verified_full",
                "dag_fulltext_claim_bound_verified",
                True,
                "full",
                True,
                True,
            ),
        ],
    )
    def test_builder_maps_depth_to_verified_backend_contract(
        self,
        tmp_path,
        depth,
        rag_profile,
        enabled,
        mode,
        active,
        iterative,
    ):
        db_path = tmp_path / "test.db"
        run_migrations(db_path)
        with get_connection(db_path) as conn:
            conn.execute(
                "INSERT INTO workspaces (workspace_id, slug, title, status, created_at, updated_at) "
                "VALUES ('w1', 'w1', 'Test', 'active', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
            )
            conn.commit()

        settings_repo = WorkspaceSettingsVersionRepository(db_path)
        payload = WorkspaceSettingsPayload()
        payload.research_defaults.depth = depth
        settings_repo.create(
            settings_version_id="sv-depth",
            workspace_id="w1",
            version=1,
            settings=payload,
            created_at=_utc_now_iso(),
            activated_at=_utc_now_iso(),
        )
        builder = AgentXRunConfigBuilder(settings_repo=settings_repo)
        result = builder.build(
            settings_version_id="sv-depth",
            execution_input=_make_execution_input(trace_dir=str(tmp_path / "trace")),
        )

        configurable = result["configurable"]
        effective = configurable["canonical_effective_config"]
        for payload in (configurable, effective):
            assert payload["rag_profile"] == rag_profile
            assert payload["red_blue_enabled"] is enabled
            assert payload["red_blue_mode"] == mode
            assert payload["red_blue_enable_active_search"] is active
            assert payload["red_blue_enable_iterative_retrieval"] is iterative
            assert payload["red_blue_active_search_write_back"] is active
        assert effective["agentx_capability_version"] == "agentx_full_v1"

    @pytest.mark.parametrize(
        ("source_scope", "allow_external", "source_mode"),
        [
            ("workspace_only", False, "workspace_only"),
            ("workspace_web", True, "external_allowed"),
            ("web_for_gaps", True, "web_for_gaps"),
        ],
    )
    def test_builder_maps_source_scope_to_search_contract(
        self,
        tmp_path,
        source_scope,
        allow_external,
        source_mode,
    ):
        db_path = tmp_path / "test.db"
        run_migrations(db_path)
        with get_connection(db_path) as conn:
            conn.execute(
                "INSERT INTO workspaces (workspace_id, slug, title, status, created_at, updated_at) "
                "VALUES ('w1', 'w1', 'Test', 'active', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
            )
            conn.commit()

        settings_repo = WorkspaceSettingsVersionRepository(db_path)
        payload = WorkspaceSettingsPayload()
        payload.research_defaults.source_scope = source_scope
        settings_repo.create(
            settings_version_id="sv-source",
            workspace_id="w1",
            version=1,
            settings=payload,
            created_at=_utc_now_iso(),
            activated_at=_utc_now_iso(),
        )
        builder = AgentXRunConfigBuilder(settings_repo=settings_repo)
        result = builder.build(
            settings_version_id="sv-source",
            execution_input=_make_execution_input(allow_external_search=False),
        )

        configurable = result["configurable"]
        effective = configurable["canonical_effective_config"]
        assert configurable["allow_external_search"] is allow_external
        assert configurable["source_mode"] == source_mode
        assert effective["allow_external_search"] is allow_external
        assert effective["source_mode"] == source_mode
        assert effective["source_scope"] == source_scope

    def test_builder_keeps_legacy_settings_as_audit_only(self, tmp_path):
        db_path = tmp_path / "test.db"
        run_migrations(db_path)

        with get_connection(db_path) as conn:
            conn.execute(
                "INSERT INTO workspaces (workspace_id, slug, title, status, created_at, updated_at) "
                "VALUES ('w1', 'w1', 'Test', 'active', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
            )
            conn.commit()

        settings_repo = WorkspaceSettingsVersionRepository(db_path)
        payload = WorkspaceSettingsPayload()
        payload.research_defaults.research_profile = (
            "dag_fulltext_claim_bound_verified"
        )
        payload.research_defaults.verifier_mode = "full"
        settings_repo.create(
            settings_version_id="sv-1",
            workspace_id="w1",
            version=1,
            settings=payload,
            created_at=_utc_now_iso(),
            activated_at=_utc_now_iso(),
        )

        builder = AgentXRunConfigBuilder(settings_repo=settings_repo)
        execution_input = _make_execution_input()
        result = builder.build(
            settings_version_id="sv-1",
            execution_input=execution_input,
        )

        configurable = result["configurable"]
        assert configurable["rag_profile"] == "dag_fulltext_claim_bound"
        assert configurable["red_blue_enabled"] is False
        assert configurable["red_blue_mode"] == "off"
        assert "research_profile" not in configurable
        assert "verifier_mode" not in configurable

        effective = configurable["canonical_effective_config"]
        assert effective["depth"] == "deep"
        assert effective["legacy_config_source"] == {
            "research_profile": "dag_fulltext_claim_bound_verified",
            "verifier_mode": "full",
        }

    def test_builder_preserves_web_for_gaps_source_scope(self):
        settings_repo = WorkspaceSettingsVersionRepository(db_path=None)
        builder = AgentXRunConfigBuilder(settings_repo=settings_repo)
        execution_input = _make_execution_input(
            source_policy=SourcePolicySnapshot(retrieval_mode="web_for_gaps"),
            allow_external_search=False,
        )

        result = builder.build(
            settings_version_id="sv-any",
            execution_input=execution_input,
        )

        configurable = result["configurable"]
        assert configurable["allow_external_search"] is True
        assert configurable["source_mode"] == "web_for_gaps"
        assert (
            configurable["canonical_effective_config"]["source_scope"]
            == "web_for_gaps"
        )

    def test_builder_propagates_source_policy_family_allowlist(self):
        settings_repo = WorkspaceSettingsVersionRepository(db_path=None)
        builder = AgentXRunConfigBuilder(settings_repo=settings_repo)
        execution_input = _make_execution_input(
            source_policy=SourcePolicySnapshot(
                retrieval_mode="external_allowed",
                allowed_source_families=["official_doc", "company_doc"],
                required_source_families=["official_doc"],
                excluded_source_families=["company_doc"],
            ),
        )

        result = builder.build(
            settings_version_id="sv-any",
            execution_input=execution_input,
        )

        configurable = result["configurable"]
        assert configurable["retrieval_source_families"] == ["official_doc"]
        effective = configurable["canonical_effective_config"]
        assert effective["retrieval_source_families"] == ["official_doc"]
        assert effective["source_policy"]["allowed_source_families"] == [
            "official_doc",
            "company_doc",
        ]
        assert effective["source_policy"]["excluded_source_families"] == [
            "company_doc",
        ]

    def test_builder_preserves_named_source_policy_contract_in_canonical_config(
        self,
    ):
        settings_repo = WorkspaceSettingsVersionRepository(db_path=None)
        builder = AgentXRunConfigBuilder(settings_repo=settings_repo)
        execution_input = _make_execution_input(
            source_policy=SourcePolicySnapshot(
                retrieval_mode="external_allowed",
                policy_name="official",
                allowed_source_families=[
                    "official_doc",
                    "company_doc",
                    "code",
                ],
                excluded_source_families=[
                    "low_quality_web",
                    "content_farm",
                    "unaffiliated_blog",
                ],
                min_source_constraint_score=0.7,
                fallback_policy={
                    "allow_company_doc_if_formal_standard_missing": True,
                    "record_fallback_reason": True,
                },
            ),
        )

        result = builder.build(
            settings_version_id="sv-any",
            execution_input=execution_input,
        )

        effective = result["configurable"]["canonical_effective_config"]
        assert effective["source_policy"]["policy_name"] == "official"
        assert effective["source_policy"]["min_source_constraint_score"] == 0.7
        assert effective["source_policy"]["fallback_policy"] == {
            "allow_company_doc_if_formal_standard_missing": True,
            "record_fallback_reason": True,
        }
        assert effective["retrieval_source_families"] == [
            "official_doc",
            "company_doc",
            "code",
        ]

    def test_builder_records_full_runtime_budget_contract(self):
        settings_repo = WorkspaceSettingsVersionRepository(db_path=None)
        builder = AgentXRunConfigBuilder(settings_repo=settings_repo)

        result = builder.build(
            settings_version_id="sv-any",
            execution_input=_make_execution_input(),
        )

        configurable = result["configurable"]
        budgets = configurable["canonical_effective_config"]["runtime_budgets"]
        assert budgets == {
            "max_dag_tasks": 8,
            "max_dag_concurrency": 3,
            "max_task_retries": 2,
            "dag_global_timeout": 600,
            "max_task_search_rounds": 3,
            "max_dynamic_revisions": 3,
            "max_total_dynamic_tasks": 10,
            "max_total_tasks": 18,
            "max_gap_repair_items": 3,
            "red_blue_max_claims": 50,
            "red_blue_max_claims_to_verify": 12,
            "red_blue_max_claims_to_revise": 6,
            "red_blue_max_active_search_claims": 3,
            "red_blue_active_search_top_k": 5,
            "red_blue_active_search_timeout": 120,
            "max_total_active_search": 12,
            "max_iterative_retrieval_rounds": 2,
            "red_blue_max_full_claims": 3,
            "red_blue_max_retrieval_rounds": 3,
            "red_blue_max_total_llm_calls": 30,
            "red_blue_timeout_seconds": 600,
        }
        for key, value in budgets.items():
            assert configurable[key] == value

    def test_auto_review_mode_uses_zero_second_review_windows(self):
        request = CreateSessionRequest(
            question="Test question",
            review_mode="auto",
            coverage_plan_review_seconds=60,
            dag_plan_review_seconds=60,
        )

        assert request.coverage_plan_review_seconds == 0
        assert request.dag_plan_review_seconds == 0

    def test_builder_writes_canonical_artifacts(self, tmp_path):
        settings_repo = WorkspaceSettingsVersionRepository(db_path=None)
        builder = AgentXRunConfigBuilder(settings_repo=settings_repo)
        execution_input = _make_execution_input(trace_dir=str(tmp_path))

        builder.build(
            settings_version_id="sv-any",
            execution_input=execution_input,
        )

        assert (tmp_path / "canonical_effective_config.json").exists()
        assert (tmp_path / "resolved_model_matrix.json").exists()

    def test_builder_uses_compact_model_matrix_overrides(self, tmp_path):
        db_path = tmp_path / "test.db"
        run_migrations(db_path)

        with get_connection(db_path) as conn:
            conn.execute(
                "INSERT INTO workspaces (workspace_id, slug, title, status, created_at, updated_at) "
                "VALUES ('w1', 'w1', 'Test', 'active', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
            )
            conn.commit()

        settings_repo = WorkspaceSettingsVersionRepository(db_path)
        payload = WorkspaceSettingsPayload()
        payload.research_defaults.model_matrix.base_model = "deepseek:deepseek-v4-flash"
        payload.research_defaults.model_matrix.route_overrides["writer"] = (
            WorkspaceModelRoute(mode="explicit", model="deepseek:writer-test")
        )
        settings_repo.create(
            settings_version_id="sv-1",
            workspace_id="w1",
            version=1,
            settings=payload,
            created_at=_utc_now_iso(),
            activated_at=_utc_now_iso(),
        )

        builder = AgentXRunConfigBuilder(settings_repo=settings_repo)
        execution_input = _make_execution_input()
        result = builder.build(
            settings_version_id="sv-1",
            execution_input=execution_input,
        )

        resolved = result["configurable"]["resolved_model_matrix"]
        assert resolved["final_writer"]["model"] == "deepseek:writer-test"
        assert resolved["final_writer"]["source"] == "group_override"
        assert resolved["coverage_planner"]["model"] == "deepseek:deepseek-v4-flash"
        assert result["configurable"]["final_report_model"] == "deepseek:writer-test"
