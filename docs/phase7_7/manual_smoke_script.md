# Research Workspace Manual Smoke Script

## Setup

Before starting, make sure the model/provider environment is available in the
shell that starts the backend and workers. For the current Research Flow path,
coverage and DAG planning use the configured research model, and the workspace
QA default is `deepseek:deepseek-v4-flash`.

```bash
# Optional preflight: prints only whether variables are present.
python - <<'PY'
import os
for name in ["DEEPSEEK_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "TAVILY_API_KEY"]:
    print(f"{name}={'present' if os.getenv(name) else 'missing'}")
PY
```

Start the full local stack:

```bash
# Terminal 1: Backend API
uv run uvicorn open_deep_research_app.main:app --host 0.0.0.0 --port 8000

# Terminal 2: Research Worker
uv run python -m open_deep_research_app.research_runs.worker

# Terminal 3: Report Worker
uv run python -m open_deep_research_app.report_review.worker

# Terminal 4: Research Flow Worker
uv run python -m open_deep_research_app.research_flow.worker

# Terminal 5: Frontend
cd frontend && npm run dev
```

`scripts/start-all.sh` also starts backend, research worker, report worker,
guided research worker, research flow worker, and frontend together.

## Steps

1. Open http://localhost:5173/workspaces
2. Create a workspace named "Research Flow Smoke".
3. Add at least one Text source. Add a PDF or URL source if provider/network conditions allow.
4. Open Sources and verify the source reaches `ready`; inspect chunk/evidence previews and process logs.
5. Run a source-scoped Retrieval Test and verify at least one hit.
6. Open Research from the workspace dashboard or sidebar.
7. Enter a research question.
8. Keep the default `all_ready` source scope and verify external search is off by default.
9. Click Start Research and confirm the URL stays under `/workspaces/:workspaceId/research/:sessionId`.
10. Wait for Coverage Plan generation.
11. Edit at least one Coverage item and verify save state returns to saved.
12. Confirm Coverage Plan now, or wait past the backend deadline and confirm the worker advances it.
13. Wait for DAG Plan generation.
14. Edit an allowed DAG task field: title, description, expected output, or priority.
15. Confirm DAG Plan now, or wait past the backend deadline and confirm the worker starts the run.
16. Watch DAG Research Running in the same Research Flow page; verify tasks/events/evidence/artifact counts update.
17. Wait for automatic Report generation and transition into Report Processing.
18. Verify report body, citation chips, EvidenceDrawer, Verifier summary, and weak coverage/evidence sections.
19. Use the right-side Assistant during the session and verify suggestions require explicit user action.
20. Use Report follow-up and verify it is strict-report scoped: no workspace/global/web fallback.
21. Open Plans, Runs, Reports, Verifier, and History from Console navigation.
22. Verify the same `research_session_id`, run, report, citations, verifier status, follow-up, and rerun lineage are visible.
23. Start another Research session after the first reaches report processing; verify no old active session blocks it.

## Pass Criteria

- User never has to manually create Plan, Coverage, Snapshot, Run, or Report as the default path.
- Coverage and DAG auto-confirm continue if the browser is closed or refreshed.
- External search is only enabled when explicitly selected.
- Report follow-up is bound to the current report citation map and evidence.
- History includes source, research session, coverage, DAG, run, report, verifier, and follow-up events.
