import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi, type Mock } from "vitest";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { AppProviders } from "@/app/providers";
import { WorkspaceSettingsPage } from "@/pages/WorkspaceSettingsPage";
import { apiClient } from "@/shared/api/client";

vi.mock("@/shared/api/client", () => ({
  apiBaseUrl: "",
  apiClient: {
    GET: vi.fn(),
    PUT: vi.fn(),
  },
}));

vi.mock("@/features/model-routes/api", () => ({
  useModelRouteDefaults: () => ({
    data: {
      defaultBaseModel: "deepseek:deepseek-v4-flash",
      groups: {
        planning: ["coverage_planner", "dag_planner"],
        writer: ["final_writer"],
      },
      routes: ["coverage_planner", "dag_planner", "final_writer"],
      catalog: [
        {
          model: "deepseek:deepseek-v4-flash",
          provider: "deepseek",
          configured: true,
          status: "available",
        },
        {
          model: "openai:gpt-4.1-mini",
          provider: "openai",
          configured: true,
          status: "available",
        },
      ],
    },
    isLoading: false,
    isError: false,
    error: null,
  }),
  useResolveModelRoutes: () => ({
    mutate: vi.fn(),
    data: undefined,
    isPending: false,
    isError: false,
    error: null,
  }),
  useTestModelRoute: () => ({
    mutate: vi.fn(),
    data: undefined,
    isPending: false,
    isError: false,
    error: null,
  }),
  useTestAllModels: () => ({
    mutate: vi.fn(),
    data: undefined,
    isPending: false,
    isError: false,
    error: null,
  }),
}));

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("Workspace settings page", () => {
  it("renders active settings and saves a new immutable settings version", async () => {
    const user = userEvent.setup();
    const getMock = apiClient.GET as unknown as Mock;
    const putMock = apiClient.PUT as unknown as Mock;
    getMock.mockImplementation(async (path: string) => {
      if (path === "/api/workspaces/{workspace_id}/settings") {
        return {
          data: {
            workspace_id: "workspace-settings-test",
            active_settings_version_id: "settings-v1",
            active_version: 1,
            settings: {
              general: { default_language: "zh-CN" },
              ingestion_policy: {
                parser_profile: "default",
                chunker_profile: "default",
                embedding_profile: "default",
                deduplicate_by_hash: true,
              },
              qa_policy: {
                model: "deepseek:deepseek-v4-flash",
                retrieval_profile: "hybrid_rrf",
                fusion_top_k: 30,
                evidence_max_chunks: 8,
              },
              research_defaults: {
                research_profile: "dag_fulltext_claim_bound",
                verifier_mode: "lite",
                source_policy_name: "official",
                model_matrix: {
                  base_model: "deepseek:deepseek-v4-flash",
                  route_overrides: {},
                },
              },
            },
          },
          error: undefined,
        };
      }
      if (path === "/api/workspaces/{workspace_id}/settings/versions") {
        return {
          data: {
            items: [
              {
                settings_version_id: "settings-v1",
                version: 1,
                activated_at: "2026-07-01T00:00:00Z",
                settings: {},
              },
            ],
          },
          error: undefined,
        };
      }
      return { data: {}, error: undefined };
    });
    putMock.mockResolvedValue({
      data: { settings_version_id: "settings-v2", version: 2 },
      error: undefined,
    });

    render(
      <AppProviders>
        <MemoryRouter initialEntries={["/workspaces/workspace-settings-test/settings"]}>
          <Routes>
            <Route
              path="/workspaces/:workspaceId/settings"
              element={<WorkspaceSettingsPage />}
            />
          </Routes>
        </MemoryRouter>
      </AppProviders>,
    );

    await screen.findByText("Settings");
    expect(screen.getByText("Model Diagnostics")).toBeInTheDocument();
    expect(screen.getByLabelText("Depth")).toHaveValue("verified_lite");
    expect(screen.getByLabelText("Review mode")).toHaveValue("guided");
    expect(screen.getByLabelText("Source scope")).toHaveValue("web_for_gaps");
    expect(screen.getByLabelText("Source policy")).toHaveValue("official");

    await user.selectOptions(screen.getByLabelText("Depth"), "verified_standard");
    await user.selectOptions(screen.getByLabelText("Source policy"), "academic");
    expect(screen.getByRole("combobox", { name: "Base model" })).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText("Base model"), "openai:gpt-4.1-mini");
    await user.click(screen.getByRole("button", { name: /Save Settings/ }));

    await waitFor(() => expect(putMock).toHaveBeenCalled());
    expect(putMock.mock.calls[0]).toMatchObject([
      "/api/workspaces/{workspace_id}/settings",
      {
        params: { path: { workspace_id: "workspace-settings-test" } },
        body: {
          settings: expect.objectContaining({
            qa_policy: expect.objectContaining({
              model: "deepseek:deepseek-v4-flash",
            }),
            research_defaults: expect.objectContaining({
              depth: "verified_standard",
              review_mode: "guided",
              source_scope: "web_for_gaps",
              source_policy_name: "academic",
              model_matrix: expect.objectContaining({
                base_model: "openai:gpt-4.1-mini",
              }),
            }),
          }),
        },
      },
    ]);
  });
});
