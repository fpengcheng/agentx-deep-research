from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from open_deep_research_app.core import config as app_config
from open_deep_research_app.main import create_app


def _create_client() -> TestClient:
    app_config._settings = None
    return TestClient(create_app())


def _workspace_payload(title: str = "Workspace A") -> dict:
    return {"title": title, "settings": {}}


def test_retrieval_test_returns_workspace_scoped_results(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )

    with _create_client() as client:
        workspace_id = client.post(
            "/api/workspaces", json=_workspace_payload()
        ).json()["workspace_id"]
        source = client.post(
            f"/api/workspaces/{workspace_id}/sources/text",
            json={
                "title": "Hybrid Retrieval Notes",
                "text": "Hybrid retrieval combines sparse BM25 with dense retrieval and reranking.",
            },
        ).json()["source"]

        response = client.post(
            f"/api/workspaces/{workspace_id}/retrieval-tests",
            json={
                "query": "hybrid sparse dense retrieval reranking",
                "workspace_source_ids": [source["workspace_source_id"]],
                "profile": "fts_only",
                "top_k": 5,
                "rerank": False,
            },
        )
        assert response.status_code == 200
        body = response.json()
        assert body["results"]
        assert body["results"][0]["workspace_source_id"] == source["workspace_source_id"]
        assert body["trace"]["selected_count"] >= 1


def test_evidence_detail_returns_chunk_and_blocks_other_workspace(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )

    with _create_client() as client:
        workspace_a = client.post(
            "/api/workspaces", json=_workspace_payload("Workspace A")
        ).json()["workspace_id"]
        workspace_b = client.post(
            "/api/workspaces", json=_workspace_payload("Workspace B")
        ).json()["workspace_id"]

        response = client.post(
            f"/api/workspaces/{workspace_a}/sources/text",
            json={"title": "Evidence", "text": "This chunk belongs to workspace A."},
        )
        source = response.json()["source"]

        retrieval = client.post(
            f"/api/workspaces/{workspace_a}/retrieval-tests",
            json={
                "query": "workspace A chunk evidence",
                "workspace_source_ids": [source["workspace_source_id"]],
                "profile": "fts_only",
                "top_k": 5,
                "rerank": False,
            },
        ).json()
        chunk_id = retrieval["results"][0]["chunk_id"]

        detail = client.get(f"/api/workspaces/{workspace_a}/evidence/{chunk_id}")
        assert detail.status_code == 200
        body = detail.json()
        assert body["chunk_id"] == chunk_id
        assert body["workspace_source_id"] == source["workspace_source_id"]

        blocked = client.get(f"/api/workspaces/{workspace_b}/evidence/{chunk_id}")
        assert blocked.status_code == 404
