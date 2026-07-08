import { useQuery } from "@tanstack/react-query";
import { apiClient } from "@/shared/api/client";
import { raiseApiError } from "@/shared/api/errors";
import { isQARunningStatus } from "@/shared/status/polling";

export function useQARun(workspaceId: string | undefined, qaRunId: string | undefined) {
  return useQuery({
    queryKey: ["workspace", workspaceId, "qa-run", qaRunId],
    enabled: Boolean(workspaceId && qaRunId),
    refetchInterval: (query) => {
      const data = query.state.data as Record<string, unknown> | undefined;
      return isQARunningStatus(data?.status as string) ? 2000 : false;
    },
    queryFn: async () => {
      const { data, error } = await apiClient.GET(
        "/api/workspaces/{workspace_id}/qa-runs/{qa_run_id}",
        { params: { path: { workspace_id: workspaceId!, qa_run_id: qaRunId! } } },
      );
      if (error) raiseApiError(error);
      return data;
    },
  });
}
