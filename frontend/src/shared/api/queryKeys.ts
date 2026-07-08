export const queryKeys = {
  workspaces: () => ["workspaces"] as const,
  workspace: (workspaceId: string) => ["workspace", workspaceId] as const,
  dashboard: (workspaceId: string) =>
    ["workspace", workspaceId, "ui", "dashboard"] as const,
  researchRunDetail: (workspaceId: string, runId: string) =>
    ["workspace", workspaceId, "ui", "research-run", runId] as const,
  reportVersionDetail: (workspaceId: string, reportVersionId: string) =>
    ["workspace", workspaceId, "ui", "report-version", reportVersionId] as const,
  evidenceResolve: (workspaceId: string) =>
    ["workspace", workspaceId, "ui", "evidence-resolve"] as const,
  researchControl: (workspaceId: string) =>
    ["workspace", workspaceId, "ui", "research-control"] as const,
  researchRuns: (workspaceId: string) =>
    ["workspace", workspaceId, "ui", "research-runs"] as const,
};
