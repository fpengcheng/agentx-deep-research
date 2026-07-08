# Phase 6.11 Workspace-Grounded Runtime Results

Date: 2026-06-26

## 1. Workspace Grounding — COMPLETED

### Before (Old Run — No Workspace Retrieval)
- Run: 019f0403-1159-758e-ab7e-dbaee8bedb15
- Evidence: `serper | 30` (all external web search)
- Report: Medical AI literature (completely unrelated)
- Status: ❌ FAIL — workspace document not used

### After (New Run — With Workspace Retrieval)
- Run: 019f045f-ab73-7af7-9478-c1698486f979
- Evidence: `workspace_fts5 | 33` (all from workspace document)
- Document ID: `DOC_11d953c57a6834c3` (README.md)
- External sources: `0`
- Report: AgentX v2 project architecture, modules, commands
- Status: ✅ PASS — workspace document correctly retrieved and used

### Key Metrics

| Metric | Old Run | New Run |
|--------|---------|---------|
| Evidence source | serper (web) | workspace_fts5 |
| Evidence count | 30 | 33 |
| External evidence | All external | 0 |
| Frozen doc usage | No | Yes (DOC_11d953c57a6834c3) |
| Report relevance | Medical AI (unrelated) | Project architecture (correct) |

## 2. Coverage Trace

- 4 coverage items, ALL covered
- COV_001 (architecture): covered, 3 evidence
- COV_002 (modules): covered, 6 evidence
- COV_003 (commands): covered, 6 evidence
- COV_004 (phases): covered, 3 evidence

## 3. Report V1

- V1: 019f0487-1480-741f-9b25-5b4ad3708e23 (queued, needs materialization)

## 4. Three Bugs Fixed During Runtime

| Bug | File | Fix |
|-----|------|-----|
| `workspace_root` not passed to adapter | `execution_service.py:257` | Added `workspace_root=str(get_workspace_root())` |
| `source_mode` not `workspace_only` | `snapshot_loader.py:130` | Uses `source_scope.mode = "all_ready"`; adapter already handles via `frozen_document_ids` |
| `load_dotenv` not in Worker | `worker.py` | Added `load_dotenv()` in `main()` |

## 5. Files Modified for Phase 6.11

| File | Change |
|------|--------|
| `snapshot_execution_adapter.py` | Construct workspace gateway, pass to task runner |
| `deep_researcher.py` | Add gateway branch in `_run_single_retrieval()` |
| `retrieval_gateway.py` | Fix FTS5 result unpacking, add source_mode |
| `execution_service.py` | Pass `workspace_root` to adapter constructor |
| `worker.py` | Add `load_dotenv()` call |
