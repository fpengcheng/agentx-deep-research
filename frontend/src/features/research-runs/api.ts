import { useQuery } from "@tanstack/react-query";
import { apiClient } from "@/shared/api/client";
import { raiseApiError } from "@/shared/api/errors";
import { isRunningStatus } from "@/shared/status/polling";
import { mapChunkDetail, mapRunChunks } from "@/features/sources/mappers";

function notReadyError(error: unknown) {
  const detail = (error as { detail?: unknown } | undefined)?.detail;
  return {
    unavailable: true,
    message: typeof detail === "string" ? detail : "Unavailable",
  };
}

export function useResearchRuns(workspaceId: string | undefined) {
  return useQuery({
    queryKey: workspaceId ? ["workspace", workspaceId, "ui", "research-runs"] : ["rr", "missing"],
    enabled: Boolean(workspaceId),
    refetchInterval: (query) => {
      const data = query.state.data as Record<string, unknown> | undefined;
      const runs = (data?.runs ?? []) as Record<string, unknown>[];
      const hasRunning = runs.some((r: Record<string, unknown>) =>
        isRunningStatus(r.status as string)
      );
      return hasRunning ? 5000 : false;
    },
    queryFn: async () => {
      const { data, error } = await apiClient.GET(
        "/api/workspaces/{workspace_id}/ui/research-runs",
        { params: { path: { workspace_id: workspaceId! } } },
      );
      if (error) raiseApiError(error);
      return data;
    },
  });
}

export function useResearchRunDetail(workspaceId: string | undefined, runId: string | undefined) {
  return useQuery({
    queryKey: workspaceId && runId
      ? ["workspace", workspaceId, "ui", "research-run", runId]
      : ["rr", "missing"],
    enabled: Boolean(workspaceId && runId),
    refetchInterval: (query) => {
      const data = query.state.data as Record<string, unknown> | undefined;
      const run = (data?.run ?? {}) as Record<string, unknown>;
      return isRunningStatus(run.status as string) ? 2000 : false;
    },
    queryFn: async () => {
      const { data, error } = await apiClient.GET(
        "/api/workspaces/{workspace_id}/ui/research-runs/{run_id}",
        { params: { path: { workspace_id: workspaceId!, run_id: runId! } } },
      );
      if (error) raiseApiError(error);
      return data;
    },
  });
}

export function useResearchRunChunks(workspaceId: string | undefined, runId: string | undefined) {
  return useQuery({
    queryKey: workspaceId && runId
      ? ["workspace", workspaceId, "ui", "research-run", runId, "chunks"]
      : ["rr", "chunks", "missing"],
    enabled: Boolean(workspaceId && runId),
    queryFn: async () => {
      const { data, error } = await apiClient.GET(
        "/api/workspaces/{workspace_id}/ui/research-runs/{run_id}/chunks",
        { params: { path: { workspace_id: workspaceId!, run_id: runId! } } },
      );
      if (error) raiseApiError(error);
      return mapRunChunks(data);
    },
  });
}

export function useResearchRunChunkDetail(
  workspaceId: string | undefined,
  runId: string | undefined,
  chunkId: string | undefined,
) {
  return useQuery({
    queryKey: workspaceId && runId && chunkId
      ? ["workspace", workspaceId, "ui", "research-run", runId, "chunk", chunkId]
      : ["rr", "chunk-detail", "missing"],
    enabled: Boolean(workspaceId && runId && chunkId),
    queryFn: async () => {
      const { data, error } = await apiClient.GET(
        "/api/workspaces/{workspace_id}/ui/research-runs/{run_id}/chunks/{chunk_id}",
        {
          params: {
            path: {
              workspace_id: workspaceId!,
              run_id: runId!,
              chunk_id: chunkId!,
            },
          },
        },
      );
      if (error) raiseApiError(error);
      return mapChunkDetail(data);
    },
  });
}

export function useResearchRunChunkGraph(
  workspaceId: string | undefined,
  runId: string | undefined,
  focus: string,
  id: string | undefined,
) {
  return useQuery({
    queryKey: workspaceId && runId && id
      ? ["workspace", workspaceId, "ui", "research-run", runId, "chunk-graph", focus, id]
      : ["rr", "chunk-graph", "missing"],
    enabled: Boolean(workspaceId && runId && id),
    queryFn: async () => {
      const { data, error } = await apiClient.GET(
        "/api/workspaces/{workspace_id}/ui/research-runs/{run_id}/chunk-graph",
        {
          params: {
            path: { workspace_id: workspaceId!, run_id: runId! },
            query: { focus, id: id! },
          },
        },
      );
      if (error) raiseApiError(error);
      return data as Record<string, unknown>;
    },
  });
}

export function useRunRerunOptions(workspaceId: string | undefined, runId: string | undefined) {
  return useQuery({
    queryKey: workspaceId && runId
      ? ["workspace", workspaceId, "research-run", runId, "rerun-options"]
      : ["rr", "rerun-options", "missing"],
    enabled: Boolean(workspaceId && runId),
    queryFn: async () => {
      const { data, error } = await apiClient.GET(
        "/api/workspaces/{workspace_id}/research-runs/{run_id}/rerun-options",
        { params: { path: { workspace_id: workspaceId!, run_id: runId! } } },
      );
      if (error) raiseApiError(error);
      return data as Record<string, unknown>;
    },
  });
}

export function useRunChildren(workspaceId: string | undefined, runId: string | undefined) {
  return useQuery({
    queryKey: workspaceId && runId
      ? ["workspace", workspaceId, "research-run", runId, "children"]
      : ["rr", "children", "missing"],
    enabled: Boolean(workspaceId && runId),
    queryFn: async () => {
      const { data, error } = await apiClient.GET(
        "/api/workspaces/{workspace_id}/research-runs/{run_id}/children",
        { params: { path: { workspace_id: workspaceId!, run_id: runId! } } },
      );
      if (error) raiseApiError(error);
      return (data ?? []) as Record<string, unknown>[];
    },
  });
}

export function useRunLineage(workspaceId: string | undefined, runId: string | undefined) {
  return useQuery({
    queryKey: workspaceId && runId
      ? ["workspace", workspaceId, "research-run", runId, "lineage"]
      : ["rr", "lineage", "missing"],
    enabled: Boolean(workspaceId && runId),
    retry: false,
    queryFn: async () => {
      const { data, error, response } = await apiClient.GET(
        "/api/workspaces/{workspace_id}/research-runs/{run_id}/lineage",
        { params: { path: { workspace_id: workspaceId!, run_id: runId! } } },
      );
      if (error) {
        if (response.status === 404) return notReadyError(error);
        raiseApiError(error, response.status);
      }
      return data as Record<string, unknown>;
    },
  });
}

export function useRunArtifactDetail(
  workspaceId: string | undefined,
  runId: string | undefined,
  artifactId: string | undefined,
) {
  return useQuery({
    queryKey: workspaceId && runId && artifactId
      ? ["workspace", workspaceId, "research-run", runId, "artifact", artifactId]
      : ["rr", "artifact", "missing"],
    enabled: Boolean(workspaceId && runId && artifactId),
    retry: false,
    queryFn: async () => {
      const { data, error, response } = await apiClient.GET(
        "/api/workspaces/{workspace_id}/research-runs/{run_id}/artifacts/{artifact_id}",
        {
          params: {
            path: {
              workspace_id: workspaceId!,
              run_id: runId!,
              artifact_id: artifactId!,
            },
          },
        },
      );
      if (error) raiseApiError(error, response.status);
      return data as Record<string, unknown>;
    },
  });
}
