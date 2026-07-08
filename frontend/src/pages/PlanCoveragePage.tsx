import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useResearchControlView } from "@/features/research-control/api";
import { useCreatePlan, useConfirmPlan, useCreateCoverage, useConfirmCoverage, useCompileSnapshot } from "@/features/research-control/mutations";
import { LoadingState } from "@/shared/ui/LoadingState";
import { ErrorState } from "@/shared/ui/ErrorState";
import { EmptyState } from "@/shared/ui/EmptyState";
import { ProcessStatusBadge } from "@/shared/ui/ProcessStatus";
import { ActionButton, ActionRouterLink, SectionCard } from "@/shared/ui/Primitives";
import { PageHeader } from "@/shared/ui/PageHeader";

function StaleNotice({ type, status }: { type: string; status: string }) {
  if (status !== "stale") return null;
  return (
    <div className="rounded-md border border-[var(--agentx-warning)] bg-[var(--agentx-warning-soft)] p-3 text-sm text-[var(--agentx-warning)]">
      This {type} is stale. Please review and confirm again before starting a research run.
    </div>
  );
}

function ResearchSessionLink({
  workspaceId,
  item,
}: {
  workspaceId: string | undefined;
  item: Record<string, unknown>;
}) {
  const sessionId = String(item.research_session_id ?? "");
  if (!workspaceId || !sessionId) return null;
  return (
    <Link
      to={`/workspaces/${workspaceId}/research/${sessionId}`}
      className="inline-flex max-w-full min-h-8 items-center rounded-md border border-[var(--agentx-data)] bg-[var(--agentx-data-soft)] px-2.5 py-1 text-xs font-medium text-[var(--agentx-data)] hover:bg-[var(--agentx-surface)]"
    >
      <span className="truncate">
        Research: {String(item.research_session_question ?? sessionId)}
      </span>
    </Link>
  );
}

export function PlanCoveragePage() {
  const { workspaceId } = useParams();
  const query = useResearchControlView(workspaceId);
  const createPlan = useCreatePlan(workspaceId!);
  const confirmPlan = useConfirmPlan(workspaceId!);
  const createCoverage = useCreateCoverage(workspaceId!);
  const confirmCoverage = useConfirmCoverage(workspaceId!);
  const compileSnapshot = useCompileSnapshot(workspaceId!);

  const [planTitle, setPlanTitle] = useState("");
  const [planObjective, setPlanObjective] = useState("");
  const [planQuestions, setPlanQuestions] = useState("");
  const [showCreatePlan, setShowCreatePlan] = useState(false);
  const [showCreateCov, setShowCreateCov] = useState(false);
  const [covItems, setCovItems] = useState<{ title: string; description: string }[]>([{ title: "", description: "" }]);
  const [snapPlanV, setSnapPlanV] = useState("");
  const [snapCovV, setSnapCovV] = useState("");

  if (query.isLoading) return <LoadingState label="Loading research control..." />;
  if (query.isError) return <ErrorState error={query.error} />;

  const data = (query.data ?? {}) as Record<string, unknown>;
  const activePlan = (data.active_plan ?? null) as Record<string, unknown> | null;
  const activeCoverage = (data.active_coverage ?? null) as Record<string, unknown> | null;
  const activeDagPlan = (data.active_dag_plan ?? null) as Record<string, unknown> | null;
  const planVersions = (data.plan_versions ?? []) as Record<string, unknown>[];
  const coverageVersions = (data.coverage_versions ?? []) as Record<string, unknown>[];
  const dagPlanVersions = (data.dag_plan_versions ?? []) as Record<string, unknown>[];
  const sourceSummary = (data.source_summary ?? {}) as Record<string, unknown>;
  const snapshotSummary = (data.snapshot_summary ?? null) as Record<string, unknown> | null;
  const warnings = (data.warnings ?? []) as Record<string, unknown>[];

  const svId = (activePlan as unknown as { settings_version_id?: string })?.settings_version_id ?? "";

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <PageHeader
          eyebrow="Plan & Coverage"
          title="Advanced Planning"
          description="Most research should start from Research. This page is for manual planning, snapshot compilation, and debugging lower-level research-control artifacts."
        />
        {snapshotSummary && (
          <ActionRouterLink to={`/workspaces/${workspaceId}/runs`} variant="primary">
            Go to Research Runs
          </ActionRouterLink>
        )}
      </div>

      {warnings.map((w: Record<string, unknown>, i: number) => (
        <div key={i} className={`rounded-md border p-3 text-sm ${String(w.severity) === "error" ? "border-[var(--agentx-danger)] bg-[var(--agentx-danger-soft)] text-[var(--agentx-danger)]" : "border-[var(--agentx-warning)] bg-[var(--agentx-warning-soft)] text-[var(--agentx-warning)]"}`}>
          {String(w.message)}
        </div>
      ))}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <SectionCard title="Research Plan" description="Manual research plan artifact and confirmation state.">
          <div className="p-4">
          <div className="flex items-center justify-between">
            {!activePlan && (
              <button className="inline-flex min-h-10 cursor-pointer items-center rounded-md border border-[var(--agentx-primary)] bg-[var(--agentx-primary)] px-3 py-2 text-sm font-medium text-white hover:bg-[var(--agentx-accent)]" onClick={() => setShowCreatePlan(true)}>Create Plan</button>
            )}
            {activePlan && activePlan.status === "draft" && (
              <button className="inline-flex min-h-10 cursor-pointer items-center rounded-md border border-[var(--agentx-accent)] bg-[var(--agentx-accent)] px-3 py-2 text-sm font-medium text-white hover:bg-[var(--agentx-primary)]"
                onClick={() => confirmPlan.mutate({ planId: String(activePlan.plan_id), versionId: String(activePlan.version_id ?? activePlan.plan_id), contentHash: String(activePlan.content_hash ?? "") })}>
                Confirm Plan
              </button>
            )}
          </div>

          {showCreatePlan && (
            <div className="mt-4 space-y-3">
              <input className="agentx-input px-3 py-2 text-sm" placeholder="Title" value={planTitle} onChange={e => setPlanTitle(e.target.value)} />
              <textarea className="agentx-input px-3 py-2 text-sm" rows={2} placeholder="Objective" value={planObjective} onChange={e => setPlanObjective(e.target.value)} />
              <textarea className="agentx-input px-3 py-2 text-sm" rows={3} placeholder="Research questions (one per line)" value={planQuestions} onChange={e => setPlanQuestions(e.target.value)} />
              <div className="flex gap-2">
                <button className="inline-flex min-h-10 cursor-pointer items-center rounded-md border border-[var(--agentx-primary)] bg-[var(--agentx-primary)] px-3 py-2 text-sm font-medium text-white hover:bg-[var(--agentx-accent)]"
                  onClick={() => { createPlan.mutate({ title: planTitle, research_question: planQuestions.split("\n")[0] || "?", objective: planObjective, scope: { depth: "standard" }, exclusions: [], key_questions: planQuestions.split("\n").filter(Boolean).map((q, i) => ({ key: `q${i}`, question: q, priority: "required" })), constraints: {}, source_policy: {}, output_requirements: {}, assumptions: [], clarifications: [] }); setShowCreatePlan(false); }}>
                  Create
                </button>
                <button className="inline-flex min-h-10 cursor-pointer items-center rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface)] px-3 py-2 text-sm font-medium text-[var(--agentx-ink-muted)] hover:bg-[var(--agentx-surface-subtle)]" onClick={() => setShowCreatePlan(false)}>Cancel</button>
              </div>
            </div>
          )}

          {activePlan && (
            <div className="mt-4 space-y-2">
              <div className="flex items-center gap-2"><ProcessStatusBadge status={String(activePlan.status)} /><span className="font-medium">{String(activePlan.title ?? "Untitled")}</span></div>
              <div className="text-xs text-[var(--agentx-ink-muted)]">Version {String(activePlan.version ?? "?")}</div>
              <ResearchSessionLink workspaceId={workspaceId} item={activePlan} />
              <StaleNotice type="plan" status={String(activePlan.status)} />
            </div>
          )}

          {planVersions.length > 1 && (
            <details className="mt-4">
              <summary className="cursor-pointer text-xs text-[var(--agentx-ink-muted)]">Versions ({planVersions.length})</summary>
              <div className="mt-2 space-y-1 text-xs">
                {planVersions.map((v: Record<string, unknown>, i: number) => (
                  <div key={i} className="flex justify-between"><span>{String(v.title ?? "v" + String(v.version))}</span><ProcessStatusBadge status={String(v.status)} /></div>
                ))}
              </div>
            </details>
          )}
          </div>
        </SectionCard>

        <SectionCard title="Coverage Plan" description="Manual coverage artifact and confirmation state.">
          <div className="p-4">
          <div className="flex items-center justify-between">
            {activePlan && activePlan.status === "confirmed" && !activeCoverage && (
              <button className="inline-flex min-h-10 cursor-pointer items-center rounded-md border border-[var(--agentx-primary)] bg-[var(--agentx-primary)] px-3 py-2 text-sm font-medium text-white hover:bg-[var(--agentx-accent)]" onClick={() => setShowCreateCov(true)}>Create Coverage</button>
            )}
            {activeCoverage && activeCoverage.status === "draft" && (
              <button className="inline-flex min-h-10 cursor-pointer items-center rounded-md border border-[var(--agentx-accent)] bg-[var(--agentx-accent)] px-3 py-2 text-sm font-medium text-white hover:bg-[var(--agentx-primary)]"
                onClick={() => confirmCoverage.mutate({ coverageId: String(activeCoverage.coverage_id), versionId: String(activeCoverage.version_id ?? activeCoverage.coverage_id), contentHash: String(activeCoverage.content_hash ?? "") })}>
                Confirm Coverage
              </button>
            )}
          </div>

          {!activePlan && (
            <p className="mt-4 text-sm text-[var(--agentx-ink-muted)]">Confirm a research plan first.</p>
          )}

          {showCreateCov && activePlan && (
            <div className="mt-4 space-y-3">
              {covItems.map((item, i) => (
                <div key={i} className="flex gap-2">
                  <input className="agentx-input min-h-10 flex-1 px-2 py-1 text-sm" placeholder="Item title" value={item.title} onChange={e => { const next = [...covItems]; next[i] = { ...next[i], title: e.target.value }; setCovItems(next); }} />
                  <button className="text-xs text-[var(--agentx-danger)]" onClick={() => setCovItems(covItems.length > 1 ? covItems.filter((_, j) => j !== i) : [{ title: "", description: "" }])}>Remove</button>
                </div>
              ))}
              <button className="text-xs text-[var(--agentx-data)]" onClick={() => setCovItems([...covItems, { title: "", description: "" }])}>+ Add Item</button>
              <div className="flex gap-2">
                <button className="inline-flex min-h-10 cursor-pointer items-center rounded-md border border-[var(--agentx-primary)] bg-[var(--agentx-primary)] px-3 py-2 text-sm font-medium text-white hover:bg-[var(--agentx-accent)]"
                  onClick={() => { createCoverage.mutate({ planId: String(activePlan.plan_id), planVersionId: String(activePlan.version_id ?? activePlan.plan_id), items: covItems.map((item, i) => ({ item_key: `ci${i}`, title: item.title, description: item.description || " ", category: "core", priority: "required", acceptance_criteria: ["Evidence exists"], required_source_families: ["local"], minimum_evidence_count: 1, dependencies: [], related_key_question_keys: ["q0"], display_order: i })) }); setShowCreateCov(false); }}>
                  Create
                </button>
                <button className="inline-flex min-h-10 cursor-pointer items-center rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface)] px-3 py-2 text-sm font-medium text-[var(--agentx-ink-muted)] hover:bg-[var(--agentx-surface-subtle)]" onClick={() => setShowCreateCov(false)}>Cancel</button>
              </div>
            </div>
          )}

          {activeCoverage && (
            <div className="mt-4 space-y-2">
              <div className="flex items-center gap-2"><ProcessStatusBadge status={String(activeCoverage.status)} /><span className="font-medium">Items: {String(activeCoverage.item_count ?? 0)}</span></div>
              <div className="text-xs text-[var(--agentx-ink-muted)]">Version {String(activeCoverage.version ?? "?")}</div>
              <ResearchSessionLink workspaceId={workspaceId} item={activeCoverage} />
              <StaleNotice type="coverage" status={String(activeCoverage.status)} />
            </div>
          )}

          {coverageVersions.length > 1 && (
            <details className="mt-4">
              <summary className="cursor-pointer text-xs text-[var(--agentx-ink-muted)]">Versions ({coverageVersions.length})</summary>
              <div className="mt-2 space-y-1 text-xs">
                {coverageVersions.map((v: Record<string, unknown>, i: number) => (
                  <div key={i} className="flex justify-between"><span>v{String(v.version)}</span><ProcessStatusBadge status={String(v.status)} /></div>
                ))}
              </div>
            </details>
          )}
          </div>
        </SectionCard>
      </div>

      <SectionCard title="DAG Plan" description="Research Flow generated execution graph and linked run/report lineage.">
        <div className="p-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          {activeDagPlan ? <ProcessStatusBadge status={String(activeDagPlan.status)} /> : null}
        </div>

        {activeDagPlan ? (
          <div className="mt-4 grid gap-4 lg:grid-cols-[minmax(0,1fr)_auto]">
            <div className="min-w-0 space-y-3">
              <div>
                <div className="truncate font-medium text-[var(--agentx-ink)]">{String(activeDagPlan.title ?? "DAG Plan")}</div>
                <div className="mt-1 flex flex-wrap gap-2 text-xs text-[var(--agentx-ink-muted)]">
                  <span>{String(activeDagPlan.task_count ?? 0)} task(s)</span>
                  <span>{activeDagPlan.auto_confirm ? "Auto-confirm enabled" : "Manual confirm"}</span>
                  {activeDagPlan.review_deadline_at ? <span>Deadline {String(activeDagPlan.review_deadline_at).slice(0, 19).replace("T", " ")}</span> : null}
                  {activeDagPlan.confirmed_at ? <span>Confirmed {String(activeDagPlan.confirmed_at).slice(0, 19).replace("T", " ")}</span> : null}
                </div>
              </div>
              <ResearchSessionLink workspaceId={workspaceId} item={activeDagPlan} />
            </div>
            <div className="flex flex-wrap items-center gap-2 lg:justify-end">
              {activeDagPlan.research_run_id ? (
                <ActionRouterLink
                  to={`/workspaces/${workspaceId}/runs/${String(activeDagPlan.research_run_id)}`}
                  size="sm"
                >
                  Linked Run
                </ActionRouterLink>
              ) : null}
              {activeDagPlan.report_version_id ? (
                <ActionRouterLink
                  to={`/workspaces/${workspaceId}/reports/${String(activeDagPlan.report_version_id)}`}
                  size="sm"
                >
                  Linked Report
                </ActionRouterLink>
              ) : null}
            </div>
          </div>
        ) : (
          <div className="mt-4 rounded-[8px] border border-dashed border-[var(--agentx-border-strong)] bg-[var(--agentx-surface-subtle)] p-4 text-sm text-[var(--agentx-ink-muted)]">
            No DAG Plan has been generated by Research Flow yet.
          </div>
        )}

        {dagPlanVersions.length > 1 && (
          <details className="mt-4">
            <summary className="cursor-pointer text-xs text-[var(--agentx-ink-muted)]">DAG versions ({dagPlanVersions.length})</summary>
            <div className="mt-2 divide-y divide-[var(--agentx-border)] rounded-[8px] border border-[var(--agentx-border)] text-xs">
              {dagPlanVersions.map((v: Record<string, unknown>, i: number) => (
                <div key={`${String(v.dag_plan_id)}-${i}`} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
                  <span className="truncate">{String(v.title ?? "DAG Plan")}</span>
                  <div className="flex items-center gap-2">
                    <span className="text-[var(--agentx-ink-muted)]">{String(v.task_count ?? 0)} tasks</span>
                    <ProcessStatusBadge status={String(v.status)} />
                  </div>
                </div>
              ))}
            </div>
          </details>
        )}
        </div>
      </SectionCard>

      <SectionCard title="Snapshot" description="Compiled, immutable planning snapshot used to start research runs.">
        <div className="p-4">
        {snapshotSummary ? (
          <div className="mt-4 space-y-2 text-sm">
            <div><span className="text-[var(--agentx-ink-muted)]">ID: </span><span className="font-mono text-xs">{String(snapshotSummary.snapshot_id ?? "").slice(0, 20)}...</span></div>
            <div><span className="text-[var(--agentx-ink-muted)]">Compiled: </span>{String(snapshotSummary.compiled_at ?? "")}</div>
            <ActionRouterLink to={`/workspaces/${workspaceId}/runs`} size="sm">View research runs</ActionRouterLink>
          </div>
        ) : activeCoverage && activeCoverage.status === "confirmed" && activePlan ? (
          <div className="mt-4">
            <ActionButton
              type="button"
              variant="primary"
              onClick={() => compileSnapshot.mutate({ planVersionId: String((activePlan as Record<string,unknown>).version_id ?? activePlan.plan_id), coverageVersionId: String((activeCoverage as Record<string,unknown>).version_id ?? activeCoverage.coverage_id), settingsVersionId: svId })}>
              Compile Snapshot
            </ActionButton>
          </div>
        ) : (
          <div className="mt-4 text-sm text-[var(--agentx-ink-muted)]">Confirm both a research plan and coverage plan to enable snapshot compilation.</div>
        )}
        </div>
      </SectionCard>
    </div>
  );
}
