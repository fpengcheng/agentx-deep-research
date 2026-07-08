import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "@/shared/api/client";
import { raiseApiError } from "@/shared/api/errors";

function unavailableComposite(error: unknown) {
  const detail = (error as { detail?: unknown } | undefined)?.detail;
  return {
    unavailable: true,
    message: typeof detail === "string" ? detail : "Composite artifact is not available yet",
  };
}

export function useReportVersion(workspaceId: string | undefined, reportVersionId: string | undefined) {
  return useQuery({
    queryKey: workspaceId && reportVersionId ? ["report", workspaceId, reportVersionId] : ["report", "missing"],
    enabled: Boolean(workspaceId && reportVersionId),
    refetchInterval: (query) => {
      const data = query.state.data as Record<string, unknown> | undefined;
      const rv = (data?.report_version ?? {}) as Record<string, unknown>;
      return ["queued", "running"].includes(String(rv.status ?? "")) ? 2000 : false;
    },
    queryFn: async () => {
      const { data, error } = await apiClient.GET(
        "/api/workspaces/{workspace_id}/ui/report-versions/{report_version_id}",
        { params: { path: { workspace_id: workspaceId!, report_version_id: reportVersionId! } } },
      );
      if (error) raiseApiError(error);
      return data;
    },
  });
}

export function useReportVersions(workspaceId: string | undefined) {
  return useQuery({
    queryKey: workspaceId ? ["workspace", workspaceId, "ui", "report-versions"] : ["rv", "missing"],
    enabled: Boolean(workspaceId),
    queryFn: async () => {
      const { data, error } = await apiClient.GET(
        "/api/workspaces/{workspace_id}/ui/report-versions",
        { params: { path: { workspace_id: workspaceId! } } },
      );
      if (error) raiseApiError(error);
      return data;
    },
  });
}

export function useReportCoverage(
  workspaceId: string | undefined,
  reportVersionId: string | undefined,
  enabled = true,
) {
  return useQuery({
    queryKey: workspaceId && reportVersionId
      ? ["report", workspaceId, reportVersionId, "coverage"]
      : ["report", "coverage", "missing"],
    enabled: enabled && Boolean(workspaceId && reportVersionId),
    retry: false,
    queryFn: async () => {
      const { data, error, response } = await apiClient.GET(
        "/api/workspaces/{workspace_id}/report-versions/{report_version_id}/coverage",
        { params: { path: { workspace_id: workspaceId!, report_version_id: reportVersionId! } } },
      );
      if (error) {
        if (response.status === 409 || response.status === 404) return unavailableComposite(error);
        raiseApiError(error, response.status);
      }
      return data as Record<string, unknown>;
    },
  });
}

export function useReportEvidence(
  workspaceId: string | undefined,
  reportVersionId: string | undefined,
  enabled = true,
) {
  return useQuery({
    queryKey: workspaceId && reportVersionId
      ? ["report", workspaceId, reportVersionId, "evidence"]
      : ["report", "evidence", "missing"],
    enabled: enabled && Boolean(workspaceId && reportVersionId),
    retry: false,
    queryFn: async () => {
      const { data, error, response } = await apiClient.GET(
        "/api/workspaces/{workspace_id}/report-versions/{report_version_id}/evidence",
        { params: { path: { workspace_id: workspaceId!, report_version_id: reportVersionId! } } },
      );
      if (error) {
        if (response.status === 409 || response.status === 404) return unavailableComposite(error);
        raiseApiError(error, response.status);
      }
      return data as Record<string, unknown>;
    },
  });
}

export function useCreateStrictReportFollowup(
  workspaceId: string | undefined,
  reportVersionId: string | undefined,
) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (title?: string) => {
      if (!workspaceId || !reportVersionId) {
        throw new Error("Missing workspace or report version");
      }

      const convRes = await apiClient.POST(
        "/api/workspaces/{workspace_id}/conversations",
        {
          params: { path: { workspace_id: workspaceId } },
          body: {
            title: title ?? "Report follow-up",
            conversation_type: "report_followup" as never,
          },
        },
      );
      if (convRes.error) raiseApiError(convRes.error);
      const conversation = convRes.data as Record<string, unknown>;
      const conversationId = String(conversation.conversation_id ?? conversation.id ?? "");
      if (!conversationId) throw new Error("Conversation was not created");

      const ctxRes = await apiClient.POST(
        "/api/workspaces/{workspace_id}/report-versions/{report_version_id}/follow-up-conversations",
        {
          params: {
            path: {
              workspace_id: workspaceId,
              report_version_id: reportVersionId,
            },
          },
          body: {
            conversation_id: conversationId,
            scope_mode: "strict_report",
            allow_workspace_latest: false,
            allow_external_search: false,
          },
        },
      );
      if (ctxRes.error) raiseApiError(ctxRes.error);
      return {
        conversation_id: conversationId,
        followup_context: ctxRes.data as Record<string, unknown>,
      };
    },
    onSuccess: (data) => {
      qc.invalidateQueries({
        queryKey: ["report", workspaceId, reportVersionId],
      });
      qc.invalidateQueries({
        queryKey: ["research-flow", workspaceId],
      });
      qc.invalidateQueries({
        queryKey: ["workspace", workspaceId, "conversations"],
      });
      qc.invalidateQueries({
        queryKey: ["workspace", workspaceId, "ui", "conversation", data.conversation_id],
      });
    },
  });
}
