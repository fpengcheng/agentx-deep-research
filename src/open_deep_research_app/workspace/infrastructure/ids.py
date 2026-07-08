"""Shared UUIDv7-like ID helpers for workspace resources."""

from __future__ import annotations

import secrets
import time
import uuid


def uuid7() -> uuid.UUID:
    """Generate a UUIDv7-compatible identifier.

    Python 3.11 does not ship uuid.uuid7 yet, so we compose the bit layout
    directly from the RFC 9562 field structure.
    """

    timestamp_ms = int(time.time_ns() // 1_000_000) & ((1 << 48) - 1)
    rand_a = secrets.randbits(12)
    rand_b = secrets.randbits(62)
    value = (
        (timestamp_ms << 80)
        | (0x7 << 76)
        | (rand_a << 64)
        | (0b10 << 62)
        | rand_b
    )
    return uuid.UUID(int=value)


def uuid7_str() -> str:
    return str(uuid7())

