from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from open_deep_research_app.core import config as app_config
from open_deep_research_app.main import create_app
from open_deep_research_app.qa.domain.models import QAAnswerDraft


def _create_client() -> TestClient:
    app_config._settings = None
    return TestClient(create_app())


def _workspace_payload(title: str = "Workspace A") -> dict:
    return {"title": title, "settings": {}}


def test_responses_api_creates_qa_run_and_assistant_message(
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
        conversation_id = client.post(
            f"/api/workspaces/{workspace_id}/conversations",
            json={"title": "QA", "conversation_type": "workspace_qa"},
        ).json()["conversation_id"]
        source_id = client.post(
            f"/api/workspaces/{workspace_id}/sources/text",
            json={
                "title": "Hybrid Retrieval Notes",
                "text": "Hybrid retrieval combines sparse BM25 with dense retrieval and reranking.",
            },
        ).json()["source"]["workspace_source_id"]
        user_message = client.post(
            f"/api/workspaces/{workspace_id}/conversations/{conversation_id}/messages",
            json={
                "role": "user",
                "content": "Does hybrid retrieval combine sparse and dense retrieval?",
                "context_refs": [
                    {"resource_type": "workspace_source", "resource_id": source_id}
                ],
            },
        ).json()

        response = client.post(
            f"/api/workspaces/{workspace_id}/conversations/{conversation_id}/responses",
            json={"user_message_id": user_message["message_id"], "mode": "workspace_qa"},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "succeeded"
        assert body["assistant_message"]["role"] == "assistant"
        assert body["citations"]

        qa_runs = client.get(f"/api/workspaces/{workspace_id}/qa-runs").json()["items"]
        assert len(qa_runs) == 1
        qa_run = qa_runs[0]
        assert qa_run["user_message_id"] == user_message["message_id"]

        citations = client.get(
            f"/api/workspaces/{workspace_id}/conversations/{conversation_id}/messages/{body['assistant_message']['message_id']}/citations"
        ).json()["items"]
        assert citations


def test_workspace_qa_uses_model_matrix_route(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )
    seen = {}

    async def fake_generate(self, *, context, settings):
        del self
        seen["model"] = settings.model
        chunk_id = context.evidence_chunk_ids[0]
        return QAAnswerDraft(
            answer_markdown=f"The system uses hybrid retrieval. [[cite:{chunk_id}]]"
        )

    monkeypatch.setattr(
        "open_deep_research_app.qa.infrastructure.llm_gateway.WorkspaceQALLMGateway.generate",
        fake_generate,
    )

    with _create_client() as client:
        workspace_id = client.post(
            "/api/workspaces",
            json={
                "title": "QA",
                "settings": {
                    "research_defaults": {
                        "model_matrix": {
                            "base_model": "deepseek:deepseek-v4-flash",
                            "route_overrides": {
                                "workspace_qa": {
                                    "mode": "explicit",
                                    "model": "deepseek:workspace-qa-test",
                                }
                            },
                        }
                    }
                },
            },
        ).json()["workspace_id"]
        conversation_id = client.post(
            f"/api/workspaces/{workspace_id}/conversations",
            json={"title": "QA", "conversation_type": "workspace_qa"},
        ).json()["conversation_id"]
        source_id = client.post(
            f"/api/workspaces/{workspace_id}/sources/text",
            json={
                "title": "Hybrid Retrieval Notes",
                "text": "Hybrid retrieval combines sparse BM25 with dense retrieval and reranking.",
            },
        ).json()["source"]["workspace_source_id"]
        user_message = client.post(
            f"/api/workspaces/{workspace_id}/conversations/{conversation_id}/messages",
            json={
                "role": "user",
                "content": "Does hybrid retrieval combine sparse and dense retrieval?",
                "context_refs": [
                    {"resource_type": "workspace_source", "resource_id": source_id}
                ],
            },
        ).json()

        response = client.post(
            f"/api/workspaces/{workspace_id}/conversations/{conversation_id}/responses",
            json={"user_message_id": user_message["message_id"], "mode": "workspace_qa"},
        )

        assert response.status_code == 200, response.text
        assert seen["model"] == "deepseek:workspace-qa-test"
        qa_runs = client.get(f"/api/workspaces/{workspace_id}/qa-runs").json()["items"]
        assert qa_runs[0]["model_name"] == "deepseek:workspace-qa-test"


def test_responses_api_is_idempotent_for_same_user_message(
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
        conversation_id = client.post(
            f"/api/workspaces/{workspace_id}/conversations",
            json={"title": "QA", "conversation_type": "workspace_qa"},
        ).json()["conversation_id"]
        source_id = client.post(
            f"/api/workspaces/{workspace_id}/sources/text",
            json={
                "title": "Hybrid Retrieval Notes",
                "text": "Hybrid retrieval combines sparse BM25 with dense retrieval and reranking.",
            },
        ).json()["source"]["workspace_source_id"]
        user_message = client.post(
            f"/api/workspaces/{workspace_id}/conversations/{conversation_id}/messages",
            json={
                "role": "user",
                "content": "Does hybrid retrieval combine sparse and dense retrieval?",
                "context_refs": [
                    {"resource_type": "workspace_source", "resource_id": source_id}
                ],
            },
        ).json()

        first = client.post(
            f"/api/workspaces/{workspace_id}/conversations/{conversation_id}/responses",
            json={"user_message_id": user_message["message_id"], "mode": "workspace_qa"},
        ).json()
        second = client.post(
            f"/api/workspaces/{workspace_id}/conversations/{conversation_id}/responses",
            json={"user_message_id": user_message["message_id"], "mode": "workspace_qa"},
        ).json()

        assert first["qa_run_id"] == second["qa_run_id"]
        assert (
            first["assistant_message"]["message_id"]
            == second["assistant_message"]["message_id"]
        )


def test_responses_api_returns_insufficient_evidence_when_no_results(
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
        conversation_id = client.post(
            f"/api/workspaces/{workspace_id}/conversations",
            json={"title": "QA", "conversation_type": "workspace_qa"},
        ).json()["conversation_id"]
        source_id = client.post(
            f"/api/workspaces/{workspace_id}/sources/text",
            json={"title": "Unrelated", "text": "Only apples and bananas are here."},
        ).json()["source"]["workspace_source_id"]
        user_message = client.post(
            f"/api/workspaces/{workspace_id}/conversations/{conversation_id}/messages",
            json={
                "role": "user",
                "content": "How does HybridChunkRetriever work?",
                "context_refs": [
                    {"resource_type": "workspace_source", "resource_id": source_id}
                ],
            },
        ).json()

        response = client.post(
            f"/api/workspaces/{workspace_id}/conversations/{conversation_id}/responses",
            json={"user_message_id": user_message["message_id"], "mode": "workspace_qa"},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["insufficient_evidence"] is True
        assert body["citations"] == []
