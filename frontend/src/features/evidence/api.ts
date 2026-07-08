import { useMutation } from "@tanstack/react-query";
import { apiClient } from "@/shared/api/client";
import { raiseApiError } from "@/shared/api/errors";

export function useResolveEvidence(workspaceId: string) {
  return useMutation({
    mutationFn: async (target: { kind: string; [key: string]: unknown }) => {
      const { data, error } = await apiClient.POST(
        "/api/workspaces/{workspace_id}/ui/evidence/resolve",
        {
          params: { path: { workspace_id: workspaceId } },
          body: { targets: [target as never] },
        },
      );
      if (error) raiseApiError(error);
      return data as Record<string, unknown>;
    },
  });
}
