export type PlanStatus = "draft" | "confirmed" | "stale" | string;

export type CoverageStatus = "draft" | "confirmed" | "stale" | string;

export type ResearchPlanSummary = {
  plan_id: string;
  title?: string | null;
  status: string;
  version?: number | null;
  created_at?: string | null;
  updated_at?: string | null;
  confirmed_at?: string | null;
  is_active?: boolean;
};

export type CoverageSummary = {
  coverage_id: string;
  plan_id?: string | null;
  status: string;
  version?: number | null;
  item_count?: number;
  confirmed_item_count?: number | null;
  created_at?: string | null;
  updated_at?: string | null;
  confirmed_at?: string | null;
  is_active?: boolean;
};

export type SnapshotSummary = {
  snapshot_id?: string | null;
  plan_id?: string | null;
  coverage_id?: string | null;
  status?: string | null;
  compiled_at?: string | null;
  can_start_research_run?: boolean;
};

export type ResearchControlWarning = {
  code: string;
  message: string;
  severity: "info" | "warning" | "error";
};
