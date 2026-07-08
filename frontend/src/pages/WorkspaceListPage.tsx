import { useState } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, Boxes, FileText, GitBranch, Plus, ShieldCheck, X } from "lucide-react";
import { useWorkspaces, type WorkspaceListItem } from "@/features/workspaces/api";
import { useCreateWorkspace } from "@/features/workspaces/mutations";
import { EmptyState } from "@/shared/ui/EmptyState";
import { ErrorState } from "@/shared/ui/ErrorState";
import { LoadingState } from "@/shared/ui/LoadingState";
import { ActionButton, MetricCard, SectionCard } from "@/shared/ui/Primitives";
import { PageHeader } from "@/shared/ui/PageHeader";
import { StatusBadge } from "@/widgets/StatusBadge";

export function WorkspaceListPage() {
  const query = useWorkspaces();
  const createMutation = useCreateWorkspace();
  const [showCreate, setShowCreate] = useState(false);
  const [title, setTitle] = useState("");

  if (query.isLoading) {
    return <LoadingState label="Loading workspaces..." />;
  }

  if (query.isError) {
    return <ErrorState error={query.error} />;
  }

  const workspaces: WorkspaceListItem[] = query.data ?? [];

  const activeCount = workspaces.filter((workspace) => workspace.status === "active").length;
  const recentWorkspaces = workspaces.slice(0, 6);

  return (
    <div className="space-y-5">
      <section className="overflow-hidden rounded-[8px] border border-[var(--agentx-border)] bg-[var(--agentx-surface)] shadow-[var(--agentx-shadow)]">
        <div className="grid gap-0 lg:grid-cols-[minmax(0,1fr)_360px]">
          <div className="min-w-0 border-b border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] p-5 lg:border-b-0 lg:border-r">
            <PageHeader
              eyebrow="AgentX Evidence Workbench"
              title="Workspaces"
              description="Choose an isolated research environment with its own sources, runs, reports, and verification ledger."
            />
            <div className="mt-5 flex flex-wrap gap-2">
              <ActionButton
                type="button"
                icon={Plus}
                variant="primary"
                onClick={() => setShowCreate(true)}
              >
                Create Workspace
              </ActionButton>
              {recentWorkspaces[0] ? (
                <Link
                  className="inline-flex min-h-10 items-center gap-2 rounded-[7px] border border-[var(--agentx-border)] bg-[var(--agentx-surface)] px-3.5 py-2 text-sm font-medium text-[var(--agentx-ink)] shadow-[var(--agentx-shadow-tight)] hover:border-[var(--agentx-accent)] hover:bg-[var(--agentx-primary-soft)]"
                  to={`/workspaces/${recentWorkspaces[0].workspace_id}`}
                >
                  Open latest
                  <ArrowRight className="h-4 w-4" />
                </Link>
              ) : null}
            </div>
          </div>
          <div className="grid grid-cols-3 gap-0 divide-x divide-[var(--agentx-border)]">
            <WorkbenchSignal icon={Boxes} label="Sources" value="ingest" />
            <WorkbenchSignal icon={GitBranch} label="DAG" value="plan" />
            <WorkbenchSignal icon={ShieldCheck} label="Verify" value="audit" />
          </div>
        </div>
      </section>

      {showCreate && (
        <div className="fixed inset-0 z-40 bg-black/40 px-4" onClick={() => setShowCreate(false)}>
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="create-workspace-title"
            className="absolute left-1/2 top-1/2 w-[min(420px,calc(100vw-32px))] -translate-x-1/2 -translate-y-1/2 rounded-[8px] border border-[var(--agentx-border)] bg-[var(--agentx-surface)] p-5 shadow-xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between gap-3">
              <div>
                <h2 id="create-workspace-title" className="text-base font-semibold text-[var(--agentx-ink)]">Create Workspace</h2>
                <p className="mt-1 text-sm text-[var(--agentx-ink-muted)]">Start a separate research context.</p>
              </div>
              <button
                type="button"
                className="inline-flex h-9 w-9 cursor-pointer items-center justify-center rounded-md text-[var(--agentx-ink-muted)] hover:bg-[var(--agentx-surface-subtle)] hover:text-[var(--agentx-ink)]"
                onClick={() => setShowCreate(false)}
                aria-label="Close"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <label className="mt-4 block">
              <span className="text-xs font-medium text-[var(--agentx-ink-muted)]">Workspace name</span>
            <input
              className="mt-1 min-h-11 w-full rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface)] px-3 py-2 text-sm text-[var(--agentx-ink)] shadow-sm focus:border-[var(--agentx-accent)] focus:outline-none focus:ring-2 focus:ring-[var(--agentx-accent-soft)]"
              placeholder="Workspace name"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && title) { createMutation.mutate({ title }); setShowCreate(false); }}}
            />
            </label>
            <div className="mt-4 flex justify-end gap-2">
              <button
                type="button"
                className="inline-flex min-h-10 cursor-pointer items-center rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface)] px-3 py-2 text-sm font-medium text-[var(--agentx-ink)] hover:bg-[var(--agentx-surface-subtle)]"
                onClick={() => setShowCreate(false)}
              >
                Cancel
              </button>
              <button
                type="button"
                className="inline-flex min-h-10 cursor-pointer items-center rounded-md border border-[var(--agentx-primary)] bg-[var(--agentx-primary)] px-3 py-2 text-sm font-medium text-white hover:bg-[#0d302d] disabled:cursor-not-allowed disabled:opacity-50"
                disabled={!title || createMutation.isPending}
                onClick={() => { createMutation.mutate({ title }); setShowCreate(false); }}
              >
                Create
              </button>
            </div>
          </div>
        </div>
      )}

      <div className="grid gap-3 sm:grid-cols-3">
        <MetricCard label="Workspaces" value={workspaces.length} icon={Boxes} tone="info" detail="total contexts" />
        <MetricCard label="Active" value={activeCount} icon={Boxes} tone="success" detail="available now" />
        <MetricCard label="Archived" value={Math.max(workspaces.length - activeCount, 0)} icon={Boxes} detail="inactive contexts" />
      </div>

      {workspaces.length === 0 ? (
        <EmptyState
          title="No workspaces yet"
          description="Create a workspace to start managing sources, research runs, reports, and verification."
        />
      ) : (
        <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_360px]">
          <SectionCard
            title="Workspace Inventory"
            description="Each workspace keeps its own source library, run evidence, reports, and audits."
          >
            <div className="grid gap-3 p-4 md:grid-cols-2">
              {recentWorkspaces.map((ws) => (
                <Link
                  key={ws.workspace_id}
                  className="group rounded-[8px] border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] p-4 transition hover:border-[var(--agentx-accent)] hover:bg-[var(--agentx-primary-soft)]"
                  to={`/workspaces/${ws.workspace_id}`}
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <div className="truncate text-sm font-semibold text-[var(--agentx-ink)]">{ws.title}</div>
                      <div className="mt-1 truncate font-mono text-[11px] text-[var(--agentx-ink-faint)]">{ws.workspace_id}</div>
                    </div>
                    <ArrowRight className="h-4 w-4 shrink-0 text-[var(--agentx-ink-faint)] transition group-hover:translate-x-0.5 group-hover:text-[var(--agentx-accent)]" />
                  </div>
                  <div className="mt-4 flex items-center justify-between gap-3">
                    <StatusBadge status={ws.status} />
                    <span className="inline-flex items-center gap-1.5 text-xs text-[var(--agentx-ink-muted)]">
                      <FileText className="h-3.5 w-3.5" />
                      isolated ledger
                    </span>
                  </div>
                </Link>
              ))}
            </div>
          </SectionCard>

          <SectionCard
            title="What Each Workspace Owns"
            description="The product model is intentionally isolated so runs remain reproducible."
          >
            <div className="space-y-3 p-4">
              {[
                ["Sources", "Uploaded and promoted evidence material"],
                ["Research runs", "DAG execution and run-scoped evidence"],
                ["Reports", "Citation-bound synthesis outputs"],
                ["Verification", "Red-blue audit and claim checks"],
              ].map(([label, description]) => (
                <div key={label} className="rounded-[7px] border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-3 py-2">
                  <div className="text-sm font-semibold text-[var(--agentx-ink)]">{label}</div>
                  <div className="mt-1 text-xs leading-5 text-[var(--agentx-ink-muted)]">{description}</div>
                </div>
              ))}
            </div>
          </SectionCard>
        </div>
      )}
    </div>
  );
}

function WorkbenchSignal({
  icon: Icon,
  label,
  value,
}: {
  icon: typeof Boxes;
  label: string;
  value: string;
}) {
  return (
    <div className="flex min-h-[132px] flex-col justify-between p-4">
      <Icon className="h-5 w-5 text-[var(--agentx-accent)]" />
      <div>
        <div className="font-mono text-lg font-semibold text-[var(--agentx-ink)]">{value}</div>
        <div className="mt-1 text-[11px] font-semibold uppercase tracking-[0.18em] text-[var(--agentx-ink-faint)]">{label}</div>
      </div>
    </div>
  );
}
