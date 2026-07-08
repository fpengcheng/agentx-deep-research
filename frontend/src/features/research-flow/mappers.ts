import type {
  ActiveResearchSession,
  AssistantAction,
  AssistantConversation,
  AssistantEvidenceTarget,
  AssistantMessage,
  Citation,
  CoverageItem,
  DAGTask,
  ProcessEvent,
  ReportDetail,
  ResearchRunDetail,
  ResearchSessionSummary,
  ResearchSessionStartResponse,
  ResearchSessionView,
  ResearchSourceOption,
  ReviewWindow,
  RunArtifact,
  VerificationRunSummary,
} from "./types";

function record(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value)
    ? value as Record<string, unknown>
    : {};
}

function records(value: unknown): Record<string, unknown>[] {
  return Array.isArray(value)
    ? value.filter((item): item is Record<string, unknown> => Boolean(item) && typeof item === "object" && !Array.isArray(item))
    : [];
}

function actionRecords(value: unknown): Record<string, unknown>[] {
  if (Array.isArray(value)) return records(value);
  const single = record(value);
  return Object.keys(single).length ? [single] : [];
}

function snakeCase(value: string): string {
  return value
    .replace(/([a-z0-9])([A-Z])/g, "$1_$2")
    .replace(/[-\s]+/g, "_")
    .toLowerCase();
}

function stringValue(value: unknown, fallback = ""): string {
  return value === null || value === undefined ? fallback : String(value);
}

function numberValue(value: unknown, fallback = 0): number {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : fallback;
}

function stringList(value: unknown): string[] {
  return Array.isArray(value) ? value.map((item) => String(item)) : [];
}

function actionText(
  payload: Record<string, unknown>,
  keys: string[],
  fallback = "",
) {
  for (const key of keys) {
    const value = payload[key];
    if (value !== null && value !== undefined && String(value).trim()) {
      return String(value);
    }
  }
  return fallback;
}

export function mapResearchSessionStartResponse(raw: unknown): ResearchSessionStartResponse {
  const data = record(raw);
  return {
    researchSessionId: stringValue(data.research_session_id),
    status: stringValue(data.status),
  };
}

export function mapResearchSourceOption(raw: unknown): ResearchSourceOption {
  const data = record(raw);
  const id = stringValue(data.workspace_source_id || data.workspaceSourceId);
  const ingestionStatus = stringValue(data.ingestion_status || data.ingestionStatus);
  const status = stringValue(data.status || ingestionStatus, "pending");
  return {
    id,
    title: stringValue(data.display_name || data.displayName || data.title || id, "Untitled source"),
    sourceType: stringValue(data.source_type || data.sourceType, "source"),
    chunkCount: numberValue(data.chunk_count ?? data.chunkCount),
    ready: status === "ready" || ingestionStatus === "ready",
  };
}

export function mapResearchSourceOptions(raw: unknown): ResearchSourceOption[] {
  const data = record(raw);
  return records(data.sources)
    .map(mapResearchSourceOption)
    .filter((source) => source.id);
}

export function mapActiveResearchSession(raw: unknown): ActiveResearchSession {
  const data = record(raw);
  return {
    researchSessionId: stringValue(data.research_session_id || data.researchSessionId),
  };
}

export function mapResearchSessionSummary(raw: unknown): ResearchSessionSummary {
  const data = record(raw);
  return {
    researchSessionId: stringValue(data.research_session_id || data.researchSessionId),
    workspaceId: stringValue(data.workspace_id || data.workspaceId),
    question: stringValue(data.question),
    title: stringValue(data.title),
    status: stringValue(data.status),
    currentStage: stringValue(data.current_stage || data.currentStage),
    createdAt: stringValue(data.created_at || data.createdAt),
    completedAt: stringValue(data.completed_at || data.completedAt) || null,
    researchRunId: stringValue(data.research_run_id || data.researchRunId),
    reportVersionId: stringValue(data.report_version_id || data.reportVersionId),
  };
}

export function mapResearchSessionSummaries(raw: unknown): ResearchSessionSummary[] {
  return records(record(raw).items).map(mapResearchSessionSummary);
}

export function mapReviewWindow(raw: unknown): ReviewWindow {
  const data = record(raw);
  return {
    deadlineAt: stringValue(data.deadline_at || data.deadlineAt) || null,
    remainingSeconds: data.remaining_seconds === null || data.remaining_seconds === undefined
      ? null
      : numberValue(data.remaining_seconds),
    autoConfirm: Boolean(data.auto_confirm ?? data.autoConfirm),
  };
}

export function mapCoverageItem(raw: unknown): CoverageItem {
  const data = record(raw);
  const id = stringValue(data.coverage_item_id || data.item_id || data.coverageItemId || data.itemKey);
  return {
    coverageItemId: id,
    itemKey: stringValue(data.item_key || data.itemKey || id),
    title: stringValue(data.title),
    description: stringValue(data.description),
    priority: stringValue(data.priority, "medium"),
    category: stringValue(data.category, "background"),
    status: stringValue(data.status, "pending"),
    evidenceCount: numberValue(data.evidence_count ?? data.evidenceCount),
    acceptanceCriteria: stringList(data.acceptance_criteria || data.acceptanceCriteria),
    requiredSourceFamilies: stringList(data.required_source_families || data.requiredSourceFamilies),
    minimumEvidenceCount: numberValue(data.minimum_evidence_count ?? data.minimumEvidenceCount, 1),
    dependencies: stringList(data.dependencies),
    relatedKeyQuestionKeys: stringList(data.related_key_question_keys || data.relatedKeyQuestionKeys),
    expectedOutput: stringValue(data.expected_output || data.expectedOutput),
    notes: stringValue(data.notes),
    displayOrder: numberValue(data.display_order ?? data.displayOrder),
  };
}

export function mapDAGTask(raw: unknown): DAGTask {
  const data = record(raw);
  const taskId = stringValue(data.task_id || data.taskId);
  return {
    taskId,
    title: stringValue(data.title),
    description: stringValue(data.description),
    expectedOutput: stringValue(data.expected_output || data.expectedOutput),
    taskType: stringValue(data.task_type || data.taskType, "research"),
    priority: stringValue(data.priority, "medium"),
    status: stringValue(data.status, "pending"),
    dependsOn: stringList(data.depends_on || data.dependsOn),
    coverageIds: stringList(data.coverage_ids || data.coverageIds),
  };
}

export function mapProcessEvent(raw: unknown): ProcessEvent {
  const data = record(raw);
  return {
    eventId: stringValue(data.event_id || data.eventId),
    eventType: stringValue(data.event_type || data.eventType, "event"),
    createdAt: stringValue(data.created_at || data.createdAt),
    message: stringValue(data.message),
    severity: stringValue(data.severity, "info"),
    source: stringValue(data.source, "flow"),
    stage: stringValue(data.stage),
    payload: record(data.payload),
  };
}

export function mapRunArtifact(raw: unknown): RunArtifact {
  const data = record(raw);
  return {
    artifactId: stringValue(data.artifact_id || data.artifactId),
    artifactType: stringValue(data.artifact_type || data.artifactType),
  };
}

export function mapResearchRunDetail(raw: unknown): ResearchRunDetail {
  const data = record(raw);
  const evidenceSummary = record(data.evidence_summary || data.evidenceSummary);
  return {
    coverageItems: records(data.coverage_items || data.coverageItems).map(mapCoverageItem),
    taskItems: records(data.task_items || data.taskItems).map(mapDAGTask),
    events: records(data.events).map(mapProcessEvent),
    artifacts: records(data.artifacts).map(mapRunArtifact),
    evidenceTotal: numberValue(evidenceSummary.total),
  };
}

export function mapCitation(raw: unknown): Citation {
  const data = record(raw);
  const marker = stringValue(data.marker || data.citation_key || data.citationKey);
  return {
    marker,
    citationKey: stringValue(
      data.global_evidence_ref
      || data.globalEvidenceRef
      || data.citation_key
      || data.citationKey
      || data.key
      || data.id
      || marker,
    ),
  };
}

export function mapVerificationRun(raw: unknown): VerificationRunSummary {
  const data = record(raw);
  return {
    verificationRunId: stringValue(data.verification_run_id || data.verificationRunId),
    status: stringValue(data.status),
    verifierMode: stringValue(data.verifier_mode || data.verifierMode, "verifier"),
    findingCount: numberValue(data.finding_count ?? data.findingCount),
  };
}

export function mapReportDetail(raw: unknown): ReportDetail {
  const data = record(raw);
  const reportVersion = record(data.report_version || data.reportVersion);
  const citationMap = record(data.citation_map || data.citationMap);
  const coverageSummary = record(data.coverage_summary || data.coverageSummary);
  const evidenceSummary = record(data.evidence_summary || data.evidenceSummary);
  const citations = records(citationMap.citations).map(mapCitation);
  return {
    reportStatus: stringValue(reportVersion.status),
    finalReport: stringValue(data.final_report || data.finalReport),
    citationCount: numberValue(citationMap.citation_count ?? citationMap.citationCount, citations.length),
    citations,
    coverageTotal: numberValue(coverageSummary.total),
    coverageCovered: numberValue(coverageSummary.covered),
    coverageWeak: numberValue(coverageSummary.weak),
    coverageMissing: numberValue(coverageSummary.missing),
    coveragePending: numberValue(coverageSummary.pending),
    evidenceTotal: numberValue(evidenceSummary.total),
    verificationRuns: records(data.verification_runs || data.verificationRuns).map(mapVerificationRun),
    followupContexts: records(data.followup_contexts || data.followupContexts),
  };
}

export function mapResearchSession(raw: unknown): ResearchSessionView {
  const data = record(raw);
  const coveragePlan = record(data.coverage_plan || data.coveragePlan);
  const dagPlan = record(data.dag_plan || data.dagPlan);
  const researchRun = record(data.research_run || data.researchRun);
  const report = record(data.report);
  const assistant = record(data.assistant);
  return {
    researchSessionId: stringValue(data.research_session_id || data.researchSessionId),
    workspaceId: stringValue(data.workspace_id || data.workspaceId),
    question: stringValue(data.question),
    status: stringValue(data.status),
    currentStage: stringValue(data.current_stage || data.currentStage),
    sourceScopeMode: stringValue(data.source_scope_mode || data.sourceScopeMode, "all_ready"),
    selectedWorkspaceSourceIds: stringList(data.selected_workspace_source_ids || data.selectedWorkspaceSourceIds),
    allowExternalSearch: Boolean(data.allow_external_search ?? data.allowExternalSearch),
    autoConfirmCoveragePlan: Boolean(data.auto_confirm_coverage_plan ?? data.autoConfirmCoveragePlan),
    autoConfirmDagPlan: Boolean(data.auto_confirm_dag_plan ?? data.autoConfirmDagPlan),
    coveragePlanId: stringValue(data.coverage_plan_id || data.coveragePlanId),
    coveragePlanGenerationMethod: stringValue(coveragePlan.generation_method || coveragePlan.generationMethod),
    coveragePlanGenerationMetadata: record(coveragePlan.generation_metadata || coveragePlan.generationMetadata),
    dagPlanId: stringValue(data.dag_plan_id || data.dagPlanId),
    researchRunId: stringValue(data.research_run_id || data.researchRunId),
    reportVersionId: stringValue(data.report_version_id || data.reportVersionId),
    verificationId: stringValue(data.verification_id || data.verificationId),
    failedStage: stringValue(data.failed_stage || data.failedStage, "unknown"),
    errorCode: stringValue(data.error_code || data.errorCode),
    errorMessage: stringValue(data.error_message || data.errorMessage, "Unknown error"),
    retryable: Boolean(data.retryable),
    assistantConversationId: stringValue(
      assistant.conversation_id
      || assistant.conversationId
      || data.assistant_conversation_id
      || data.assistantConversationId,
    ),
    review: mapReviewWindow(data.review),
    coverageItems: records(coveragePlan.items).map(mapCoverageItem),
    dagTasks: records(dagPlan.tasks).map(mapDAGTask),
    researchRun: {
      status: stringValue(researchRun.status),
    },
    researchRunDetail: mapResearchRunDetail(data.research_run_detail || data.researchRunDetail),
    reportStatus: stringValue(report.status),
    reportDetail: mapReportDetail(data.report_detail || data.reportDetail),
    events: records(data.events).map(mapProcessEvent),
    errors: records(data.errors).map(mapProcessEvent),
  };
}

export function mapAssistantMessage(raw: unknown): AssistantMessage {
  const data = record(raw);
  const metadata = record(data.model_metadata || data.modelMetadata);
  const suggestedActions = [
    ...actionRecords(data.suggested_action || data.suggestedAction),
    ...actionRecords(data.suggested_actions || data.suggestedActions),
    ...actionRecords(metadata.suggested_action || metadata.suggestedAction),
    ...actionRecords(metadata.suggested_actions || metadata.suggestedActions),
  ].map(mapAssistantAction);
  return {
    messageId: stringValue(data.message_id || data.messageId),
    role: stringValue(data.role),
    content: stringValue(data.content),
    createdAt: stringValue(data.created_at || data.createdAt),
    modelMetadata: metadata,
    contextRefs: records(data.context_refs || data.contextRefs),
    citations: records(data.citations),
    suggestedActions,
  };
}

export function mapAssistantAction(raw: unknown): AssistantAction {
  const data = record(raw);
  const actionType = snakeCase(stringValue(
    data.action_type
    || data.actionType
    || data.type,
  ));
  return {
    actionType,
    label: stringValue(data.label, actionType.replace(/_/g, " ") || "Action"),
    payload: record(data.payload),
  };
}

export function mapAssistantConversation(raw: unknown): AssistantConversation {
  const data = record(raw);
  return {
    conversationId: stringValue(data.conversation_id || data.conversationId),
    messages: records(data.messages).map(mapAssistantMessage),
  };
}

export function mapAssistantActionToCoverageItem(
  action: AssistantAction,
  index: number,
): CoverageItem {
  const payload = action.payload;
  const itemKey = actionText(
    payload,
    ["item_key", "itemKey", "coverage_item_id", "coverageItemId"],
    `assistant_cov_${index + 1}`,
  );
  return {
    coverageItemId: actionText(payload, ["coverage_item_id", "coverageItemId"], itemKey),
    itemKey,
    title: actionText(payload, ["title"], `Assistant coverage ${index + 1}`),
    description: actionText(payload, ["description", "body"], ""),
    priority: actionText(payload, ["priority"], "required"),
    category: actionText(payload, ["category"], "assistant"),
    status: actionText(payload, ["status"], "pending"),
    evidenceCount: numberValue(payload.evidence_count ?? payload.evidenceCount),
    acceptanceCriteria: stringList(payload.acceptance_criteria || payload.acceptanceCriteria),
    requiredSourceFamilies: stringList(payload.required_source_families || payload.requiredSourceFamilies),
    minimumEvidenceCount: numberValue(payload.minimum_evidence_count ?? payload.minimumEvidenceCount, 1),
    dependencies: stringList(payload.dependencies),
    relatedKeyQuestionKeys: stringList(payload.related_key_question_keys || payload.relatedKeyQuestionKeys),
    expectedOutput: actionText(payload, ["expected_output", "expectedOutput"], ""),
    notes: actionText(payload, ["notes"], ""),
    displayOrder: index,
  };
}

export function mapAssistantActionToDAGTask(
  action: AssistantAction,
  index: number,
): DAGTask {
  const payload = action.payload;
  const taskId = actionText(payload, ["task_id", "taskId"], `T_ASSIST_${index + 1}`);
  return {
    taskId,
    title: actionText(payload, ["title"], `Assistant task ${index + 1}`),
    description: actionText(payload, ["description", "body"], ""),
    expectedOutput: actionText(payload, ["expected_output", "expectedOutput"], ""),
    taskType: actionText(payload, ["task_type", "taskType"], "research"),
    priority: actionText(payload, ["priority"], "medium"),
    status: actionText(payload, ["status"], "pending"),
    dependsOn: stringList(payload.depends_on || payload.dependsOn),
    coverageIds: stringList(payload.coverage_ids || payload.coverageIds),
  };
}

export function mapAssistantActionToEvidenceTarget(
  action: AssistantAction,
  reportVersionId: string,
): AssistantEvidenceTarget | null {
  const payload = action.payload;
  const ref = actionText(payload, ["global_evidence_ref", "globalEvidenceRef", "ref"]);
  if (ref) return { kind: "global_evidence_ref", ref };

  const citationKey = actionText(payload, ["citation_key", "citationKey", "marker"]);
  const actionReportId = actionText(payload, ["report_version_id", "reportVersionId"], reportVersionId);
  if (citationKey && actionReportId) {
    return { kind: "report_citation", reportVersionId: actionReportId, citationKey };
  }

  const citationId = actionText(payload, ["citation_id", "citationId", "message_citation_id", "messageCitationId"]);
  if (citationId) return { kind: "message_citation", citationId };

  const findingId = actionText(payload, ["finding_id", "findingId"]);
  if (findingId) return { kind: "verification_finding", findingId };

  return null;
}
