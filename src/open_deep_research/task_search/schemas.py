"""Schemas for adaptive task search."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class SearchAction(str, Enum):
    """Actions the LLM evaluator can decide on."""

    SEARCH = "search"
    CALL_TOOL = "call_tool"
    STOP = "stop"


@dataclass
class TaskSearchDecision:
    """LLM evaluator decision for the next search step."""

    action: SearchAction
    new_query: str = ""
    tool_name: str = ""
    tool_args: dict[str, Any] = field(default_factory=dict)
    reasoning: str = ""


@dataclass
class SearchRound:
    """One round of search within an adaptive task loop."""

    round: int
    query: str
    action: str  # "search" from planner, or "llm_generated"
    retrieval_status: str
    provider: str
    source_count: int
    effective_source_count: int
    evidence_ids: list[int] = field(default_factory=list)
    fallback_used: bool = False
    tool_name: str = ""
    tool_args: dict[str, Any] = field(default_factory=dict)


@dataclass
class TaskSearchTrace:
    """Full adaptive search trace for one DAG task."""

    enabled: bool
    total_rounds: int
    max_rounds: int
    stop_reason: str  # "evidence_sufficient" | "max_rounds_reached" | "token_limit"
    rounds: list[SearchRound] = field(default_factory=list)
