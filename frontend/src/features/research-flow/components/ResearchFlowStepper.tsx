const steps = [
  {
    key: "coverage",
    label: "Coverage Plan",
    statuses: ["coverage_plan_generating", "coverage_plan_review", "coverage_plan_confirming"],
  },
  {
    key: "dag",
    label: "DAG Plan",
    statuses: ["dag_plan_generating", "dag_plan_review", "dag_plan_confirming"],
  },
  {
    key: "research",
    label: "Research",
    statuses: ["research_run_starting", "research_running", "research_completed"],
  },
  {
    key: "report",
    label: "Report",
    statuses: ["report_generating", "report_processing"],
  },
  {
    key: "done",
    label: "Done",
    statuses: ["completed"],
  },
];

const order = [
  "coverage_plan_generating",
  "coverage_plan_review",
  "coverage_plan_confirming",
  "dag_plan_generating",
  "dag_plan_review",
  "dag_plan_confirming",
  "research_run_starting",
  "research_running",
  "research_completed",
  "report_generating",
  "report_processing",
  "completed",
];

export function ResearchFlowStepper({ status }: { status: string }) {
  const currentIdx = order.indexOf(status);
  const normalizedCurrentIdx = currentIdx >= 0 ? currentIdx : 0;

  return (
    <div className="rounded-[8px] border border-[var(--agentx-border)] bg-[var(--agentx-surface)] p-3 shadow-[var(--agentx-shadow-tight)]">
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:flex lg:items-center lg:gap-1">
      {steps.map((step, i) => {
        const firstStatusIndex = Math.min(...step.statuses.map((item) => order.indexOf(item)).filter((item) => item >= 0));
        const lastStatusIndex = Math.max(...step.statuses.map((item) => order.indexOf(item)).filter((item) => item >= 0));
        const isDone = normalizedCurrentIdx > lastStatusIndex;
        const isActive = step.statuses.includes(status);
        return (
          <div key={step.key} className="flex min-w-0 items-center gap-1">
            {i > 0 && <div className={`hidden h-0.5 w-10 lg:block ${isDone ? "bg-[var(--agentx-accent)]" : "bg-[var(--agentx-border)]"}`} />}
            <div
              className={`flex min-h-10 min-w-0 flex-1 items-center gap-1.5 rounded-md px-2.5 py-1.5 text-xs font-medium lg:flex-none ${
                isDone
                  ? "bg-[var(--agentx-accent-soft)] text-[var(--agentx-accent)]"
                  : isActive
                    ? "bg-[var(--agentx-primary)] text-white"
                    : firstStatusIndex < normalizedCurrentIdx
                      ? "text-[var(--agentx-ink-muted)]"
                      : "text-[var(--agentx-ink-faint)]"
              }`}
            >
              <span className={`flex h-5 w-5 items-center justify-center rounded-full text-[10px] ${
                isDone
                  ? "bg-[var(--agentx-accent)] text-white"
                  : isActive
                    ? "bg-white text-[var(--agentx-primary)]"
                    : "bg-[var(--agentx-surface-muted)] text-[var(--agentx-ink-muted)]"
              }`}>
                {isDone ? "✓" : i + 1}
              </span>
              <span className="min-w-0 truncate">{step.label}</span>
            </div>
          </div>
        );
      })}
      </div>
    </div>
  );
}
