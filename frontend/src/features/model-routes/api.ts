import { useMutation, useQuery } from "@tanstack/react-query";
import { apiBaseUrl } from "@/shared/api/client";
import type { WorkspaceSettingsPayload } from "@/features/workspaces/settings";

export type ModelCatalogItem = {
  model: string;
  provider?: string;
  configured?: boolean;
  status?: string;
  capabilities?: string[];
};

export type ModelRouteDefaults = {
  defaultBaseModel: string;
  groups: Record<string, string[]>;
  routes: string[];
  catalog: ModelCatalogItem[];
};

async function apiFetch<T>(path: string): Promise<T> {
  const response = await fetch(`${apiBaseUrl}${path}`);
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
  return response.json() as Promise<T>;
}

function stringValue(value: unknown, fallback = ""): string {
  return typeof value === "string" && value.length > 0 ? value : fallback;
}

function record(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value)
    ? value as Record<string, unknown>
    : {};
}

function mapModelCatalogItem(raw: unknown): ModelCatalogItem {
  const data = record(raw);
  return {
    model: stringValue(data.model),
    provider: stringValue(data.provider),
    configured: Boolean(data.configured),
    status: stringValue(data.status),
    capabilities: Array.isArray(data.capabilities)
      ? data.capabilities.map((capability) => String(capability))
      : [],
  };
}

export function useModelRouteDefaults() {
  return useQuery({
    queryKey: ["model-routes", "defaults"],
    queryFn: async (): Promise<ModelRouteDefaults> => {
      const [defaultsPayload, catalogPayload] = await Promise.all([
        apiFetch<unknown>("/api/model-routes/defaults"),
        apiFetch<unknown>("/api/models/catalog"),
      ]);

      const defaults = record(defaultsPayload);
      const groupsRaw = record(defaults.groups);
      const groups = Object.fromEntries(
        Object.entries(groupsRaw).map(([group, routes]) => [
          group,
          Array.isArray(routes) ? routes.map((route) => String(route)) : [],
        ]),
      );
      const catalog = record(catalogPayload);
      return {
        defaultBaseModel: stringValue(
          defaults.default_base_model,
          "deepseek:deepseek-v4-flash",
        ),
        groups,
        routes: Array.isArray(defaults.routes)
          ? defaults.routes.map((route) => String(route))
          : [],
        catalog: Array.isArray(catalog.items)
          ? catalog.items.map(mapModelCatalogItem).filter((item) => item.model)
          : [],
      };
    },
  });
}

export function useRunModelRoutes(runId: string | undefined) {
  return useQuery({
    queryKey: runId ? ["model-routes", "run", runId] : ["model-routes", "run", "missing"],
    enabled: Boolean(runId),
    queryFn: async (): Promise<Record<string, unknown>> => {
      return apiFetch<Record<string, unknown>>(`/api/model-routes/run/${encodeURIComponent(runId!)}`);
    },
  });
}

async function apiPost<T>(path: string, body?: unknown): Promise<T> {
  const response = await fetch(`${apiBaseUrl}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) {
    let detail = response.statusText;
    try {
      const payload = await response.json();
      detail = payload?.error?.message || payload?.detail || JSON.stringify(payload);
    } catch {
      // keep status text
    }
    throw new Error(detail);
  }
  return response.json() as Promise<T>;
}

export function useResolveModelRoutes() {
  return useMutation({
    mutationFn: async (modelMatrix: WorkspaceSettingsPayload["research_defaults"]["model_matrix"]) => {
      return apiPost<Record<string, unknown>>("/api/model-routes/resolve", {
        model_matrix: modelMatrix,
      });
    },
  });
}

export function useTestModelRoute() {
  return useMutation({
    mutationFn: async (input: { model: string; route?: string; capabilities?: string[] }) => {
      return apiPost<Record<string, unknown>>("/api/models/test", {
        model: input.model,
        route: input.route,
        capabilities: input.capabilities,
      });
    },
  });
}

export function useTestAllModels() {
  return useMutation({
    mutationFn: async () => {
      return apiPost<Record<string, unknown>>("/api/models/test-all");
    },
  });
}
