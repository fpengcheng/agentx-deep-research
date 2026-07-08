import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi, type Mock } from "vitest";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { AppProviders } from "@/app/providers";
import { QARunStatusPanel } from "@/features/qa/components/QARunStatusPanel";
import { mapConversationDetail } from "@/features/qa/mappers";
import { WorkspaceQAPage } from "@/pages/WorkspaceQAPage";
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

describe("Workspace QA source scope", () => {
  it("renders QA run status with shared process feedback", () => {
    render(
      <AppProviders>
        <QARunStatusPanel
          latestQaRun={{
            status: "retrieving",
            insufficientEvidence: false,
            errorCode: "",
            errorMessage: "",
            citationCount: 0,
          }}
        />
      </AppProviders>,
    );

    expect(screen.getByText("retrieving")).toBeInTheDocument();
    expect(screen.getByText("Retrieving and answering...")).toBeInTheDocument();
  });

  it("maps conversation detail messages and latest QA run once", () => {
    const detail = mapConversationDetail({
      messages: [{
        message_id: "msg-1",
        role: "assistant",
        content: "Answer",
        citations: [{ citation_id: "cit-1", marker: "[1]" }],
      }],
      latest_qa_run: {
        status: "succeeded",
        insufficient_evidence: true,
        citation_count: 1,
      },
    });

    expect(detail.messages[0]).toMatchObject({
      messageId: "msg-1",
      citations: [{ citationId: "cit-1", marker: "[1]" }],
    });
    expect(detail.latestQaRun).toMatchObject({
      status: "succeeded",
      insufficientEvidence: true,
      citationCount: 1,
    });
  });

  it("sends selected workspace sources as message context refs", async () => {
    const user = userEvent.setup();
    const getMock = apiClient.GET as unknown as Mock;
    const postMock = apiClient.POST as unknown as Mock;
    getMock.mockImplementation(async (path: string) => {
      if (path === "/api/workspaces/{workspace_id}/conversations") {
        return {
          data: {
            items: [
              {
                conversation_id: "conv-1",
                title: "Workspace QA",
                status: "active",
              },
            ],
          },
          error: undefined,
        };
      }
      if (path === "/api/workspaces/{workspace_id}/ui/conversations/{conversation_id}") {
        return {
          data: {
            conversation: {
              conversation_id: "conv-1",
              workspace_id: "workspace-1",
              status: "active",
              created_at: "2026-07-01T00:00:00Z",
            },
            messages: [],
            latest_qa_run: null,
          },
          error: undefined,
        };
      }
      if (path === "/api/workspaces/{workspace_id}/ui/sources") {
        return {
          data: {
            workspace_id: "workspace-1",
            sources: [
              {
                workspace_source_id: "source-1",
                display_name: "Scope Source",
                source_type: "text",
                status: "ready",
                ingestion_status: "ready",
                chunk_count: 3,
                is_deleted: false,
              },
            ],
            active_jobs: [],
            recent_events: [],
            totals: {
              total_sources: 1,
              ready_sources: 1,
              failed_sources: 0,
              running_jobs: 0,
              health_status: "healthy",
            },
          },
          error: undefined,
        };
      }
      return { data: {}, error: undefined };
    });
    postMock
      .mockResolvedValueOnce({
        data: { message_id: "msg-1" },
        error: undefined,
      })
      .mockResolvedValueOnce({
        data: { qa_run_id: "qa-1", status: "succeeded" },
        error: undefined,
      });

    render(
      <AppProviders>
        <MemoryRouter initialEntries={["/workspaces/workspace-1/chat/conv-1"]}>
          <Routes>
            <Route
              path="/workspaces/:workspaceId/chat/:conversationId"
              element={<WorkspaceQAPage />}
            />
          </Routes>
        </MemoryRouter>
      </AppProviders>,
    );

    await user.click(await screen.findByLabelText("Select sources"));
    await user.click(await screen.findByLabelText("Scope Source"));
    await user.type(
      screen.getByPlaceholderText("Ask a question about your workspace sources..."),
      "What does this source say?",
    );
    await user.click(screen.getByRole("button", { name: "Send" }));

    await waitFor(() => expect(postMock).toHaveBeenCalledTimes(2));
    expect(postMock.mock.calls[0]).toMatchObject([
      "/api/workspaces/{workspace_id}/conversations/{conversation_id}/messages",
      {
        body: {
          content: "What does this source say?",
          context_refs: [
            {
              resource_type: "workspace_source",
              resource_id: "source-1",
            },
          ],
        },
      },
    ]);
  });
});
