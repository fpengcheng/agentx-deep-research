import { useMutation, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "@/shared/api/client";
import { raiseApiError } from "@/shared/api/errors";

export function useGenerateReport(workspaceId: string, runId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      const { data, error } = await apiClient.POST(
        "/api/workspaces/{workspace_id}/research-runs/{root_run_id}/report-versions",
        { params: { path: { workspace_id: workspaceId, root_run_id: runId } }, body: { result_set_run_ids: [runId] } as never },
      );
      if (error) raiseApiError(error);
      return data as Record<string, unknown>;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["workspace", workspaceId, "ui", "report-versions"] });
      qc.invalidateQueries({ queryKey: ["workspace", workspaceId] });
    },
  });
}

export function useMaterializeReportVersion(
  workspaceId: string | undefined,
  reportVersionId: string | undefined,
) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      if (!workspaceId || !reportVersionId) throw new Error("Missing workspace or report version");
      const { data, error } = await apiClient.POST(
        "/api/workspaces/{workspace_id}/report-versions/{report_version_id}/materialize",
        {
          params: {
            path: {
              workspace_id: workspaceId,
              report_version_id: reportVersionId,
            },
          },
        },
      );
      if (error) raiseApiError(error);
      return data as Record<string, unknown>;
    },
    onSuccess: () => {
      if (!workspaceId || !reportVersionId) return;
      qc.invalidateQueries({ queryKey: ["report", workspaceId, reportVersionId] });
      qc.invalidateQueries({ queryKey: ["workspace", workspaceId, "ui", "report-version", reportVersionId] });
      qc.invalidateQueries({ queryKey: ["workspace", workspaceId, "ui", "report-versions"] });
      qc.invalidateQueries({ queryKey: ["report", workspaceId, reportVersionId, "coverage"] });
      qc.invalidateQueries({ queryKey: ["report", workspaceId, reportVersionId, "evidence"] });
    },
  });
}

export function useCreateReportVerification(
  workspaceId: string | undefined,
  reportVersionId: string | undefined,
) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (input?: { verifierMode?: string; verifierVersion?: string }) => {
      if (!workspaceId || !reportVersionId) throw new Error("Missing workspace or report version");
      const { data, error } = await apiClient.POST(
        "/api/workspaces/{workspace_id}/report-versions/{report_version_id}/verifications",
        {
          params: {
            path: {
              workspace_id: workspaceId,
              report_version_id: reportVersionId,
            },
          },
          body: {
            verifier_mode: input?.verifierMode ?? "deterministic_lite",
            verifier_version: input?.verifierVersion ?? "v1",
          },
        },
      );
      if (error) raiseApiError(error);
      return data as Record<string, unknown>;
    },
    onSuccess: () => {
      if (!workspaceId || !reportVersionId) return;
      qc.invalidateQueries({ queryKey: ["report", workspaceId, reportVersionId] });
      qc.invalidateQueries({ queryKey: ["workspace", workspaceId, "ui", "report-version", reportVersionId] });
      qc.invalidateQueries({ queryKey: ["workspace", workspaceId, "ui", "verifications"] });
    },
  });
}
