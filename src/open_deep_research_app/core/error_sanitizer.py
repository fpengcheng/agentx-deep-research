"""Helpers for sanitizing exception messages before returning them to clients."""

from __future__ import annotations

import os


def sanitize_exception_message(exc: Exception) -> str:
    if isinstance(exc, FileNotFoundError):
        return "Required source asset is unavailable."
    if isinstance(exc, PermissionError):
        return "Storage operation failed."
    if isinstance(exc, OSError):
        return "File system operation failed."
    message = str(exc)
    if os.path.isabs(message):
        return "Internal operation failed."
    return message
