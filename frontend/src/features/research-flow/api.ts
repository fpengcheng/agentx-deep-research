import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiBaseUrl } from "@/shared/api/client";
import {
  mapActiveResearchSession,
  mapAssistantConversation,
  mapResearchSourceOptions,
  mapResearchSession,
  mapResearchSessionSummaries,
  mapResearchSessionStartResponse,
} from "./mappers";
import type {
  CoverageRerunResponse,
  CoverageItem,
  CreateResearchSessionInput,
  DAGTask,
  ResearchSourceOption,
  ResearchSessionView,
} from "./types";
import { useSourceLibrary } from "@/features/sources/api";

async function apiFetch<T>(method: string, path: string, body?: unknown): Promise<T> {
  const url = `${apiBaseUrl}${path}`;
  const resp = await fetch(url, {
    method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!resp.ok) {
    let detail = resp.statusText;
    try {
      const err = await resp.json();
      detail = err?.error?.message || err?.detail || JSON.stringify(err);
    } catch { /* ignore */ }
    throw new Error(detail);
  }
  return resp.json() as Promise<T>;
}

function invalidateResearchFlow(
  qc: ReturnType<typeof useQueryClient>,
  workspaceId?: string,
  sessionId?: string,
) {
  qc.invalidateQueries({ queryKey: ["research-flow", workspaceId] });
  if (sessionId) {
    qc.invalidateQueries({ queryKey: ["research-flow", workspaceId, sessionId] });
  }
}

export function useCreateResearchSession(workspaceId?: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: CreateResearchSessionInput) => {
      const payload = await apiFetch<unknown>(
        "POST",
        `/api/workspaces/${workspaceId}/research-sessions`,
        body,
      );
      return mapResearchSessionStartResponse(payload);
    },
    onSuccess: () => {
      invalidateResearchFlow(qc, workspaceId);
    },
  });
}

export function useResearchAssistantConversation(workspaceId?: string, sessionId?: string) {
  return useQuery({
    queryKey: ["research-flow", workspaceId, sessionId, "assistant"],
    enabled: Boolean(workspaceId && sessionId),
    queryFn: async () => {
      const payload = await apiFetch<unknown>(
        "GET",
        `/api/workspaces/${workspaceId}/research-sessions/${sessionId}/assistant/conversation`,
      );
      return mapAssistantConversation(payload);
    },
  });
}

export function useSendResearchAssistantMessage(workspaceId?: string, sessionId?: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (content: string) => {
      return apiFetch<Record<string, unknown>>(
        "POST",
        `/api/workspaces/${workspaceId}/research-sessions/${sessionId}/assistant/messages`,
        { content },
      );
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["research-flow", workspaceId, sessionId, "assistant"] });
    },
  });
}

export function useResearchSession(workspaceId?: string, sessionId?: string) {
  return useQuery({
    queryKey: ["research-flow", workspaceId, sessionId],
    enabled: Boolean(workspaceId && sessionId),
    queryFn: async () => {
      const payload = await apiFetch<unknown>(
        "GET",
        `/api/workspaces/${workspaceId}/research-sessions/${sessionId}`,
      );
      return mapResearchSession(payload);
    },
    refetchInterval: (query) => {
      const status = String((query.state.data as ResearchSessionView | undefined)?.status ?? "");
      const terminal = ["completed", "failed", "cancelled"];
      return terminal.includes(status) ? false : 2000;
    },
  });
}

export function useResearchSessions(workspaceId?: string) {
  return useQuery({
    queryKey: ["research-flow", workspaceId, "sessions"],
    enabled: Boolean(workspaceId),
    queryFn: async () => {
      const payload = await apiFetch<unknown>(
        "GET",
        `/api/workspaces/${workspaceId}/research-sessions`,
      );
      return mapResearchSessionSummaries(payload);
    },
  });
}

export function useResearchSourceOptions(workspaceId?: string) {
  const query = useSourceLibrary(workspaceId);
  return {
    ...query,
    data: mapResearchSourceOptions(query.data),
  } as typeof query & { data: ResearchSourceOption[] };
}

export function useActiveResearchSession(workspaceId?: string) {
  return useQuery({
    queryKey: ["research-flow", workspaceId, "active"],
    enabled: Boolean(workspaceId),
    queryFn: async () => {
      const payload = await apiFetch<unknown>(
        "GET",
        `/api/workspaces/${workspaceId}/research-sessions/active`,
      );
      return mapActiveResearchSession(payload);
    },
  });
}

export function useUpdateCoveragePlan(workspaceId?: string, sessionId?: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (items: CoverageItem[]) => {
      return apiFetch<Record<string, unknown>>(
        "PATCH",
        `/api/workspaces/${workspaceId}/research-sessions/${sessionId}/coverage-plan`,
        {
          items: items.map((item) => ({
            coverage_item_id: item.coverageItemId,
            item_key: item.itemKey,
            title: item.title,
            description: item.description,
            priority: item.priority,
            category: item.category,
            status: item.status,
            evidence_count: item.evidenceCount,
            acceptance_criteria: item.acceptanceCriteria ?? [],
            required_source_families: item.requiredSourceFamilies ?? [],
            minimum_evidence_count: item.minimumEvidenceCount ?? 1,
            dependencies: item.dependencies ?? [],
            related_key_question_keys: item.relatedKeyQuestionKeys ?? [],
            expected_output: item.expectedOutput ?? "",
            notes: item.notes ?? "",
            display_order: item.displayOrder ?? 0,
          })),
        },
      );
    },
    onSuccess: () => {
      invalidateResearchFlow(qc, workspaceId, sessionId);
    },
  });
}

export function useConfirmCoveragePlan(workspaceId?: string, sessionId?: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      return apiFetch<Record<string, unknown>>(
        "POST",
        `/api/workspaces/${workspaceId}/research-sessions/${sessionId}/coverage-plan/confirm`,
      );
    },
    onSuccess: () => {
      invalidateResearchFlow(qc, workspaceId, sessionId);
    },
  });
}

export function useUpdateDAGPlan(workspaceId?: string, sessionId?: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (tasks: DAGTask[]) => {
      return apiFetch<Record<string, unknown>>(
        "PATCH",
        `/api/workspaces/${workspaceId}/research-sessions/${sessionId}/dag-plan`,
        {
          tasks: tasks.map((task) => ({
            task_id: task.taskId,
            title: task.title,
            description: task.description,
            expected_output: task.expectedOutput,
            priority: task.priority,
          })),
        },
      );
    },
    onSuccess: () => {
      invalidateResearchFlow(qc, workspaceId, sessionId);
    },
  });
}

export function useCreateCoverageRerun(workspaceId?: string, runId?: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: { targetCoverageIds: string[]; reason?: string }) => {
      if (!workspaceId || !runId) {
        throw new Error("Missing workspace or research run");
      }
      const payload = await apiFetch<Record<string, unknown>>(
        "POST",
        `/api/workspaces/${workspaceId}/research-runs/${runId}/coverage-reruns`,
        {
          target_coverage_ids: body.targetCoverageIds,
          reason: body.reason,
        },
      );
      return {
        childRunId: String(payload.child_run_id ?? ""),
        childSnapshotId: String(payload.child_snapshot_id ?? ""),
        childAttemptId: String(payload.child_attempt_id ?? ""),
        derivationId: String(payload.derivation_id ?? ""),
        targetCoverageIds: Array.isArray(payload.target_coverage_ids)
          ? payload.target_coverage_ids.map(String)
          : [],
      } satisfies CoverageRerunResponse;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["workspace", workspaceId, "ui", "research-runs"] });
      qc.invalidateQueries({ queryKey: ["workspace", workspaceId, "ui", "history"] });
      qc.invalidateQueries({ queryKey: ["research-flow", workspaceId] });
    },
  });
}

export function useConfirmDAGPlan(workspaceId?: string, sessionId?: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      return apiFetch<Record<string, unknown>>(
        "POST",
        `/api/workspaces/${workspaceId}/research-sessions/${sessionId}/dag-plan/confirm`,
      );
    },
    onSuccess: () => {
      invalidateResearchFlow(qc, workspaceId, sessionId);
    },
  });
}

export function useCancelResearchSession(workspaceId?: string, sessionId?: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      return apiFetch<Record<string, unknown>>(
        "POST",
        `/api/workspaces/${workspaceId}/research-sessions/${sessionId}/cancel`,
      );
    },
    onSuccess: () => {
      invalidateResearchFlow(qc, workspaceId, sessionId);
    },
  });
}

export function useRetryResearchSession(workspaceId?: string, sessionId?: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      return apiFetch<Record<string, unknown>>(
        "POST",
        `/api/workspaces/${workspaceId}/research-sessions/${sessionId}/retry`,
      );
    },
    onSuccess: () => {
      invalidateResearchFlow(qc, workspaceId, sessionId);
    },
  });
}

export function useReopenCoveragePlan(workspaceId?: string, sessionId?: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      return apiFetch<Record<string, unknown>>(
        "POST",
        `/api/workspaces/${workspaceId}/research-sessions/${sessionId}/coverage-plan/reopen`,
      );
    },
    onSuccess: () => {
      invalidateResearchFlow(qc, workspaceId, sessionId);
    },
  });
}
