import os
from pathlib import Path

from pydantic import BaseModel, Field


class AppSettings(BaseModel):
    app_name: str = "AgentX Research Workspace API"
    app_env: str = Field(default_factory=lambda: os.getenv("APP_ENV", "local"))

    data_dir: Path = Field(
        default_factory=lambda: Path(os.getenv("AGENTX_APP_DATA_DIR", "data"))
    )
    app_db_path: Path = Field(
        default_factory=lambda: Path(
            os.getenv("AGENTX_APP_DB_PATH", "data/app.db")
        )
    )
    workspace_root: Path = Field(
        default_factory=lambda: Path(
            os.getenv("AGENTX_WORKSPACE_ROOT", "data/workspaces")
        )
    )

    enable_cors: bool = Field(
        default_factory=lambda: os.getenv("AGENTX_ENABLE_CORS", "true").lower()
        == "true"
    )


_settings: AppSettings | None = None


def get_settings() -> AppSettings:
    global _settings
    if _settings is None:
        _settings = AppSettings()
    return _settings
