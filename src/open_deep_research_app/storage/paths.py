from pathlib import Path

from open_deep_research_app.core.config import get_settings


def get_data_dir() -> Path:
    return get_settings().data_dir


def get_app_db_path() -> Path:
    return get_settings().app_db_path


def get_workspace_root() -> Path:
    return get_settings().workspace_root


def ensure_app_storage_dirs() -> None:
    settings = get_settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    settings.workspace_root.mkdir(parents=True, exist_ok=True)
    settings.app_db_path.parent.mkdir(parents=True, exist_ok=True)
