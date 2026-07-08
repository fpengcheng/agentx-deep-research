import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "@/shared/api/client";
import { raiseApiError } from "@/shared/api/errors";

export function useGuidedSession(workspaceId: string | undefined, sessionId: string | undefined) {
  return useQuery({
    queryKey: ["guided", workspaceId, sessionId],
    enabled: Boolean(workspaceId && sessionId),
    refetchInterval: (query) => {
      const s = (query.state.data ?? {}) as Record<string, unknown>;
      const status = String(s.status ?? "");
      return ["run_started","completed","failed","cancelled"].includes(status) ? false : 2000;
    },
    queryFn: async () => {
      const { data, error } = await apiClient.GET(
        "/api/workspaces/{workspace_id}/guided-research-sessions/{session_id}",
        { params: { path: { workspace_id: workspaceId!, session_id: sessionId! } } },
      );
      if (error) raiseApiError(error);
      return data;
    },
  });
}

export function useStartGuidedResearch(workspaceId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (opts: { question: string; allow_external_search?: boolean }) => {
      const { data, error } = await apiClient.POST(
        "/api/workspaces/{workspace_id}/guided-research-sessions",
        { params: { path: { workspace_id: workspaceId } },
          body: { question: opts.question, allow_external_search: opts.allow_external_search ?? false } as never },
      );
      if (error) raiseApiError(error);
      return data as Record<string, unknown>;
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["guided", workspaceId] }),
  });
}

export function useConfirmGuidedSession(workspaceId: string, sessionId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      const { data, error } = await apiClient.POST(
        "/api/workspaces/{workspace_id}/guided-research-sessions/{session_id}/confirm",
        { params: { path: { workspace_id: workspaceId, session_id: sessionId } } },
      );
      if (error) raiseApiError(error);
      return data;
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["guided", workspaceId, sessionId] }),
  });
}

export function useCancelGuidedSession(workspaceId: string, sessionId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      const { data, error } = await apiClient.POST(
        "/api/workspaces/{workspace_id}/guided-research-sessions/{session_id}/cancel",
        { params: { path: { workspace_id: workspaceId, session_id: sessionId } } },
      );
      if (error) raiseApiError(error);
      return data;
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["guided", workspaceId] }),
  });
}
