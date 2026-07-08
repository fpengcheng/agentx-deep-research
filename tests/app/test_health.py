from fastapi.testclient import TestClient

from open_deep_research_app.main import app


def test_health_endpoint_returns_ok():
    with TestClient(app) as client:
        response = client.get("/api/health")

        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "ok"
        assert body["app"] == "AgentX Research Workspace API"
        assert "schema_version" in body
