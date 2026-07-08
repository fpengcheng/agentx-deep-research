"""Compatibility entrypoint for the Research Flow auto worker."""

from __future__ import annotations

from open_deep_research_app.research_flow.worker import main, main_loop

__all__ = ["main", "main_loop"]
