import { useMutation, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "@/shared/api/client";
import { raiseApiError } from "@/shared/api/errors";
import type { MessageContextRef } from "./types";

export function useSendQuestion(workspaceId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (input: {
      conversationId: string;
      question: string;
      contextRefs?: MessageContextRef[];
    }) => {
      // Step 1: Create user message
      const msgRes = await apiClient.POST(
        "/api/workspaces/{workspace_id}/conversations/{conversation_id}/messages",
        {
          params: { path: { workspace_id: workspaceId, conversation_id: input.conversationId } },
          body: {
            role: "user" as never,
            content: input.question,
            context_refs: input.contextRefs ?? [],
          },
        },
      );
      const msgErr = (msgRes as { error?: unknown }).error;
      if (msgErr) raiseApiError(msgErr);
      const msgData = (msgRes as { data?: Record<string, unknown> | null }).data;
      const msgId = String(msgData?.message_id ?? "");

      // Step 2: Trigger QA response
      const qaRes = await apiClient.POST(
        "/api/workspaces/{workspace_id}/conversations/{conversation_id}/responses",
        {
          params: { path: { workspace_id: workspaceId, conversation_id: input.conversationId } },
          body: { user_message_id: msgId, mode: "workspace_qa" as never },
        },
      );
      const qaErr = (qaRes as { error?: unknown }).error;
      if (qaErr) raiseApiError(qaErr);
      return (qaRes as { data?: Record<string, unknown> | null }).data;
    },
    onSuccess: (_data, variables) => {
      qc.invalidateQueries({
        queryKey: ["workspace", workspaceId, "ui", "conversation", variables.conversationId],
      });
    },
  });
}
