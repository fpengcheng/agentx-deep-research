# Question-First Research Workspace PRD

## 1. Product Definition

A question-driven Research Workspace where:
- Workspace Sources are the knowledge base (like RAGFlow Dataset)
- Research Flow is the default entry (single-page, auto-advancing)
- Console pages (Sources/QA/Plans/Runs/Reports/Verifier/History) provide control and traceability

## 2. Core User Flow

```
Question Input
→ Coverage Plan Generating
→ Coverage Plan Review (60s, editable, auto-confirm)
→ DAG Plan Generating
→ DAG Plan Review (60s, editable, auto-confirm)
→ DAG Research Running
→ Report Generating
→ Report Processing
```

All stages on one page. No auto-redirect between stages.

## 3. Key Rules

1. Default source scope: workspace_only, all_ready. External search requires explicit user opt-in.
2. 60-second review windows for Coverage Plan and DAG Plan. Backend deadline + worker guarantees auto-confirm. Frontend countdown is display-only.
3. One active ResearchSession per workspace at a time.
4. All objects (Plan, Coverage, DAG, Run, Report) created by Research Flow must appear in Console pages.
5. QA has three layers: Workspace QA, Research Session Assistant, Report Follow-up (strict_report).
6. Report follow-up never falls back to global workspace or web.
7. Failures are visible with retry options.

## 4. Source Scope Modes

- `all_ready`: use all ready workspace sources (default)
- `explicit`: user selects specific sources
- `external_allowed`: user explicitly enables external web search

## 5. Coverage Plan Review

User can:
- View research objective, coverage directions, per-item questions, expected evidence types
- Edit coverage items (title, description, priority)
- Save draft (auto-save with 800-1500ms debounce)
- Confirm Now
- Do nothing → auto-confirm after 60s

## 6. DAG Plan Review

User can:
- View task list, descriptions, dependencies, expected outputs, parallel relationships
- Edit task title, description, expected output, priority (no dependency editing in v1)
- Save draft
- Confirm Now
- Do nothing → auto-confirm after 60s

## 7. Research Session Assistant

Right-side panel in Research Flow page. Scope varies by stage:
- Question Input: workspace ready sources
- Coverage Review: workspace sources + coverage plan draft
- DAG Review: workspace sources + coverage plan + DAG plan draft
- Research Running: run tasks + events + evidence
- Report Processing: report version + citation map + verifier findings

## 8. Cancellation Rules

Cancellable stages: coverage_plan_generating, coverage_plan_review, dag_plan_generating, dag_plan_review.
After run starts: no force cancel, redirect to Runs page for details.
