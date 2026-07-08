import { useParams } from "react-router-dom";
import { useRetryVerification, useVerificationDetail } from "@/features/verifier/api";
import { LoadingState } from "@/shared/ui/LoadingState";
import { ErrorState } from "@/shared/ui/ErrorState";
import { AuditPanel } from "@/shared/ui/AuditPanel";
import { ProcessStatusBadge, RetryAction } from "@/shared/ui/ProcessStatus";
import { ActionRouterLink, MetricCard } from "@/shared/ui/Primitives";
import { PageHeader } from "@/shared/ui/PageHeader";
import { useEvidenceDrawer } from "@/widgets/EvidenceDrawer";
import {
  VerificationFindingsPanel,
  VerificationLineagePanel,
  VerificationSummaryPanel,
} from "@/features/verifier/components/VerificationDetailPanels";
import { FileText, FlaskConical, ShieldCheck } from "lucide-react";

export function VerificationDetailPage() {
  const { workspaceId, verificationRunId } = useParams();
  const { openEvidence } = useEvidenceDrawer();
  const query = useVerificationDetail(workspaceId, verificationRunId);
  const retryVerification = useRetryVerification(workspaceId, verificationRunId);
  if (query.isLoading) return <LoadingState label="Loading verification..." />;
  if (query.isError) return <ErrorState error={query.error} />;
  const data = query.data as Record<string, unknown> | undefined;
  const run = (data?.verification_run ?? {}) as Record<string, unknown>;
  const findings = (data?.findings ?? []) as Record<string, unknown>[];
  const audit = (data?.audit ?? {}) as Record<string, Record<string, unknown> | undefined>;
  const reportVersionId = String(run.report_version_id ?? "");
  const sessionId = String(run.research_session_id ?? "");
  const rootRunId = String(run.root_run_id ?? "");
  const status = String(run.status ?? "");
  const findingCount = findings.length;
  const errorCount = findings.filter((finding) => String(finding.severity ?? "").toLowerCase() === "error").length;
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <PageHeader
          eyebrow="Workspace Console"
          title="Verification Detail"
          description="Inspect verifier status, findings, lineage, and linked report evidence."
        />
        <div className="flex flex-wrap gap-2">
          {status === "failed" ? (
            <RetryAction
              onClick={() => retryVerification.mutate()}
              disabled={retryVerification.isPending}
              label={retryVerification.isPending ? "Retrying verifier..." : "Retry verifier"}
            />
          ) : null}
          {sessionId ? (
            <ActionRouterLink
              variant="primary"
              icon={FlaskConical}
              to={`/workspaces/${workspaceId}/research/${sessionId}`}
            >
              Open Research Flow
            </ActionRouterLink>
          ) : rootRunId ? (
            <ActionRouterLink
              variant="primary"
              icon={FlaskConical}
              to={`/workspaces/${workspaceId}/runs/${rootRunId}`}
            >
              Open Root Run
            </ActionRouterLink>
          ) : null}
          {reportVersionId ? (
            <ActionRouterLink
              icon={FileText}
              to={`/workspaces/${workspaceId}/reports/${reportVersionId}`}
            >
              View Report
            </ActionRouterLink>
          ) : null}
        </div>
      </div>
      <div className="agentx-panel flex flex-wrap items-center gap-2 px-4 py-3">
        <ProcessStatusBadge status={status} />
        <span className="break-all font-mono text-xs text-[var(--agentx-ink-muted)]">{String(run.verification_run_id)}</span>
      </div>
      <div className="grid gap-3 sm:grid-cols-3">
        <MetricCard label="Findings" value={findingCount} icon={ShieldCheck} tone={findingCount > 0 ? "warning" : "success"} />
        <MetricCard label="Errors" value={errorCount} icon={ShieldCheck} tone={errorCount > 0 ? "danger" : "neutral"} />
        <MetricCard label="Mode" value={String(run.verifier_mode ?? "-")} icon={ShieldCheck} detail="verifier route" />
      </div>
      {retryVerification.isError ? (
        <div className="rounded-md border border-[var(--agentx-danger)] bg-[var(--agentx-danger-soft)] px-4 py-3 text-sm text-[var(--agentx-danger)]">
          Retry verifier failed: {(retryVerification.error as Error)?.message || "Unknown error"}
        </div>
      ) : null}

      <VerificationSummaryPanel run={run} findings={findings} />
      <VerificationLineagePanel workspaceId={workspaceId} run={run} />
      <VerificationFindingsPanel
        workspaceId={workspaceId}
        findings={findings}
        onOpenEvidence={(findingId) => {
          if (!workspaceId) return;
          openEvidence(workspaceId, {
            kind: "verification_finding",
            findingId,
          });
        }}
      />

      <AuditPanel audit={audit} title="Verification Audit" />
    </div>
  );
}
