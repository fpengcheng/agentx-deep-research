import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, describe, expect, it, vi, type Mock } from "vitest";
import { MemoryRouter } from "react-router-dom";
import {
  EvidenceDrawer,
  EvidenceDrawerProvider,
  useEvidenceDrawer,
} from "@/widgets/EvidenceDrawer";
import { apiClient } from "@/shared/api/client";

vi.mock("@/shared/api/client", () => ({
  apiClient: {
    POST: vi.fn(),
  },
}));

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("EvidenceDrawer", () => {
  it("renders citation graph trace fields from the evidence resolver", async () => {
    const user = userEvent.setup();
    const postMock = apiClient.POST as unknown as Mock;
    postMock.mockResolvedValue({
      data: {
        results: [
          {
            target: {
              kind: "report_citation",
              report_version_id: "rv-1",
              citation_key: "1",
            },
            resolved: true,
            citation_key: "C1",
            citation_marker: "[1]",
            report_anchor: "executive-summary",
            trace_status: "chunk_bound",
            resolution_status: "resolved",
            resolution_source: "report_citation_graph",
            citation_safe: true,
            verified: true,
            source_title: "Evidence Source",
            source_type: "web",
            text: "Citation graph chunk text is the authoritative report trace.",
            chunk_id: "chunk-1",
            chunk_ids: ["chunk-1"],
            document_id: "doc-1",
            document_ids: ["doc-1"],
            claim_ids: ["CLAIM_1"],
            source_refs: [
              {
                title: "Graph Source",
                source_family: "web",
                url: "https://example.com/graph",
              },
            ],
            metadata: {
              citation_trace: {
                root_run_id: "run-1",
                trace_status: "chunk_bound",
              },
            },
          },
        ],
      },
      error: undefined,
    });

    render(<EvidenceDrawerHarness />);

    await user.click(screen.getByRole("button", { name: "Open evidence" }));

    expect(await screen.findByText("Citation Trace")).toBeInTheDocument();
    expect(screen.getByText("[1]")).toBeInTheDocument();
    expect(screen.getByText("Chunk bound")).toBeInTheDocument();
    expect(screen.getByText("CLAIM_1")).toBeInTheDocument();
    expect(screen.getAllByText("chunk-1").length).toBeGreaterThan(0);
    expect(screen.getAllByText("doc-1").length).toBeGreaterThan(0);
    expect(screen.getByText("Graph Source")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open run evidence chunks" }))
      .toHaveAttribute("href", "/workspaces/workspace-1/runs/run-1");
  });

  it("shows source-level citations as degraded rather than pretending chunk binding exists", async () => {
    const user = userEvent.setup();
    const postMock = apiClient.POST as unknown as Mock;
    postMock.mockResolvedValue({
      data: {
        results: [
          {
            target: {
              kind: "report_citation",
              report_version_id: "rv-1",
              citation_key: "2",
            },
            resolved: true,
            citation_key: "C2",
            citation_marker: "[2]",
            trace_status: "source_level_only",
            source_refs: [{ title: "Source Only" }],
            metadata: {
              citation_trace: {
                trace_status: "source_level_only",
              },
            },
          },
        ],
      },
      error: undefined,
    });

    render(<EvidenceDrawerHarness citationKey="2" />);

    await user.click(screen.getByRole("button", { name: "Open evidence" }));

    expect(await screen.findByText("Source level")).toBeInTheDocument();
    expect(screen.getByText(
      "This citation is source-level only. No chunk-level binding was recorded.",
    )).toBeInTheDocument();
    expect(screen.queryByText("Chunks")).not.toBeInTheDocument();
  });
});

function EvidenceDrawerHarness({ citationKey = "1" }: { citationKey?: string }) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });

  return (
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <EvidenceDrawerProvider>
          <OpenEvidenceButton citationKey={citationKey} />
          <EvidenceDrawer />
        </EvidenceDrawerProvider>
      </MemoryRouter>
    </QueryClientProvider>
  );
}

function OpenEvidenceButton({ citationKey }: { citationKey: string }) {
  const { openEvidence } = useEvidenceDrawer();
  return (
    <button
      type="button"
      onClick={() => openEvidence("workspace-1", {
        kind: "report_citation",
        reportVersionId: "rv-1",
        citationKey,
      })}
    >
      Open evidence
    </button>
  );
}
