from datetime import UTC, datetime

from fastapi.testclient import TestClient

from open_deep_research_app.core import config as app_config
from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.db.migrations import run_migrations
from open_deep_research_app.main import create_app
from open_deep_research_app.model_routes.resolver import (
    DEFAULT_BASE_MODEL,
    model_for_route,
    resolve_model_matrix,
)
from open_deep_research_app.model_routes.workspace import resolve_workspace_model_route
from open_deep_research_app.research_runs.domain.enums import (
    ResearchArtifactType,
    ResearchAttemptStatus,
    ResearchRunStatus,
)
from open_deep_research_app.research_runs.domain.models import (
    ResearchRun,
    ResearchRunArtifact,
    ResearchRunAttempt,
)
from open_deep_research_app.research_runs.infrastructure.repositories import (
    ResearchArtifactRepository,
    ResearchRunRepository,
)
from open_deep_research_app.workspace.domain.settings import (
    WorkspaceModelMatrix,
    WorkspaceModelRoute,
    WorkspaceSettingsPayload,
)
from open_deep_research_app.workspace.infrastructure.repositories import (
    WorkspaceSettingsVersionRepository,
)


def _client() -> TestClient:
    app_config._settings = None
    return TestClient(create_app())


def test_resolver_applies_group_and_route_overrides():
    matrix = WorkspaceModelMatrix(
        base_model=DEFAULT_BASE_MODEL,
        route_overrides={
            "planning": WorkspaceModelRoute(
                mode="explicit",
                model="deepseek:planning",
            ),
            "dag_planner": WorkspaceModelRoute(
                mode="explicit",
                model="deepseek:dag",
            ),
            "red_agent": WorkspaceModelRoute(mode="disabled"),
        },
    )

    compact, resolved = resolve_model_matrix(matrix)

    assert compact["base_model"] == DEFAULT_BASE_MODEL
    assert resolved["coverage_planner"]["model"] == "deepseek:planning"
    assert resolved["coverage_planner"]["source"] == "group_override"
    assert resolved["dag_planner"]["model"] == "deepseek:dag"
    assert resolved["dag_planner"]["source"] == "route_override"
    assert resolved["red_agent"]["status"] == "disabled"
    assert model_for_route(resolved, "red_agent", DEFAULT_BASE_MODEL) == DEFAULT_BASE_MODEL


def test_model_route_endpoints_resolve_matrix(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv("AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces"))

    with _client() as client:
        defaults = client.get("/api/model-routes/defaults")
        assert defaults.status_code == 200
        assert "coverage_planner" in defaults.json()["routes"]

        catalog = client.get("/api/models/catalog")
        assert catalog.status_code == 200
        assert catalog.json()["items"][0]["model"] == DEFAULT_BASE_MODEL

        model_test = client.post(
            "/api/models/test",
            json={"model": DEFAULT_BASE_MODEL, "route": "coverage_planner"},
        )
        assert model_test.status_code == 200
        assert model_test.json()["required_capabilities"] == [
            "chat_ping",
            "structured_output",
        ]
        assert model_test.json()["status"] in {"passed", "unconfigured"}

        all_models = client.post("/api/models/test-all")
        assert all_models.status_code == 200
        assert all_models.json()["total"] >= 1

        resolved = client.post(
            "/api/model-routes/resolve",
            json={
                "model_matrix": {
                    "base_model": DEFAULT_BASE_MODEL,
                    "route_overrides": {
                        "writer": {
                            "mode": "explicit",
                            "model": "deepseek:writer",
                        }
                    },
                }
            },
        )
        assert resolved.status_code == 200
        body = resolved.json()
        assert body["resolved_model_matrix"]["final_writer"]["model"] == (
            "deepseek:writer"
        )
        assert body["resolved_model_matrix"]["coverage_planner"]["model"] == (
            DEFAULT_BASE_MODEL
        )


def test_workspace_model_route_uses_active_settings(tmp_path):
    db_path = tmp_path / "app.db"

    run_migrations(db_path)
    with get_connection(db_path) as conn:
        conn.execute(
            "INSERT INTO workspaces (workspace_id, slug, title, status, created_at, updated_at) "
            "VALUES ('w1', 'w1', 'Test', 'active', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.commit()

    payload = WorkspaceSettingsPayload()
    payload.research_defaults.model_matrix.route_overrides["final_writer"] = (
        WorkspaceModelRoute(mode="explicit", model="deepseek:writer-route")
    )
    repo = WorkspaceSettingsVersionRepository(db_path)
    repo.create(
        settings_version_id="sv-1",
        workspace_id="w1",
        version=1,
        settings=payload,
        created_at="2026-01-01T00:00:00",
        activated_at="2026-01-01T00:00:00",
    )
    with get_connection(db_path) as conn:
        conn.execute(
            "UPDATE workspaces SET active_settings_version_id = ? WHERE workspace_id = ?",
            ("sv-1", "w1"),
        )
        conn.commit()

    assert (
        resolve_workspace_model_route(
            workspace_id="w1",
            route="final_writer",
            db_path=db_path,
        )
        == "deepseek:writer-route"
    )


def test_run_model_routes_endpoint_reads_resolved_model_matrix(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv("AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces"))

    db_path = tmp_path / "data" / "app.db"
    run_migrations(db_path)
    now = datetime.now(UTC)

    with get_connection(db_path) as conn:
        conn.execute("PRAGMA foreign_keys = OFF")
        conn.execute(
            "INSERT INTO workspaces (workspace_id, slug, title, status, created_at, updated_at) "
            "VALUES ('w-routes', 'w-routes', 'Routes', 'active', ?, ?)",
            (now.isoformat(), now.isoformat()),
        )
        conn.execute(
            "INSERT INTO research_input_snapshots ("
            "snapshot_id, schema_version, compiler_version, workspace_id, "
            "research_plan_id, plan_version_id, plan_content_hash, "
            "coverage_plan_id, coverage_version_id, coverage_content_hash, "
            "settings_version_id, source_scope_json, research_brief_override, "
            "coverage_plan_override_json, coverage_dependency_order_json, "
            "compile_diagnostics_json, checksum, created_at"
            ") VALUES ("
            "'snap-routes', '1.0', 'test', 'w-routes', "
            "'plan-routes', 'plan-version-routes', 'plan-hash', "
            "'coverage-routes', 'coverage-version-routes', 'coverage-hash', "
            "'settings-routes', '{}', '', '{}', '[]', '{}', 'sha256:test', ?"
            ")",
            (now.isoformat(),),
        )
        conn.commit()

    run_repo = ResearchRunRepository(db_path)
    run_repo.create(
        ResearchRun(
            research_run_id="run-routes",
            workspace_id="w-routes",
            snapshot_id="snap-routes",
            status=ResearchRunStatus.completed,
            created_at=now,
            updated_at=now,
        )
    )
    from open_deep_research_app.research_runs.infrastructure.repositories import (
        ResearchAttemptRepository,
    )

    ResearchAttemptRepository(db_path).create(
        ResearchRunAttempt(
            attempt_id="attempt-routes",
            research_run_id="run-routes",
            attempt_number=1,
            status=ResearchAttemptStatus.completed,
            created_at=now,
        )
    )
    ResearchArtifactRepository(db_path).create(
        ResearchRunArtifact(
            artifact_id="artifact-routes",
            research_run_id="run-routes",
            attempt_id="attempt-routes",
            artifact_type=ResearchArtifactType.run_manifest,
            content_json=(
                '{"resolved_model_matrix":{"final_writer":'
                '{"model":"deepseek:writer","source":"route_override",'
                '"status":"configured"}}}'
            ),
            content_text=None,
            file_path=None,
            checksum=None,
            metadata_json=None,
            created_at=now,
        )
    )

    with _client() as client:
        response = client.get("/api/model-routes/run/run-routes")

    assert response.status_code == 200
    body = response.json()
    assert body["resolved_model_matrix"]["final_writer"]["model"] == "deepseek:writer"
    final_writer = next(
        item for item in body["routes"] if item["route"] == "final_writer"
    )
    assert final_writer["model"] == "deepseek:writer"
    assert final_writer["test"]["route"] == "final_writer"
