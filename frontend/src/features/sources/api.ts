import { useMutation } from "@tanstack/react-query";
import { useQuery } from "@tanstack/react-query";
import { apiClient } from "@/shared/api/client";
import { raiseApiError } from "@/shared/api/errors";
import {
  mapChunkDetail,
  mapRetrievalTest,
  mapSourceChunks,
  mapSourceDetail,
  mapSourceLibrary,
} from "./mappers";
import type { RetrievalTestInput } from "./types";

export function useSourceLibrary(workspaceId: string | undefined) {
  return useQuery({
    queryKey: workspaceId ? ["sources", workspaceId] : ["sources", "missing"],
    enabled: Boolean(workspaceId),
    queryFn: async () => {
      const { data, error } = await apiClient.GET(
        "/api/workspaces/{workspace_id}/ui/sources",
        { params: { path: { workspace_id: workspaceId! } } },
      );
      if (error) raiseApiError(error);
      return mapSourceLibrary(data);
    },
  });
}

export function useSourceDetail(
  workspaceId: string | undefined,
  workspaceSourceId: string | undefined,
) {
  return useQuery({
    queryKey: workspaceId && workspaceSourceId
      ? ["sources", workspaceId, workspaceSourceId]
      : ["sources", "missing"],
    enabled: Boolean(workspaceId && workspaceSourceId),
    queryFn: async () => {
      const { data, error } = await apiClient.GET(
        "/api/workspaces/{workspace_id}/ui/sources/{workspace_source_id}",
        { params: { path: { workspace_id: workspaceId!, workspace_source_id: workspaceSourceId! } } },
      );
      if (error) raiseApiError(error);
      return mapSourceDetail(data);
    },
  });
}

export function useSourceChunks(
  workspaceId: string | undefined,
  workspaceSourceId: string | undefined,
) {
  return useQuery({
    queryKey: workspaceId && workspaceSourceId
      ? ["source-chunks", workspaceId, workspaceSourceId]
      : ["source-chunks", "missing"],
    enabled: Boolean(workspaceId && workspaceSourceId),
    queryFn: async () => {
      const { data, error } = await apiClient.GET(
        "/api/workspaces/{workspace_id}/ui/sources/{workspace_source_id}/chunks",
        { params: { path: { workspace_id: workspaceId!, workspace_source_id: workspaceSourceId! } } },
      );
      if (error) raiseApiError(error);
      return mapSourceChunks(data);
    },
  });
}

export function useSourceChunkDetail(
  workspaceId: string | undefined,
  workspaceSourceId: string | undefined,
  chunkId: string | undefined,
) {
  return useQuery({
    queryKey: workspaceId && workspaceSourceId && chunkId
      ? ["source-chunk-detail", workspaceId, workspaceSourceId, chunkId]
      : ["source-chunk-detail", "missing"],
    enabled: Boolean(workspaceId && workspaceSourceId && chunkId),
    queryFn: async () => {
      const { data, error } = await apiClient.GET(
        "/api/workspaces/{workspace_id}/ui/sources/{workspace_source_id}/chunks/{chunk_id}",
        {
          params: {
            path: {
              workspace_id: workspaceId!,
              workspace_source_id: workspaceSourceId!,
              chunk_id: chunkId!,
            },
          },
        },
      );
      if (error) raiseApiError(error);
      return mapChunkDetail(data);
    },
  });
}

export function useRetrievalTest(workspaceId: string | undefined) {
  return useMutation({
    mutationFn: async (input: RetrievalTestInput) => {
      const { data, error } = await apiClient.POST(
        "/api/workspaces/{workspace_id}/retrieval-tests",
        {
          params: { path: { workspace_id: workspaceId! } },
          body: {
            query: input.query,
            workspace_source_ids: input.workspace_source_ids ?? [],
            profile: input.profile ?? "fts_only",
            top_k: input.top_k ?? 8,
            rerank: input.rerank ?? false,
            context_refs: [],
          },
        },
      );
      if (error) raiseApiError(error);
      return mapRetrievalTest(data);
    },
  });
}
