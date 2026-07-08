import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { apiClient } from "@/shared/api/client";
import { raiseApiError } from "@/shared/api/errors";

export function useCreateWorkspace() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  return useMutation({
    mutationFn: async (input: { title: string; slug?: string }) => {
      const slug = input.slug ?? input.title.toLowerCase().replace(/\s+/g, "-");
      const { data, error } = await apiClient.POST("/api/workspaces", {
        body: { title: input.title, slug, settings: {} },
      });
      if (error) raiseApiError(error);
      return data;
    },
    onSuccess: (data: Record<string, unknown>) => {
      qc.invalidateQueries({ queryKey: ["workspaces"] });
      const id = (data.workspace_id ?? data.id) as string;
      if (id) navigate(`/workspaces/${id}`);
    },
  });
}
