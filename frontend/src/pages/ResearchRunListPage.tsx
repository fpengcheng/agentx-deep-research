import { Link, useParams } from "react-router-dom";
import { AlertTriangle, CheckCircle2, Clock, FlaskConical, Loader2, Plus, Search, ShieldCheck } from "lucide-react";
import { useResearchRuns } from "@/features/research-runs/api";
import { LoadingState } from "@/shared/ui/LoadingState";
import { ErrorState } from "@/shared/ui/ErrorState";
import { ProcessStatusBadge } from "@/shared/ui/ProcessStatus";
import { ActionRouterLink, MetricCard, SectionCard } from "@/shared/ui/Primitives";
import { PageHeader } from "@/shared/ui/PageHeader";

function numberDisplay(value: unknown) {
  if (value === null || value === undefined || value === "") return "-";
  return String(value);
}

function shortId(value: unknown) {
  const text = String(value ?? "");
  if (!text) return "-";
  return text.length > 12 ? `${text.slice(0, 12)}...` : text;
}

function dateDisplay(value: unknown) {
  const text = String(value ?? "");
  return text ? text.slice(0, 10) : "-";
}

export function ResearchRunListPage() {
  const { workspaceId } = useParams();
  const query = useResearchRuns(workspaceId);

  if (query.isLoading) return <LoadingState label="Loading research runs..." />;
  if (query.isError) return <ErrorState error={query.error} />;

  const data = query.data as Record<string, unknown> | undefined;
  const runs = (data?.runs ?? []) as Record<string, unknown>[];
  const totals = (data?.totals ?? {}) as Record<string, unknown>;
  const verifiedCount = runs.filter((run) => String(run.rag_profile ?? "").includes("verified")).length;
  const reportCount = runs.filter((run) => Boolean(run.report_version_id ?? run.latest_report_version_id ?? run.report_status)).length;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <PageHeader
          eyebrow="Run Inspector"
          title="Research Runs"
          description="Review deep research runs, evidence density, report availability, and verification readiness before opening the full run inspector."
        />
        <ActionRouterLink
          to={`/workspaces/${workspaceId}/research`}
          icon={Plus}
          variant="primary"
        >
          New Research
        </ActionRouterLink>
      </div>

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-6">
        <MetricCard label="Total" value={numberDisplay(totals.total_runs ?? runs.length)} icon={FlaskConical} detail="all runs" />
        <MetricCard label="Queued" value={numberDisplay(totals.queued_runs)} icon={Clock} tone="info" detail="waiting" />
        <MetricCard label="Running" value={numberDisplay(totals.running_runs)} icon={Loader2} tone="info" detail="in progress" />
        <MetricCard label="Completed" value={numberDisplay(totals.completed_runs)} icon={CheckCircle2} tone="success" detail="finished" />
        <MetricCard label="Failed" value={numberDisplay(totals.failed_runs)} icon={AlertTriangle} tone={Number(totals.failed_runs ?? 0) > 0 ? "danger" : "neutral"} detail="needs review" />
        <MetricCard label="Verified" value={verifiedCount} icon={ShieldCheck} tone={verifiedCount > 0 ? "success" : "neutral"} detail={`${reportCount} reports linked`} />
      </div>

      <SectionCard
        title="Run History"
        description="High-density list of research runs and the evidence surface available for inspection."
        actions={(
          <div className="agentx-chip px-2.5 py-1.5">
            <Search className="h-3.5 w-3.5" />
            {runs.length} visible
          </div>
        )}
      >
        <div className="overflow-x-auto">
          <table className="agentx-table min-w-[980px] text-left text-sm">
            <thead>
              <tr>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Run</th>
                <th className="px-4 py-3">Research</th>
                <th className="px-4 py-3">Profile</th>
                <th className="px-4 py-3">Coverage</th>
                <th className="px-4 py-3">Tasks</th>
                <th className="px-4 py-3">Evidence</th>
                <th className="px-4 py-3">Report</th>
                <th className="px-4 py-3">Created</th>
                <th className="px-4 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody>
              {runs.length === 0 && (
                <tr>
                  <td colSpan={10} className="px-4 py-8 text-center text-sm text-[var(--agentx-ink-muted)]">
                    No research runs yet. Start a new research flow to create the first run.
                  </td>
                </tr>
              )}
              {runs.map((r: Record<string, unknown>, index) => {
                const runId = String(r.research_run_id ?? r.run_id ?? `run-${index}`);
                const sessionId = String(r.research_session_id ?? "");
                const profile = String(r.rag_profile ?? r.profile ?? "-");
                const reportStatus = String(r.report_status ?? (r.report_version_id || r.latest_report_version_id ? "available" : "-"));
                return (
                  <tr key={`${runId}:${sessionId || "manual"}:${index}`} className="align-top">
                    <td className="px-4 py-3"><ProcessStatusBadge status={String(r.status ?? "unknown")} /></td>
                    <td className="whitespace-nowrap px-4 py-3">
                      <div className="font-mono text-xs text-[var(--agentx-ink)]">{shortId(runId)}</div>
                      {r.parent_run_id ? <div className="mt-1 text-[11px] text-[var(--agentx-ink-muted)]">child of {shortId(r.parent_run_id)}</div> : null}
                    </td>
                    <td className="max-w-[320px] px-4 py-3 text-xs">
                      {sessionId ? (
                        <Link className="agentx-link line-clamp-2" to={`/workspaces/${workspaceId}/research/${sessionId}`}>
                          {String(r.research_session_question ?? sessionId)}
                        </Link>
                      ) : (
                        <span className="text-[var(--agentx-ink-faint)]">Manual run</span>
                      )}
                    </td>
                    <td className="px-4 py-3">
                      <span className="agentx-chip max-w-[180px] px-2 py-1">
                        <span className="truncate">{profile}</span>
                      </span>
                    </td>
                    <td className="px-4 py-3 font-medium text-[var(--agentx-ink)]">{numberDisplay(r.coverage_item_count)}</td>
                    <td className="px-4 py-3 font-medium text-[var(--agentx-ink)]">{numberDisplay(r.task_count)}</td>
                    <td className="px-4 py-3 font-medium text-[var(--agentx-ink)]">{numberDisplay(r.evidence_count)}</td>
                    <td className="px-4 py-3 text-xs text-[var(--agentx-ink-muted)]">{reportStatus}</td>
                    <td className="whitespace-nowrap px-4 py-3 text-xs text-[var(--agentx-ink-muted)]">{dateDisplay(r.created_at)}</td>
                    <td className="whitespace-nowrap px-4 py-3 text-right">
                      <ActionRouterLink
                        size="sm"
                        to={`/workspaces/${workspaceId}/runs/${runId}`}
                      >
                        Open
                      </ActionRouterLink>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </SectionCard>
    </div>
  );
}
