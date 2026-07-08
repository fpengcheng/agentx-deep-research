import { useQuery } from "@tanstack/react-query";
import { apiClient } from "@/shared/api/client";
import { raiseApiError } from "@/shared/api/errors";

export function useConversations(workspaceId: string | undefined) {
  return useQuery({
    queryKey: ["workspace", workspaceId, "conversations"],
    enabled: Boolean(workspaceId),
    queryFn: async () => {
      const { data, error } = await apiClient.GET(
        "/api/workspaces/{workspace_id}/conversations",
        { params: { path: { workspace_id: workspaceId! } } },
      );
      if (error) raiseApiError(error);
      return data;
    },
  });
}

export function useConversationDetail(
  workspaceId: string | undefined, conversationId: string | undefined,
) {
  return useQuery({
    queryKey: ["workspace", workspaceId, "ui", "conversation", conversationId],
    enabled: Boolean(workspaceId && conversationId),
    queryFn: async () => {
      const { data, error } = await apiClient.GET(
        "/api/workspaces/{workspace_id}/ui/conversations/{conversation_id}",
        { params: { path: { workspace_id: workspaceId!, conversation_id: conversationId! } } },
      );
      if (error) raiseApiError(error);
      return data;
    },
  });
}
