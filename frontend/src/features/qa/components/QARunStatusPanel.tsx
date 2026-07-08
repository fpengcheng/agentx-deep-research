import { isQARunningStatus } from "@/shared/status/polling";
import { ProcessProgressBar, ProcessStatusBadge } from "@/shared/ui/ProcessStatus";
import type { QARunSummaryView } from "@/features/qa/types";

type Props = {
  latestQaRun?: QARunSummaryView | null;
};

export function QARunStatusPanel({ latestQaRun }: Props) {
  if (!latestQaRun) return null;
  const status = String(latestQaRun.status ?? "");
  const isRunning = isQARunningStatus(status);

  return (
    <div className="agentx-panel p-4">
      <div className="flex items-center justify-between gap-3">
        <h3 className="text-sm font-semibold text-[var(--agentx-ink)]">QA Status</h3>
        <ProcessStatusBadge status={status} />
      </div>
      <div className="mt-3 space-y-3 text-xs">
        {Boolean(isRunning) && (
          <div className="space-y-1">
            <ProcessProgressBar indeterminate />
            <p className="text-[var(--agentx-ink-muted)]">Retrieving and answering...</p>
          </div>
        )}
        {latestQaRun.insufficientEvidence && (
          <div className="rounded-md border border-[var(--agentx-warning)] bg-[var(--agentx-warning-soft)] p-2 text-[var(--agentx-warning)]">
            Evidence insufficient to answer.
          </div>
        )}
        {status === "failed" && (
          <div className="rounded-md border border-[var(--agentx-danger)] bg-[var(--agentx-danger-soft)] p-2 text-[var(--agentx-danger)]">
            <div className="font-medium">QA failed</div>
            {latestQaRun.errorCode ? <div>Code: {latestQaRun.errorCode}</div> : null}
            {latestQaRun.errorMessage ? <div>{latestQaRun.errorMessage}</div> : null}
          </div>
        )}
        <div className="rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-3 py-2 text-[var(--agentx-ink-muted)]">
          Citations: {latestQaRun.citationCount}
        </div>
      </div>
    </div>
  );
}
