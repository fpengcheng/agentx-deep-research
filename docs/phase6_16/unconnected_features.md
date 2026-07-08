# Unconnected Features: Standalone AgentX vs. Workspace MVP

Features implemented in `deep_researcher.py` / `final_report_generation()` that
are **not yet wired** into the Workspace MVP V2 report generation path
(`report_generation_service.py` → `generate_final_report_standalone()`).

## Summary

The standalone LangGraph flow calls `final_report_generation()` which contains a
rich post-generation pipeline. The Workspace MVP only calls the stripped-down
`generate_final_report_standalone()` which does a single LLM invocation plus a
bare citation_map fallback. All features below exist in the codebase but are not
connected.

## Feature Gap Table

| # | Feature | Code Location | What It Does | Priority |
|---|---------|---------------|-------------|----------|
| 1 | **Red-Blue Verifier** | `deep_researcher.py:3773` `run_red_blue_verifier()` | Red agent challenges claims, Blue agent defends them. Can drive active search for evidence gaps. Produces `red_blue_audit.json`. | High |
| 2 | **Writer Fallback** | `deep_researcher.py:3604` `_invoke_final_writer_with_fallback()` | Primary model → if fails/timeout → fallback model (e.g. pro→flash). Produces `writer_trace.json`. | High |
| 3 | **Claim Evidence Outline** | `deep_researcher.py:3547` `build_claim_evidence_outline()` | Maps claims to evidence chunks with support scores. Feeds into structured writer context. | Medium |
| 4 | **Claim-Bound Writer Context** | `deep_researcher.py:3561` `render_claim_bound_writer_context()` | Replaces raw findings text with claim→evidence structured input for the writer LLM. | Medium |
| 5 | **Citation Render Trace** | `enable_citation_render_trace` flag + `CitationRenderer` in `writer/citation_renderer.py` | Renders `[[cite:CHUNK_ID]]` markers in writer output and traces which chunks were cited. | Medium |
| 6 | **Claim-Level Verifier** | `deep_researcher.py:3801` `enable_claim_level_verifier` | Post-generation step: extracts claims from final report and verifies each against evidence store. | Medium |
| 7 | **Insight Layer (RACE)** | `deep_researcher.py:3633` `assess_insight_preflight()` + revision | Evaluates report depth (missing dimensions). If below threshold, auto-triggers a revision round with the writer model. | Low |
| 8 | **Coverage Claim Alignment** | `deep_researcher.py:3799` `_build_coverage_claim_alignment_trace()` | Audits coverage items against verified claims, produces alignment trace JSON. | Low |
| 9 | **Model Usage Trace** | `deep_researcher.py:3619` `build_model_usage_trace()` | Token usage + latency per writer/model call. | Low |

## How to Connect

All features require replacing the current single-call pipeline:

```
report_generation_service._build_report_content()
  └─ generate_final_report_standalone()          # one LLM call
  └─ _build_citation_map()                       # regex fallback
```

with a path that calls (or wraps) `final_report_generation()` from the
standalone LangGraph node *without* the full LangGraph runtime. Options:

- **A. Extract to standalone async functions**: Pull each feature out of
  `final_report_generation()` into independently callable functions, then
  compose them in `_build_report_content()`.
- **B. Call `final_report_generation()` directly**: Pass a minimal AgentState
  and RunnableConfig. Requires mocking LangGraph checkpointer or using a
  no-op one.

## Phase 6 MVP Blockers vs. Non-Blockers

Features 1 (Red-Blue), 2 (Fallback), and 5 (Citation Render) are most relevant
to the Workspace MVP because they directly improve report quality and auditability.
Features 3-4 (Claim-Bound) and 6-9 are valuable for evaluation/drb use cases but
not blockers for a Phase 7 frontend integration.

## Standard Verifier Note

`VerifierMode.standard` and `existing_audit` are implemented
(`verifier_gateway.py:51`) but not validated at runtime in Phase 6.
This is separate from features 1-9 above — it uses pre-existing audit files,
not the live Red-Blue producer.
