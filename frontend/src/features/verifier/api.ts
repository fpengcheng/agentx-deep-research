import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiBaseUrl, apiClient } from "@/shared/api/client";
import { raiseApiError } from "@/shared/api/errors";

export function useVerifications(workspaceId: string | undefined) {
  return useQuery({
    queryKey: workspaceId ? ["workspace", workspaceId, "ui", "verifications"] : ["v", "missing"],
    enabled: Boolean(workspaceId),
    queryFn: async () => {
      const { data, error } = await apiClient.GET(
        "/api/workspaces/{workspace_id}/ui/verifications",
        { params: { path: { workspace_id: workspaceId! } } },
      );
      if (error) raiseApiError(error);
      return data;
    },
  });
}

export function useVerificationDetail(workspaceId: string | undefined, verificationId: string | undefined) {
  return useQuery({
    queryKey: workspaceId && verificationId ? ["verification", workspaceId, verificationId] : ["v", "missing"],
    enabled: Boolean(workspaceId && verificationId),
    queryFn: async () => {
      const { data, error } = await apiClient.GET(
        "/api/workspaces/{workspace_id}/ui/verifications/{verification_run_id}",
        { params: { path: { workspace_id: workspaceId!, verification_run_id: verificationId! } } },
      );
      if (error) raiseApiError(error);
      return data;
    },
  });
}

export function useRetryVerification(workspaceId: string | undefined, verificationId: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      if (!workspaceId || !verificationId) {
        throw new Error("Missing workspace or verification run");
      }
      const response = await fetch(
        `${apiBaseUrl}/api/workspaces/${workspaceId}/verifications/${verificationId}/retry`,
        { method: "POST" },
      );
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
      return response.json() as Promise<Record<string, unknown>>;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["verification", workspaceId, verificationId] });
      qc.invalidateQueries({ queryKey: ["workspace", workspaceId, "ui", "verifications"] });
      qc.invalidateQueries({ queryKey: ["research-flow", workspaceId] });
    },
  });
}
