import uuid
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from open_deep_research_app.api import health
from open_deep_research_app.core.config import get_settings
from open_deep_research_app.core.errors import AppError, app_error_handler
from open_deep_research_app.core.request_context import set_request_id
from open_deep_research_app.db.migrations import run_migrations
from open_deep_research_app.guided_research.api.routes import router as guided_router
from open_deep_research_app.model_routes.api import router as model_routes_router
from open_deep_research_app.qa.api.routes import router as qa_router
from open_deep_research_app.report_review.api.routes import router as rr_router
from open_deep_research_app.research_control.api.routes import router as rc_router
from open_deep_research_app.research_flow.api.routes import router as rf_router
from open_deep_research_app.research_progression.api.routes import router as rp_router
from open_deep_research_app.research_runs.api.routes import router as run_router
from open_deep_research_app.storage.paths import ensure_app_storage_dirs
from open_deep_research_app.ui_read_models.api.routes import router as ui_router
from open_deep_research_app.workspace.api.conversations import (
    router as conversation_router,
)
from open_deep_research_app.workspace.api.sources import router as source_router
from open_deep_research_app.workspace.api.workspaces import router as workspace_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    load_dotenv()
    ensure_app_storage_dirs()
    run_migrations()
    yield


def create_app() -> FastAPI:
    settings = get_settings()

    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        lifespan=lifespan,
    )

    if settings.enable_cors:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=["*"],
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    app.add_exception_handler(AppError, app_error_handler)

    @app.middleware("http")
    async def request_context_middleware(request, call_next):
        request_id = uuid.uuid4().hex
        set_request_id(request_id)
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response

    app.include_router(health.router, prefix="/api")
    app.include_router(model_routes_router)
    app.include_router(workspace_router, prefix="/api")
    app.include_router(source_router, prefix="/api")
    app.include_router(conversation_router, prefix="/api")
    app.include_router(qa_router, prefix="/api")
    app.include_router(guided_router)
    app.include_router(rc_router)
    app.include_router(run_router)
    app.include_router(rp_router)
    app.include_router(rr_router)
    app.include_router(rf_router)
    app.include_router(ui_router)

    return app


app = create_app()
