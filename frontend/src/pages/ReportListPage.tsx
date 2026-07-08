import { Link, useParams } from "react-router-dom";
import { Eye, FileText, ShieldCheck, Workflow } from "lucide-react";
import { useReportVersions } from "@/features/reports/api";
import { LoadingState } from "@/shared/ui/LoadingState";
import { ErrorState } from "@/shared/ui/ErrorState";
import { ProcessStatusBadge } from "@/shared/ui/ProcessStatus";
import { ActionRouterLink, MetricCard, SectionCard } from "@/shared/ui/Primitives";
import { PageHeader } from "@/shared/ui/PageHeader";

export function ReportListPage() {
  const { workspaceId } = useParams();
  const query = useReportVersions(workspaceId);
  if (query.isLoading) return <LoadingState label="Loading reports..." />;
  if (query.isError) return <ErrorState error={query.error} />;
  const items = (query.data as unknown as { items?: Record<string, unknown>[] } | undefined)?.items ?? [];
  const completedCount = items.filter((item) => String(item.status ?? "") === "completed").length;
  const linkedResearchCount = items.filter((item) => item.research_session_id).length;
  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Report Workspace"
        title="Reports"
        description="Generated research reports with links back to research sessions, run evidence, citations, and verification readers."
      />

      <div className="grid gap-4 sm:grid-cols-3">
        <MetricCard label="Report Versions" value={items.length} icon={FileText} tone="info" />
        <MetricCard label="Completed" value={completedCount} icon={ShieldCheck} tone="success" />
        <MetricCard label="Linked Research" value={linkedResearchCount} icon={Workflow} tone="neutral" />
      </div>

      <SectionCard title="Report Inventory" description="Open a report to inspect its citations, verifier output, and evidence links.">
        <div className="divide-y divide-[var(--agentx-border)] sm:hidden">
          {items.length === 0 ? (
            <p className="px-4 py-6 text-center text-sm text-[var(--agentx-ink-muted)]">No reports yet.</p>
          ) : null}
          {items.map((r: Record<string, unknown>) => {
            const reportId = String(r.report_version_id);
            const sessionId = String(r.research_session_id ?? "");
            return (
              <article key={reportId} className="space-y-3 px-4 py-4">
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <div className="text-sm font-semibold text-[var(--agentx-ink)]">v{String(r.version_number ?? 1)}</div>
                    <div className="mt-1 truncate font-mono text-xs text-[var(--agentx-ink-muted)]">{reportId}</div>
                  </div>
                  <ProcessStatusBadge status={String(r.status)} />
                </div>
                <div className="text-xs">
                  {sessionId ? (
                    <Link className="agentx-link block truncate" to={`/workspaces/${workspaceId}/research/${sessionId}`}>
                      {String(r.research_session_question ?? sessionId)}
                    </Link>
                  ) : (
                    <span className="text-[var(--agentx-ink-faint)]">Manual report</span>
                  )}
                  <div className="mt-1 text-[var(--agentx-ink-muted)]">{String(r.created_at ?? "").slice(0, 10)}</div>
                </div>
                <ActionRouterLink
                  className="w-full"
                  size="sm"
                  icon={Eye}
                  to={`/workspaces/${workspaceId}/reports/${reportId}`}
                >
                  View Report
                </ActionRouterLink>
              </article>
            );
          })}
        </div>

        <div className="hidden overflow-x-auto sm:block">
          <table className="agentx-table min-w-[780px] text-left text-sm">
            <thead>
              <tr>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Version</th>
                <th className="px-4 py-3">Report ID</th>
                <th className="px-4 py-3">Research</th>
                <th className="px-4 py-3">Created</th>
                <th className="px-4 py-3">Actions</th>
              </tr>
            </thead>
            <tbody>
              {items.length === 0 && <tr><td colSpan={6} className="px-4 py-6 text-center text-[var(--agentx-ink-muted)]">No reports yet.</td></tr>}
              {items.map((r: Record<string, unknown>) => {
                const reportId = String(r.report_version_id);
                const sessionId = String(r.research_session_id ?? "");
                return (
                  <tr key={reportId} className="align-top">
                    <td className="px-4 py-3"><ProcessStatusBadge status={String(r.status)} /></td>
                    <td className="whitespace-nowrap px-4 py-3 font-medium text-[var(--agentx-ink)]">v{String(r.version_number ?? 1)}</td>
                    <td className="whitespace-nowrap px-4 py-3 font-mono text-xs text-[var(--agentx-ink-muted)]">{reportId.slice(0, 12)}...</td>
                    <td className="max-w-[340px] px-4 py-3 text-xs">
                      {sessionId ? (
                        <Link className="agentx-link block truncate" to={`/workspaces/${workspaceId}/research/${sessionId}`}>
                          {String(r.research_session_question ?? sessionId)}
                        </Link>
                      ) : (
                        <span className="text-[var(--agentx-ink-faint)]">Manual report</span>
                      )}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 text-xs text-[var(--agentx-ink-muted)]">{String(r.created_at ?? "").slice(0, 10)}</td>
                    <td className="whitespace-nowrap px-4 py-3">
                      <ActionRouterLink
                        size="sm"
                        icon={Eye}
                        to={`/workspaces/${workspaceId}/reports/${reportId}`}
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
