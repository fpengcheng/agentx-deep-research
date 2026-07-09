import { Link, useNavigate, useParams } from "react-router-dom";
import { useState } from "react";
import { ClipboardCheck, Database, FileText, Quote, ShieldCheck } from "lucide-react";
import { ReportFollowupPanel } from "@/features/reports/ReportFollowupPanel";
import { useReportCoverage, useReportEvidence } from "@/features/reports/api";
import { useCreateReportVerification, useMaterializeReportVersion } from "@/features/reports/mutations";
import { useCreateCoverageRerun } from "@/features/research-runs/mutations";
import { useReportVersionDetail } from "@/features/ui-read-models/api";
import { AuditPanel } from "@/shared/ui/AuditPanel";
import { ErrorState } from "@/shared/ui/ErrorState";
import { LoadingState } from "@/shared/ui/LoadingState";
import { MarkdownContent } from "@/shared/markdown/MarkdownContent";
import { ProcessStatusBadge } from "@/shared/ui/ProcessStatus";
import { ActionButton, ActionRouterLink, MetricCard, SectionCard } from "@/shared/ui/Primitives";
import { PageHeader } from "@/shared/ui/PageHeader";
import { useEvidenceDrawer } from "@/widgets/EvidenceDrawer";

function metricValue(obj: Record<string, unknown> | null | undefined, key: string) {
  const value = obj?.[key];
  return typeof value === "number" ? value : Number(value ?? 0);
}

function MetricTile({ label, value, helper }: { label: string; value: number; helper?: string }) {
  return (
    <div className="rounded-[8px] border border-[var(--agentx-border)] bg-[var(--agentx-surface)] p-4 shadow-[var(--agentx-shadow-tight)]">
      <div className="text-sm text-[var(--agentx-ink-muted)]">{label}</div>
      <div className="mt-2 font-mono text-2xl font-semibold tracking-tight text-[var(--agentx-ink)]">{value}</div>
      {helper ? <div className="mt-1 text-xs text-[var(--agentx-ink-muted)]">{helper}</div> : null}
    </div>
  );
}

function TextTile({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-[8px] border border-[var(--agentx-border)] bg-[var(--agentx-surface)] p-4 shadow-[var(--agentx-shadow-tight)]">
      <div className="text-sm text-[var(--agentx-ink-muted)]">{label}</div>
      <div className="mt-2 truncate text-sm font-semibold text-[var(--agentx-ink)]" title={value}>{value}</div>
    </div>
  );
}

function labelize(value: unknown) {
  return String(value ?? "")
    .replace(/_/g, " ")
    .replace(/\b\w/g, (char) => char.toUpperCase());
}

function CitationInspector({
  workspaceId,
  reportVersionId,
  citations,
  openEvidence,
}: {
  workspaceId: string | undefined;
  reportVersionId: string | undefined;
  citations: Record<string, unknown>[];
  openEvidence: ReturnType<typeof useEvidenceDrawer>["openEvidence"];
}) {
  if (citations.length === 0) {
    return (
      <div className="rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-3 py-3 text-sm text-[var(--agentx-ink-muted)]">
        No citation markers are available for this report version.
      </div>
    );
  }

  return (
      <div className="flex flex-wrap gap-2">
      {citations.slice(0, 32).map((citation, index) => {
        const citationKey = String(
          citation.citation_key
          ?? citation.citationKey
          ?? citation.key
          ?? citation.marker
          ?? citation.global_evidence_ref
          ?? index + 1,
        );
        return (
          <button
            key={`${citationKey}-${index}`}
            type="button"
            onClick={() => workspaceId && reportVersionId && openEvidence(workspaceId, {
              kind: "report_citation",
              reportVersionId,
              citationKey,
            })}
            className="inline-flex min-h-8 cursor-pointer items-center rounded-md border border-[var(--agentx-data)] bg-[var(--agentx-data-soft)] px-2.5 py-1 text-xs font-medium text-[var(--agentx-data)] hover:bg-[var(--agentx-surface)]"
          >
            {String(citation.marker ?? citationKey)}
          </button>
        );
      })}
    </div>
  );
}

function VerifierInspector({
  workspaceId,
  verificationRuns,
}: {
  workspaceId: string | undefined;
  verificationRuns: Record<string, unknown>[];
}) {
  if (verificationRuns.length === 0) {
    return (
      <div className="rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-3 py-3 text-sm text-[var(--agentx-ink-muted)]">
        No verification run is linked to this report yet.
      </div>
    );
  }

  return (
    <div className="divide-y divide-[var(--agentx-border)] rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface)]">
      {verificationRuns.slice(0, 5).map((verification) => (
        <div key={String(verification.verification_run_id)} className="flex items-center justify-between gap-3 px-3 py-2 text-sm">
          <div className="min-w-0">
            <Link
              className="agentx-link block truncate"
              to={`/workspaces/${workspaceId}/verifications/${String(verification.verification_run_id)}`}
            >
              {String(verification.verifier_mode ?? "verifier")}
            </Link>
            <div className="text-xs text-[var(--agentx-ink-muted)]">{String(verification.finding_count ?? 0)} finding(s)</div>
          </div>
          <ProcessStatusBadge status={String(verification.status ?? "unknown")} />
        </div>
      ))}
    </div>
  );
}

export function ReportVersionPage() {
  const { workspaceId, reportVersionId } = useParams();
  const navigate = useNavigate();
  const { openEvidence } = useEvidenceDrawer();
  const query = useReportVersionDetail(workspaceId, reportVersionId);
  const [reportActionMessage, setReportActionMessage] = useState<string | null>(null);
  const [coverageRerunError, setCoverageRerunError] = useState<string | null>(null);
  const materializeReport = useMaterializeReportVersion(workspaceId, reportVersionId);
  const createVerification = useCreateReportVerification(workspaceId, reportVersionId);

  const data = query.data as Record<string, unknown> | undefined;
  const reportVersion = (data?.report_version ?? {}) as Record<string, unknown>;
  const headerSummary = (data?.header_summary ?? {}) as Record<string, unknown>;
  const finalReport = String(data?.final_report ?? "");
  const citationMap = data?.citation_map as Record<string, unknown> | null;
  const citations = ((citationMap?.citations as Record<string, unknown>[] | undefined) ?? []);
  const citationCount =
    (citationMap?.citation_count as number) ??
    citations.length ??
    0;
  const sourceRuns = ((data?.source_runs ?? []) as Record<string, unknown>[]);
  const verificationRuns = ((data?.verification_runs ?? []) as Record<string, unknown>[]);
  const audit = (data?.audit ?? {}) as Record<string, Record<string, unknown> | undefined>;
  const coverageSummary = (data?.coverage_summary ?? {}) as Record<string, unknown>;
  const evidenceSummary = (data?.evidence_summary ?? {}) as Record<string, unknown>;
  const baselineSnapshot = (data?.baseline_snapshot ?? null) as Record<string, unknown> | null;
  const artifactContract = (data?.artifact_contract ?? null) as Record<string, unknown> | null;
  const claimGraphItems = ((data?.claim_graph_items ?? []) as Record<string, unknown>[]);
  const citationGraphItems = ((data?.citation_graph_items ?? []) as Record<string, unknown>[]);
  const coverageItems = ((data?.coverage_items ?? []) as Record<string, unknown>[]);
  const followupContexts = ((data?.followup_contexts ?? []) as Record<string, unknown>[]);
  const rootRunId = String(
    reportVersion.root_run_id
    ?? sourceRuns[0]?.research_run_id
    ?? "",
  );
  const createCoverageRerun = useCreateCoverageRerun(workspaceId, rootRunId || undefined);
  const coverageWeak = metricValue(coverageSummary, "weak");
  const coverageMissing = metricValue(coverageSummary, "missing");
  const coveragePending = metricValue(coverageSummary, "pending");
  const targetCoverageItems = coverageItems.filter((item) => {
    const status = String(item.status ?? "").toLowerCase();
    const evidenceCount = Number(item.evidence_count ?? item.evidenceCount ?? 0);
    return ["weak", "missing", "pending", "contradicted", "failed"].includes(status) || evidenceCount <= 0;
  });
  const targetCoverageIds = Array.from(new Set(
    targetCoverageItems
      .map((item) => String(item.coverage_item_id ?? item.coverageItemId ?? item.item_key ?? item.itemKey ?? ""))
      .filter(Boolean),
  ));
  const reportStatus = String(reportVersion.status ?? "").toLowerCase();
  const canMaterialize = ["queued", "failed"].includes(reportStatus) || !finalReport;
  const canVerify = reportStatus === "completed" || Boolean(finalReport);
  const canLoadReportComposites = reportStatus === "completed" || Boolean(finalReport);
  const reportCoverageQuery = useReportCoverage(workspaceId, reportVersionId, canLoadReportComposites);
  const reportEvidenceQuery = useReportEvidence(workspaceId, reportVersionId, canLoadReportComposites);
  const reportCoverage = reportCoverageQuery.data as Record<string, unknown> | undefined;
  const reportEvidence = reportEvidenceQuery.data as Record<string, unknown> | undefined;
  const reportEvidenceEntries = Array.isArray(reportEvidence?.entries)
    ? reportEvidence.entries as Record<string, unknown>[]
    : [];
  const supportedClaimCount = claimGraphItems.filter((item) => String(item.support_status ?? "").toLowerCase() === "supported").length;
  const unresolvedClaimCount = claimGraphItems.filter((item) => String(item.resolution_status ?? "").toLowerCase() === "unresolved").length;
  const resolvedCitationCount = citationGraphItems.filter((item) => String(item.resolution_status ?? "").toLowerCase() !== "unresolved").length;

  const runMaterialize = async () => {
    try {
      setReportActionMessage("Materializing report...");
      await materializeReport.mutateAsync();
      setReportActionMessage("Report materialization started.");
    } catch (error) {
      setReportActionMessage((error as Error)?.message || "Materialize report failed");
    }
  };

  const runVerification = async () => {
    try {
      setReportActionMessage("Creating verification run...");
      const result = await createVerification.mutateAsync({ verifierMode: "deterministic_lite" });
      const verificationRunId = String(result.verification_run_id ?? "");
      setReportActionMessage(verificationRunId ? `Created verification ${verificationRunId}` : "Verification created.");
      if (verificationRunId) {
        navigate(`/workspaces/${workspaceId}/verifications/${verificationRunId}`);
      }
    } catch (error) {
      setReportActionMessage((error as Error)?.message || "Create verification failed");
    }
  };

  const startCoverageRerun = async () => {
    if (!rootRunId || targetCoverageIds.length === 0) return;
    setCoverageRerunError(null);
    try {
      const result = await createCoverageRerun.mutateAsync({
        targetCoverageIds,
        reason: "Report coverage repair",
      });
      const childRunId = String(result.child_run_id ?? result.research_run_id ?? "");
      if (childRunId) {
        navigate(`/workspaces/${workspaceId}/runs/${childRunId}`);
      }
    } catch (error) {
      setCoverageRerunError(error instanceof Error ? error.message : "Targeted rerun failed");
    }
  };

  if (query.isLoading) {
    return <LoadingState label="Loading report..." />;
  }

  if (query.isError) {
    return <ErrorState error={query.error} />;
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <PageHeader
          eyebrow="Workspace Console"
          title="Report Version"
          description={String(headerSummary.label ?? "Read the report with citation, coverage, claim, and verifier context.")}
        />
        <div className="flex flex-wrap gap-2">
          {String(reportVersion.research_session_id ?? "") ? (
            <ActionRouterLink
              variant="primary"
              to={`/workspaces/${workspaceId}/research/${String(reportVersion.research_session_id)}`}
            >
              Open Research Flow
            </ActionRouterLink>
          ) : null}
          {canMaterialize ? (
            <ActionButton
              type="button"
              onClick={() => void runMaterialize()}
              disabled={materializeReport.isPending}
              variant="secondary"
            >
              {materializeReport.isPending ? "Materializing..." : "Materialize Report"}
            </ActionButton>
          ) : null}
          {canVerify ? (
            <ActionButton
              type="button"
              onClick={() => void runVerification()}
              disabled={createVerification.isPending}
              variant="success"
            >
              {createVerification.isPending ? "Creating..." : "Run Verification"}
            </ActionButton>
          ) : null}
        </div>
      </div>

      <div className="agentx-panel flex flex-wrap items-center gap-2 px-4 py-3">
        <ProcessStatusBadge status={String(reportVersion.status ?? "unknown")} />
        {headerSummary.depth ? (
          <span className="rounded-md border border-[var(--agentx-data)] bg-[var(--agentx-data-soft)] px-2 py-1 text-xs font-medium text-[var(--agentx-data)]">
            {labelize(headerSummary.depth)}
          </span>
        ) : null}
        {headerSummary.review_mode ? (
          <span className="agentx-chip px-2 py-1">
            {labelize(headerSummary.review_mode)}
          </span>
        ) : null}
        {headerSummary.source_scope ? (
          <span className="agentx-chip px-2 py-1">
            {labelize(headerSummary.source_scope)}
          </span>
        ) : null}
        {headerSummary.max_dag_tasks ? (
          <span className="agentx-chip px-2 py-1">
            {String(headerSummary.max_dag_tasks)} DAG tasks
          </span>
        ) : null}
        {Number(headerSummary.warning_count ?? 0) > 0 ? (
          <span className="rounded-md border border-[var(--agentx-warning)] bg-[var(--agentx-warning-soft)] px-2 py-1 text-xs font-medium text-[var(--agentx-warning)]">
            {String(headerSummary.warning_count)} warning(s)
          </span>
        ) : null}
        <span className="break-all font-mono text-xs text-[var(--agentx-ink-muted)]">
          {String(reportVersion.report_version_id ?? reportVersionId)}
        </span>
      </div>

      {reportActionMessage ? (
        <div className="rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface)] px-4 py-3 text-sm text-[var(--agentx-ink-muted)]">
          {reportActionMessage}
        </div>
      ) : null}

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <MetricCard label="Citations" value={citationCount} icon={Quote} detail="report markers" />
        <MetricCard label="Evidence" value={metricValue(evidenceSummary, "total")} icon={Database} detail="evidence refs" />
        <MetricCard
          label="Coverage"
          value={metricValue(coverageSummary, "covered")}
          icon={ClipboardCheck}
          detail={`${metricValue(coverageSummary, "total")} total`}
        />
        <MetricCard label="Verifier" value={verificationRuns.length} icon={ShieldCheck} detail="linked audits" />
      </div>

      <SectionCard
        title="Report Reader"
        description="Read the report while keeping citation and verification context visible."
        actions={rootRunId ? (
          <Link
            to={`/workspaces/${workspaceId}/runs/${rootRunId}`}
            className="inline-flex min-h-8 items-center gap-2 rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface)] px-2.5 py-1.5 text-xs font-medium text-[var(--agentx-ink-muted)] hover:bg-[var(--agentx-surface-subtle)]"
          >
            Open Root Run
          </Link>
        ) : null}
      >
        <div className="grid min-w-0 gap-0 lg:grid-cols-[minmax(0,1fr)_360px]">
          <article className="prose prose-sm min-w-0 max-w-none overflow-hidden break-words border-b border-[var(--agentx-border)] p-5 [overflow-wrap:anywhere] lg:border-b-0 lg:border-r">
            {finalReport ? (
              <MarkdownContent>{finalReport}</MarkdownContent>
            ) : (
              <p className="text-[var(--agentx-ink-muted)]">No final report content available.</p>
            )}
          </article>
          <aside className="min-w-0 space-y-5 bg-[var(--agentx-surface-subtle)] p-4">
            <div>
              <div className="flex items-center gap-2 text-sm font-semibold text-[var(--agentx-ink)]">
                <Quote className="h-4 w-4 text-[var(--agentx-data)]" />
                Citation Inspector
              </div>
              <p className="mt-1 text-xs text-[var(--agentx-ink-muted)]">
                Click a marker to open the evidence drawer for the report citation.
              </p>
              <div className="mt-3">
                <CitationInspector
                  workspaceId={workspaceId}
                  reportVersionId={reportVersionId}
                  citations={citations}
                  openEvidence={openEvidence}
                />
              </div>
            </div>
            <div>
              <div className="flex items-center gap-2 text-sm font-semibold text-[var(--agentx-ink)]">
                <ShieldCheck className="h-4 w-4 text-[var(--agentx-accent)]" />
                Verification
              </div>
              <p className="mt-1 text-xs text-[var(--agentx-ink-muted)]">
                Linked verifier runs and finding counts for this report version.
              </p>
              <div className="mt-3">
                <VerifierInspector workspaceId={workspaceId} verificationRuns={verificationRuns} />
              </div>
            </div>
            <div>
              <div className="flex items-center gap-2 text-sm font-semibold text-[var(--agentx-ink)]">
                <FileText className="h-4 w-4 text-[var(--agentx-ink-muted)]" />
                Report Identity
              </div>
              <dl className="mt-3 space-y-2 text-xs">
                <div>
                  <dt className="text-[var(--agentx-ink-muted)]">Version</dt>
                  <dd className="font-medium text-[var(--agentx-ink)]">{String(reportVersion.version_number ?? "-")}</dd>
                </div>
                <div>
                  <dt className="text-[var(--agentx-ink-muted)]">Checksum</dt>
                  <dd className="break-all font-mono text-[var(--agentx-ink)]">{String(reportVersion.source_set_checksum ?? "-")}</dd>
                </div>
                <div>
                  <dt className="text-[var(--agentx-ink-muted)]">Created</dt>
                  <dd className="text-[var(--agentx-ink)]">{String(reportVersion.created_at ?? "-")}</dd>
                </div>
              </dl>
            </div>
          </aside>
        </div>
      </SectionCard>

      <div className="grid gap-4 lg:grid-cols-2">
        <section className="agentx-panel p-4">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <div className="text-sm font-semibold text-[var(--agentx-ink)]">Report Baseline</div>
              <div className="mt-1 text-xs text-[var(--agentx-ink-muted)]">
                Frozen source, evidence, claim, citation, coverage, and verifier contract for this report version.
              </div>
            </div>
            <span className="agentx-chip px-2 py-0.5">
              {String(baselineSnapshot?.status ?? headerSummary.baseline_status ?? "not built")}
            </span>
          </div>
          {baselineSnapshot ? (
            <div className="mt-4 grid gap-3 sm:grid-cols-4">
              <MetricTile
                label="Run Sources"
                value={metricValue(baselineSnapshot.source_summary as Record<string, unknown>, "run_source_count")}
              />
              <MetricTile
                label="Chunks"
                value={metricValue(baselineSnapshot.evidence_summary as Record<string, unknown>, "chunk_count")}
              />
              <MetricTile
                label="Claims"
                value={metricValue(baselineSnapshot.claim_summary as Record<string, unknown>, "claim_count")}
              />
              <MetricTile
                label="Citations"
                value={metricValue(baselineSnapshot.citation_summary as Record<string, unknown>, "citation_count")}
              />
            </div>
          ) : (
            <div className="mt-4 text-sm text-[var(--agentx-ink-muted)]">No baseline snapshot has been built for this report yet.</div>
          )}
          {Array.isArray(baselineSnapshot?.warnings) && baselineSnapshot.warnings.length > 0 ? (
            <div className="mt-3 rounded border border-[var(--agentx-warning)] bg-[var(--agentx-warning-soft)] px-3 py-2 text-xs text-[var(--agentx-warning)]">
              {baselineSnapshot.warnings.map((warning) => String(warning)).join(" · ")}
            </div>
          ) : null}
        </section>

        <section className="agentx-panel p-4">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <div className="text-sm font-semibold text-[var(--agentx-ink)]">Artifact Contract</div>
              <div className="mt-1 text-xs text-[var(--agentx-ink-muted)]">
                Required AgentX artifacts for the resolved depth/profile.
              </div>
            </div>
            <span className="agentx-chip px-2 py-0.5">
              {String(artifactContract?.status ?? headerSummary.artifact_contract_status ?? "not built")}
            </span>
          </div>
          {artifactContract ? (
            <div className="mt-4 grid gap-3 sm:grid-cols-3">
              <TextTile label="Depth" value={String(artifactContract.depth ?? "unknown")} />
              <TextTile label="RAG" value={String(artifactContract.rag_profile ?? "unknown")} />
              <TextTile label="Red-Blue" value={String(artifactContract.red_blue_mode ?? "off")} />
            </div>
          ) : (
            <div className="mt-4 text-sm text-[var(--agentx-ink-muted)]">No artifact contract has been built for this report yet.</div>
          )}
          {Array.isArray(artifactContract?.warnings) && artifactContract.warnings.length > 0 ? (
            <div className="mt-3 rounded border border-[var(--agentx-warning)] bg-[var(--agentx-warning-soft)] px-3 py-2 text-xs text-[var(--agentx-warning)]">
              {artifactContract.warnings.map((warning) => String(warning)).join(" · ")}
            </div>
          ) : null}
        </section>
      </div>

      <div className="grid min-w-0 gap-4 lg:grid-cols-2">
        <section className="agentx-panel min-w-0">
          <div className="agentx-panel-header flex flex-wrap items-start justify-between gap-3 px-4 py-3">
            <div>
              <div className="text-sm font-semibold text-[var(--agentx-ink)]">Claim Graph</div>
              <div className="mt-1 text-xs text-[var(--agentx-ink-muted)]">
                Report claims resolved to evidence chunks, sources, and verifier status.
              </div>
            </div>
            <span className="agentx-chip px-2 py-0.5">
              {String(headerSummary.claim_graph_status ?? (claimGraphItems.length ? "partial" : "not built"))}
            </span>
          </div>
          <div className="grid gap-3 p-4 sm:grid-cols-3">
            <MetricTile label="Claims" value={claimGraphItems.length} />
            <MetricTile label="Supported" value={supportedClaimCount} />
            <MetricTile label="Unresolved" value={unresolvedClaimCount} />
          </div>
          {claimGraphItems.length > 0 ? (
            <div className="max-h-96 overflow-auto border-t border-[var(--agentx-border)]">
              <table className="agentx-table min-w-[760px] text-left text-sm">
                <thead>
                  <tr>
                    <th className="px-4 py-3">Claim</th>
                    <th className="px-4 py-3">Support</th>
                    <th className="px-4 py-3">Verifier</th>
                    <th className="px-4 py-3">Resolution</th>
                    <th className="px-4 py-3">Chunks</th>
                  </tr>
                </thead>
                <tbody>
                  {claimGraphItems.slice(0, 20).map((claim, index) => (
                    <tr key={`${String(claim.claim_id ?? "claim")}:${index}`}>
                      <td className="max-w-md px-4 py-3">
                        <div className="font-mono text-xs text-[var(--agentx-ink-muted)]">{String(claim.claim_id ?? "-")}</div>
                        <div className="mt-1 line-clamp-2 text-[var(--agentx-ink)] [&_.katex-display]:my-0 [&_p]:my-0">
                          <MarkdownContent autoMath>{String(claim.claim_text ?? "")}</MarkdownContent>
                        </div>
                      </td>
                      <td className="px-4 py-3">{String(claim.support_status ?? "unknown")}</td>
                      <td className="px-4 py-3">{String(claim.verifier_status ?? "not_verified")}</td>
                      <td className="px-4 py-3">
                        <div>{String(claim.resolution_status ?? "unknown")}</div>
                        <div className="text-xs text-[var(--agentx-ink-muted)]">{String(claim.resolution_source ?? "-")}</div>
                      </td>
                      <td className="px-4 py-3">
                        {Array.isArray(claim.supporting_chunk_ids) ? claim.supporting_chunk_ids.length : 0}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="border-t border-[var(--agentx-border)] px-4 py-4 text-sm text-[var(--agentx-ink-muted)]">
              No claim graph has been built for this report yet.
            </div>
          )}
        </section>

        <section className="agentx-panel min-w-0">
          <div className="agentx-panel-header flex flex-wrap items-start justify-between gap-3 px-4 py-3">
            <div>
              <div className="text-sm font-semibold text-[var(--agentx-ink)]">Citation Graph</div>
              <div className="mt-1 text-xs text-[var(--agentx-ink-muted)]">
                Report citation markers mapped to chunks, documents, and run sources when available.
              </div>
            </div>
            <span className="agentx-chip px-2 py-0.5">
              {String(headerSummary.citation_graph_status ?? (citationGraphItems.length ? "partial" : "not built"))}
            </span>
          </div>
          <div className="grid gap-3 p-4 sm:grid-cols-3">
            <MetricTile label="Citations" value={citationGraphItems.length} />
            <MetricTile label="Resolved" value={resolvedCitationCount} />
            <MetricTile label="Unresolved" value={Math.max(citationGraphItems.length - resolvedCitationCount, 0)} />
          </div>
          {citationGraphItems.length > 0 ? (
            <div className="max-h-96 overflow-auto border-t border-[var(--agentx-border)]">
              <table className="agentx-table min-w-[720px] text-left text-sm">
                <thead>
                  <tr>
                    <th className="px-4 py-3">Citation</th>
                    <th className="px-4 py-3">Resolution</th>
                    <th className="px-4 py-3">Chunks</th>
                    <th className="px-4 py-3">Documents</th>
                    <th className="px-4 py-3">Run Sources</th>
                  </tr>
                </thead>
                <tbody>
                  {citationGraphItems.slice(0, 20).map((citation, index) => (
                    <tr key={`${String(citation.citation_key ?? "citation")}:${index}`}>
                      <td className="px-4 py-3">
                        <div className="font-mono text-xs text-[var(--agentx-ink-muted)]">{String(citation.citation_key ?? "-")}</div>
                        <div className="mt-1 text-[var(--agentx-ink)]">{String(citation.marker ?? "")}</div>
                      </td>
                      <td className="px-4 py-3">
                        <div>{String(citation.resolution_status ?? "unknown")}</div>
                        <div className="text-xs text-[var(--agentx-ink-muted)]">{String(citation.resolution_source ?? "-")}</div>
                      </td>
                      <td className="px-4 py-3">{Array.isArray(citation.chunk_ids) ? citation.chunk_ids.length : 0}</td>
                      <td className="px-4 py-3">{Array.isArray(citation.document_ids) ? citation.document_ids.length : 0}</td>
                      <td className="px-4 py-3">{Array.isArray(citation.run_source_ids) ? citation.run_source_ids.length : 0}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="border-t border-[var(--agentx-border)] px-4 py-4 text-sm text-[var(--agentx-ink-muted)]">
              No citation graph has been built for this report yet.
            </div>
          )}
        </section>
      </div>

      {(coverageWeak + coverageMissing + coveragePending > 0 || targetCoverageItems.length > 0) ? (
        <div className="rounded-md border border-[var(--agentx-warning)] bg-[var(--agentx-warning-soft)] p-4">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <div className="text-sm font-semibold text-[var(--agentx-warning)]">Coverage needs attention</div>
              <div className="mt-1 text-xs text-[var(--agentx-warning)]">
                {coverageWeak} weak · {coverageMissing} missing · {coveragePending} pending
              </div>
              {targetCoverageItems.length > 0 ? (
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {targetCoverageItems.slice(0, 8).map((item) => (
                    <span
                      key={String(item.coverage_item_id ?? item.item_key)}
                      className="rounded bg-[var(--agentx-surface)] px-2 py-0.5 text-xs text-[var(--agentx-warning)]"
                    >
                      {String(item.title ?? item.item_key ?? item.coverage_item_id)}
                    </span>
                  ))}
                </div>
              ) : (
                <p className="mt-2 text-xs text-[var(--agentx-warning)]">No coverage item ids were available in this report view yet.</p>
              )}
            </div>
            <div className="flex flex-wrap gap-2">
              <ActionButton
                type="button"
                size="sm"
                variant="secondary"
                onClick={() => void startCoverageRerun()}
                disabled={!rootRunId || targetCoverageIds.length === 0 || createCoverageRerun.isPending}
              >
                {createCoverageRerun.isPending ? "Starting rerun..." : "Start Targeted Rerun"}
              </ActionButton>
              {rootRunId ? (
                <Link
                  to={`/workspaces/${workspaceId}/runs/${rootRunId}`}
                  className="inline-flex min-h-8 items-center rounded-md border border-[var(--agentx-warning)] bg-[var(--agentx-surface)] px-3 py-1.5 text-xs font-medium text-[var(--agentx-warning)] hover:bg-[var(--agentx-warning-soft)]"
                >
                  Open Run Repair
                </Link>
              ) : null}
            </div>
          </div>
          {coverageRerunError ? (
            <div className="mt-3 rounded-md border border-[var(--agentx-danger)] bg-[var(--agentx-danger-soft)] px-3 py-2 text-xs text-[var(--agentx-danger)]">
              {coverageRerunError}
            </div>
          ) : null}
        </div>
      ) : null}

      <AuditPanel audit={audit} title="Report Audit" />

      <section className="grid gap-4 lg:grid-cols-2">
        <div className="agentx-panel">
          <div className="agentx-panel-header px-4 py-3">
            <h2 className="text-sm font-semibold text-[var(--agentx-ink)]">Report Coverage Composite</h2>
            <div className="mt-1 text-xs text-[var(--agentx-ink-muted)]">Persisted report-level coverage, separate from run repair controls.</div>
          </div>
          <div className="p-4">
            {reportCoverageQuery.isLoading ? <div className="text-sm text-[var(--agentx-ink-muted)]">Loading coverage composite...</div> : null}
            {reportCoverage?.unavailable ? (
              <div className="text-sm text-[var(--agentx-ink-muted)]">{String(reportCoverage.message ?? "Coverage composite is not materialized yet.")}</div>
            ) : null}
            {!reportCoverage?.unavailable ? (
              <div className="space-y-3">
                <div className="grid grid-cols-3 gap-3">
                  <MetricTile label="Items" value={Array.isArray(reportCoverage?.items) ? reportCoverage.items.length : 0} />
                  <MetricTile label="Missing" value={metricValue(reportCoverage?.coverage_summary as Record<string, unknown>, "missing")} />
                  <MetricTile label="Weak" value={metricValue(reportCoverage?.coverage_summary as Record<string, unknown>, "weak")} />
                </div>
                {Array.isArray(reportCoverage?.items) && reportCoverage.items.length > 0 ? (
                  <div className="max-h-64 overflow-auto rounded border border-[var(--agentx-border)]">
                    {(reportCoverage.items as Record<string, unknown>[]).slice(0, 20).map((item, index) => (
                      <div key={`${String(item.coverage_item_id ?? item.item_key ?? "coverage")}:${index}`} className="border-b border-[var(--agentx-border)] px-3 py-2 text-sm last:border-b-0">
                        <div className="font-medium text-[var(--agentx-ink)]">{String(item.title ?? item.item_key ?? item.coverage_item_id ?? "Coverage item")}</div>
                        <div className="mt-1 text-xs text-[var(--agentx-ink-muted)]">{String(item.status ?? "-")}</div>
                      </div>
                    ))}
                  </div>
                ) : null}
              </div>
            ) : null}
          </div>
        </div>

        <div className="agentx-panel">
          <div className="agentx-panel-header px-4 py-3">
            <h2 className="text-sm font-semibold text-[var(--agentx-ink)]">Report Evidence Index</h2>
            <div className="mt-1 text-xs text-[var(--agentx-ink-muted)]">Report-level evidence refs used by citations and follow-up.</div>
          </div>
          <div className="p-4">
            {reportEvidenceQuery.isLoading ? <div className="text-sm text-[var(--agentx-ink-muted)]">Loading evidence index...</div> : null}
            {reportEvidence?.unavailable ? (
              <div className="text-sm text-[var(--agentx-ink-muted)]">{String(reportEvidence.message ?? "Evidence index is not materialized yet.")}</div>
            ) : null}
            {!reportEvidence?.unavailable ? (
              <div className="space-y-3">
                <MetricTile label="Evidence Entries" value={Number(reportEvidence?.total_entries ?? reportEvidenceEntries.length)} />
                {reportEvidenceEntries.length > 0 ? (
                  <div className="max-h-64 overflow-auto rounded border border-[var(--agentx-border)]">
                    {reportEvidenceEntries.slice(0, 20).map((entry, index) => {
                      const ref = String(entry.global_ref ?? entry.global_evidence_ref ?? entry.evidence_ref ?? index);
                      return (
                        <button
                          key={`${ref}:${index}`}
                          type="button"
                          onClick={() => workspaceId && openEvidence(workspaceId, { kind: "global_evidence_ref", ref })}
                          className="block w-full border-b border-[var(--agentx-border)] px-3 py-2 text-left text-sm last:border-b-0 hover:bg-[var(--agentx-data-soft)]"
                        >
                          <div className="font-mono text-xs font-semibold text-[var(--agentx-data)]">{ref}</div>
                          <div className="mt-1 line-clamp-2 text-xs text-[var(--agentx-ink-muted)]">{String(entry.source_title ?? entry.title ?? entry.quote_preview ?? "")}</div>
                        </button>
                      );
                    })}
                  </div>
                ) : null}
              </div>
            ) : null}
          </div>
        </div>
      </section>

      {workspaceId && reportVersionId ? (
        <ReportFollowupPanel
          workspaceId={workspaceId}
          reportVersionId={reportVersionId}
          followupContexts={followupContexts}
        />
      ) : null}
    </div>
  );
}
