from __future__ import annotations

import logging
from pathlib import Path

from fastapi.testclient import TestClient

from open_deep_research_app.core import config as app_config
from open_deep_research_app.main import create_app


def _create_client() -> TestClient:
    app_config._settings = None
    return TestClient(create_app())


def test_phase2_logs_emit_key_workspace_events(tmp_path: Path, monkeypatch, caplog):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )

    caplog.set_level(logging.INFO)

    with _create_client() as client:
        workspace_id = client.post(
            "/api/workspaces",
            json={"title": "Workspace A", "settings": {}},
        ).json()["workspace_id"]

        client.post(
            f"/api/workspaces/{workspace_id}/sources/text",
            json={"title": "Text Source", "text": "log me"},
        )

        client.post(f"/api/workspaces/{workspace_id}/archive")
        client.post(
            f"/api/workspaces/{workspace_id}/sources/text",
            json={"title": "Blocked", "text": "blocked"},
        )

    messages = [record.message for record in caplog.records]
    assert "workspace_created" in messages
    assert "source_created" in messages
    assert "ingestion_started" in messages
    assert "ingestion_stage_changed" in messages
    assert "ingestion_completed" in messages
    assert "workspace_archived" in messages
    assert "workspace_access_blocked" in messages
