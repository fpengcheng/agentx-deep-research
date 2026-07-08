export type ResearchSessionStatus =
  | "created"
  | "coverage_plan_generating"
  | "coverage_plan_review"
  | "coverage_plan_confirming"
  | "dag_plan_generating"
  | "dag_plan_review"
  | "dag_plan_confirming"
  | "research_run_starting"
  | "research_running"
  | "research_completed"
  | "report_generating"
  | "report_processing"
  | "completed"
  | "failed"
  | "cancelled"
  | string;

export type CreateResearchSessionInput = {
  question: string;
  depth?: "deep" | "verified_lite" | "verified_standard" | "verified_full";
  review_mode?: "guided" | "auto";
  source_scope?: "workspace_only" | "workspace_web" | "web_for_gaps";
  model_matrix?: {
    base_model: string;
    route_overrides: Record<string, {
      mode: "inherit" | "explicit" | "disabled";
      model?: string | null;
      max_tokens?: number | null;
      temperature?: number | null;
      timeout_seconds?: number | null;
    }>;
  };
  source_scope_mode?: string;
  selected_workspace_source_ids?: string[];
  allow_external_search?: boolean;
};

export type ResearchSourceOption = {
  id: string;
  title: string;
  sourceType: string;
  chunkCount: number;
  ready: boolean;
};

export type ResearchSessionStartResponse = {
  researchSessionId: string;
  status: ResearchSessionStatus;
};

export type ActiveResearchSession = {
  researchSessionId?: string;
};

export type ResearchSessionSummary = {
  researchSessionId: string;
  workspaceId: string;
  question: string;
  title: string;
  status: ResearchSessionStatus;
  currentStage: string;
  createdAt: string;
  completedAt: string | null;
  researchRunId: string;
  reportVersionId: string;
};

export type ReviewWindow = {
  deadlineAt: string | null;
  remainingSeconds: number | null;
  autoConfirm: boolean;
};

export type CoverageItem = {
  coverageItemId: string;
  itemKey: string;
  title: string;
  description: string;
  priority: string;
  category: string;
  status: string;
  evidenceCount: number;
  acceptanceCriteria?: string[];
  requiredSourceFamilies?: string[];
  minimumEvidenceCount?: number;
  dependencies?: string[];
  relatedKeyQuestionKeys?: string[];
  expectedOutput?: string;
  notes?: string;
  displayOrder?: number;
};

export type DAGTask = {
  taskId: string;
  title: string;
  description: string;
  expectedOutput: string;
  taskType: string;
  priority: string;
  status: string;
  dependsOn: string[];
  coverageIds: string[];
};

export type ProcessEvent = {
  eventId: string;
  eventType: string;
  createdAt: string;
  message: string;
  severity: string;
  source: string;
  stage: string;
  payload: Record<string, unknown>;
};

export type RunArtifact = {
  artifactId: string;
  artifactType: string;
};

export type ResearchRunSummary = {
  status: string;
};

export type ResearchRunDetail = {
  coverageItems: CoverageItem[];
  taskItems: DAGTask[];
  events: ProcessEvent[];
  artifacts: RunArtifact[];
  evidenceTotal: number;
};

export type Citation = {
  marker: string;
  citationKey: string;
};

export type VerificationRunSummary = {
  verificationRunId: string;
  status: string;
  verifierMode: string;
  findingCount: number;
};

export type ReportDetail = {
  reportStatus: string;
  finalReport: string;
  citationCount: number;
  citations: Citation[];
  coverageTotal: number;
  coverageCovered: number;
  coverageWeak: number;
  coverageMissing: number;
  coveragePending: number;
  evidenceTotal: number;
  verificationRuns: VerificationRunSummary[];
  followupContexts: Record<string, unknown>[];
};

export type CoverageRerunResponse = {
  childRunId: string;
  childSnapshotId: string;
  childAttemptId: string;
  derivationId: string;
  targetCoverageIds: string[];
};

export type ResearchSessionView = {
  researchSessionId: string;
  workspaceId: string;
  question: string;
  status: ResearchSessionStatus;
  currentStage: string;
  sourceScopeMode: string;
  selectedWorkspaceSourceIds: string[];
  allowExternalSearch: boolean;
  autoConfirmCoveragePlan: boolean;
  autoConfirmDagPlan: boolean;
  coveragePlanId: string;
  coveragePlanGenerationMethod: string;
  coveragePlanGenerationMetadata: Record<string, unknown>;
  dagPlanId: string;
  researchRunId: string;
  reportVersionId: string;
  verificationId: string;
  failedStage: string;
  errorCode: string;
  errorMessage: string;
  retryable: boolean;
  assistantConversationId: string;
  review: ReviewWindow;
  coverageItems: CoverageItem[];
  dagTasks: DAGTask[];
  researchRun: ResearchRunSummary;
  researchRunDetail: ResearchRunDetail;
  reportStatus: string;
  reportDetail: ReportDetail;
  events: ProcessEvent[];
  errors: ProcessEvent[];
};

export type AssistantMessage = {
  messageId: string;
  role: string;
  content: string;
  createdAt: string;
  modelMetadata: Record<string, unknown>;
  contextRefs: Record<string, unknown>[];
  citations: Record<string, unknown>[];
  suggestedActions: AssistantAction[];
};

export type AssistantConversation = {
  conversationId: string;
  messages: AssistantMessage[];
};

export type AssistantAction = {
  actionType: string;
  label: string;
  payload: Record<string, unknown>;
};

export type AssistantEvidenceTarget =
  | { kind: "global_evidence_ref"; ref: string }
  | { kind: "report_citation"; reportVersionId: string; citationKey: string }
  | { kind: "message_citation"; citationId: string }
  | { kind: "verification_finding"; findingId: string };
