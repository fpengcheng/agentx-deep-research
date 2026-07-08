"""Phase 4 domain enums."""

from __future__ import annotations

from enum import Enum


class ResearchPlanStatus(str, Enum):
    active = "active"
    archived = "archived"


class PlanVersionStatus(str, Enum):
    draft = "draft"
    confirmed = "confirmed"
    superseded = "superseded"


class CoveragePlanStatus(str, Enum):
    active = "active"
    archived = "archived"


class CoverageVersionStatus(str, Enum):
    draft = "draft"
    confirmed = "confirmed"
    stale = "stale"
    superseded = "superseded"


class GenerationMethod(str, Enum):
    manual = "manual"
    system_draft = "system_draft"
    llm_draft = "llm_draft"
    llm_revision = "llm_revision"


class CoveragePriority(str, Enum):
    required = "required"
    high = "high"
    medium = "medium"
    optional = "optional"


class CoverageCategory(str, Enum):
    background = "background"
    method = "method"
    comparison = "comparison"
    performance = "performance"
    cost = "cost"
    risk = "risk"
    regulation = "regulation"
    market = "market"
    timeline = "timeline"
    limitation = "limitation"
    future = "future"
    custom = "custom"
