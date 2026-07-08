import { useQuery } from "@tanstack/react-query";
import { apiClient } from "@/shared/api/client";
import { raiseApiError } from "@/shared/api/errors";

export function useIngestionJob(
  workspaceId: string | undefined,
  jobId: string | undefined,
) {
  return useQuery({
    queryKey: workspaceId && jobId
      ? ["ingestion", workspaceId, jobId]
      : ["ingestion", "missing"],
    enabled: Boolean(workspaceId && jobId),
    refetchInterval: (query) => {
      const data = query.state.data as Record<string, unknown> | undefined;
      const status = (data?.status as string) ?? "";
      return ["completed", "failed", "cancelled"].includes(status) ? false : 2000;
    },
    queryFn: async () => {
      const { data, error } = await apiClient.GET(
        "/api/workspaces/{workspace_id}/ingestion-jobs/{job_id}",
        { params: { path: { workspace_id: workspaceId!, job_id: jobId! } } },
      );
      if (error) raiseApiError(error);
      return data;
    },
  });
}
