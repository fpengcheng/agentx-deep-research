"""Evidence reference canonicalization and validation for research progression."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from typing import Any


def canonicalize_evidence_refs(
    entries: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    return sorted(
        [
            dict(
                research_run_id=e["research_run_id"],
                attempt_id=e.get("attempt_id", ""),
                evidence_id=e["evidence_id"],
            )
            for e in entries
        ],
        key=lambda x: (x["research_run_id"], x["attempt_id"], x["evidence_id"]),
    )


def calculate_evidence_refs_checksum(
    entries: list[dict[str, Any]],
) -> str:
    canonical = json.dumps(
        canonicalize_evidence_refs(entries),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def validate_global_evidence_refs(
    entries: list[dict[str, Any]],
) -> list[str]:
    errors: list[str] = []
    for i, entry in enumerate(entries):
        if not isinstance(entry.get("research_run_id"), str) or not entry["research_run_id"]:
            errors.append(f"Entry {i}: missing research_run_id")
        if not isinstance(entry.get("evidence_id"), str) or not entry["evidence_id"]:
            errors.append(f"Entry {i}: missing evidence_id")
        if "attempt_id" in entry and not isinstance(entry["attempt_id"], str):
            errors.append(f"Entry {i}: invalid attempt_id type")
    return errors


def calculate_source_set_checksum(
    run_ids: list[str],
    attempts: dict[str, str],
    roles: dict[str, str],
) -> str:
    canonical = json.dumps(
        dict(
            run_ids=sorted(run_ids),
            attempts=dict(sorted(attempts.items())),
            roles=dict(sorted(roles.items())),
        ),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _utc_now_iso() -> str:
    return _utc_now().isoformat()


def _json_dump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True)
