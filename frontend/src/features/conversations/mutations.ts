import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { apiClient } from "@/shared/api/client";
import { raiseApiError } from "@/shared/api/errors";

export function useCreateConversation(workspaceId: string) {
  const qc = useQueryClient();
  const navigate = useNavigate();
  return useMutation({
    mutationFn: async (title?: string) => {
      const { data, error } = await apiClient.POST(
        "/api/workspaces/{workspace_id}/conversations",
        {
          params: { path: { workspace_id: workspaceId } },
          body: { title: title ?? "New Chat", conversation_type: "workspace_qa" as never },
        },
      );
      if (error) raiseApiError(error);
      return data as Record<string, unknown>;
    },
    onSuccess: (data) => {
      qc.invalidateQueries({ queryKey: ["workspace", workspaceId, "conversations"] });
      const id = (data.conversation_id ?? data.id) as string;
      if (id) navigate(`/workspaces/${workspaceId}/chat/${id}`);
    },
  });
}
