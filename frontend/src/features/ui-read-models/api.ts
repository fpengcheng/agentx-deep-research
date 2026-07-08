import { useQuery } from "@tanstack/react-query";
import { apiClient } from "@/shared/api/client";
import { raiseApiError } from "@/shared/api/errors";
import { queryKeys } from "@/shared/api/queryKeys";

export function useWorkspaceDashboard(workspaceId: string | undefined) {
  return useQuery({
    queryKey: workspaceId ? queryKeys.dashboard(workspaceId) : ["dashboard", "missing"],
    enabled: Boolean(workspaceId),
    queryFn: async () => {
      const { data, error } = await apiClient.GET(
        "/api/workspaces/{workspace_id}/ui/dashboard",
        {
          params: {
            path: { workspace_id: workspaceId! },
          },
        },
      );

      if (error) {
        raiseApiError(error);
      }

      return data;
    },
  });
}

export function useResearchRunDetail(
  workspaceId: string | undefined,
  runId: string | undefined,
) {
  return useQuery({
    queryKey:
      workspaceId && runId
        ? queryKeys.researchRunDetail(workspaceId, runId)
        : ["research-run", "missing"],
    enabled: Boolean(workspaceId && runId),
    refetchInterval: (query) => {
      const data = query.state.data as Record<string, unknown> | undefined;
      const run = (data?.run as Record<string, unknown> | undefined);
      const status = run?.status as string | undefined;
      return status === "queued" || status === "running" ? 2000 : false;
    },
    queryFn: async () => {
      const { data, error } = await apiClient.GET(
        "/api/workspaces/{workspace_id}/ui/research-runs/{run_id}",
        {
          params: {
            path: {
              workspace_id: workspaceId!,
              run_id: runId!,
            },
          },
        },
      );

      if (error) {
        raiseApiError(error);
      }

      return data;
    },
  });
}

export function useReportVersionDetail(
  workspaceId: string | undefined,
  reportVersionId: string | undefined,
) {
  return useQuery({
    queryKey:
      workspaceId && reportVersionId
        ? queryKeys.reportVersionDetail(workspaceId, reportVersionId)
        : ["report-version", "missing"],
    enabled: Boolean(workspaceId && reportVersionId),
    refetchInterval: (query) => {
      const data = query.state.data as Record<string, unknown> | undefined;
      const rv = (data?.report_version as Record<string, unknown> | undefined);
      const status = rv?.status as string | undefined;
      return status === "queued" || status === "running" ? 2000 : false;
    },
    queryFn: async () => {
      const { data, error } = await apiClient.GET(
        "/api/workspaces/{workspace_id}/ui/report-versions/{report_version_id}",
        {
          params: {
            path: {
              workspace_id: workspaceId!,
              report_version_id: reportVersionId!,
            },
          },
        },
      );

      if (error) {
        raiseApiError(error);
      }

      return data;
    },
  });
}
