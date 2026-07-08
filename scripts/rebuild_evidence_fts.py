#!/usr/bin/env python
"""Rebuild AgentX evidence chunk FTS indexes for one evidence database."""

from __future__ import annotations

import argparse
from pathlib import Path

from open_deep_research.evidence.evidence_store import EvidenceStore


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "db_path",
        type=Path,
        help="Path to the run-scoped evidence SQLite database.",
    )
    args = parser.parse_args()
    store = EvidenceStore(str(args.db_path))
    rebuilt = store.rebuild_chunk_fts()
    print(f"Rebuilt FTS rows for {rebuilt} chunks in {args.db_path}")


if __name__ == "__main__":
    main()
