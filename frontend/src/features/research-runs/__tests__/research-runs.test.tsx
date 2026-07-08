import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi, type Mock } from "vitest";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { AppProviders } from "@/app/providers";
import { ResearchRunDetailPage } from "@/pages/ResearchRunDetailPage";
import { apiClient } from "@/shared/api/client";

vi.mock("@/shared/api/client", () => ({
  apiBaseUrl: "",
  apiClient: {
    GET: vi.fn(),
    POST: vi.fn(),
  },
}));

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("Research run detail console", () => {
  it("renders shared process badges and process log drawer for run detail", async () => {
    const user = userEvent.setup();
    const getMock = apiClient.GET as unknown as Mock;
    const postMock = apiClient.POST as unknown as Mock;
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        run_id: "run-1",
        routes: [
          {
            route: "planner",
            model: "deepseek:deepseek-v4-flash",
            source: "run_manifest",
            status: "configured",
            test: { status: "passed" },
          },
        ],
      }),
    }));
    const runDetail = {
        run: {
          research_run_id: "run-1",
          status: "completed",
          snapshot_id: "snapshot-1",
          research_session_id: "session-1",
          research_session_question: "How does run lineage work?",
          created_at: "2026-07-01T00:00:00Z",
        },
        attempts: [],
        coverage_items: [
          {
            coverage_item_id: "ci-1",
            item_key: "ci1",
            title: "Core architecture",
            status: "covered",
            evidence_count: 2,
          },
        ],
        task_items: [
          {
            task_id: "T1",
            status: "SUCCESS",
            coverage_ids: ["ci-1"],
            promotion_status: "not_promoted",
          },
        ],
        evidence_summary: { total: 2, external: 0, providers: {} },
        source_summary: {
          total: 1,
          external: 1,
          workspace: 0,
          cited: 1,
          fulltext: 0,
          snippet: 1,
          verified: 1,
        },
        source_items: [
          {
            run_source_id: "ev-source-1",
            source_origin: "external_web",
            source_family: "web",
            url: "https://example.com/a2a",
            title: "A2A protocol source",
            domain: "example.com",
            provider: "serper",
            fetch_status: "not_recorded",
            parse_status: "snippet",
            chunk_count: 0,
            evidence_count: 2,
            citation_count: 1,
            citation_safe: true,
            verified: true,
            verified_claim_ids: ["CO1"],
            verified_chunk_ids: ["chunk-1"],
            trust_score: 0.92,
            task_ids: ["T1"],
            coverage_ids: ["ci-1"],
          },
        ],
        discovery_summary: {
          total: 1,
          accepted: 1,
          rejected: 0,
          duplicate: 0,
          fetch_failed: 0,
          external: 1,
          workspace: 0,
        },
        discovery_items: [
          {
            candidate_source_id: "cand-1",
            discovery_stage: "active_search",
            task_id: "T1",
            claim_id: "CO1",
            coverage_ids: ["ci-1"],
            query: "A2A protocol search",
            provider: "serper",
            url: "https://example.com/a2a",
            title: "A2A protocol source",
            domain: "example.com",
            rank: 1,
            source_family_hint: "web",
            source_origin: "external_web",
            decision: "accepted",
            decision_reason: "selected_for_run_evidence",
            fetch_status: "snippet",
            run_source_id: "ev-source-1",
          },
        ],
        source_route_items: [
          {
            route_id: "route-1",
            task_id: "T1",
            coverage_ids: ["ci-1"],
            query: "A2A protocol search",
            source_mode: "web_for_gaps",
            workspace_allowed: true,
            external_allowed: true,
            external_invoked: true,
            external_strategy: "only_when_workspace_results_below_threshold",
            workspace_result_count: 0,
            final_result_count: 1,
            allowed_source_families: ["web", "official_doc"],
            excluded_source_families: ["low_quality_web"],
            latency_ms: 1234,
          },
        ],
        verification_summary: {
          status: "success",
          red_blue_mode: "full",
          total_claims: 16,
          bound_claims: 16,
          unsupported_claims: 1,
          unsupported_claim_rate: 0.0625,
          claim_support_count: 37,
          claim_retrieval_event_count: 10,
          max_chunk_chars: 11998,
          binding_method_counts: {
            citation_marker: 6,
            candidate_dense_rerank: 10,
          },
          support_label_counts: {
            supports: 37,
          },
          embedding_provider_counts: {
            "openai_compatible:text-embedding-v4": 158,
          },
          mock_embedding_count: 0,
          latency_seconds: 62.661,
        },
        claim_evidence_items: [
          {
            claim_id: "CO1",
            claim_text: "A2A and MCP cover different sides of agent interoperability.",
            action: "keep",
            evidence_ids: ["E1"],
            coverage_ids: ["ci-1"],
            metadata: {
              primary_binding_method: "candidate_dense_rerank",
              binding_method_counts: {
                candidate_dense_rerank: 1,
              },
            },
            sources: [
              {
                run_source_id: "ev-source-1",
                title: "A2A protocol source",
                domain: "example.com",
                source_origin: "external_web",
                evidence_count: 1,
                chunk_ids: ["chunk-1"],
                support_label: "supports",
                binding_method: "candidate_dense_rerank",
                support_score: 0.92,
                verified: true,
              },
            ],
            supporting_source_count: 1,
            contradicting_source_count: 0,
            insufficient_source_count: 0,
          },
        ],
        citation_evidence_items: [
          {
            citation_key: "EVID-1",
            marker: "[1]",
            chunk_ids: ["chunk-1"],
            document_ids: ["doc-1"],
            sources: [
              {
                run_source_id: "ev-source-1",
                title: "A2A protocol source",
                domain: "example.com",
                source_origin: "external_web",
                chunk_ids: ["chunk-1"],
              },
            ],
          },
        ],
        events: [
          {
            event_id: "event-1",
            event_type: "run_completed",
            sequence: 3,
            payload_json: "{\"phase\":\"research\",\"artifact\":\"coverage_trace\"}",
            created_at: "2026-07-01T00:02:00Z",
          },
        ],
        artifacts: [],
        audit: {
          canonical_effective_config: {
            status: "present",
            raw_path: "/tmp/run/canonical_effective_config.json",
            summary: {
              depth: "verified_full",
              review_mode: "auto",
              source_scope: "web_for_gaps",
              red_blue_mode: "full",
            },
          },
          coverage_trace: {
            status: "present",
            raw_path: "/tmp/run/coverage_trace.json",
            summary: { item_count: 6 },
          },
          retrieval_trace: {
            status: "present",
            raw_path: "/tmp/run/retrieval_trace.json",
            summary: { call_count: 12 },
          },
          retrieval_broker_trace: {
            status: "present",
            raw_path: "/tmp/run/retrieval_broker_trace.json",
            summary: { broker_trace_count: 4 },
          },
          budget_trace: {
            status: "present",
            raw_path: "/tmp/run/budget_trace.json",
            summary: { max_total_tasks: 18 },
          },
          writer_argument_input: {
            status: "present",
            raw_path: "/tmp/run/writer_argument_input.json",
            summary: { argument_slot_count: 3 },
          },
          claim_evidence_outline: {
            status: "present",
            raw_path: "/tmp/run/claim_evidence_outline.json",
            summary: { section_count: 5 },
          },
          red_blue_audit: {
            status: "present",
            raw_path: "/tmp/run/red_blue_audit.json",
            summary: {
              status: "success",
              red_blue_mode: "full",
              total_claims: 16,
              bound: 16,
              unsupported_claim_rate: 0.0625,
              binding_method_counts: {
                citation_marker: 6,
                candidate_dense_rerank: 10,
              },
            },
          },
          active_search_trace: {
            status: "present",
            raw_path: "/tmp/run/active_search_trace.json",
            summary: { searched_claims: 5 },
          },
          iterative_retrieval_trace: {
            status: "present",
            raw_path: "/tmp/run/iterative_retrieval_trace.json",
            summary: { total_rounds: 2 },
          },
        },
        child_runs: [],
        report_versions: [
          {
            report_version_id: "report-1",
            version_number: 1,
            status: "completed",
            created_at: "2026-07-01T00:03:00Z",
          },
        ],
    };
    const runChunks = {
      workspace_id: "workspace-1",
      run_id: "run-1",
      attempt_id: "attempt-1",
      evidence_store_path: "/tmp/run/evidence.db",
      document_count: 1,
      summary: {
        total_chunks: 1,
        total_tokens: 128,
        avg_tokens: 128,
        max_tokens: 128,
        table_chunks: 1,
        visual_chunks: 0,
        equation_chunks: 0,
        empty_or_near_empty_chunks: 0,
        oversized_chunks: 0,
        chunks_without_section: 0,
        chunks_without_position: 0,
        duplicate_chunk_hashes: 0,
        quality_flag_counts: {},
      },
      chunks: [
        {
          chunk_id: "chunk-1",
          document_id: "doc-1",
          chunk_index: 0,
          text_preview: "A2A protocol source describes agent interoperability and MCP comparison.",
          token_count: 128,
          char_start: 0,
          char_end: 620,
          page_num: 1,
          page_range: [1],
          section_title: "Protocol comparison",
          section_path: ["A2A", "Protocol comparison"],
          block_types: ["table"],
          layout_types: ["table"],
          has_table: true,
          has_visual: false,
          has_equation: false,
          has_code: false,
          quality_flags: [],
          positions: [[1, 12, 24, 200, 260]],
          retrieval_routes: ["candidate_dense_rerank"],
          task_ids: ["T1"],
          claim_ids: ["CO1"],
          citation_keys: ["EVID-1"],
          support_labels: ["supports"],
          final_score: 0.92,
          selected_for_writer: true,
          verified: true,
          metadata: {},
        },
      ],
    };
    const runChunkDetail = {
      workspace_id: "workspace-1",
      workspace_source_id: "workspace-source-1",
      document: {
        document_id: "doc-1",
        title: "A2A protocol source",
        source_type: "web",
        file_kind: "html",
        content_type: "text/html",
        source_family: "web",
        source_url: "https://example.com/a2a",
        chunk_count: 1,
        citation_safe: true,
        metadata: {},
      },
      chunk: runChunks.chunks[0],
      text: "A2A protocol source describes agent interoperability and compares A2A with MCP.",
      markdown: "A2A protocol source describes agent interoperability and compares A2A with MCP.",
      structured_payload: {
        table: {
          markdown: "| Protocol | Focus |\\n| --- | --- |\\n| A2A | agent interoperability |",
        },
      },
      neighbors: {
        previous_chunk_id: null,
        next_chunk_id: null,
        parent_chunk_id: null,
        child_chunk_ids: [],
      },
      metadata: {
        run_usage: {
          retrieval_routes: ["candidate_dense_rerank"],
          task_ids: ["T1"],
          claim_ids: ["CO1"],
        },
      },
    };
    const chunkGraph = {
      node_count: 5,
      edge_count: 4,
      relation_counts: {
        document_has_chunk: 1,
        task_used_chunk: 1,
        claim_supported_by_chunk: 1,
        citation_points_to_chunk: 1,
      },
      node_type_counts: {
        document: 1,
        chunk: 1,
        task: 1,
        claim: 1,
        citation: 1,
      },
      edges: [
        {
          edge_id: "edge-doc",
          relation: "document_has_chunk",
          from_type: "document",
          from_id: "doc-1",
          to_type: "chunk",
          to_id: "chunk-1",
          metadata: {},
        },
        {
          edge_id: "edge-task",
          relation: "task_used_chunk",
          from_type: "task",
          from_id: "T1",
          to_type: "chunk",
          to_id: "chunk-1",
          metadata: {},
        },
        {
          edge_id: "edge-claim",
          relation: "claim_supported_by_chunk",
          from_type: "claim",
          from_id: "CO1",
          to_type: "chunk",
          to_id: "chunk-1",
          metadata: {},
        },
        {
          edge_id: "edge-citation",
          relation: "citation_points_to_chunk",
          from_type: "citation",
          from_id: "EVID-1",
          to_type: "chunk",
          to_id: "chunk-1",
          metadata: {},
        },
      ],
      warnings: [],
    };
    getMock.mockImplementation((path: string) => {
      if (path.includes("/ui/research-runs/{run_id}/chunk-graph")) {
        return Promise.resolve({ data: chunkGraph, error: undefined });
      }
      if (path.includes("/ui/research-runs/{run_id}/chunks/{chunk_id}")) {
        return Promise.resolve({ data: runChunkDetail, error: undefined });
      }
      if (path.includes("/ui/research-runs/{run_id}/chunks")) {
        return Promise.resolve({ data: runChunks, error: undefined });
      }
      if (path.includes("/rerun-options")) {
        return Promise.resolve({
          data: {
            research_run_id: "run-1",
            is_root: true,
            can_coverage_rerun: true,
            can_task_rerun: true,
            available_coverage_ids: ["ci-1"],
            available_task_ids: ["T1"],
            child_count: 0,
            child_run_ids: [],
          },
          error: undefined,
        });
      }
      if (path.includes("/children")) {
        return Promise.resolve({ data: [], error: undefined });
      }
      if (path.includes("/lineage")) {
        return Promise.resolve({ data: { detail: "Run lineage not found." }, error: { detail: "Run lineage not found." }, response: { status: 404 } });
      }
      return Promise.resolve({
        data: runDetail,
        error: undefined,
      });
    });
    postMock.mockImplementation((path: string) => {
      if (path.includes("/batch")) {
        return Promise.resolve({
          data: {
            mode: "cited",
            requested_count: 1,
            promoted_count: 1,
            already_promoted_count: 0,
            skipped_count: 0,
            results: [
              {
                run_source_id: "ev-source-1",
                status: "promoted",
                source: {
                  workspace_source_id: "workspace-source-1",
                  source_locator: { url: "https://example.com/a2a" },
                },
              },
            ],
            skipped: [],
          },
          error: undefined,
        });
      }
      return Promise.resolve({
        data: {
          run_source_id: "ev-source-1",
          status: "promoted",
          source: {
            workspace_source_id: "workspace-source-1",
            source_locator: { url: "https://example.com/a2a" },
          },
        },
        error: undefined,
      });
    });

    render(
      <AppProviders>
        <MemoryRouter initialEntries={["/workspaces/workspace-1/runs/run-1"]}>
          <Routes>
            <Route
              path="/workspaces/:workspaceId/runs/:runId"
              element={<ResearchRunDetailPage />}
            />
          </Routes>
        </MemoryRouter>
      </AppProviders>,
    );

    expect(await screen.findByText("Research Run")).toBeInTheDocument();
    expect(screen.getByText("completed")).toBeInTheDocument();
    expect(screen.getByText("covered")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Lineage" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open Research Flow" })).toHaveAttribute(
      "href",
      "/workspaces/workspace-1/research/session-1",
    );
    expect(screen.getByRole("link", { name: "How does run lineage work?" })).toHaveAttribute(
      "href",
      "/workspaces/workspace-1/research/session-1",
    );
    expect(screen.getByText("snapshot-1")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "report-1..." })).toHaveAttribute(
      "href",
      "/workspaces/workspace-1/reports/report-1",
    );
    expect(screen.getByText("Run Sources")).toBeInTheDocument();
    expect(screen.getByText("Verifier Retrieval")).toBeInTheDocument();
    expect(screen.getByText("candidate_dense_rerank")).toBeInTheDocument();
    expect(screen.getByText("real")).toBeInTheDocument();
    expect(screen.getByText("openai_compatible:text-embedding-v4 158")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Tasks" }));
    expect(screen.getByText("SUCCESS")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Rerun Task" })).toBeEnabled();

    await user.click(screen.getByRole("button", { name: "Repair" }));
    expect(screen.getByRole("heading", { name: "Coverage Rerun" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Task Rerun" })).toBeInTheDocument();
    expect(screen.getByText("No child runs yet.")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Contract" }));
    expect(screen.getByRole("heading", { name: "Run Contract" })).toBeInTheDocument();
    expect(await screen.findByText("deepseek:deepseek-v4-flash")).toBeInTheDocument();
    expect(screen.getByText("canonical_effective_config")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Events" }));
    await waitFor(() => expect(screen.getByText("run completed")).toBeInTheDocument());
    expect(screen.getByText("research_run")).toBeInTheDocument();
    expect(screen.getByText(/coverage_trace/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Audit" }));
    expect(screen.getByText("Run Audit")).toBeInTheDocument();
    expect(screen.getByText("Run Config")).toBeInTheDocument();
    expect(screen.getByText("Coverage Trace")).toBeInTheDocument();
    expect(screen.getByText("Retrieval Trace")).toBeInTheDocument();
    expect(screen.getByText("Retrieval Broker")).toBeInTheDocument();
    expect(screen.getByText("Budget Trace")).toBeInTheDocument();
    expect(screen.getByText("Writer Input")).toBeInTheDocument();
    expect(screen.getByText("Claim Outline")).toBeInTheDocument();
    expect(screen.getByText("Red-Blue Audit")).toBeInTheDocument();
    expect(screen.getByText("Active Search Trace")).toBeInTheDocument();
    expect(screen.getByText("Iterative Retrieval Trace")).toBeInTheDocument();
    expect(screen.getByText("verified_full")).toBeInTheDocument();
    expect(screen.getByText("/tmp/run/red_blue_audit.json")).toBeInTheDocument();
    expect(screen.getByText("/tmp/run/retrieval_broker_trace.json")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Discovery" }));
    expect(screen.getByRole("heading", { name: "Discovered Sources" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Source Routing Decisions" })).toBeInTheDocument();
    expect(screen.getAllByText("A2A protocol search").length).toBeGreaterThan(1);
    expect(screen.getByText("serper")).toBeInTheDocument();
    expect(screen.getByText("accepted")).toBeInTheDocument();
    expect(screen.getByText("active_search")).toBeInTheDocument();
    expect(screen.getAllByText("CO1").length).toBeGreaterThan(0);
    expect(screen.getByText("only_when_workspace_results_below_threshold")).toBeInTheDocument();
    expect(screen.getByText("allowed: web, official_doc")).toBeInTheDocument();
    expect(screen.getByText("excluded: low_quality_web")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Sources" }));
    expect(screen.getByRole("heading", { name: "Promotion Queue" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save selected (0)" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Save cited (1)" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Save verified (1)" })).toBeEnabled();
    expect(screen.getByRole("heading", { name: "Run Sources" })).toBeInTheDocument();
    expect(screen.getByText("A2A protocol source")).toBeInTheDocument();
    expect(screen.getByText("citation-safe")).toBeInTheDocument();
    expect(screen.getByText("verified")).toBeInTheDocument();
    expect(screen.getByText("external_web")).toBeInTheDocument();
    expect(screen.getByText("snippet")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open original" })).toHaveAttribute(
      "href",
      "https://example.com/a2a",
    );
    await user.click(screen.getByLabelText("Select A2A protocol source"));
    expect(screen.getByRole("button", { name: "Save selected (1)" })).toBeEnabled();
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(screen.getByText("Saved")).toBeInTheDocument());
    expect(postMock).toHaveBeenCalledWith(
      "/api/workspaces/{workspace_id}/research-runs/{run_id}/sources/promotions",
      expect.objectContaining({
        params: { path: { workspace_id: "workspace-1", run_id: "run-1" } },
        body: expect.objectContaining({ run_source_id: "ev-source-1" }),
      }),
    );
    await user.click(screen.getByRole("button", { name: "Save cited (1)" }));
    await waitFor(() => expect(screen.getByText("Saved 1, already saved 0, skipped 0")).toBeInTheDocument());
    expect(postMock).toHaveBeenCalledWith(
      "/api/workspaces/{workspace_id}/research-runs/{run_id}/sources/promotions/batch",
      expect.objectContaining({
        params: { path: { workspace_id: "workspace-1", run_id: "run-1" } },
        body: expect.objectContaining({ mode: "cited" }),
      }),
    );

    await user.click(screen.getByRole("button", { name: "Evidence Map" }));
    expect(screen.getByRole("heading", { name: "Interactive Evidence Graph" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Selected Evidence Path" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Coverage Evidence Map" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Task Evidence Map" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Source Evidence Map" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Claim Evidence Map" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Citation Evidence Map" })).toBeInTheDocument();
    expect(screen.getByText("ci-1")).toBeInTheDocument();
    expect(screen.getByText("T1")).toBeInTheDocument();
    expect(screen.getAllByText("CO1").length).toBeGreaterThan(0);
    expect(screen.getByText("A2A and MCP cover different sides of agent interoperability.")).toBeInTheDocument();
    expect(screen.getByText("EVID-1")).toBeInTheDocument();
    expect(screen.getAllByText(/chunks: chunk-1/).length).toBeGreaterThan(0);
    expect(screen.getByText("supports")).toBeInTheDocument();
    expect(screen.getAllByText("candidate_dense_rerank").length).toBeGreaterThan(0);
    expect(screen.getAllByText("A2A protocol source").length).toBeGreaterThan(0);
    expect(screen.getAllByText("1 sources").length).toBeGreaterThan(0);

    await user.click(screen.getByRole("button", { name: "Evidence Chunks" }));
    expect(await screen.findByRole("heading", { name: "Evidence Chunks" })).toBeInTheDocument();
    expect(screen.getByText("Run-scoped evidence chunks from the active attempt evidence store.")).toBeInTheDocument();
    expect(screen.getByText("1 documents · 1 chunks")).toBeInTheDocument();
    expect(screen.getAllByText("verified").length).toBeGreaterThan(0);
    expect(screen.getAllByText("writer").length).toBeGreaterThan(0);
    expect(screen.getAllByText("candidate_dense_rerank").length).toBeGreaterThan(0);
    expect(screen.getAllByText("T1").length).toBeGreaterThan(0);
    expect(screen.getAllByText("CO1").length).toBeGreaterThan(0);
    expect(await screen.findByText("Table Payload")).toBeInTheDocument();
    expect(screen.getAllByText("EVID-1").length).toBeGreaterThan(0);
    expect(screen.getAllByText(/agent interoperability/).length).toBeGreaterThan(0);
    expect(await screen.findByText("Focused Graph")).toBeInTheDocument();
    expect(screen.getByText("citation_points_to_chunk")).toBeInTheDocument();
    expect(screen.getByText("claim_supported_by_chunk")).toBeInTheDocument();
  });
});
