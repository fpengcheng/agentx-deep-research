import { Link } from "react-router-dom";
import { AlertTriangle, CheckCircle2, FileWarning, ShieldCheck } from "lucide-react";
import { MetricCard, SectionCard } from "@/shared/ui/Primitives";

type VerificationSummaryPanelProps = {
  run: Record<string, unknown>;
  findings: Record<string, unknown>[];
};

type VerificationLineagePanelProps = {
  workspaceId?: string;
  run: Record<string, unknown>;
};

type VerificationFindingsPanelProps = {
  workspaceId?: string;
  findings: Record<string, unknown>[];
  onOpenEvidence: (findingId: string) => void;
};

const severityColor: Record<string, string> = {
  error: "border-[var(--agentx-danger)] bg-[var(--agentx-danger-soft)] text-[var(--agentx-danger)]",
  warning: "border-[var(--agentx-warning)] bg-[var(--agentx-warning-soft)] text-[var(--agentx-warning)]",
  info: "border-[var(--agentx-data)] bg-[var(--agentx-data-soft)] text-[var(--agentx-data)]",
};

export function VerificationSummaryPanel({ run, findings }: VerificationSummaryPanelProps) {
  const errorCount = findings.filter((finding) => String(finding.severity ?? "") === "error").length;
  const warningCount = findings.filter((finding) => String(finding.severity ?? "") === "warning").length;
  const infoCount = findings.filter((finding) => String(finding.severity ?? "info") === "info").length;
  return (
    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-6">
      <MetricCard label="Mode" value={String(run.verifier_mode ?? "?")} icon={ShieldCheck} detail="verifier profile" />
      <MetricCard label="Findings" value={String(run.finding_count ?? findings.length)} icon={FileWarning} detail="total recorded" />
      <MetricCard label="Errors" value={errorCount} icon={AlertTriangle} tone={errorCount > 0 ? "danger" : "success"} detail="blocking issues" />
      <MetricCard label="Warnings" value={warningCount} icon={AlertTriangle} tone={warningCount > 0 ? "warning" : "neutral"} detail="review needed" />
      <MetricCard label="Info" value={infoCount} icon={CheckCircle2} tone="info" detail="diagnostic notes" />
      <MetricCard label="Report" value={String(run.report_status ?? "-")} icon={ShieldCheck} detail={String(run.created_at ?? "").slice(0, 10) || "-"} />
    </div>
  );
}

export function VerificationLineagePanel({ workspaceId, run }: VerificationLineagePanelProps) {
  const reportVersionId = String(run.report_version_id ?? "");
  const sessionId = String(run.research_session_id ?? "");
  const rootRunId = String(run.root_run_id ?? "");
  return (
    <SectionCard
      title="Lineage"
      description="Verification context linked back to the research session, root run, and report version."
    >
      <div className="grid gap-3 p-4 text-sm md:grid-cols-3">
        <LineageLink
          label="Research"
          value={String(run.research_session_question ?? sessionId) || "No research session"}
          to={sessionId ? `/workspaces/${workspaceId}/research/${sessionId}` : undefined}
        />
        <LineageLink
          label="Root Run"
          value={rootRunId || "No root run"}
          to={rootRunId ? `/workspaces/${workspaceId}/runs/${rootRunId}` : undefined}
          mono
        />
        <LineageLink
          label="Report"
          value={reportVersionId || "No report"}
          to={reportVersionId ? `/workspaces/${workspaceId}/reports/${reportVersionId}` : undefined}
          mono
        />
      </div>
    </SectionCard>
  );
}

export function VerificationFindingsPanel({
  workspaceId,
  findings,
  onOpenEvidence,
}: VerificationFindingsPanelProps) {
  return (
    <SectionCard
      title="Findings"
      description="Verifier findings grouped as audit items with subject references and evidence drill-down."
    >
      <div className="space-y-2 p-4">
        {findings.length === 0 ? (
          <p className="py-4 text-center text-sm text-[var(--agentx-ink-muted)]">No findings recorded.</p>
        ) : null}
        {findings.map((finding) => {
          const findingId = String(finding.finding_id);
          const severity = String(finding.severity ?? "info");
          return (
            <div
              key={findingId}
              className={`rounded-md border p-3 text-sm shadow-sm ${severityColor[severity] ?? severityColor.info}`}
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0">
                  <div className="font-medium">
                    {String(finding.finding_type ?? "finding")} · <span className="text-xs uppercase">{severity}</span>
                  </div>
                  <div className="mt-1">{String(finding.message)}</div>
                  <div className="mt-2 text-xs opacity-80">
                    {String(finding.subject_type ?? "subject")}: {String(finding.subject_ref ?? "-")}
                  </div>
                </div>
                {workspaceId ? (
                  <button
                    type="button"
                    className="inline-flex min-h-8 cursor-pointer items-center rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface)] px-2.5 py-1 text-xs font-medium text-[var(--agentx-data)] hover:bg-white"
                    onClick={() => onOpenEvidence(findingId)}
                  >
                    Open Evidence
                  </button>
                ) : null}
              </div>
            </div>
          );
        })}
      </div>
    </SectionCard>
  );
}

function LineageLink({
  label,
  value,
  to,
  mono = false,
}: {
  label: string;
  value: string;
  to?: string;
  mono?: boolean;
}) {
  const valueClass = mono ? "font-mono" : "";
  return (
    <div className="min-w-0">
      <div className="text-xs font-medium uppercase tracking-wide text-[var(--agentx-ink-muted)]">{label}</div>
      {to ? (
        <Link className={`agentx-link mt-1 block truncate ${valueClass}`} to={to}>
          {value}
        </Link>
      ) : (
        <div className={`mt-1 truncate text-[var(--agentx-ink-faint)] ${valueClass}`}>{value}</div>
      )}
    </div>
  );
}
