import { useMutation, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "@/shared/api/client";
import { raiseApiError } from "@/shared/api/errors";

function invalidate(workspaceId: string, qc: ReturnType<typeof useQueryClient>) {
  qc.invalidateQueries({ queryKey: ["workspace", workspaceId, "ui", "research-control"] });
  qc.invalidateQueries({ queryKey: ["workspace", workspaceId] });
}

export function useCreatePlan(workspaceId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (content: Record<string, unknown>) => {
      const { data, error } = await apiClient.POST(
        "/api/workspaces/{workspace_id}/research-plans",
        { params: { path: { workspace_id: workspaceId } },
          body: { content: content as never, generation_method: "manual" as never } },
      );
      if (error) raiseApiError(error);
      return data;
    },
    onSuccess: () => invalidate(workspaceId, qc),
  });
}

export function useConfirmPlan(workspaceId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (opts: { planId: string; versionId: string; contentHash: string }) => {
      const { data, error } = await apiClient.POST(
        "/api/workspaces/{workspace_id}/research-plans/{plan_id}/versions/{version_id}/confirm",
        { params: { path: { workspace_id: workspaceId, plan_id: opts.planId, version_id: opts.versionId } },
          body: { expected_content_hash: opts.contentHash } as never },
      );
      if (error) raiseApiError(error);
      return data;
    },
    onSuccess: () => invalidate(workspaceId, qc),
  });
}

export function useCreateCoverage(workspaceId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (opts: { planId: string; planVersionId: string; items: Record<string, unknown>[] }) => {
      const { data, error } = await apiClient.POST(
        "/api/workspaces/{workspace_id}/research-plans/{plan_id}/coverage-plans",
        { params: { path: { workspace_id: workspaceId, plan_id: opts.planId } },
          body: { plan_version_id: opts.planVersionId, items: opts.items as never } },
      );
      if (error) raiseApiError(error);
      return data;
    },
    onSuccess: () => invalidate(workspaceId, qc),
  });
}

export function useConfirmCoverage(workspaceId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (opts: { coverageId: string; versionId: string; contentHash: string }) => {
      const { data, error } = await apiClient.POST(
        "/api/workspaces/{workspace_id}/coverage-plans/{coverage_plan_id}/versions/{version_id}/confirm",
        { params: { path: { workspace_id: workspaceId, coverage_plan_id: opts.coverageId, version_id: opts.versionId } },
          body: { expected_content_hash: opts.contentHash } as never },
      );
      if (error) raiseApiError(error);
      return data;
    },
    onSuccess: () => invalidate(workspaceId, qc),
  });
}

export function useCompileSnapshot(workspaceId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (opts: { planVersionId: string; coverageVersionId: string; settingsVersionId: string }) => {
      const { data, error } = await apiClient.POST(
        "/api/workspaces/{workspace_id}/research-input-snapshots",
        { params: { path: { workspace_id: workspaceId } },
          body: { plan_version_id: opts.planVersionId, coverage_version_id: opts.coverageVersionId, settings_version_id: opts.settingsVersionId, source_scope_mode: "all_ready" } as never },
      );
      if (error) raiseApiError(error);
      return data;
    },
    onSuccess: () => invalidate(workspaceId, qc),
  });
}
