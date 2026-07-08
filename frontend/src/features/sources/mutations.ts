import { useMutation, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "@/shared/api/client";
import { raiseApiError } from "@/shared/api/errors";
import { uploadFile } from "@/shared/api/upload";
import type { AddTextSourceInput, AddUrlSourceInput, UploadFileSourceInput, UploadPdfSourceInput } from "./types";

export function useAddUrlSource(workspaceId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (input: AddUrlSourceInput) => {
      const { data, error } = await apiClient.POST(
        "/api/workspaces/{workspace_id}/sources/url",
        {
          params: { path: { workspace_id: workspaceId } },
          body: { url: input.url, title: input.title },
        },
      );
      if (error) raiseApiError(error);
      return data;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["sources", workspaceId] });
      qc.invalidateQueries({ queryKey: ["workspace", workspaceId] });
    },
  });
}

export function useAddTextSource(workspaceId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (input: AddTextSourceInput) => {
      const { data, error } = await apiClient.POST(
        "/api/workspaces/{workspace_id}/sources/text",
        {
          params: { path: { workspace_id: workspaceId } },
          body: { title: input.title, text: input.text },
        },
      );
      if (error) raiseApiError(error);
      return data;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["sources", workspaceId] });
      qc.invalidateQueries({ queryKey: ["workspace", workspaceId] });
    },
  });
}

export function useReingestSource(workspaceId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (workspaceSourceId: string) => {
      const { data, error } = await apiClient.POST(
        "/api/workspaces/{workspace_id}/sources/{workspace_source_id}/reingest",
        { params: { path: { workspace_id: workspaceId, workspace_source_id: workspaceSourceId } } },
      );
      if (error) raiseApiError(error);
      return data;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["sources", workspaceId] });
    },
  });
}

export function useDeleteWorkspaceSource(workspaceId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (workspaceSourceId: string) => {
      const { data, error } = await apiClient.DELETE(
        "/api/workspaces/{workspace_id}/sources/{workspace_source_id}",
        {
          params: {
            path: {
              workspace_id: workspaceId,
              workspace_source_id: workspaceSourceId,
            },
          },
        },
      );
      if (error) raiseApiError(error);
      return data;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["sources", workspaceId] });
      qc.invalidateQueries({ queryKey: ["workspace", workspaceId] });
    },
  });
}

export function useUploadPdfSource(workspaceId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (input: UploadPdfSourceInput) => {
      const extraFields: Record<string, string> = {};
      if (input.title) extraFields.title = input.title;
      return uploadFile<Record<string, unknown>>({
        url: `/api/workspaces/${workspaceId}/sources/pdf`,
        file: input.file,
        fileFieldName: "file",
        extraFields: Object.keys(extraFields).length > 0 ? extraFields : undefined,
      });
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["sources", workspaceId] });
      qc.invalidateQueries({ queryKey: ["workspace", workspaceId] });
    },
  });
}

export function useUploadFileSource(workspaceId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (input: UploadFileSourceInput) => {
      const extraFields: Record<string, string> = {};
      if (input.title) extraFields.title = input.title;
      return uploadFile<Record<string, unknown>>({
        url: `/api/workspaces/${workspaceId}/sources/file`,
        file: input.file,
        fileFieldName: "file",
        extraFields: Object.keys(extraFields).length > 0 ? extraFields : undefined,
      });
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["sources", workspaceId] });
      qc.invalidateQueries({ queryKey: ["workspace", workspaceId] });
    },
  });
}
