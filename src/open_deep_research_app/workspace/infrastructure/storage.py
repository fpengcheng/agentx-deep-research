"""Storage adapter implementations for workspace files."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Protocol

from open_deep_research_app.core.errors import AppError
from open_deep_research_app.workspace.domain.errors import STORAGE_OPERATION_FAILED


class StorageAdapter(Protocol):
    def write_bytes(self, key: str, data: bytes) -> None: ...
    def read_bytes(self, key: str) -> bytes: ...
    def write_text(self, key: str, data: str) -> None: ...
    def read_text(self, key: str) -> str: ...
    def exists(self, key: str) -> bool: ...
    def delete(self, key: str) -> None: ...
    def delete_prefix(self, prefix: str) -> None: ...
    def list(self, prefix: str) -> list[str]: ...


class LocalStorageAdapter:
    """Filesystem-backed storage rooted at the app data directory."""

    def __init__(self, root_dir: Path) -> None:
        self.root_dir = root_dir.resolve()
        self.root_dir.mkdir(parents=True, exist_ok=True)

    def resolve_path(self, key: str) -> Path:
        normalized = key.strip().replace("\\", "/").lstrip("/")
        if not normalized:
            raise AppError(
                code=STORAGE_OPERATION_FAILED,
                message="Storage key cannot be empty.",
                status_code=400,
            )
        candidate = (self.root_dir / normalized).resolve()
        if os.path.commonpath([str(self.root_dir), str(candidate)]) != str(
            self.root_dir
        ):
            raise AppError(
                code=STORAGE_OPERATION_FAILED,
                message="Storage key escapes the configured root.",
                status_code=400,
            )
        return candidate

    def write_bytes(self, key: str, data: bytes) -> None:
        path = self.resolve_path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
            tmp.write(data)
            temp_path = Path(tmp.name)
        temp_path.replace(path)

    def read_bytes(self, key: str) -> bytes:
        return self.resolve_path(key).read_bytes()

    def write_text(self, key: str, data: str) -> None:
        self.write_bytes(key, data.encode("utf-8"))

    def read_text(self, key: str) -> str:
        return self.read_bytes(key).decode("utf-8")

    def exists(self, key: str) -> bool:
        return self.resolve_path(key).exists()

    def delete(self, key: str) -> None:
        path = self.resolve_path(key)
        if path.exists():
            path.unlink()

    def delete_prefix(self, prefix: str) -> None:
        path = self.resolve_path(prefix)
        if not path.exists():
            return
        if path.is_file():
            path.unlink()
            return
        for child in sorted(path.rglob("*"), reverse=True):
            if child.is_file():
                child.unlink()
            else:
                child.rmdir()
        path.rmdir()

    def list(self, prefix: str) -> list[str]:
        path = self.resolve_path(prefix)
        if not path.exists():
            return []
        if path.is_file():
            return [prefix]
        return [
            str(item.relative_to(self.root_dir)).replace("\\", "/")
            for item in sorted(path.rglob("*"))
            if item.is_file()
        ]
