import { useQuery } from "@tanstack/react-query";
import { apiClient } from "@/shared/api/client";
import { raiseApiError } from "@/shared/api/errors";

export function useResearchControlView(workspaceId: string | undefined) {
  return useQuery({
    queryKey: workspaceId ? ["workspace", workspaceId, "ui", "research-control"] : ["rc", "missing"],
    enabled: Boolean(workspaceId),
    queryFn: async () => {
      const { data, error } = await apiClient.GET(
        "/api/workspaces/{workspace_id}/ui/research-control",
        { params: { path: { workspace_id: workspaceId! } } },
      );
      if (error) raiseApiError(error);
      return data as Record<string, unknown>;
    },
  });
}
