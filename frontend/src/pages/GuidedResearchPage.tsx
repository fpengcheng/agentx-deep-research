import { useNavigate, useParams } from "react-router-dom";
import { useGuidedSession, useConfirmGuidedSession, useCancelGuidedSession } from "@/features/guided-research/api";
import { CancelAction, ProcessProgressBar, ProcessStatusBadge } from "@/shared/ui/ProcessStatus";
import { ActionButton, ActionRouterLink, SectionCard } from "@/shared/ui/Primitives";
import { ErrorState } from "@/shared/ui/ErrorState";
import { LoadingState } from "@/shared/ui/LoadingState";
import { PageHeader } from "@/shared/ui/PageHeader";
import { CheckCircle2, PlayCircle } from "lucide-react";

export function GuidedResearchPage() {
  const { workspaceId, sessionId } = useParams();
  const navigate = useNavigate();
  const query = useGuidedSession(workspaceId, sessionId);
  const confirmSession = useConfirmGuidedSession(workspaceId!, sessionId!);
  const cancelSession = useCancelGuidedSession(workspaceId!, sessionId!);

  if (!workspaceId || !sessionId) return <ErrorState error={new Error("Missing guided research parameters")} />;
  if (query.isError) return <ErrorState error={query.error} />;
  if (!query.data) return <LoadingState label="Loading guided research..." />;

  const s = query.data as Record<string, unknown>;
  const status = String(s.status ?? "unknown");
  const coverage = s.coverage as Record<string, unknown> | undefined;
  const isWorking = !["coverage_review", "run_started", "failed", "cancelled", "completed"].includes(status);

  if (status === "run_started" && s.research_run_id) {
    navigate(`/workspaces/${workspaceId}/runs/${s.research_run_id}`, { replace: true });
    return <LoadingState label="Redirecting to run..." />;
  }

  return (
    <div className="mx-auto max-w-3xl space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <PageHeader
          eyebrow="Guided Research"
          title="Review And Start"
          description="Confirm the generated coverage plan before starting the research run."
        />
        <ProcessStatusBadge status={status} />
      </div>

      <SectionCard title="Research Question" description="The user request that produced this guided session.">
        <div className="p-4 text-sm">
        <div className="font-medium text-[var(--agentx-ink)]">{String(s.question ?? "")}</div>
        {s.review_deadline_at ? (
          <div className="mt-1 text-[var(--agentx-data)]">
            Auto-confirm at {String(s.review_deadline_at).slice(11, 19)}
          </div>
        ) : null}
        </div>
      </SectionCard>

      {status === "coverage_review" && (
        <SectionCard title="Coverage Review" description="Coverage Plan has been generated. Review below and confirm to start the research run.">
          <div className="space-y-3 p-4">
          {coverage?.items ? (
            <ul className="max-h-72 space-y-2 overflow-y-auto text-sm text-[var(--agentx-ink-muted)]">
              {(coverage.items as Record<string,unknown>[]).map((item, i) => (
                <li key={i} className="rounded-[8px] border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-3 py-2">
                  <div className="font-medium text-[var(--agentx-ink)]">{String(item.title ?? `Item ${i+1}`)}</div>
                  <div className="mt-1 text-xs text-[var(--agentx-ink-muted)]">{String(item.description ?? "")}</div>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-[var(--agentx-ink-muted)]">Loading coverage items...</p>
          )}
          <ActionButton
            type="button"
            icon={CheckCircle2}
            variant="success"
            onClick={() => confirmSession.mutate()}
            disabled={confirmSession.isPending}
          >
            Confirm and Start Research
          </ActionButton>
          </div>
        </SectionCard>
      )}

      {status === "failed" && (
        <div className="rounded-[8px] border border-[var(--agentx-danger)] bg-[var(--agentx-danger-soft)] p-4 text-sm text-[var(--agentx-danger)]">
          Research failed: {String(s.error_message ?? "Unknown error")}
        </div>
      )}

      {isWorking && (
        <div className="space-y-3 rounded-[8px] border border-[var(--agentx-border)] bg-[var(--agentx-surface)] p-4 text-sm text-[var(--agentx-ink-muted)] shadow-[var(--agentx-shadow)]">
          <ProcessProgressBar indeterminate />
          <div>
            {status === "generating_coverage" ? "Generating coverage plan..." :
             status === "confirming" ? "Confirming and compiling..." :
             status === "compiling_snapshot" ? "Compiling snapshot..." :
             status === "starting_run" ? "Starting research run..." :
             `Processing: ${status}...`}
          </div>
        </div>
      )}

      <div className="flex gap-2">
        {!["run_started","completed","failed","cancelled"].includes(status) && (
          <CancelAction onClick={() => cancelSession.mutate()} disabled={cancelSession.isPending} />
        )}
        <ActionRouterLink to={`/workspaces/${workspaceId}/runs`} icon={PlayCircle}>
          View Runs
        </ActionRouterLink>
      </div>
    </div>
  );
}
