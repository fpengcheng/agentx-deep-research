# RAGFlow-Inspired Research Workspace Audit

## 1. Current Frontend Problems

### 1.1 Object Management as Default Path
The current frontend exposes internal objects (Sources, Plans, Coverage, Runs, Reports) as the primary navigation. Users must manually:
- Create Plan → Create Coverage → Compile Snapshot → Start Run → Generate Report

This is a developer workflow, not a user workflow.

### 1.2 Guided Research Page is Fragile
- Redirects to Run Detail page on `run_started` (breaks single-page flow)
- No DAG Plan review stage
- Coverage Plan not editable (display only)
- No Research Assistant panel
- Auto-confirm uses single `review_seconds` field, no separate coverage/DAG deadlines

### 1.3 Missing DAG Plan Review
The `guided_research` module has a `dag_plan_id` field but it is never populated. DAG plans are only generated inside the engine during run execution. Users cannot review or edit DAG plans before execution.

### 1.4 Navigation Structure
Current sidebar: Dashboard, Sources, QA, Plan/Coverage, Runs, Reports, Verifier, History
Missing: Research as a first-class nav item

### 1.5 No Session-Level Object Linkage
Plans, Runs, and Reports pages do not show which Research Session they belong to. History does not record session-level events.

## 2. Target Information Architecture

```
Research (default entry, first nav item)
Sources
QA
Plans
Runs
Reports
Verifier
History
Settings
```

## 3. Object Mapping

| Plan Object | Existing Backend | Gap |
|---|---|---|
| ResearchSession | guided_research (partial) | Need new research_flow module with full state machine |
| CoveragePlan | research_control | Reusable, need session linkage |
| DAGPlan | engine-internal only | **NEW**: need app-layer storage + LLM generation + review |
| ResearchRun | research_runs | Reusable, need session linkage |
| ReportVersion | report_review | Reusable, need session linkage |

## 4. API Gaps

| Needed API | Exists? |
|---|---|
| POST /research-sessions | Partial (guided-research-sessions) |
| GET /research-sessions/{id} read model | Partial |
| PATCH .../coverage-plan | No |
| POST .../coverage-plan/confirm | Partial (confirm) |
| PATCH .../dag-plan | No |
| POST .../dag-plan/confirm | No |
| POST .../cancel | Yes |
| POST .../retry | No |
| POST .../assistant/messages | No |
| GET .../assistant/conversation | No |

## 5. Implementation Phases

- Phase A: Audit + PRD (this doc)
- Phase B: ResearchSession backend skeleton
- Phase C: Coverage Plan generation/review/confirm
- Phase D: DAG Plan generation/review/confirm (NEW)
- Phase E: Single-page Research Flow frontend
- Phase F: Research Running same-page display
- Phase G: Report Processing same-page display
- Phase H: Console linkage
- Phase I: Sources RAGFlow enhancement
