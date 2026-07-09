import { useQuery } from "@tanstack/react-query";
import { apiClient } from "@/shared/api/client";
import { apiBaseUrl } from "@/shared/api/client";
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

async function apiFetch<T>(path: string): Promise<T> {
  const response = await fetch(`${apiBaseUrl}${path}`);
  if (!response.ok) {
    let detail = response.statusText;
    try {
      const body = await response.json();
      detail = body?.error?.message || body?.detail || JSON.stringify(body);
    } catch {
      // keep status text
    }
    throw new Error(detail);
  }
  return response.json() as Promise<T>;
}

function runPath(workspaceId: string, runId: string, suffix: string) {
  return `/api/workspaces/${encodeURIComponent(workspaceId)}/ui/research-runs/${encodeURIComponent(runId)}${suffix}`;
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

export function useResearchRunOverview(workspaceId: string | undefined, runId: string | undefined) {
  return useQuery({
    queryKey: workspaceId && runId
      ? ["workspace", workspaceId, "ui", "research-run", runId, "overview"]
      : ["rr", "overview", "missing"],
    enabled: Boolean(workspaceId && runId),
    refetchInterval: (query) => {
      const data = query.state.data as Record<string, unknown> | undefined;
      const run = (data?.run ?? {}) as Record<string, unknown>;
      return isRunningStatus(run.status as string) ? 2000 : false;
    },
    queryFn: () => apiFetch<Record<string, unknown>>(
      runPath(workspaceId!, runId!, "/overview"),
    ),
  });
}

export function useResearchRunCoverage(
  workspaceId: string | undefined,
  runId: string | undefined,
  enabled = true,
) {
  return useQuery({
    queryKey: workspaceId && runId
      ? ["workspace", workspaceId, "ui", "research-run", runId, "coverage"]
      : ["rr", "coverage", "missing"],
    enabled: Boolean(workspaceId && runId && enabled),
    queryFn: () => apiFetch<Record<string, unknown>>(
      runPath(workspaceId!, runId!, "/coverage"),
    ),
  });
}

export function useResearchRunTasks(
  workspaceId: string | undefined,
  runId: string | undefined,
  enabled = true,
) {
  return useQuery({
    queryKey: workspaceId && runId
      ? ["workspace", workspaceId, "ui", "research-run", runId, "tasks"]
      : ["rr", "tasks", "missing"],
    enabled: Boolean(workspaceId && runId && enabled),
    queryFn: () => apiFetch<Record<string, unknown>>(
      runPath(workspaceId!, runId!, "/tasks"),
    ),
  });
}

export function useResearchRunSources(
  workspaceId: string | undefined,
  runId: string | undefined,
  enabled = true,
  limit = 50,
  offset = 0,
) {
  return useQuery({
    queryKey: workspaceId && runId
      ? ["workspace", workspaceId, "ui", "research-run", runId, "sources", limit, offset]
      : ["rr", "sources", "missing"],
    enabled: Boolean(workspaceId && runId && enabled),
    queryFn: () => apiFetch<Record<string, unknown>>(
      `${runPath(workspaceId!, runId!, "/sources")}?limit=${limit}&offset=${offset}`,
    ),
  });
}

export function useResearchRunDiscovery(
  workspaceId: string | undefined,
  runId: string | undefined,
  enabled = true,
  limit = 50,
  offset = 0,
) {
  return useQuery({
    queryKey: workspaceId && runId
      ? ["workspace", workspaceId, "ui", "research-run", runId, "discovery", limit, offset]
      : ["rr", "discovery", "missing"],
    enabled: Boolean(workspaceId && runId && enabled),
    queryFn: () => apiFetch<Record<string, unknown>>(
      `${runPath(workspaceId!, runId!, "/discovery")}?limit=${limit}&offset=${offset}`,
    ),
  });
}

export function useResearchRunSourceLifecycle(
  workspaceId: string | undefined,
  runId: string | undefined,
  enabled = true,
  limit = 100,
  offset = 0,
) {
  return useQuery({
    queryKey: workspaceId && runId
      ? ["workspace", workspaceId, "ui", "research-run", runId, "source-lifecycle", limit, offset]
      : ["rr", "source-lifecycle", "missing"],
    enabled: Boolean(workspaceId && runId && enabled),
    queryFn: () => apiFetch<Record<string, unknown>>(
      `${runPath(workspaceId!, runId!, "/source-lifecycle")}?limit=${limit}&offset=${offset}`,
    ),
  });
}

export function useResearchRunEvidenceMap(
  workspaceId: string | undefined,
  runId: string | undefined,
  enabled = true,
  includeGraph = true,
) {
  const mode = includeGraph ? "full" : "summary";
  return useQuery({
    queryKey: workspaceId && runId
      ? ["workspace", workspaceId, "ui", "research-run", runId, "evidence-map-graph", mode]
      : ["rr", "evidence-map", "missing"],
    enabled: Boolean(workspaceId && runId && enabled),
    queryFn: () => apiFetch<Record<string, unknown>>(
      `${runPath(workspaceId!, runId!, "/evidence-map/graph")}?mode=${mode}`,
    ),
  });
}

export function useResearchRunEvidenceMapSummary(
  workspaceId: string | undefined,
  runId: string | undefined,
  enabled = true,
) {
  return useQuery({
    queryKey: workspaceId && runId
      ? ["workspace", workspaceId, "ui", "research-run", runId, "evidence-map-summary"]
      : ["rr", "evidence-map-summary", "missing"],
    enabled: Boolean(workspaceId && runId && enabled),
    queryFn: () => apiFetch<Record<string, unknown>>(
      runPath(workspaceId!, runId!, "/evidence-map/summary"),
    ),
  });
}

export function useResearchRunAudit(
  workspaceId: string | undefined,
  runId: string | undefined,
  enabled = true,
) {
  return useQuery({
    queryKey: workspaceId && runId
      ? ["workspace", workspaceId, "ui", "research-run", runId, "audit"]
      : ["rr", "audit", "missing"],
    enabled: Boolean(workspaceId && runId && enabled),
    queryFn: () => apiFetch<Record<string, unknown>>(
      runPath(workspaceId!, runId!, "/audit"),
    ),
  });
}

export function useResearchRunEvents(
  workspaceId: string | undefined,
  runId: string | undefined,
  enabled = true,
  limit = 100,
  offset = 0,
) {
  return useQuery({
    queryKey: workspaceId && runId
      ? ["workspace", workspaceId, "ui", "research-run", runId, "events", limit, offset]
      : ["rr", "events", "missing"],
    enabled: Boolean(workspaceId && runId && enabled),
    queryFn: () => apiFetch<Record<string, unknown>>(
      `${runPath(workspaceId!, runId!, "/events")}?limit=${limit}&offset=${offset}`,
    ),
  });
}

export function useResearchRunArtifacts(
  workspaceId: string | undefined,
  runId: string | undefined,
  enabled = true,
) {
  return useQuery({
    queryKey: workspaceId && runId
      ? ["workspace", workspaceId, "ui", "research-run", runId, "artifacts"]
      : ["rr", "artifacts", "missing"],
    enabled: Boolean(workspaceId && runId && enabled),
    queryFn: () => apiFetch<Record<string, unknown>>(
      runPath(workspaceId!, runId!, "/artifacts"),
    ),
  });
}

export function useResearchRunChunks(
  workspaceId: string | undefined,
  runId: string | undefined,
  limit = 50,
  offset = 0,
) {
  return useQuery({
    queryKey: workspaceId && runId
      ? ["workspace", workspaceId, "ui", "research-run", runId, "chunks", limit, offset]
      : ["rr", "chunks", "missing"],
    enabled: Boolean(workspaceId && runId),
    queryFn: async () => {
      const data = await apiFetch<unknown>(
        `${runPath(workspaceId!, runId!, "/chunks")}?limit=${limit}&offset=${offset}`,
      );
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
