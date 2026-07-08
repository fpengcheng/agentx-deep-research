import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { AppProviders } from "@/app/providers";
import { mapSourceDetail, mapSourceLibrary } from "@/features/sources/mappers";
import { RetrievalTestPanel, SourcePanelPage } from "@/pages/SourcePanelPage";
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
});

describe("Source retrieval test", () => {
  it("renders source library ingestion status with process widgets", async () => {
    vi.mocked(apiClient.GET).mockResolvedValue({
      data: {
        workspace_id: "workspace-source-status",
        sources: [
          {
            workspace_source_id: "source-ready-1",
            display_name: "Ready Notes",
            source_type: "text",
            status: "ready",
            ingestion_status: "ready",
            chunk_count: 4,
            updated_at: "2026-07-01T00:00:00Z",
          },
          {
            workspace_source_id: "source-failed-1",
            display_name: "Broken Import",
            source_type: "pdf",
            status: "failed",
            ingestion_status: "failed",
            chunk_count: 0,
            metadata: {
              error_message: "Parser could not read file",
            },
            updated_at: "2026-07-01T00:01:00Z",
          },
        ],
        active_jobs: [
          {
            job_id: "job-running-1",
            workspace_source_id: "source-ready-1",
            status: "running",
            current_stage: "chunking",
            progress_current: 1,
            progress_total: 4,
            created_at: "2026-07-01T00:00:00Z",
          },
        ],
        recent_events: [
          {
            event_id: "event-chunks-created",
            job_id: "job-running-1",
            event_type: "chunks_created",
            status: "completed",
            severity: "info",
            message: "Created 4 chunks",
            stage: "chunking",
            payload: { chunk_count: 4 },
            created_at: "2026-07-01T00:02:00Z",
          },
        ],
        totals: {
          total_sources: 2,
          ready_sources: 1,
          failed_sources: 1,
          ingesting_sources: 0,
          running_jobs: 1,
          total_chunks: 4,
          health_status: "attention_needed",
        },
      },
      error: undefined,
    } as never);

    render(
      <AppProviders>
        <MemoryRouter initialEntries={["/workspaces/workspace-source-status/sources"]}>
          <Routes>
            <Route path="/workspaces/:workspaceId/sources" element={<SourcePanelPage />} />
          </Routes>
        </MemoryRouter>
      </AppProviders>,
    );

    expect(await screen.findByRole("heading", { name: "Workspace Sources" })).toBeInTheDocument();
    expect(screen.getByText("Discovered Sources")).toBeInTheDocument();
    expect(screen.getByText("Run Evidence")).toBeInTheDocument();
    expect(screen.getByText("Workspace Source Inventory")).toBeInTheDocument();
    expect((await screen.findAllByText("Ready Notes")).length).toBeGreaterThan(0);
    expect(screen.getByText("Knowledge Health")).toBeInTheDocument();
    expect(screen.getAllByText("Broken Import").length).toBeGreaterThan(1);
    expect(screen.getByText("Parser could not read file")).toBeInTheDocument();
    expect(screen.getByText("Created 4 chunks")).toBeInTheDocument();
    expect(screen.getByText("Active Ingestion")).toBeInTheDocument();
    expect(screen.getAllByText("chunking").length).toBeGreaterThan(1);
    expect(screen.getAllByText("ready").length).toBeGreaterThan(0);
    expect(screen.getAllByText("running").length).toBeGreaterThan(0);
  });

  it("filters source inventory by search text and status", async () => {
    const user = userEvent.setup();
    vi.mocked(apiClient.GET).mockResolvedValue({
      data: {
        workspace_id: "workspace-source-filters",
        sources: [
          {
            workspace_source_id: "source-ready-1",
            display_name: "Ready Notes",
            source_type: "text",
            status: "ready",
            ingestion_status: "ready",
            chunk_count: 4,
            updated_at: "2026-07-01T00:00:00Z",
          },
          {
            workspace_source_id: "source-failed-1",
            display_name: "Broken Import",
            source_type: "pdf",
            status: "failed",
            ingestion_status: "failed",
            chunk_count: 0,
            updated_at: "2026-07-01T00:01:00Z",
          },
        ],
        active_jobs: [],
        recent_events: [],
        totals: {
          total_sources: 2,
          ready_sources: 1,
          failed_sources: 1,
          ingesting_sources: 0,
          running_jobs: 0,
          total_chunks: 4,
          health_status: "attention_needed",
        },
      },
      error: undefined,
    } as never);

    render(
      <AppProviders>
        <MemoryRouter initialEntries={["/workspaces/workspace-source-filters/sources"]}>
          <Routes>
            <Route path="/workspaces/:workspaceId/sources" element={<SourcePanelPage />} />
          </Routes>
        </MemoryRouter>
      </AppProviders>,
    );

    const table = await screen.findByRole("table", { name: "Source inventory table" });
    expect(within(table).getByText("Ready Notes")).toBeInTheDocument();
    expect(within(table).getByText("Broken Import")).toBeInTheDocument();

    await user.type(screen.getByLabelText("Search sources"), "ready");
    expect(within(table).getByText("Ready Notes")).toBeInTheDocument();
    expect(within(table).queryByText("Broken Import")).not.toBeInTheDocument();

    await user.clear(screen.getByLabelText("Search sources"));
    await user.selectOptions(screen.getByLabelText("Filter sources by status"), "failed");
    expect(within(table).getByText("Broken Import")).toBeInTheDocument();
    expect(within(table).queryByText("Ready Notes")).not.toBeInTheDocument();
  });

  it("shows direct source actions when the workspace source inventory is empty", async () => {
    const user = userEvent.setup();
    vi.mocked(apiClient.GET).mockResolvedValue({
      data: {
        workspace_id: "workspace-empty-sources",
        sources: [],
        active_jobs: [],
        recent_events: [],
        totals: {
          total_sources: 0,
          ready_sources: 0,
          failed_sources: 0,
          ingesting_sources: 0,
          running_jobs: 0,
          total_chunks: 0,
          health_status: "empty",
        },
      },
      error: undefined,
    } as never);

    render(
      <AppProviders>
        <MemoryRouter initialEntries={["/workspaces/workspace-empty-sources/sources"]}>
          <Routes>
            <Route path="/workspaces/:workspaceId/sources" element={<SourcePanelPage />} />
          </Routes>
        </MemoryRouter>
      </AppProviders>,
    );

    const table = await screen.findByRole("table", { name: "Source inventory table" });
    expect(within(table).getByText("No workspace sources yet")).toBeInTheDocument();
    expect(within(table).getByText(/ready sources can be used by workspace-only research/i)).toBeInTheDocument();

    await user.click(within(table).getByRole("button", { name: "Upload File" }));
    expect(screen.getByRole("heading", { name: "Upload File" })).toBeInTheDocument();
  });

  it("shows reingest loading only on the selected source row", async () => {
    const user = userEvent.setup();
    vi.mocked(apiClient.GET).mockResolvedValue({
      data: {
        workspace_id: "workspace-source-reingest",
        sources: [
          {
            workspace_source_id: "source-ready-1",
            display_name: "Ready Notes",
            source_type: "text",
            status: "ready",
            ingestion_status: "ready",
            chunk_count: 4,
            updated_at: "2026-07-01T00:00:00Z",
          },
          {
            workspace_source_id: "source-ready-2",
            display_name: "Second Notes",
            source_type: "pdf",
            status: "ready",
            ingestion_status: "ready",
            chunk_count: 8,
            updated_at: "2026-07-01T00:01:00Z",
          },
        ],
        active_jobs: [],
        recent_events: [],
        totals: {
          total_sources: 2,
          ready_sources: 2,
          failed_sources: 0,
          ingesting_sources: 0,
          running_jobs: 0,
          total_chunks: 12,
          health_status: "healthy",
        },
      },
      error: undefined,
    } as never);
    let resolvePost: (value: unknown) => void = () => undefined;
    vi.mocked(apiClient.POST).mockImplementation(
      () =>
        new Promise((resolve) => {
          resolvePost = resolve;
        }) as never,
    );

    render(
      <AppProviders>
        <MemoryRouter initialEntries={["/workspaces/workspace-source-reingest/sources"]}>
          <Routes>
            <Route path="/workspaces/:workspaceId/sources" element={<SourcePanelPage />} />
          </Routes>
        </MemoryRouter>
      </AppProviders>,
    );

    const table = await screen.findByRole("table", { name: "Source inventory table" });
    const firstRow = within(table).getByText("Ready Notes").closest("tr");
    const secondRow = within(table).getByText("Second Notes").closest("tr");
    expect(firstRow).not.toBeNull();
    expect(secondRow).not.toBeNull();

    const firstButton = within(firstRow as HTMLElement).getByLabelText("Reingest");
    const secondButton = within(secondRow as HTMLElement).getByLabelText("Reingest");
    await user.click(secondButton);

    await waitFor(() => {
      expect(secondButton).toBeDisabled();
    });
    expect(firstButton).not.toBeDisabled();
    expect(apiClient.POST).toHaveBeenCalledWith(
      "/api/workspaces/{workspace_id}/sources/{workspace_source_id}/reingest",
      {
        params: {
          path: {
            workspace_id: "workspace-source-reingest",
            workspace_source_id: "source-ready-2",
          },
        },
      },
    );
    resolvePost({ data: {}, error: undefined });
    vi.mocked(apiClient.POST).mockClear();
  });

  it("maps source library read model to camelCase defaults", () => {
    const library = mapSourceLibrary({
      workspace_id: "workspace-1",
      sources: [
        {
          workspace_source_id: "source-1",
          display_name: "Hybrid Retrieval Notes",
          source_type: "text",
          status: "ready",
          chunk_count: 2,
          updated_at: "2026-07-01T00:00:00Z",
        },
      ],
      active_jobs: [
        {
          job_id: "job-1",
          status: "running",
          current_stage: "chunking",
          progress_current: 1,
          progress_total: 3,
        },
      ],
      recent_events: [
        {
          event_id: "event-1",
          job_id: "job-1",
          event_type: "chunk_written",
          status: "completed",
          severity: "info",
          message: "Created 2 chunks",
          stage: "chunking",
          created_at: "2026-07-01T00:00:01Z",
        },
      ],
      totals: {
        total_sources: 1,
        ready_sources: 1,
        failed_sources: 0,
        ingesting_sources: 0,
        running_jobs: 1,
        total_chunks: 2,
        health_status: "healthy",
      },
    });

    expect(library.workspaceId).toBe("workspace-1");
    expect(library.sources[0].workspaceSourceId).toBe("source-1");
    expect(library.sources[0].chunkCount).toBe(2);
    expect(library.activeJobs[0].currentStage).toBe("chunking");
    expect(library.recentEvents[0].eventType).toBe("chunk_written");
    expect(library.recentEvents[0]).toMatchObject({
      status: "completed",
      severity: "info",
      message: "Created 2 chunks",
      stage: "chunking",
    });
    expect(library.totals.totalChunks).toBe(2);
  });

  it("derives source totals when the backend returns summary-shaped aggregates", () => {
    const library = mapSourceLibrary({
      workspace_id: "workspace-summary",
      sources: [
        {
          workspace_source_id: "source-ready-1",
          display_name: "Ready PDF",
          source_type: "pdf",
          status: "ready",
          ingestion_status: "ready",
          chunk_count: 42,
        },
        {
          workspace_source_id: "source-processing-1",
          display_name: "Processing DOCX",
          source_type: "docx",
          status: "processing",
          ingestion_status: "running",
          chunk_count: 0,
        },
      ],
      active_jobs: [
        {
          job_id: "job-running-1",
          status: "running",
        },
      ],
      summary: {
        total: 0,
        ready: 0,
      },
    });

    expect(library.totals.totalSources).toBe(2);
    expect(library.totals.readySources).toBe(1);
    expect(library.totals.ingestingSources).toBe(1);
    expect(library.totals.runningJobs).toBe(1);
    expect(library.totals.totalChunks).toBe(42);
    expect(library.totals.healthStatus).toBe("healthy");
  });

  it("displays uploaded file sources by concrete file kind", () => {
    const library = mapSourceLibrary({
      workspace_id: "workspace-file-types",
      sources: [
        {
          workspace_source_id: "source-xlsx",
          display_name: "outcome-measures.xlsx",
          source_type: "file",
          status: "ready",
          chunk_count: 12,
          metadata: {
            source_locator: {
              upload_filename: "outcome-measures.xlsx",
              content_type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
              file_kind: "xlsx",
            },
          },
        },
        {
          workspace_source_id: "source-html",
          display_name: "clinical-guideline.html",
          source_type: "file",
          status: "ready",
          chunk_count: 24,
          metadata: {
            source_locator: {
              upload_filename: "clinical-guideline.html",
              content_type: "text/html",
              file_kind: "html",
            },
          },
        },
      ],
      totals: {
        total_sources: 2,
        ready_sources: 2,
        total_chunks: 36,
      },
    });

    expect(library.sources.map((source) => source.sourceType)).toEqual(["xlsx", "html"]);
  });

  it("maps source detail evidence preview", () => {
    const detail = mapSourceDetail({
      source: {
        workspace_source_id: "source-1",
        display_name: "Hybrid Retrieval Notes",
        source_type: "text",
        status: "ready",
      },
      chunk_preview: [
        {
          chunk_id: "chunk-1",
          text_preview: "Sparse and dense retrieval work together.",
          token_count: 24,
        },
      ],
      evidence_preview: [
        {
          chunk_id: "chunk-1",
          document_id: "doc-1",
          source_title: "Hybrid Retrieval Notes",
          source_family: "local_file",
          citation_safe: true,
          text_preview: "Sparse and dense retrieval work together.",
          token_count: 24,
          page_number: 2,
          section_title: "Retrieval",
          metadata: { source_quality_tier: "workspace" },
        },
      ],
      lifecycle_summary: {
        canonical_url: "https://example.com/source",
        promotion_count: 2,
        historical_run_count: 3,
        reused_run_count: 2,
        verified_promotion_count: 1,
        total_citation_count: 5,
        total_evidence_count: 7,
        trust_score: 0.92,
        last_used_at: "2026-07-03T00:00:00Z",
        promotion_modes: ["selected", "verified"],
        source_families: ["web"],
        url_dedupe_keys: ["https://example.com/source"],
      },
      historical_runs: [
        {
          research_run_id: "run-verified",
          run_source_id: "run-source-verified",
          relationship: "promoted_and_reused",
          promotion_status: "already_promoted",
          promotion_mode: "verified",
          source_origin: "external_search",
          source_family: "web",
          citation_count: 2,
          evidence_count: 3,
          verified: true,
          trust_score: 0.92,
          task_ids: ["T1"],
          coverage_ids: ["COV_001"],
          updated_at: "2026-07-03T00:00:00Z",
        },
      ],
    });

    expect(detail.source?.workspaceSourceId).toBe("source-1");
    expect(detail.chunkPreview[0].chunkId).toBe("chunk-1");
    expect(detail.evidencePreview[0]).toMatchObject({
      chunkId: "chunk-1",
      documentId: "doc-1",
      sourceTitle: "Hybrid Retrieval Notes",
      sourceFamily: "local_file",
      citationSafe: true,
      pageNumber: 2,
      sectionTitle: "Retrieval",
    });
    expect(detail.lifecycleSummary).toMatchObject({
      promotionCount: 2,
      historicalRunCount: 3,
      verifiedPromotionCount: 1,
      trustScore: 0.92,
      urlDedupeKeys: ["https://example.com/source"],
    });
    expect(detail.historicalRuns[0]).toMatchObject({
      researchRunId: "run-verified",
      relationship: "promoted_and_reused",
      verified: true,
      trustScore: 0.92,
    });
  });

  it("shows promotion lineage in source detail drawer", async () => {
    const user = userEvent.setup();
    vi.mocked(apiClient.GET).mockImplementation(async (path: string) => {
      if (path === "/api/workspaces/{workspace_id}/ui/sources") {
        return {
          data: {
            workspace_id: "workspace-lineage",
            sources: [
              {
                workspace_source_id: "source-promoted-1",
                display_name: "Announcing the Agent2Agent Protocol (A2A)",
                source_type: "url",
                status: "ready",
                ingestion_status: "ready",
                chunk_count: 3,
                updated_at: "2026-07-01T00:00:00Z",
                metadata: {
                  source_locator: {
                    url: "https://developers.googleblog.com/en/a2a-a-new-era-of-agent-interoperability/",
                    promotion_metadata: {
                      promoted_from_run_id: "run-drb69",
                      promoted_from_run_source_id: "ev-google-blog",
                      source_origin: "external_web",
                      source_family: "web",
                      coverage_ids: ["COV_001", "COV_003"],
                      task_ids: ["T1", "T4"],
                      citation_count: 2,
                      evidence_count: 2,
                      promotion_mode: "selected",
                      promotion_status: "promoted",
                      reason: "Saved from run sources table",
                    },
                  },
                },
              },
            ],
            active_jobs: [],
            recent_events: [],
            totals: {
              total_sources: 1,
              ready_sources: 1,
              failed_sources: 0,
              ingesting_sources: 0,
              running_jobs: 0,
              total_chunks: 3,
              health_status: "healthy",
            },
          },
          error: undefined,
        } as never;
      }
      if (path === "/api/workspaces/{workspace_id}/ui/sources/{workspace_source_id}/chunks") {
        return {
          data: {
            workspace_id: "workspace-lineage",
            workspace_source_id: "source-promoted-1",
            document: {
              document_id: "doc-normalized-1",
              title: "Announcing the Agent2Agent Protocol (A2A)",
              source_type: "url",
              file_kind: null,
              content_type: "text/html",
              source_family: "web",
              chunk_count: 1,
              citation_safe: true,
              metadata: {},
            },
            chunks: [
              {
                chunk_id: "chunk-normalized-1",
                document_id: "doc-normalized-1",
                chunk_index: 0,
                text_preview: "Revenue table: 2026 revenue equals 42.",
                token_count: 32,
                section_title: "Protocol metrics",
                block_types: ["table"],
                layout_types: ["table"],
                has_table: true,
                has_visual: true,
                quality_flags: [],
                positions: [],
                metadata: {},
              },
            ],
            summary: {
              total_chunks: 1,
              total_tokens: 32,
              avg_tokens: 32,
              max_tokens: 32,
              table_chunks: 1,
              visual_chunks: 1,
              equation_chunks: 0,
              quality_flag_counts: {},
            },
          },
          error: undefined,
        } as never;
      }
      if (path === "/api/workspaces/{workspace_id}/ui/sources/{workspace_source_id}/chunks/{chunk_id}") {
        return {
          data: {
            workspace_id: "workspace-lineage",
            workspace_source_id: "source-promoted-1",
            chunk: {
              chunk_id: "chunk-normalized-1",
              document_id: "doc-normalized-1",
              chunk_index: 0,
              text_preview: "Revenue table: 2026 revenue equals 42.",
              token_count: 32,
              section_title: "Protocol metrics",
              section_path: ["Protocol metrics"],
              block_types: ["table"],
              layout_types: ["table"],
              has_table: true,
              has_visual: true,
              quality_flags: [],
              positions: [],
              metadata: {},
            },
            document: {
              document_id: "doc-normalized-1",
              title: "Announcing the Agent2Agent Protocol (A2A)",
              source_type: "url",
              file_kind: null,
              content_type: "text/html",
              source_family: "web",
              chunk_count: 1,
              citation_safe: true,
              metadata: {},
            },
            text: "Revenue table: 2026 revenue equals 42.",
            markdown: "| Metric | Value |\\n| --- | --- |\\n| Revenue | 42 |",
            structured_payload: {
              table: {
                markdown: "| Metric | Value |\\n| --- | --- |\\n| Revenue | 42 |",
              },
              visual: {
                description: "Revenue=42",
              },
            },
            neighbors: {
              previous_chunk_id: null,
              next_chunk_id: null,
              parent_chunk_id: null,
              child_chunk_ids: [],
            },
            metadata: {
              table_columns: [["Metric", "Value"]],
              visual_data_points: ["Revenue=42"],
            },
          },
          error: undefined,
        } as never;
      }
      return {
        data: {
          source: {
            workspace_source_id: "source-promoted-1",
            display_name: "Announcing the Agent2Agent Protocol (A2A)",
            source_type: "url",
            status: "ready",
            ingestion_status: "ready",
            chunk_count: 3,
            metadata: {
              source_locator: {
                url: "https://developers.googleblog.com/en/a2a-a-new-era-of-agent-interoperability/",
                promotion_metadata: {
                  promoted_from_run_id: "run-drb69",
                  promoted_from_run_source_id: "ev-google-blog",
                  source_origin: "external_web",
                  source_family: "web",
                  coverage_ids: ["COV_001", "COV_003"],
                  task_ids: ["T1", "T4"],
                  citation_count: 2,
                  evidence_count: 2,
                  promotion_mode: "selected",
                  promotion_status: "promoted",
                  reason: "Saved from run sources table",
                },
              },
            },
          },
          ingestion_jobs: [],
          ingestion_events: [],
          chunk_preview: [
            {
              chunk_id: "chunk-normalized-1",
              text_preview: "Revenue table: 2026 revenue equals 42.",
              token_count: 32,
              metadata: {
                table_columns: [["Metric", "Value"]],
                table_rows: [[["Revenue", "42"]]],
                visual_kinds: ["table"],
                visual_data_points: ["Revenue=42"],
                media_prompt_profiles: ["deepdoc_visual_block_v1"],
                normalization_qualities: [
                  {
                    text_quality: "high",
                    structure_quality: "high",
                    visual_quality: "high",
                    position_quality: "high",
                    should_cite: true,
                    should_index: true,
                  },
                ],
              },
            },
          ],
          evidence_preview: [
            {
              chunk_id: "chunk-normalized-1",
              document_id: "doc-normalized-1",
              source_title: "Announcing the Agent2Agent Protocol (A2A)",
              source_family: "web",
              citation_safe: true,
              text_preview: "Revenue table: 2026 revenue equals 42.",
              token_count: 32,
              metadata: {
                table_columns: [["Metric", "Value"]],
                table_rows: [[["Revenue", "42"]]],
                visual_kinds: ["table"],
                visible_text: ["Revenue"],
                visual_data_points: ["Revenue=42"],
                normalization_qualities: [
                  {
                    text_quality: "high",
                    structure_quality: "high",
                    visual_quality: "high",
                    position_quality: "high",
                    should_cite: true,
                    should_index: true,
                  },
                ],
              },
            },
          ],
          lifecycle_summary: {
            canonical_url: "https://developers.googleblog.com/en/a2a-a-new-era-of-agent-interoperability/",
            promotion_count: 2,
            historical_run_count: 2,
            reused_run_count: 2,
            verified_promotion_count: 1,
            total_citation_count: 4,
            total_evidence_count: 5,
            trust_score: 0.92,
            last_used_at: "2026-07-03T00:00:00Z",
            last_promoted_at: "2026-07-03T00:00:00Z",
            promotion_modes: ["selected", "verified"],
            source_families: ["web"],
            url_dedupe_keys: [
              "https://developers.googleblog.com/en/a2a-a-new-era-of-agent-interoperability/",
            ],
          },
          historical_runs: [
            {
              research_run_id: "run-drb69-verified",
              run_source_id: "ev-google-blog-verified",
              relationship: "promoted_and_reused",
              promotion_status: "already_promoted",
              promotion_mode: "verified",
              source_origin: "external_web",
              source_family: "web",
              citation_count: 2,
              evidence_count: 3,
              verified: true,
              trust_score: 0.92,
              updated_at: "2026-07-03T00:00:00Z",
            },
            {
              research_run_id: "run-drb69",
              run_source_id: "ev-google-blog",
              relationship: "promoted_and_reused",
              promotion_status: "promoted",
              promotion_mode: "selected",
              source_origin: "external_web",
              source_family: "web",
              citation_count: 2,
              evidence_count: 2,
              verified: false,
              updated_at: "2026-07-01T00:00:00Z",
            },
          ],
        },
        error: undefined,
      } as never;
    });

    render(
      <AppProviders>
        <MemoryRouter initialEntries={["/workspaces/workspace-lineage/sources"]}>
          <Routes>
            <Route path="/workspaces/:workspaceId/sources" element={<SourcePanelPage />} />
          </Routes>
        </MemoryRouter>
      </AppProviders>,
    );

    expect((await screen.findAllByText("Announcing the Agent2Agent Protocol (A2A)")).length).toBeGreaterThan(0);
    await user.click(screen.getByLabelText("Preview"));

    expect(await screen.findByRole("heading", { name: "Promotion Lineage" })).toBeInTheDocument();
    expect(screen.getByText("Saved from run")).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: "run-drb69" })[0]).toHaveAttribute(
      "href",
      "/workspaces/workspace-lineage/runs/run-drb69",
    );
    expect(screen.getByText("ev-google-blog")).toBeInTheDocument();
    expect(screen.getAllByText("2 evidence / 2 citations").length).toBeGreaterThan(0);
    expect(screen.getAllByText("selected").length).toBeGreaterThan(0);
    expect(screen.getAllByText("promoted").length).toBeGreaterThan(0);
    expect(screen.getByText("Tasks: T1, T4")).toBeInTheDocument();
    expect(screen.getByText("Coverage: COV_001, COV_003")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Source Lifecycle" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Historical Runs" })).toBeInTheDocument();
    expect(screen.getAllByText("trust 0.92").length).toBeGreaterThan(0);
    expect(screen.getByText("verified saves")).toBeInTheDocument();
    expect(screen.getAllByText("Table Structure").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Visual Payload").length).toBeGreaterThan(0);
    expect(await screen.findByRole("heading", { name: "Parsed Chunks" })).toBeInTheDocument();
    expect(await screen.findByText("Table Payload")).toBeInTheDocument();
    expect(screen.getAllByText("Revenue=42").length).toBeGreaterThan(0);
    expect(screen.getByRole("link", { name: "run-drb69-verified" })).toHaveAttribute(
      "href",
      "/workspaces/workspace-lineage/runs/run-drb69-verified",
    );
    expect(screen.getAllByText("promoted and reused").length).toBeGreaterThan(0);
  });

  it("renders parsed HTML table chunks as tables instead of raw tags", async () => {
    const user = userEvent.setup();
    vi.mocked(apiClient.GET).mockImplementation(async (path: string) => {
      if (path === "/api/workspaces/{workspace_id}/ui/sources") {
        return {
          data: {
            workspace_id: "workspace-table-render",
            sources: [
              {
                workspace_source_id: "source-table-1",
                display_name: "Paper table source",
                source_type: "pdf",
                status: "ready",
                ingestion_status: "ready",
                chunk_count: 1,
                updated_at: "2026-07-01T00:00:00Z",
              },
            ],
            active_jobs: [],
            recent_events: [],
            totals: {
              total_sources: 1,
              ready_sources: 1,
              failed_sources: 0,
              ingesting_sources: 0,
              running_jobs: 0,
              total_chunks: 1,
              health_status: "healthy",
            },
          },
          error: undefined,
        } as never;
      }
      if (path === "/api/workspaces/{workspace_id}/ui/sources/{workspace_source_id}/chunks") {
        return {
          data: {
            workspace_id: "workspace-table-render",
            workspace_source_id: "source-table-1",
            document: {
              document_id: "doc-table-1",
              title: "Paper table source",
              source_type: "file",
              file_kind: "pdf",
              content_type: "application/pdf",
              source_family: "local_file",
              chunk_count: 1,
              citation_safe: true,
              metadata: {},
            },
            chunks: [
              {
                chunk_id: "chunk-table-1",
                document_id: "doc-table-1",
                chunk_index: 0,
                text_preview: "<tr><td>PatchTST</td><td>0.671</td></tr>",
                token_count: 32,
                page_num: 6,
                page_range: [6],
                section_title: "Results",
                section_path: ["Results"],
                block_types: ["table"],
                layout_types: ["table"],
                has_table: true,
                has_visual: true,
                quality_flags: ["table_without_markdown"],
                positions: [],
                metadata: {},
              },
            ],
            summary: {
              total_chunks: 1,
              total_tokens: 32,
              avg_tokens: 32,
              max_tokens: 32,
              table_chunks: 1,
              visual_chunks: 1,
              equation_chunks: 0,
              quality_flag_counts: { table_without_markdown: 1 },
            },
          },
          error: undefined,
        } as never;
      }
      if (path === "/api/workspaces/{workspace_id}/ui/sources/{workspace_source_id}/chunks/{chunk_id}") {
        return {
          data: {
            workspace_id: "workspace-table-render",
            workspace_source_id: "source-table-1",
            chunk: {
              chunk_id: "chunk-table-1",
              document_id: "doc-table-1",
              chunk_index: 0,
              text_preview: "<tr><td>PatchTST</td><td>0.671</td></tr>",
              token_count: 32,
              page_num: 6,
              page_range: [6],
              section_title: "Results",
              section_path: ["Results"],
              block_types: ["table"],
              layout_types: ["table"],
              has_table: true,
              has_visual: true,
              quality_flags: ["table_without_markdown"],
              positions: [],
              metadata: {},
            },
            document: {
              document_id: "doc-table-1",
              title: "Paper table source",
              source_type: "file",
              file_kind: "pdf",
              content_type: "application/pdf",
              source_family: "local_file",
              chunk_count: 1,
              citation_safe: true,
              metadata: {},
            },
            text: "<tr><td>PatchTST</td><td>0.671 (4) 0.675 (5)</td></tr>\n<tr><td>FedFormer</td><td>0.752 (8)</td></tr>",
            markdown: null,
            structured_payload: {
              table: {
                source: "metadata_table_fields",
                columns: ["Model", "NorPool", "Caiso"],
                rows: [
                  ["SSSD", "0.748 (7)", "0.208 (9)"],
                  ["PatchTST", "0.671 (4)", "0.139 (6)"],
                  ["FedFormer", "0.752 (8)", "0.205 (8)"],
                ],
                table_id: "doc-table-1_Tabc123",
                part_index: 1,
                part_count: 4,
                row_range: [1, 2],
                full_row_count: 11,
                split_part_index: 1,
                split_part_count: 4,
              },
            },
            neighbors: {
              previous_chunk_id: null,
              next_chunk_id: null,
              parent_chunk_id: null,
              child_chunk_ids: [],
            },
            metadata: {},
          },
          error: undefined,
        } as never;
      }
      return { data: { source: null, ingestion_jobs: [], ingestion_events: [] }, error: undefined } as never;
    });

    render(
      <AppProviders>
        <MemoryRouter initialEntries={["/workspaces/workspace-table-render/sources"]}>
          <Routes>
            <Route path="/workspaces/:workspaceId/sources" element={<SourcePanelPage />} />
          </Routes>
        </MemoryRouter>
      </AppProviders>,
    );

    expect(await screen.findByRole("heading", { name: "Workspace Sources" })).toBeInTheDocument();
    await user.click(screen.getByLabelText("Preview"));
    expect(await screen.findByRole("heading", { name: "Parsed Chunks" })).toBeInTheDocument();
    expect(await screen.findByText("NorPool")).toBeInTheDocument();
    expect(screen.getByText("doc-table-1_Tabc123")).toBeInTheDocument();
    expect(screen.getByText("part 2/4")).toBeInTheDocument();
    expect(screen.getByText("rows 2-3 of 11")).toBeInTheDocument();
    expect(await screen.findByText("PatchTST")).toBeInTheDocument();
    expect(screen.getByText("FedFormer")).toBeInTheDocument();
    expect(screen.getAllByRole("table").length).toBeGreaterThan(1);
    expect(screen.queryByText(/<tr><td>PatchTST/)).not.toBeInTheDocument();
  });

  it("runs a source-scoped retrieval test and renders hits", async () => {
    const user = userEvent.setup();
    vi.mocked(apiClient.POST).mockResolvedValue({
      data: {
        query: "dense retrieval",
        resolved_query: "dense retrieval",
        profile: "fts_only",
        results: [
          {
            chunk_id: "chunk-1",
            document_id: "doc-1",
            workspace_source_id: "source-1",
            source_title: "Hybrid Retrieval Notes",
            source_type: "text",
            text: "Hybrid retrieval combines sparse BM25 with dense retrieval and reranking.",
            score: { final: 12.34 },
            retrieval_channels: ["fts"],
            citation_safe: true,
          },
        ],
        trace: {
          selected_count: 1,
          fusion_candidates: 3,
          latency_ms: 7,
          warnings: [],
        },
      },
      error: undefined,
    });

    render(
      <AppProviders>
        <RetrievalTestPanel
          workspaceId="workspace-1"
          sources={[
            {
              workspaceSourceId: "source-1",
              sourceAssetId: null,
              displayName: "Hybrid Retrieval Notes",
              sourceType: "text",
              status: "ready",
              ingestionStatus: "ready",
              chunkCount: 1,
              lastIngestionJobId: null,
              createdAt: null,
              updatedAt: null,
              isDeleted: false,
              metadata: {},
            },
          ]}
        />
      </AppProviders>,
    );

    await user.type(screen.getByPlaceholderText("Test a retrieval query..."), "dense retrieval");
    await user.selectOptions(screen.getByRole("combobox"), "source-1");
    await user.click(screen.getByRole("button", { name: /Run/ }));

    await waitFor(() => expect(apiClient.POST).toHaveBeenCalled());
    expect(vi.mocked(apiClient.POST).mock.calls[0]).toMatchObject([
      "/api/workspaces/{workspace_id}/retrieval-tests",
      {
        params: { path: { workspace_id: "workspace-1" } },
        body: {
          query: "dense retrieval",
          workspace_source_ids: ["source-1"],
          profile: "fts_only",
        },
      },
    ]);
    expect(await screen.findByText("selected")).toBeInTheDocument();
    expect(screen.getByText(/Hybrid retrieval combines sparse BM25/)).toBeInTheDocument();
  });
});
