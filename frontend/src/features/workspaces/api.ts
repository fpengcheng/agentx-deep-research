import { useQuery } from "@tanstack/react-query";
import { apiClient } from "@/shared/api/client";
import { raiseApiError } from "@/shared/api/errors";
import { queryKeys } from "@/shared/api/queryKeys";

export type WorkspaceListItem = {
  workspace_id: string;
  title: string;
  slug: string;
  status: string;
  created_at?: string;
  updated_at?: string;
};

function normalize(data: unknown): WorkspaceListItem[] {
  if (Array.isArray(data)) return data as WorkspaceListItem[];
  if (data && typeof data === "object") {
    const d = data as Record<string, unknown>;
    if (Array.isArray(d.items)) return d.items as WorkspaceListItem[];
    if (Array.isArray(d.workspaces)) return d.workspaces as WorkspaceListItem[];
  }
  return [];
}

export function useWorkspaces() {
  return useQuery({
    queryKey: queryKeys.workspaces(),
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/api/workspaces");
      if (error) raiseApiError(error);
      return normalize(data);
    },
  });
}
