# Phase 7 Known Limitations

## Not in MVP
- Red-Blue Verifier (use /verifications deterministic_lite instead)
- Claim-Level Verifier
- Insight Layer / RACE Revision
- Paper Card / Compare / Mini Review
- Advanced DAG graph visualization
- Rich text editor
- PDF export
- Multi-user authentication
- WebSocket / SSE real-time updates

## Frontend Limitations
- PDF upload uses native XMLHttpRequest (typed client limitation for multipart)
- Chunk preview only shows BFF-aggregated data, not raw evidence.db chunks
- Source metadata filtering is minimal (no search, no type filter)
- Report follow-up panel is a stub — full QA flow present but not integrated in report page
- History timeline does not include ingestion jobs or plans

## Backend Limitations
- Standard Verifier not validated at runtime (DEFERRED_BY_SCOPE since Phase 6)
- 1 pre-existing test failure (test_phase6_api — URL path in test)
- 18 pre-existing ruff errors in core/ library code

## Testing Limitations
- Playwright E2E is route smoke only, not real LLM execution
- Real runtime smoke requires manual preparation of ingested Workspace
