export type ResearchRunListItem = {
  research_run_id: string;
  workspace_id?: string | null;
  snapshot_id?: string | null;
  title?: string | null;
  status: string;
  coverage_item_count?: number;
  task_count?: number;
  evidence_count?: number;
  artifact_count?: number;
  created_at?: string;
  updated_at?: string | null;
  completed_at?: string | null;
};

export type ResearchRunListView = {
  workspace_id: string;
  snapshot_summary?: Record<string, unknown> | null;
  runs: ResearchRunListItem[];
  totals?: ResearchRunTotals;
};

export type ResearchRunTotals = {
  total_runs: number;
  queued_runs: number;
  running_runs: number;
  completed_runs: number;
  failed_runs: number;
};
