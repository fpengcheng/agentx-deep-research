from fastapi import APIRouter

from open_deep_research_app.core.config import get_settings
from open_deep_research_app.db.app_db import get_schema_version
from open_deep_research_app.schemas.common import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    settings = get_settings()
    return HealthResponse(
        status="ok",
        app=settings.app_name,
        env=settings.app_env,
        schema_version=get_schema_version(),
    )
