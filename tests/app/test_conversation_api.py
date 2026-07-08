from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from open_deep_research_app.core import config as app_config
from open_deep_research_app.main import create_app


def _create_client() -> TestClient:
    app_config._settings = None
    return TestClient(create_app())


def _workspace_payload() -> dict:
    return {"title": "Workspace A", "settings": {}}


def test_conversation_message_and_attachment_promote_flow(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )

    with _create_client() as client:
        workspace_id = client.post("/api/workspaces", json=_workspace_payload()).json()[
            "workspace_id"
        ]

        conversation = client.post(
            f"/api/workspaces/{workspace_id}/conversations",
            json={"title": "Workspace QA", "conversation_type": "workspace_qa"},
        )
        assert conversation.status_code == 200
        conversation_id = conversation.json()["conversation_id"]

        message = client.post(
            f"/api/workspaces/{workspace_id}/conversations/{conversation_id}/messages",
            json={"role": "user", "content": "请总结这份材料"},
        )
        assert message.status_code == 200
        listed_messages = client.get(
            f"/api/workspaces/{workspace_id}/conversations/{conversation_id}/messages"
        )
        assert listed_messages.status_code == 200
        assert len(listed_messages.json()["items"]) == 1

        attachment = client.post(
            f"/api/workspaces/{workspace_id}/conversations/{conversation_id}/attachments",
            files={
                "file": ("notes.txt", b"temporary attachment content", "text/plain")
            },
        )
        assert attachment.status_code == 200
        attachment_id = attachment.json()["attachment_id"]

        source_list_before = client.get(
            f"/api/workspaces/{workspace_id}/sources"
        ).json()["items"]
        assert len(source_list_before) == 0

        promote = client.post(
            f"/api/workspaces/{workspace_id}/attachments/{attachment_id}/promote"
        )
        assert promote.status_code == 200
        promoted_source_id = promote.json()["source"]["workspace_source_id"]
        assert promote.json()["job"]["status"] == "completed"

        source_list_after = client.get(
            f"/api/workspaces/{workspace_id}/sources"
        ).json()["items"]
        assert len(source_list_after) == 1
        assert source_list_after[0]["workspace_source_id"] == promoted_source_id

        promote_again = client.post(
            f"/api/workspaces/{workspace_id}/attachments/{attachment_id}/promote"
        )
        assert promote_again.status_code == 200
        assert (
            promote_again.json()["attachment"]["promoted_workspace_source_id"]
            == promoted_source_id
        )


def test_archived_conversation_rejects_new_messages(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )

    with _create_client() as client:
        workspace_id = client.post("/api/workspaces", json=_workspace_payload()).json()[
            "workspace_id"
        ]
        conversation_id = client.post(
            f"/api/workspaces/{workspace_id}/conversations",
            json={"title": "Preparation", "conversation_type": "research_preparation"},
        ).json()["conversation_id"]
        client.post(
            f"/api/workspaces/{workspace_id}/conversations/{conversation_id}/archive"
        )
        response = client.post(
            f"/api/workspaces/{workspace_id}/conversations/{conversation_id}/messages",
            json={"role": "user", "content": "should fail"},
        )
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "CONVERSATION_ARCHIVED"

        attachment_response = client.post(
            f"/api/workspaces/{workspace_id}/conversations/{conversation_id}/attachments",
            files={"file": ("notes.txt", b"blocked", "text/plain")},
        )
        assert attachment_response.status_code == 409
        assert attachment_response.json()["error"]["code"] == "CONVERSATION_ARCHIVED"


def test_cross_workspace_attachment_promote_is_blocked(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )

    with _create_client() as client:
        workspace_a = client.post("/api/workspaces", json=_workspace_payload()).json()[
            "workspace_id"
        ]
        workspace_b = client.post(
            "/api/workspaces", json={"title": "Workspace B", "settings": {}}
        ).json()["workspace_id"]

        conversation_id = client.post(
            f"/api/workspaces/{workspace_a}/conversations",
            json={"title": "Workspace QA", "conversation_type": "workspace_qa"},
        ).json()["conversation_id"]
        attachment_id = client.post(
            f"/api/workspaces/{workspace_a}/conversations/{conversation_id}/attachments",
            files={"file": ("notes.txt", b"temp", "text/plain")},
        ).json()["attachment_id"]

        response = client.post(
            f"/api/workspaces/{workspace_b}/attachments/{attachment_id}/promote"
        )
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "CROSS_WORKSPACE_RESOURCE_ACCESS"


def test_cross_workspace_conversation_access_is_blocked(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )

    with _create_client() as client:
        workspace_a = client.post("/api/workspaces", json=_workspace_payload()).json()[
            "workspace_id"
        ]
        workspace_b = client.post(
            "/api/workspaces", json={"title": "Workspace B", "settings": {}}
        ).json()["workspace_id"]

        conversation_id = client.post(
            f"/api/workspaces/{workspace_a}/conversations",
            json={"title": "Workspace QA", "conversation_type": "workspace_qa"},
        ).json()["conversation_id"]

        response = client.get(
            f"/api/workspaces/{workspace_b}/conversations/{conversation_id}"
        )
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "CONVERSATION_NOT_FOUND"


def test_missing_conversation_and_attachment_errors_are_exposed(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )

    with _create_client() as client:
        workspace_id = client.post("/api/workspaces", json=_workspace_payload()).json()[
            "workspace_id"
        ]

        conversation_response = client.get(
            f"/api/workspaces/{workspace_id}/conversations/missing-conversation"
        )
        assert conversation_response.status_code == 404
        assert conversation_response.json()["error"]["code"] == "CONVERSATION_NOT_FOUND"

        attachment_response = client.post(
            f"/api/workspaces/{workspace_id}/attachments/missing-attachment/promote"
        )
        assert attachment_response.status_code == 404
        assert attachment_response.json()["error"]["code"] == "ATTACHMENT_NOT_FOUND"


def test_archived_workspace_blocks_new_conversation(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )

    with _create_client() as client:
        workspace_id = client.post("/api/workspaces", json=_workspace_payload()).json()[
            "workspace_id"
        ]
        client.post(f"/api/workspaces/{workspace_id}/archive")

        response = client.post(
            f"/api/workspaces/{workspace_id}/conversations",
            json={"title": "Blocked", "conversation_type": "workspace_qa"},
        )
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "WORKSPACE_ARCHIVED"


def test_report_followup_conversation_type_is_supported(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )

    with _create_client() as client:
        workspace_id = client.post("/api/workspaces", json=_workspace_payload()).json()[
            "workspace_id"
        ]
        response = client.post(
            f"/api/workspaces/{workspace_id}/conversations",
            json={"title": "Report Follow-up", "conversation_type": "report_followup"},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["conversation_type"] == "report_followup"
        assert body["title"] == "Report Follow-up"


def test_unsupported_conversation_types_are_rejected(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )

    with _create_client() as client:
        workspace_id = client.post("/api/workspaces", json=_workspace_payload()).json()[
            "workspace_id"
        ]
        response = client.post(
            f"/api/workspaces/{workspace_id}/conversations",
            json={"title": "Not Yet", "conversation_type": "coverage_followup"},
        )
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "INVALID_STATE_TRANSITION"


def test_message_context_refs_accept_same_workspace_resources(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )

    with _create_client() as client:
        workspace_id = client.post("/api/workspaces", json=_workspace_payload()).json()[
            "workspace_id"
        ]
        conversation_id = client.post(
            f"/api/workspaces/{workspace_id}/conversations",
            json={"title": "Workspace QA", "conversation_type": "workspace_qa"},
        ).json()["conversation_id"]
        source_id = client.post(
            f"/api/workspaces/{workspace_id}/sources/text",
            json={"title": "Text Source", "text": "same workspace context"},
        ).json()["source"]["workspace_source_id"]
        attachment_id = client.post(
            f"/api/workspaces/{workspace_id}/conversations/{conversation_id}/attachments",
            files={"file": ("notes.txt", b"context attachment", "text/plain")},
        ).json()["attachment_id"]

        response = client.post(
            f"/api/workspaces/{workspace_id}/conversations/{conversation_id}/messages",
            json={
                "role": "user",
                "content": "use refs",
                "context_refs": [
                    {
                        "resource_type": "workspace_source",
                        "resource_id": source_id,
                    },
                    {
                        "resource_type": "conversation",
                        "resource_id": conversation_id,
                    },
                    {
                        "resource_type": "attachment",
                        "resource_id": attachment_id,
                    },
                ],
            },
        )
        assert response.status_code == 200


def test_message_context_refs_reject_cross_workspace_resources(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )

    with _create_client() as client:
        workspace_a = client.post("/api/workspaces", json=_workspace_payload()).json()[
            "workspace_id"
        ]
        workspace_b = client.post(
            "/api/workspaces", json={"title": "Workspace B", "settings": {}}
        ).json()["workspace_id"]

        conversation_a = client.post(
            f"/api/workspaces/{workspace_a}/conversations",
            json={"title": "Workspace QA", "conversation_type": "workspace_qa"},
        ).json()["conversation_id"]
        source_b = client.post(
            f"/api/workspaces/{workspace_b}/sources/text",
            json={"title": "Text Source", "text": "cross workspace"},
        ).json()["source"]["workspace_source_id"]

        response = client.post(
            f"/api/workspaces/{workspace_a}/conversations/{conversation_a}/messages",
            json={
                "role": "user",
                "content": "cross refs",
                "context_refs": [
                    {
                        "resource_type": "workspace_source",
                        "resource_id": source_b,
                    }
                ],
            },
        )
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "CROSS_WORKSPACE_RESOURCE_ACCESS"
