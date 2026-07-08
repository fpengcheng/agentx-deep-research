import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Activity, ArrowRight, CheckCircle2, FileText, GitBranch, Library, Play, Search, ShieldCheck } from "lucide-react";
import { useWorkspaceDashboard } from "@/features/ui-read-models/api";
import { useCreateResearchSession, useResearchSourceOptions } from "@/features/research-flow/api";
import { EmptyState } from "@/shared/ui/EmptyState";
import { ErrorState } from "@/shared/ui/ErrorState";
import { LoadingState } from "@/shared/ui/LoadingState";
import { ProcessStatusBadge } from "@/shared/ui/ProcessStatus";
import { ActionButton, MetricCard, SectionCard } from "@/shared/ui/Primitives";
import { StatusBadge } from "@/widgets/StatusBadge";

export function WorkspaceDashboardPage() {
  const { workspaceId } = useParams();
  const navigate = useNavigate();
  const query = useWorkspaceDashboard(workspaceId);
  const startResearch = useCreateResearchSession(workspaceId!);
  const sourceOptionsQuery = useResearchSourceOptions(workspaceId);
  const [researchQuestion, setResearchQuestion] = useState("");
  const [allowExternal, setAllowExternal] = useState(false);

  if (query.isLoading) {
    return <LoadingState label="Loading dashboard..." />;
  }

  if (query.isError) {
    return <ErrorState error={query.error} />;
  }

  const data = query.data as Record<string, unknown> | undefined;

  if (!data) {
    return <EmptyState title="Dashboard unavailable" />;
  }

  const workspace = (data.workspace ?? {}) as Record<string, unknown>;
  const sourceSummary = (data.source_summary ?? {}) as Record<string, unknown>;
  const researchSummary = (data.research_summary ?? {}) as Record<string, unknown>;
  const reportSummary = (data.report_summary ?? {}) as Record<string, unknown>;
  const verificationSummary = (data.verification_summary ?? {}) as Record<string, unknown>;
  const activeJobs = (data.active_jobs ?? []) as Record<string, unknown>[];
  const recentActivity = (data.recent_activity ?? []) as Record<string, unknown>[];
  const readySourceIds = sourceOptionsQuery.data
    .filter((source) => source.ready)
    .map((source) => source.id);
  const hasReadySources = readySourceIds.length > 0;
  const sourceTotal = Number(sourceSummary.total ?? 0);
  const researchTotal = Number(researchSummary.total_runs ?? 0);
  const reportTotal = Number(reportSummary.total ?? 0);
  const verificationTotal = Number(verificationSummary.total ?? 0);
  const quickStartBlockedReason = !researchQuestion.trim()
    ? "Enter a research question."
    : startResearch.isPending
      ? "Research session is starting."
      : !hasReadySources && !allowExternal
        ? "Upload at least one ready source, or allow external web search."
        : null;
  const startResearchFromDashboard = () => {
    const question = researchQuestion.trim();
    if (quickStartBlockedReason) return;
    const sourceScope = allowExternal ? "web_for_gaps" : "workspace_only";
    const sourceScopeMode = hasReadySources ? "explicit" : "external_allowed";
    startResearch.mutate(
      {
        question,
        source_scope: sourceScope,
        source_scope_mode: sourceScopeMode,
        selected_workspace_source_ids: hasReadySources ? readySourceIds : [],
        allow_external_search: allowExternal,
      },
      {
        onSuccess: (result) => {
          setResearchQuestion("");
          if (result.researchSessionId) {
            navigate(`/workspaces/${workspaceId}/research/${result.researchSessionId}`);
          }
        },
      },
    );
  };

  return (
    <div className="space-y-5">
      <section className="overflow-hidden rounded-[8px] border border-[var(--agentx-border)] bg-[var(--agentx-surface)] shadow-[var(--agentx-shadow)]">
        <div className="grid gap-0 xl:grid-cols-[minmax(0,1fr)_420px]">
          <div className="min-w-0 border-b border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] p-5 xl:border-b-0 xl:border-r">
            <p className="text-[11px] font-semibold uppercase tracking-[0.2em] text-[var(--agentx-accent)]">Research ledger</p>
            <h1 className="mt-2 break-words text-2xl font-semibold tracking-tight text-[var(--agentx-ink)]">
              {String(workspace.name ?? workspace.title ?? "Workspace Dashboard")}
            </h1>
            <p className="mt-2 max-w-3xl text-sm leading-6 text-[var(--agentx-ink-muted)]">
              The workspace is a reproducible chain: source material enters once, each run creates scoped evidence, reports bind citations, and verification checks the claims.
            </p>
            <div className="mt-4 flex flex-wrap items-center gap-2 text-sm text-[var(--agentx-ink-muted)]">
              <StatusBadge status={workspace.status as string} />
              <span className="max-w-full truncate rounded-[7px] border border-[var(--agentx-border)] bg-[var(--agentx-surface)] px-2 py-1 font-mono text-xs">
                {String(workspace.id ?? workspaceId)}
              </span>
            </div>
            <div className="mt-5 grid gap-2 sm:grid-cols-5">
              <LedgerStep label="Sources" value={sourceTotal} active={sourceTotal > 0} />
              <LedgerStep label="Ready" value={readySourceIds.length} active={hasReadySources} />
              <LedgerStep label="Runs" value={researchTotal} active={researchTotal > 0} />
              <LedgerStep label="Reports" value={reportTotal} active={reportTotal > 0} />
              <LedgerStep label="Verify" value={verificationTotal} active={verificationTotal > 0} />
            </div>
          </div>
          <div className="p-4">
            <div className="rounded-[8px] border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] p-4">
              <div className="flex items-center gap-2 text-sm font-semibold text-[var(--agentx-ink)]">
                <GitBranch className="h-4 w-4 text-[var(--agentx-accent)]" />
                Current readiness
              </div>
              <div className="mt-4 grid grid-cols-2 gap-3">
                <div className="rounded-[7px] border border-[var(--agentx-border)] bg-[var(--agentx-surface)] p-3">
                  <div className="text-[11px] font-semibold uppercase tracking-[0.18em] text-[var(--agentx-ink-faint)]">Ready sources</div>
                  <div className="mt-1 font-mono text-2xl font-semibold text-[var(--agentx-ink)]">{readySourceIds.length}</div>
                </div>
                <div className="rounded-[7px] border border-[var(--agentx-border)] bg-[var(--agentx-surface)] p-3">
                  <div className="text-[11px] font-semibold uppercase tracking-[0.18em] text-[var(--agentx-ink-faint)]">Active jobs</div>
                  <div className="mt-1 font-mono text-2xl font-semibold text-[var(--agentx-ink)]">{activeJobs.length}</div>
                </div>
              </div>
              <Link
                className="mt-4 inline-flex min-h-10 w-full items-center justify-center gap-2 rounded-[7px] border border-[var(--agentx-border)] bg-[var(--agentx-surface)] px-3 py-2 text-sm font-medium text-[var(--agentx-ink)] shadow-[var(--agentx-shadow-tight)] hover:border-[var(--agentx-accent)] hover:bg-[var(--agentx-primary-soft)]"
                to={`/workspaces/${workspaceId}/sources`}
              >
                Manage sources
                <ArrowRight className="h-4 w-4" />
              </Link>
            </div>
          </div>
        </div>
      </section>

      <SectionCard
        title="Research Command"
        description="Start a full AgentX flow: brief generation, coverage planning, DAG execution, evidence binding, report generation, and verification-ready traces."
      >
        <div className="grid gap-4 p-4 lg:grid-cols-[minmax(0,1fr)_260px]">
          <div className="min-w-0">
            <label className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--agentx-ink-faint)]" htmlFor="workspace-research-question">Research question</label>
            <div className="flex flex-col gap-3 sm:flex-row">
              <input
                id="workspace-research-question"
                className="min-h-12 min-w-0 flex-1 rounded-[7px] border border-[var(--agentx-border)] bg-[var(--agentx-surface)] px-4 py-3 text-sm text-[var(--agentx-ink)] shadow-sm placeholder:text-[var(--agentx-ink-faint)] focus:border-[var(--agentx-accent)] focus:outline-none focus:ring-2 focus:ring-[var(--agentx-accent-soft)]"
                placeholder="What is the architecture of the uploaded source?"
                value={researchQuestion}
                onChange={e => setResearchQuestion(e.target.value)}
                onKeyDown={e => { if (e.key === "Enter" && !quickStartBlockedReason) { startResearchFromDashboard(); } }}
              />
              <ActionButton
                type="button"
                icon={startResearch.isPending ? Activity : Play}
                variant="primary"
                className="sm:w-auto"
                disabled={Boolean(quickStartBlockedReason)}
                aria-describedby={quickStartBlockedReason ? "dashboard-quick-start-reason" : undefined}
                onClick={startResearchFromDashboard}
              >
                {startResearch.isPending ? "Starting" : "Start Research"}
              </ActionButton>
            </div>
            {quickStartBlockedReason ? (
              <div id="dashboard-quick-start-reason" className="mt-2 text-xs leading-5 text-amber-700">
                {quickStartBlockedReason}{" "}
                {!hasReadySources && !allowExternal ? (
                  <Link className="font-medium underline underline-offset-2" to={`/workspaces/${workspaceId}/sources`}>
                    Upload sources
                  </Link>
                ) : null}
              </div>
            ) : null}
            <label className="mt-3 inline-flex min-h-10 cursor-pointer items-center gap-2 rounded-[7px] border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-3 py-2 text-sm font-medium text-[var(--agentx-ink)] hover:bg-[var(--agentx-primary-soft)]">
              <input
                type="checkbox"
                className="h-4 w-4 rounded border-[var(--agentx-border)] text-[var(--agentx-accent)]"
                checked={allowExternal}
                onChange={e => setAllowExternal(e.target.checked)}
              />
              Allow external web search
            </label>
          </div>
          <div className="rounded-[7px] border border-[var(--agentx-data)] bg-[var(--agentx-data-soft)] px-3 py-3 text-xs text-[var(--agentx-data)]">
            <div className="flex items-center gap-2 font-semibold">
              {allowExternal ? <Search className="h-4 w-4" /> : <ShieldCheck className="h-4 w-4" />}
              {allowExternal ? "Workspace + Web" : "Workspace Sources"}
            </div>
            <p className="mt-2 leading-5">
              {hasReadySources
                ? `${readySourceIds.length} ready workspace source${readySourceIds.length === 1 ? "" : "s"} will be included.`
                : allowExternal ? "External discovery can be used during research." : "No ready workspace sources are available yet."}
            </p>
          </div>
        </div>
      </SectionCard>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <MetricCard label="Sources" value={sourceTotal} icon={Library} tone="info" />
        <MetricCard label="Research Runs" value={researchTotal} icon={Activity} tone="neutral" />
        <MetricCard label="Reports" value={reportTotal} icon={FileText} tone="success" />
        <MetricCard label="Verifier Findings" value={verificationTotal} icon={ShieldCheck} tone="warning" />
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <SectionCard title="Active Jobs" description="Current ingestion, research, report, and verification work.">
          {activeJobs.length === 0 ? (
            <p className="p-4 text-sm text-[var(--agentx-ink-muted)]">No active jobs.</p>
          ) : (
            <ul className="divide-y divide-[var(--agentx-border)]">
              {activeJobs.map((job: Record<string, unknown>) => (
                <li key={String(job.item_id ?? job.job_id ?? "")} className="flex items-center justify-between gap-3 px-4 py-3 text-sm">
                  <span className="min-w-0 truncate font-medium text-[var(--agentx-ink)]">{String(job.title ?? job.job_type ?? "Job")}</span>
                  <ProcessStatusBadge status={String(job.status ?? "running")} />
                </li>
              ))}
            </ul>
          )}
        </SectionCard>

        <SectionCard title="Recent Activity" description="Latest workspace events across sources, runs, reports, and verification.">
          {recentActivity.length === 0 ? (
            <p className="p-4 text-sm text-[var(--agentx-ink-muted)]">No recent activity.</p>
          ) : (
            <ul className="divide-y divide-[var(--agentx-border)]">
              {recentActivity.slice(0, 8).map((item: Record<string, unknown>) => (
                <li key={String(item.item_id)} className="px-4 py-3 text-sm transition-colors hover:bg-[var(--agentx-primary-soft)]">
                  <div className="min-w-0">
                    {item.target_url ? (
                      <Link className="group flex items-center justify-between gap-3 font-medium text-[var(--agentx-data)] hover:text-[var(--agentx-accent)]" to={String(item.target_url)}>
                        <span className="min-w-0 truncate">{String(item.title)}</span>
                        <ArrowRight className="h-3.5 w-3.5 shrink-0 opacity-0 transition-opacity group-hover:opacity-100" />
                      </Link>
                    ) : (
                      <span className="block truncate font-medium text-[var(--agentx-ink)]">{String(item.title)}</span>
                    )}
                    <div className="mt-1 text-xs text-[var(--agentx-ink-muted)]">{String(item.item_type)}</div>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </SectionCard>
      </div>
    </div>
  );
}

function LedgerStep({
  label,
  value,
  active,
}: {
  label: string;
  value: number;
  active: boolean;
}) {
  return (
    <div className={`rounded-[7px] border px-3 py-2 ${active ? "border-[var(--agentx-accent)] bg-[var(--agentx-accent-soft)]" : "border-[var(--agentx-border)] bg-[var(--agentx-surface)]"}`}>
      <div className="flex items-center gap-1.5">
        <CheckCircle2 className={`h-3.5 w-3.5 ${active ? "text-[var(--agentx-accent)]" : "text-[var(--agentx-ink-faint)]"}`} />
        <span className="text-[11px] font-semibold uppercase tracking-[0.16em] text-[var(--agentx-ink-faint)]">{label}</span>
      </div>
      <div className="mt-1 font-mono text-lg font-semibold text-[var(--agentx-ink)]">{value}</div>
    </div>
  );
}
