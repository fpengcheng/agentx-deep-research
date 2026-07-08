# AgentX Agent QA Refactor Plan

Date: 2026-07-05

## 1. Purpose

The current AgentX QA backend is a strict evidence-grounded RAG service. That is useful as a trust layer, but it is not sufficient for a report assistant or research copilot.

This document defines a practical refactor plan for turning the current QA implementation into a multi-mode Agent QA system while preserving the existing strengths:

- run-scoped state tracking
- EvidencePack construction
- report-scoped retrieval
- workspace retrieval
- citation validation
- frontend-readable traces

The goal is not to replace the current QA service with a generic LangChain chain. The goal is to add the missing orchestration layers that a real Agent QA system needs.

## 2. Current Implementation Summary

Current backend entry points:

- `src/open_deep_research_app/qa/application/qa_service.py`
- `src/open_deep_research_app/qa/application/context_assembler.py`
- `src/open_deep_research_app/qa/application/evidence_pack_builder.py`
- `src/open_deep_research_app/qa/infrastructure/retrieval_router.py`
- `src/open_deep_research_app/qa/infrastructure/llm_gateway.py`
- `src/open_deep_research_app/qa/application/citation_service.py`

Current flow:

```text
User message
  -> create qa_run
  -> resolve explicit context refs
  -> simple rule-based query rewrite
  -> workspace or strict_report retrieval
  -> EvidencePack build
  -> single fixed prompt
  -> LLM call
  -> citation validation
  -> optional deterministic citation repair
  -> persist assistant message and message_citations
```

Current strengths:

- QA run lifecycle is explicit and persisted.
- Workspace QA and Report Follow-up are already separated at retrieval scope.
- EvidencePack is auditable.
- Citations are validated against the selected chunks.
- Report-scoped retrieval can read run evidence rather than requiring all web evidence to be promoted into workspace sources.

Current limitations:

- All user questions are treated as one strict evidence QA task.
- There is no intent router.
- There is no real memory system beyond recent messages.
- Query rewrite is rule-based and shallow.
- The prompt does not distinguish summary, audit, process explanation, rewrite, source inspection, and evidence verification.
- Report text, claims, coverage, DAG, retrieval trace, red-blue audit, and active-search trace are not first-class QA contexts.
- `allow_general_knowledge` exists in settings but is not meaningfully reflected in prompt policy.
- `temperature` exists in QA settings but is not currently passed to the model builder.

## 3. Design Principle

Do not make LangChain the owner of the QA orchestration.

AgentX needs strong control over:

- database state transitions
- evidence provenance
- report version scope
- citations
- source authorization
- frontend trace models
- deterministic failure modes

LangChain can remain a provider adapter for chat models, messages, structured output, and optional tracing. The QA application service should remain the owner of orchestration.

Recommended pattern:

```text
Native Python orchestration
  + small typed domain models
  + explicit repositories
  + LangChain model adapter at the boundary
```

Avoid adopting `ConversationalRetrievalChain` or a generic LangChain Agent loop as the core QA pipeline. Those abstractions hide too much state for this product.

## 4. Target Architecture

Target flow:

```text
User message
  -> QA run created
  -> MemoryResolver
  -> QAIntentRouter
  -> QueryPlanner
  -> ContextPlanner
  -> ContextLoaders
       - ReportTextLoader
       - RunEvidenceLoader
       - ClaimGraphLoader
       - AuditArtifactLoader
       - ResearchTraceLoader
       - WorkspaceRetrievalLoader
       - SourceLifecycleLoader
       - ConversationMemoryLoader
  -> EvidencePack or ContextPack build
  -> PromptBuilder by answer mode
  -> LLM generation
  -> Grounding and citation validation by answer policy
  -> optional repair
  -> optional action suggestions
  -> MemoryWriter
  -> persist assistant message, citations, QA trace
```

The most important change is that QA should stop using one universal prompt. It should first classify the user's intent, then choose the right context and grounding policy.

## 5. QA Intents

Add a typed intent enum:

```python
class QAIntent(str, Enum):
    REPORT_SUMMARY = "report_summary"
    EVIDENCE_QA = "evidence_qa"
    AUDIT_QA = "audit_qa"
    PROCESS_QA = "process_qa"
    SOURCE_QA = "source_qa"
    REWRITE = "rewrite"
    FOLLOWUP_RESEARCH = "followup_research"
    WORKSPACE_QA = "workspace_qa"
    GENERAL_CLARIFICATION = "general_clarification"
```

Intent behavior:

| Intent | Example | Primary contexts | Citation policy |
| --- | --- | --- | --- |
| `report_summary` | "总结这份报告" | report text, report outline, cited claims | relaxed but cite key factual claims |
| `evidence_qa` | "这个结论依据是什么" | EvidencePack, citations, claim bindings | strict chunk citations |
| `audit_qa` | "哪里证据弱" | red-blue audit, claim bindings, coverage gaps | cite audit items and evidence chunks |
| `process_qa` | "为什么这么研究" | DAG, coverage trace, retrieval trace | cite trace refs, not external facts |
| `source_qa` | "用了哪些来源" | candidate sources, run sources, workspace sources | cite source/evidence refs |
| `rewrite` | "改成老板能看懂的话" | report text, selected sections | citations optional unless factual change is introduced |
| `followup_research` | "继续查这个缺口" | audit gaps, coverage gaps, active search tools | returns proposed action and optional child run config |
| `workspace_qa` | "我的资料里有没有 X" | workspace sources and memory | strict or evidence-preferred depending settings |
| `general_clarification` | "你是什么意思" | conversation history | no external citations required |

## 6. Answer Policies

Add an answer policy object selected after intent classification:

```python
class CitationStrictness(str, Enum):
    STRICT = "strict"
    KEY_FACTS = "key_facts"
    TRACE_REFS = "trace_refs"
    OPTIONAL = "optional"
    NONE = "none"

class AnswerPolicy(BaseModel):
    allow_report_text: bool = True
    allow_run_evidence: bool = True
    allow_workspace_sources: bool = False
    allow_research_trace: bool = False
    allow_audit_artifacts: bool = False
    allow_general_knowledge: bool = False
    citation_strictness: CitationStrictness = CitationStrictness.STRICT
    insufficient_evidence_behavior: Literal[
        "refuse",
        "answer_with_limits",
        "ask_clarifying_question",
        "propose_research_action",
    ] = "refuse"
```

Recommended default policies:

- `evidence_qa`: strict citations, refuse if no evidence.
- `report_summary`: key-facts citations, answer with limits if incomplete.
- `audit_qa`: strict for factual claims, trace refs for audit/process statements.
- `process_qa`: trace refs, no chunk citation requirement.
- `rewrite`: optional citations, no refusal if report text exists.
- `followup_research`: propose action rather than answer as fact.

This policy split is the main fix for the current "everything becomes evidence insufficient" behavior.

## 7. Memory System

The current QA has recent messages, but not a real memory system. Add memory in three layers.

### 7.1 Turn Memory

Already mostly present:

- user message
- assistant message
- citations
- qa_run
- retrieval trace

Required improvement:

- persist detected intent
- persist answer policy
- persist context plan
- persist context refs used in answer

### 7.2 Thread Memory

Add a conversation-scoped summary table:

```sql
CREATE TABLE qa_conversation_memories (
    memory_id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL,
    workspace_id TEXT NOT NULL,
    summary TEXT NOT NULL,
    active_topic TEXT NULL,
    user_preferences_json TEXT NOT NULL,
    open_questions_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
```

Use cases:

- resolve pronouns and follow-ups more reliably
- remember that the user is inspecting a specific claim or section
- remember the user's desired output style
- avoid repeating the same explanation

### 7.3 Long-Term Workspace Memory

Add later, not in the first implementation phase.

Potential table:

```sql
CREATE TABLE workspace_memories (
    memory_id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    memory_type TEXT NOT NULL,
    content TEXT NOT NULL,
    confidence REAL NOT NULL,
    source_message_id TEXT NULL,
    source_run_id TEXT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
```

Do not write long-term memory automatically for every QA turn. Require confidence gating and user visibility.

## 8. Query Planning

Replace the current shallow `ConversationalQueryResolver` behavior with a two-level design:

1. Deterministic fast path for simple questions.
2. LLM structured query planner for ambiguous or multi-part questions.

Suggested output:

```python
class QAQueryPlan(BaseModel):
    normalized_question: str
    retrieval_queries: list[str]
    target_claim_ids: list[str] = []
    target_section_ids: list[str] = []
    target_source_ids: list[str] = []
    requires_report_text: bool = False
    requires_run_evidence: bool = False
    requires_audit: bool = False
    requires_trace: bool = False
    requires_workspace: bool = False
    requires_web_search: bool = False
    warnings: list[str] = []
```

For example:

```text
Question: "这份报告哪里证据不足，下一步怎么补？"

Plan:
- load claim verification results
- load red-blue audit weak claims
- load coverage gaps
- retrieve evidence around weak claims
- propose follow-up research actions
```

## 9. Context Planning and Loaders

Introduce `QAContextPlanner` and dedicated loaders. Do not overload `EvidencePack`.

Current `EvidencePack` should remain for strict evidence chunks. Add a broader `QAContextPack`:

```python
class QAContextPack(BaseModel):
    qa_run_id: str
    intent: QAIntent
    answer_policy: AnswerPolicy
    report_text: ReportTextContext | None = None
    evidence_pack: EvidencePack | None = None
    claims: list[ClaimContextItem] = []
    audit_items: list[AuditContextItem] = []
    trace_items: list[TraceContextItem] = []
    source_items: list[SourceContextItem] = []
    conversation_memory: ConversationMemoryContext | None = None
    warnings: list[str] = []
```

Required loaders:

### 9.1 ReportTextLoader

Load current report version text from report review storage.

Use for:

- summary
- rewrite
- report explanation

### 9.2 RunEvidenceLoader

Reuse the existing `RunScopedRetrievalAdapter`.

Use for:

- evidence QA
- report-specific factual questions
- citation-bound follow-up

### 9.3 ClaimGraphLoader

Load:

- extracted claims
- claim bindings
- claim -> evidence chunk mapping
- claim verification status

Expected sources:

- report review artifacts
- red-blue audit artifacts
- writer claim-bound traces
- verifier outputs under `data/audits/red_blue/`

### 9.4 AuditArtifactLoader

Load:

- red agent findings
- blue agent decisions
- unsupported claims
- weak evidence claims
- active search results
- iterative retrieval results

Use for:

- "哪里不可信"
- "哪些结论证据弱"
- "验证器发现了什么"

### 9.5 ResearchTraceLoader

Load:

- DAG plan
- DAG execution trace
- coverage trace
- retrieval trace
- run manifest

Use for:

- "为什么这样研究"
- "搜了什么"
- "哪些 coverage 没覆盖"
- "deep 和 verified_full 有什么区别"

### 9.6 SourceLifecycleLoader

Align with `docs/agentx_source_lifecycle_system_design.md`:

- Candidate Sources
- Run Evidence Sources
- Workspace Sources

Use for:

- "网络摄取为什么没进 source"
- "这次 run 用了哪些来源"
- "哪些来源可以保存到 workspace"

### 9.7 WorkspaceRetrievalLoader

Keep current workspace retrieval adapter.

Use for:

- workspace-level source QA
- user-uploaded document QA

### 9.8 MemoryLoader

Load:

- recent messages
- thread summary
- active topic
- explicit user preferences

## 10. Prompt System

Replace one prompt with mode-specific prompt builders.

Recommended classes:

```text
qa/application/prompts/
  intent_router_prompt.py
  query_planner_prompt.py
  report_summary_prompt.py
  evidence_qa_prompt.py
  audit_qa_prompt.py
  process_qa_prompt.py
  source_qa_prompt.py
  rewrite_prompt.py
  followup_research_prompt.py
  memory_writer_prompt.py
```

### 10.1 Intent Router Prompt

Output must be structured JSON/Pydantic.

Responsibilities:

- classify intent
- detect whether the user asks for factual answer, report transformation, audit, process explanation, or action
- detect whether strict report scope must be preserved
- detect whether web/action is needed

### 10.2 Evidence QA Prompt

Keep close to current strict prompt:

- only use EvidencePack
- every key factual claim must cite `[[cite:chunk_id]]`
- refuse if evidence is insufficient

### 10.3 Report Summary Prompt

Use:

- report text
- report outline
- key cited claims

Rules:

- summarize the report faithfully
- cite only key factual claims or controversial claims
- do not require citation after every sentence
- if report text is missing, say the report text is unavailable

### 10.4 Audit QA Prompt

Use:

- claim graph
- red-blue audit
- evidence bindings
- coverage gaps

Rules:

- separate "unsupported", "weakly supported", and "well supported"
- distinguish external factual claims from audit judgments
- cite claim IDs, audit item IDs, and evidence chunks where available

### 10.5 Process QA Prompt

Use:

- DAG trace
- coverage trace
- retrieval trace
- active search trace

Rules:

- explain the research process
- do not treat process trace as external factual evidence
- cite trace refs instead of chunk refs

### 10.6 Rewrite Prompt

Use:

- report text
- requested audience/style

Rules:

- preserve factual meaning
- do not introduce new claims
- citations optional unless new factual emphasis is added

## 11. Citation and Grounding Validation

Keep the existing `CitationService` for strict chunk citations, but add policy-aware validation.

New validator split:

```text
GroundingValidator
  -> ChunkCitationValidator
  -> ReportTextGroundingValidator
  -> TraceReferenceValidator
  -> AuditReferenceValidator
  -> SourceReferenceValidator
```

Policy examples:

- `STRICT`: fail if key facts lack chunk citations.
- `KEY_FACTS`: warn if no citations, fail only for unsupported high-risk claims.
- `TRACE_REFS`: validate trace IDs rather than evidence chunk IDs.
- `OPTIONAL`: citations allowed but not required.
- `NONE`: no citation validation.

The current all-or-nothing citation requirement should only apply to strict evidence QA.

## 12. Action Layer

Agent QA should be able to recommend and eventually trigger actions.

Initial action suggestions:

```python
class QAActionSuggestion(BaseModel):
    action_type: Literal[
        "open_source",
        "open_claim",
        "open_audit",
        "promote_source",
        "run_followup_research",
        "repair_report_section",
        "create_verification_run",
    ]
    label: str
    payload: dict
    confidence: float
```

Do not execute actions automatically in phase 1. Return suggestions to frontend.

Later phases can enable user-confirmed actions:

- run child research
- repair a report section
- promote cited sources to workspace
- create verification run

## 13. Database Changes

Add migration for:

```sql
ALTER TABLE qa_runs ADD COLUMN intent TEXT NULL;
ALTER TABLE qa_runs ADD COLUMN answer_policy_json TEXT NULL;
ALTER TABLE qa_runs ADD COLUMN query_plan_json TEXT NULL;
ALTER TABLE qa_runs ADD COLUMN context_pack_json TEXT NULL;
ALTER TABLE qa_runs ADD COLUMN grounding_trace_json TEXT NULL;
ALTER TABLE qa_runs ADD COLUMN action_suggestions_json TEXT NULL;
```

If SQLite migration compatibility is a concern, check existing columns before `ALTER TABLE`.

Add:

```sql
CREATE TABLE IF NOT EXISTS qa_conversation_memories (
    memory_id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL,
    workspace_id TEXT NOT NULL,
    summary TEXT NOT NULL,
    active_topic TEXT NULL,
    user_preferences_json TEXT NOT NULL,
    open_questions_json TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(conversation_id) REFERENCES conversations(conversation_id),
    FOREIGN KEY(workspace_id) REFERENCES workspaces(workspace_id)
);
```

Optional later:

```sql
CREATE TABLE IF NOT EXISTS workspace_memories (
    memory_id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    memory_type TEXT NOT NULL,
    content TEXT NOT NULL,
    confidence REAL NOT NULL,
    source_message_id TEXT NULL,
    source_run_id TEXT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(workspace_id) REFERENCES workspaces(workspace_id)
);
```

## 14. API and Frontend Contract

Existing QA endpoint can remain compatible.

Add to QA response/read model:

```json
{
  "qa_run_id": "...",
  "intent": "report_summary",
  "answer_policy": {...},
  "query_plan": {...},
  "context_summary": {
    "report_text": true,
    "evidence_chunks": 8,
    "claims": 12,
    "audit_items": 4,
    "trace_items": 5,
    "memory_used": true
  },
  "grounding_trace": {...},
  "action_suggestions": [...]
}
```

Frontend panels:

- Answer
- Citations / Evidence
- Why this answer
- Used context
- Suggested actions

For debugging, the "Why this answer" panel should show:

- detected intent
- retrieval scope
- selected contexts
- warnings
- citation policy
- whether memory was used

## 15. Model Routing

Use existing model matrix routes:

- `workspace_qa`
- `report_followup_qa`

Add optional routes:

- `qa_intent_router`
- `qa_query_planner`
- `qa_memory_writer`

If route proliferation is undesirable, map these initially to `workspace_qa` or `report_followup_qa` with different prompts.

Also fix current QA model settings:

- pass `temperature` to the model adapter if supported
- persist token usage if provider metadata is available
- persist model route, not only resolved model name

## 16. Implementation Phases

### Phase 1: Make Report Follow-up Multi-Mode

Scope:

- Add `QAIntentRouter`.
- Add `AnswerPolicy`.
- Add `QAContextPack`.
- Add report summary, evidence QA, process QA, rewrite modes.
- Keep existing EvidencePack for strict evidence QA.
- Add `intent`, `answer_policy_json`, `context_pack_json`, `grounding_trace_json` to `qa_runs`.

Acceptance:

- "总结这份报告" uses report text and does not fail just because chunk retrieval is sparse.
- "这个结论依据是什么" still uses strict EvidencePack citations.
- "为什么这么研究" uses trace context, not external factual evidence.
- "改写成老板能看懂的话" rewrites report text without forcing every sentence to cite chunks.

### Phase 2: Add Audit and Claim-Aware QA

Scope:

- Add `ClaimGraphLoader`.
- Add `AuditArtifactLoader`.
- Add audit QA prompt.
- Connect red-blue audit, claim bindings, coverage gaps.

Acceptance:

- User can ask "哪些 claim 证据不足".
- User can ask "red-blue audit 发现了什么".
- Answer distinguishes unsupported claims from weakly supported claims.

### Phase 3: Add Thread Memory

Scope:

- Add `qa_conversation_memories`.
- Add `MemoryResolver`.
- Add `MemoryWriter`.
- Replace simple pronoun rewrite with memory-assisted query planning.

Acceptance:

- Follow-up questions like "那它的主要风险是什么" resolve to the active report/claim/topic.
- User style preferences persist within the conversation.
- Memory trace is visible in QA run read model.

### Phase 4: Add Source Lifecycle QA and Actions

Scope:

- Add `SourceLifecycleLoader`.
- Add action suggestions.
- Connect "promote source" and "open source/evidence/claim" actions.

Acceptance:

- User can ask "这次 run 发现了哪些来源但没采用".
- User can ask "哪些来源值得保存到 workspace".
- Frontend shows promote/open actions without auto-mutating data.

### Phase 5: Optional Follow-up Research Execution

Scope:

- Convert selected action suggestions into user-confirmed operations.
- Create child research run from QA.
- Repair report section from QA.
- Create verification run from QA.

Acceptance:

- QA can propose a child run for coverage gaps.
- User confirmation creates a new run with traceable parent relation.

## 17. Testing Strategy

Unit tests:

- intent router classification
- answer policy selection
- context planner
- prompt builder per mode
- grounding validator per citation strictness
- memory resolver/writer

Integration tests:

- strict report evidence QA
- report summary without EvidencePack
- process QA using trace context
- audit QA using red-blue artifacts
- workspace QA remains compatible

Real UI smoke tests:

- open Report Follow-up drawer
- ask summary question
- ask evidence question
- ask process question
- ask rewrite question
- verify "Why this answer" panel
- verify citations still open evidence

DRB-69 focused test:

- use existing report version from DRB-69 run
- verify all above modes on one report
- do not expand to a broad multi-question benchmark until the UX contract is stable

## 18. Backward Compatibility

Keep:

- existing QA endpoint shape
- existing `qa_runs`
- existing `message_citations`
- existing EvidencePack model for strict mode
- existing workspace retrieval adapter
- existing report-scoped retrieval adapter
- existing citation service for strict chunk citations

Add fields rather than replacing existing fields.

If intent routing fails, fallback to current strict evidence QA path.

## 19. What Not To Do

Do not:

- replace the QA service with a generic LangChain chain
- require every report summary sentence to cite a chunk
- let process trace become external factual evidence
- auto-promote web sources into Workspace Sources
- write long-term memory without user-visible policy
- auto-run follow-up research from a chat answer without confirmation
- weaken strict citation validation for evidence QA

## 20. Recommended First PR

The first PR should be narrow:

1. Add domain models:
   - `QAIntent`
   - `AnswerPolicy`
   - `QAContextPack`
2. Add deterministic + LLM-backed `QAIntentRouter`.
3. Add `ReportTextLoader`.
4. Add prompt builders for:
   - `report_summary`
   - `evidence_qa`
   - `rewrite`
5. Add policy-aware grounding validator wrapper.
6. Extend `qa_runs` with intent/policy/context/grounding fields.
7. Keep existing strict QA path as fallback.

This first PR should prove the product-level fix:

```text
Report Follow-up can summarize or rewrite the current report without being incorrectly blocked by strict EvidencePack retrieval, while evidence questions remain strictly cited.
```

