import { Link, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { apiClient } from "@/shared/api/client";
import { raiseApiError } from "@/shared/api/errors";
import { LoadingState } from "@/shared/ui/LoadingState";
import { ErrorState } from "@/shared/ui/ErrorState";
import { ProcessStatusBadge } from "@/shared/ui/ProcessStatus";
import { MetricCard, SectionCard } from "@/shared/ui/Primitives";
import { PageHeader } from "@/shared/ui/PageHeader";
import { Activity, Boxes, History } from "lucide-react";

const typeLabels: Record<string, string> = {
  source: "Source",
  ingestion_job: "Ingestion",
  conversation: "Conversation",
  qa_run: "QA",
  research_session: "Research Flow",
  research_plan: "Plan",
  coverage: "Coverage",
  research_run: "Run",
  research_task: "Task",
  report_version: "Report",
  verification_run: "Verifier",
  followup: "Follow-up",
  rerun: "Rerun",
};

function eventLabel(value: unknown) {
  const event = String(value ?? "");
  if (!event) return null;
  return event
    .replace(/_/g, " ")
    .replace(/\b\w/g, (letter: string) => letter.toUpperCase());
}

function itemSubtitle(item: Record<string, unknown>) {
  const metadata = (item.metadata ?? {}) as Record<string, unknown>;
  const parts = [
    metadata.current_stage ? `Stage: ${String(metadata.current_stage)}` : null,
    metadata.event ? `Event: ${eventLabel(metadata.event)}` : null,
    metadata.confirmation_mode ? `Confirm: ${String(metadata.confirmation_mode)}` : null,
    metadata.relation_type ? `Type: ${String(metadata.relation_type)}` : null,
    metadata.source_type ? `Source: ${String(metadata.source_type)}` : null,
    metadata.current_stage ? null : metadata.conversation_type ? String(metadata.conversation_type) : null,
    metadata.root_run_id ? `Run ${String(metadata.root_run_id).slice(0, 12)}` : null,
    item.parent_id ? `Parent ${String(item.parent_id).slice(0, 12)}` : null,
  ].filter(Boolean);
  return parts.join(" · ");
}

function useHistory(workspaceId: string | undefined) {
  return useQuery({
    queryKey: workspaceId ? ["workspace", workspaceId, "ui", "history"] : ["hist", "missing"],
    enabled: Boolean(workspaceId),
    queryFn: async () => {
      const { data, error } = await apiClient.GET(
        "/api/workspaces/{workspace_id}/ui/history",
        { params: { path: { workspace_id: workspaceId! } } },
      );
      if (error) raiseApiError(error);
      return data;
    },
  });
}

export function WorkspaceHistoryPage() {
  const { workspaceId } = useParams();
  const query = useHistory(workspaceId);
  if (query.isLoading) return <LoadingState label="Loading history..." />;
  if (query.isError) return <ErrorState error={query.error} />;
  const items = (query.data ?? []) as Record<string, unknown>[];
  const counts = items.reduce<Record<string, number>>((acc, item) => {
    const type = String(item.item_type ?? "unknown");
    acc[type] = (acc[type] ?? 0) + 1;
    return acc;
  }, {});
  const topCounts = Object.entries(counts).sort((a, b) => b[1] - a[1]).slice(0, 6);
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <PageHeader
          eyebrow="Workspace Console"
          title="History"
          description="Research sessions, source ingestion, plans, runs, reports, verification, follow-up, and reruns in one traceable workspace timeline."
        />
        <div className="w-full sm:w-auto">
          <MetricCard label="Timeline" value={items.length} icon={History} tone="info" detail="workspace items" />
        </div>
      </div>

      {topCounts.length > 0 ? (
        <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-6">
          {topCounts.map(([type, count]) => (
            <div key={type} className="rounded-[8px] border border-[var(--agentx-border)] bg-[var(--agentx-surface)] px-3 py-2 shadow-[var(--agentx-shadow-tight)]">
              <div className="text-xs font-medium text-[var(--agentx-ink-muted)]">{typeLabels[type] ?? type}</div>
              <div className="mt-1 font-mono text-lg font-semibold text-[var(--agentx-ink)]">{count}</div>
            </div>
          ))}
        </div>
      ) : null}

      <SectionCard
        title="Workspace Timeline"
        description="Chronological activity across source lifecycle, research runs, reports, verifier output, and QA."
        actions={(
          <div className="agentx-chip px-2.5 py-1.5">
            <Activity className="h-3.5 w-3.5" />
            {items.length} visible
          </div>
        )}
      >
        {items.length === 0 && <p className="py-6 text-center text-sm text-[var(--agentx-ink-muted)]">No activity recorded yet.</p>}
        <div className="relative divide-y divide-[var(--agentx-border)]">
          {items.map((item: Record<string, unknown>) => {
            const subtitle = itemSubtitle(item);
            const itemType = String(item.item_type ?? "");
            return (
              <div key={`${String(item.item_type)}-${String(item.item_id)}`} className="grid grid-cols-[20px_minmax(0,1fr)] gap-3 p-4 text-sm hover:bg-[var(--agentx-primary-soft)]/60 lg:grid-cols-[20px_minmax(0,1fr)_auto]">
                <div className="flex justify-center">
                  <div className="mt-1 h-3 w-3 rounded-full border-2 border-[var(--agentx-surface)] bg-[var(--agentx-accent)] shadow ring-2 ring-[var(--agentx-accent-soft)]" />
                </div>
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="agentx-chip px-2 py-0.5">
                      <Boxes className="h-3 w-3" />
                      {typeLabels[itemType] ?? itemType}
                    </span>
                    {item.target_url ? (
                      <Link className="agentx-link" to={String(item.target_url)}>{String(item.title)}</Link>
                    ) : <span className="font-medium text-[var(--agentx-ink)]">{String(item.title)}</span>}
                  </div>
                  <div className="mt-1 font-mono text-xs text-[var(--agentx-ink-faint)]">{String(item.item_id).slice(0, 24)}</div>
                  {subtitle ? <div className="mt-1 text-xs text-[var(--agentx-ink-muted)]">{subtitle}</div> : null}
                </div>
                <div className="col-span-2 flex shrink-0 flex-wrap items-center gap-2 pl-8 lg:col-span-1 lg:flex-col lg:items-end lg:pl-0">
                  {item.status ? <ProcessStatusBadge status={String(item.status)} /> : null}
                  <span className="text-xs text-[var(--agentx-ink-muted)]">{String(item.created_at ?? "").slice(0, 19).replace("T", " ")}</span>
                </div>
              </div>
            );
          })}
        </div>
      </SectionCard>
    </div>
  );
}
