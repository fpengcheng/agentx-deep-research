import { Link, useParams } from "react-router-dom";
import { AlertTriangle, CheckCircle2, FileWarning, ShieldCheck } from "lucide-react";
import { useVerifications } from "@/features/verifier/api";
import { LoadingState } from "@/shared/ui/LoadingState";
import { ErrorState } from "@/shared/ui/ErrorState";
import { ProcessStatusBadge } from "@/shared/ui/ProcessStatus";
import { ActionRouterLink, MetricCard, SectionCard } from "@/shared/ui/Primitives";
import { PageHeader } from "@/shared/ui/PageHeader";

export function VerificationListPage() {
  const { workspaceId } = useParams();
  const query = useVerifications(workspaceId);
  if (query.isLoading) return <LoadingState label="Loading verifications..." />;
  if (query.isError) return <ErrorState error={query.error} />;
  const data = query.data as Record<string, unknown> | undefined;
  const runs = (data?.verification_runs ?? []) as Record<string, unknown>[];
  const failedCount = runs.filter((run) => String(run.status ?? "") === "failed").length;
  const completedCount = runs.filter((run) => String(run.status ?? "") === "completed").length;
  const totalFindings = runs.reduce((total, run) => total + Number(run.finding_count ?? 0), 0);
  const totalErrors = runs.reduce((total, run) => total + Number(run.error_count ?? 0), 0);
  const totalWarnings = runs.reduce((total, run) => total + Number(run.warning_count ?? 0), 0);
  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="Verification Console"
        title="Verifications"
        description="Report verification runs, red-blue audit status, and follow-up evidence checks linked back to research runs and reports."
      />

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
        <MetricCard label="Runs" value={runs.length} icon={ShieldCheck} detail="verification attempts" />
        <MetricCard label="Completed" value={completedCount} icon={CheckCircle2} tone={completedCount > 0 ? "success" : "neutral"} detail="finished runs" />
        <MetricCard label="Failed" value={failedCount} icon={AlertTriangle} tone={failedCount > 0 ? "danger" : "neutral"} detail="retry candidates" />
        <MetricCard label="Findings" value={totalFindings} icon={FileWarning} detail="total issues" />
        <MetricCard label="Warnings" value={`${totalErrors}/${totalWarnings}`} icon={AlertTriangle} tone={totalErrors > 0 ? "danger" : totalWarnings > 0 ? "warning" : "neutral"} detail="errors / warnings" />
      </div>

      <SectionCard
        title="Verification Runs"
        description="Audit runs linked to reports, root research runs, and red-blue verifier outputs."
      >
        <div className="overflow-x-auto">
          <table className="agentx-table min-w-[980px] text-left text-sm">
            <thead>
              <tr>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Verification</th>
                <th className="px-4 py-3">Research</th>
                <th className="px-4 py-3">Report</th>
                <th className="px-4 py-3">Findings</th>
                <th className="px-4 py-3">Created</th>
                <th className="px-4 py-3">Actions</th>
              </tr>
            </thead>
            <tbody>
              {runs.length === 0 ? (
                <tr><td colSpan={7} className="px-4 py-6 text-center text-[var(--agentx-ink-muted)]">No verifications yet.</td></tr>
              ) : null}
              {runs.map((r: Record<string, unknown>) => {
                const verificationId = String(r.verification_run_id);
                const reportVersionId = String(r.report_version_id ?? "");
                const sessionId = String(r.research_session_id ?? "");
                const rootRunId = String(r.root_run_id ?? "");
                return (
                  <tr key={verificationId}>
                    <td className="px-4 py-3"><ProcessStatusBadge status={String(r.status)} /></td>
                    <td className="px-4 py-3">
                      <div className="font-mono text-xs">{verificationId.slice(0, 12)}...</div>
                      <div className="mt-1 text-xs text-[var(--agentx-ink-muted)]">{String(r.verifier_mode ?? "?")}</div>
                    </td>
                    <td className="max-w-[300px] px-4 py-3 text-xs">
                      {sessionId ? (
                        <Link className="agentx-link block truncate" to={`/workspaces/${workspaceId}/research/${sessionId}`}>
                          {String(r.research_session_question ?? sessionId)}
                        </Link>
                      ) : rootRunId ? (
                        <Link className="agentx-link font-mono" to={`/workspaces/${workspaceId}/runs/${rootRunId}`}>
                          {rootRunId.slice(0, 12)}...
                        </Link>
                      ) : (
                        <span className="text-[var(--agentx-ink-faint)]">No research link</span>
                      )}
                    </td>
                    <td className="px-4 py-3 text-xs">
                      {reportVersionId ? (
                        <Link className="agentx-link" to={`/workspaces/${workspaceId}/reports/${reportVersionId}`}>
                          {reportVersionId.slice(0, 12)}...
                        </Link>
                      ) : (
                        <span className="text-[var(--agentx-ink-faint)]">No report</span>
                      )}
                    </td>
                    <td className="px-4 py-3">
                      <div className="font-medium text-[var(--agentx-ink)]">{String(r.finding_count ?? 0)}</div>
                      <div className="text-xs text-[var(--agentx-ink-muted)]">
                        {String(r.error_count ?? 0)} error / {String(r.warning_count ?? 0)} warning
                      </div>
                    </td>
                    <td className="px-4 py-3 text-xs text-[var(--agentx-ink-muted)]">{String(r.created_at ?? "").slice(0, 10)}</td>
                    <td className="px-4 py-3">
                      <ActionRouterLink
                        size="sm"
                        to={`/workspaces/${workspaceId}/verifications/${verificationId}`}
                      >
                        View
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
