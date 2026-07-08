from fastapi.testclient import TestClient

from open_deep_research_app.db.app_db import get_schema_version
from open_deep_research_app.db.migrations import MIGRATIONS
from open_deep_research_app.main import app


def test_app_db_schema_version_exists():
    with TestClient(app) as client:
        client.get("/api/health")
        version = get_schema_version()
        assert version == MIGRATIONS[-1].revision
