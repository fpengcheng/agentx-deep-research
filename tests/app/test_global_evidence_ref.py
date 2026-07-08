"""Tests for GlobalEvidenceRef domain model."""

from __future__ import annotations

from open_deep_research_app.research_progression.domain.models import (
    GlobalEvidenceRef,
)


def test_creation():
    ref = GlobalEvidenceRef(
        research_run_id="run-123",
        attempt_id="att-456",
        evidence_id="ev-789",
    )
    assert ref.research_run_id == "run-123"
    assert ref.attempt_id == "att-456"
    assert ref.evidence_id == "ev-789"


def test_serialization_evref_format():
    ref = GlobalEvidenceRef(
        research_run_id="run-abc",
        attempt_id="att-def",
        evidence_id="ev-ghi",
    )
    evref = f"evref://{ref.research_run_id}/{ref.attempt_id}/{ref.evidence_id}"
    assert evref == "evref://run-abc/att-def/ev-ghi"


def test_parsing_from_dict():
    data = {
        "research_run_id": "run-1",
        "attempt_id": "att-1",
        "evidence_id": "ev-1",
    }
    ref = GlobalEvidenceRef(**data)
    assert ref.research_run_id == "run-1"
    assert ref.attempt_id == "att-1"
    assert ref.evidence_id == "ev-1"


def test_equality():
    ref1 = GlobalEvidenceRef(
        research_run_id="r1",
        attempt_id="a1",
        evidence_id="e1",
    )
    ref2 = GlobalEvidenceRef(
        research_run_id="r1",
        attempt_id="a1",
        evidence_id="e1",
    )
    ref3 = GlobalEvidenceRef(
        research_run_id="r1",
        attempt_id="a1",
        evidence_id="e2",
    )

    assert ref1 == ref2
    assert ref1 != ref3
    assert ref1.model_dump() == ref2.model_dump()
