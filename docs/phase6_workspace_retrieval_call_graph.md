# Phase 6.10 Workspace Retrieval Call Graph

Date: 2026-06-26

## Actual Runtime Chain (observed from failed run)

```
Research Worker
  worker.py:main_loop()
    → execution_service.py:execute_attempt(run_id, attempt_id)
      → snapshot_loader.py:SnapshotLoader.load_for_execution()
        → [reads frozen_document_ids from snapshot, stores in execution_input]
      → snapshot_execution_adapter.py:SnapshotAgentXExecutionAdapter.execute()
        → [line 88]: AgentXResearchEngine(
            state=state,
            config=config,
            task_runner=...,
            precomputed_coverage_plan=...,
            retrieval_gateway=None,              ← BREAK 1: None
            event_sink=None,
            cancellation_token=None,
          )
        → [line 99]: engine_result = await engine.run()
          → research_engine.py:_plan_coverage()
            → [uses precomputed_coverage_plan, skips LLM planner]
          → research_engine.py:_plan_dag()
            → [generates DAG via LLM, attaches coverage]
          → research_engine.py:_execute_dag()
            → DAGBuilder → AsyncDAGExecutor → task_runner(task)
              → deep_researcher.py:_run_dag_research_task() [line 1234]
                → deep_researcher.py:_run_single_retrieval() [line 1050]
                  → deep_researcher.py:1072:
                    if configurable.enable_retrieval_broker:
                      broker = RetrievalBroker(configurable, config)
                      broker_result = await broker.retrieve(RetrievalRequest(
                        task_id=...,
                        preferred_source_families=...,   ← from DAG task plan
                        require_external_sources=True     ← always true
                      ))
                    → retrieval/broker.py:36
                      source_families = choose_source_families(task_type, preferred)
                      → ["web", "academic", "official_doc", "code"]
                    → retrieval/broker.py:101
                      for family in source_families:
                        router = ProviderRouter(provider_chain=...)
                        retrieval = await router.retrieve(task_id, query)
                        → evidence/provider_router.py:57
                          → TavilySearchProvider.search()  (or Serper)
                          → [queries tavily API, returns web URLs]
                    → [returns RetrievalResult with web URLs]
                  → [persists to attempt evidence.db]
```

## Injected (Not Active) Code Path — What SHOULD Happen

```
Research Worker
  → SnapshotAgentXExecutionAdapter.execute()
    → AgentXResearchEngine(
        retrieval_gateway=SnapshotHybridRetrievalGateway(
          workspace_id=...,
          evidence_store=EvidenceStore(workspace_evidence_db),  ← WORKSPACE evidence.db
          frozen_document_ids=execution_input.frozen_document_ids,
          allow_external_search=False,
        )
      )
    → engine.run()
      → _execute_dag()
        → task_runner(task)
          → IF engine.retrieval_gateway is not None:
              results = await engine.retrieval_gateway.retrieve(...)
              → SnapshotHybridRetrievalGateway.retrieve()
                → FTS5 on workspace evidence.db
                → WHERE document_id IN frozen_document_ids
                → NO web provider call
              → [returns workspace chunk results]
              → [persists to attempt evidence.db with metadata:
                  workspace_source_id, document_id, source_family="local"]
          → ELSE:
              # Existing web search path
              broker = RetrievalBroker(...)
```

## File Reference Map

| Layer | File | Key Lines | Role |
|-------|------|-----------|------|
| Entry | `research_runs/worker.py` | main_loop() | Worker polling loop |
| Orchestrator | `research_runs/application/execution_service.py` | execute_attempt() | Full chain coord |
| Adapter | `research_runs/application/snapshot_execution_adapter.py` | 88-96, 99 | Engine construction |
| Engine | `engine/research_engine.py` | 106-135, 268, 281, 294 | AgentX lifecycle |
| DAG Task | `deep_researcher.py` | 1234, 1050-1098 | Single task execution |
| Retrieval | `retrieval/broker.py` | 21-70, 91-120 | Source family routing |
| Provider | `evidence/provider_router.py` | 57 | Web search dispatch |
| Gateway (unused) | `research_runs/infrastructure/retrieval_gateway.py` | 13-28, 31-125 | Protocol + impl |
| Workspace (unused) | `qa/infrastructure/workspace_retrieval_adapter.py` | 26-232 | Existing workspace retrieval |
| Evidence | `evidence/evidence_store.py` | 1118-1139 | add_evidence() |
| Snapshot | `research_control/application/research_input_compiler.py` | compile() | Snapshot compilation |
| Loader | `research_runs/infrastructure/snapshot_loader.py` | load_for_execution() | Snapshot→input |
