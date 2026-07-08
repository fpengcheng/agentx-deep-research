import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { apiClient } from "@/shared/api/client";
import { raiseApiError } from "@/shared/api/errors";

export function useStartResearchRun(workspaceId: string) {
  const qc = useQueryClient();
  const navigate = useNavigate();
  return useMutation({
    mutationFn: async (snapshotId: string) => {
      const { data, error } = await apiClient.POST(
        "/api/workspaces/{workspace_id}/research-runs",
        { params: { path: { workspace_id: workspaceId } }, body: { snapshot_id: snapshotId } as never },
      );
      if (error) raiseApiError(error);
      return data as Record<string, unknown>;
    },
    onSuccess: (data) => {
      qc.invalidateQueries({ queryKey: ["workspace", workspaceId, "ui", "research-runs"] });
      qc.invalidateQueries({ queryKey: ["workspace", workspaceId, "ui", "research-control"] });
      const runId = (data.research_run_id ?? data.id) as string;
      if (runId) navigate(`/workspaces/${workspaceId}/runs/${runId}`);
    },
  });
}

export function usePromoteRunSource(workspaceId: string, runId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (input: { runSourceId: string; reason?: string }) => {
      const { data, error } = await apiClient.POST(
        "/api/workspaces/{workspace_id}/research-runs/{run_id}/sources/promotions",
        {
          params: { path: { workspace_id: workspaceId, run_id: runId } },
          body: {
            run_source_id: input.runSourceId,
            reason: input.reason ?? "Saved from research run",
          },
        },
      );
      if (error) raiseApiError(error);
      return data as Record<string, unknown>;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["workspace", workspaceId, "ui", "research-run", runId] });
      qc.invalidateQueries({ queryKey: ["sources", workspaceId] });
      qc.invalidateQueries({ queryKey: ["workspace", workspaceId] });
    },
  });
}

export function usePromoteRunSourcesBatch(workspaceId: string, runId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (input: { mode: string; runSourceIds?: string[]; reason?: string }) => {
      const { data, error } = await apiClient.POST(
        "/api/workspaces/{workspace_id}/research-runs/{run_id}/sources/promotions/batch",
        {
          params: { path: { workspace_id: workspaceId, run_id: runId } },
          body: {
            mode: input.mode,
            run_source_ids: input.runSourceIds ?? [],
            reason: input.reason ?? `Batch promotion: ${input.mode}`,
          },
        },
      );
      if (error) raiseApiError(error);
      return data as Record<string, unknown>;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["workspace", workspaceId, "ui", "research-run", runId] });
      qc.invalidateQueries({ queryKey: ["sources", workspaceId] });
      qc.invalidateQueries({ queryKey: ["workspace", workspaceId] });
    },
  });
}

export function useCreateCoverageRerun(workspaceId: string | undefined, runId: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (input: { targetCoverageIds: string[]; reason?: string }) => {
      if (!workspaceId || !runId) throw new Error("Missing workspace or run");
      const { data, error } = await apiClient.POST(
        "/api/workspaces/{workspace_id}/research-runs/{run_id}/coverage-reruns",
        {
          params: { path: { workspace_id: workspaceId, run_id: runId } },
          body: {
            target_coverage_ids: input.targetCoverageIds,
            reason: input.reason ?? "Targeted coverage rerun",
          },
        },
      );
      if (error) raiseApiError(error);
      return data as Record<string, unknown>;
    },
    onSuccess: () => {
      if (!workspaceId || !runId) return;
      qc.invalidateQueries({ queryKey: ["workspace", workspaceId, "ui", "research-runs"] });
      qc.invalidateQueries({ queryKey: ["workspace", workspaceId, "ui", "research-run", runId] });
      qc.invalidateQueries({ queryKey: ["workspace", workspaceId, "research-run", runId, "children"] });
      qc.invalidateQueries({ queryKey: ["workspace", workspaceId, "research-run", runId, "rerun-options"] });
    },
  });
}

export function useCreateTaskRerun(workspaceId: string | undefined, runId: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (input: { sourceTaskIds: string[]; reason?: string }) => {
      if (!workspaceId || !runId) throw new Error("Missing workspace or run");
      const { data, error } = await apiClient.POST(
        "/api/workspaces/{workspace_id}/research-runs/{run_id}/task-reruns",
        {
          params: { path: { workspace_id: workspaceId, run_id: runId } },
          body: {
            source_task_ids: input.sourceTaskIds,
            reason: input.reason ?? "Targeted task rerun",
          },
        },
      );
      if (error) raiseApiError(error);
      return data as Record<string, unknown>;
    },
    onSuccess: () => {
      if (!workspaceId || !runId) return;
      qc.invalidateQueries({ queryKey: ["workspace", workspaceId, "ui", "research-runs"] });
      qc.invalidateQueries({ queryKey: ["workspace", workspaceId, "ui", "research-run", runId] });
      qc.invalidateQueries({ queryKey: ["workspace", workspaceId, "research-run", runId, "children"] });
      qc.invalidateQueries({ queryKey: ["workspace", workspaceId, "research-run", runId, "rerun-options"] });
    },
  });
}
