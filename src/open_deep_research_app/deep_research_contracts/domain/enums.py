"""Deep research contract enums."""

from __future__ import annotations

from enum import Enum


class ArtifactContractStatus(str, Enum):
    pass_ = "pass"
    warning = "warning"
    fail = "fail"


class ArtifactRequirementStatus(str, Enum):
    present = "present"
    missing = "missing"
    not_applicable = "not_applicable"


class BaselineSnapshotStatus(str, Enum):
    complete = "complete"
    partial = "partial"
    incomplete = "incomplete"
    failed = "failed"

