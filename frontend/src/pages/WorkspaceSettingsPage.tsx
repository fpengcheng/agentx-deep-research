import { useEffect, useMemo, useState, type ReactNode } from "react";
import { useParams } from "react-router-dom";
import { AlertCircle, CheckCircle2, Database, FileSliders, RotateCcw, Save } from "lucide-react";
import {
  normalizeWorkspaceSettings,
  useUpdateWorkspaceSettings,
  useWorkspaceSettings,
  useWorkspaceSettingsVersions,
  type ModelRouteMode,
  type ResearchDepth,
  type ReviewMode,
  type SourcePolicyName,
  type SourceScope,
  type WorkspaceSettingsPayload,
} from "@/features/workspaces/settings";
import {
  useModelRouteDefaults,
  useResolveModelRoutes,
  useTestAllModels,
  useTestModelRoute,
} from "@/features/model-routes/api";
import { ErrorState } from "@/shared/ui/ErrorState";
import { LoadingState } from "@/shared/ui/LoadingState";
import { ActionButton } from "@/shared/ui/Primitives";
import { PageHeader } from "@/shared/ui/PageHeader";

function cloneSettings(settings: WorkspaceSettingsPayload): WorkspaceSettingsPayload {
  return JSON.parse(JSON.stringify(settings)) as WorkspaceSettingsPayload;
}

function objectRecords(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value)
    ? value as Record<string, unknown>
    : {};
}

function TextField({
  label,
  value,
  onChange,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
}) {
  return (
    <label className="block">
      <span className="agentx-field-label">{label}</span>
      <input
        value={value}
        onChange={(event) => onChange(event.target.value)}
        className="agentx-input mt-1 px-3 py-2 text-sm"
      />
    </label>
  );
}

function NumberField({
  label,
  value,
  min = 0,
  step = 1,
  onChange,
}: {
  label: string;
  value: number;
  min?: number;
  step?: number;
  onChange: (value: number) => void;
}) {
  return (
    <label className="block">
      <span className="agentx-field-label">{label}</span>
      <input
        type="number"
        min={min}
        step={step}
        value={value}
        onChange={(event) => onChange(Number(event.target.value))}
        className="agentx-input mt-1 px-3 py-2 text-sm"
      />
    </label>
  );
}

function SelectField<T extends string>({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: T;
  options: { value: T; label: string }[];
  onChange: (value: T) => void;
}) {
  return (
    <label className="block">
      <span className="agentx-field-label">{label}</span>
      <select
        value={value}
        onChange={(event) => onChange(event.target.value as T)}
        className="agentx-input mt-1 px-3 py-2 text-sm"
      >
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
    </label>
  );
}

function ToggleField({
  label,
  checked,
  onChange,
}: {
  label: string;
  checked: boolean;
  onChange: (value: boolean) => void;
}) {
  return (
    <label className="flex min-h-10 cursor-pointer items-center justify-between gap-3 rounded-[7px] border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-3 py-2 text-sm transition-colors hover:border-[var(--agentx-accent)] hover:bg-[var(--agentx-primary-soft)]">
      <span className="font-medium text-[var(--agentx-ink)]">{label}</span>
      <input
        type="checkbox"
        checked={checked}
        onChange={(event) => onChange(event.target.checked)}
        className="h-4 w-4 rounded border-[var(--agentx-border)] text-[var(--agentx-accent)]"
      />
    </label>
  );
}

function Section({
  title,
  icon,
  children,
  description,
}: {
  title: string;
  icon: ReactNode;
  children: ReactNode;
  description?: string;
}) {
  return (
    <section className="rounded-[8px] border border-[var(--agentx-border)] bg-[var(--agentx-surface)] p-5 shadow-[var(--agentx-shadow)]">
      <div className="mb-4 flex items-start gap-2">
        <span className="rounded-[7px] border border-[var(--agentx-data)] bg-[var(--agentx-data-soft)] p-1.5 text-[var(--agentx-data)]">{icon}</span>
        <div>
          <h2 className="text-sm font-semibold text-[var(--agentx-ink)]">{title}</h2>
          {description ? <p className="mt-1 text-xs leading-5 text-[var(--agentx-ink-muted)]">{description}</p> : null}
        </div>
      </div>
      {children}
    </section>
  );
}

const depthOptions: { value: ResearchDepth; label: string }[] = [
  { value: "deep", label: "Deep" },
  { value: "verified_lite", label: "Verified Lite" },
  { value: "verified_standard", label: "Verified Standard" },
  { value: "verified_full", label: "Verified Full" },
];

const reviewModeOptions: { value: ReviewMode; label: string }[] = [
  { value: "guided", label: "Guided" },
  { value: "auto", label: "Auto" },
];

const sourceScopeOptions: { value: SourceScope; label: string }[] = [
  { value: "workspace_only", label: "Workspace Only" },
  { value: "workspace_web", label: "Workspace + Web" },
  { value: "web_for_gaps", label: "Web For Gaps" },
];

const sourcePolicyOptions: { value: SourcePolicyName; label: string }[] = [
  { value: "auto", label: "Auto" },
  { value: "academic", label: "Academic" },
  { value: "official", label: "Official" },
  { value: "web_research", label: "Web Research" },
  { value: "code", label: "Code" },
];

const routeModeOptions: { value: ModelRouteMode; label: string }[] = [
  { value: "inherit", label: "Inherit" },
  { value: "explicit", label: "Explicit" },
  { value: "disabled", label: "Disabled" },
];

const fallbackModelRouteGroups = [
  "planning",
  "research",
  "writer",
  "verifier",
  "qa",
  "embedding_rerank",
];

export function WorkspaceSettingsPage() {
  const { workspaceId } = useParams();
  const query = useWorkspaceSettings(workspaceId);
  const versionsQuery = useWorkspaceSettingsVersions(workspaceId);
  const modelRoutesQuery = useModelRouteDefaults();
  const resolveModelRoutes = useResolveModelRoutes();
  const testModelRoute = useTestModelRoute();
  const testAllModels = useTestAllModels();
  const updateSettings = useUpdateWorkspaceSettings(workspaceId);
  const [draft, setDraft] = useState<WorkspaceSettingsPayload | null>(null);
  const [jsonDraft, setJsonDraft] = useState("");
  const [jsonError, setJsonError] = useState<string | null>(null);
  const [saveMessage, setSaveMessage] = useState<string | null>(null);

  useEffect(() => {
    if (!query.data?.settings) return;
    const next = cloneSettings(query.data.settings);
    setDraft(next);
    setJsonDraft(JSON.stringify(next, null, 2));
    setJsonError(null);
  }, [query.data?.settings]);

  const isDirty = useMemo(() => {
    if (!draft || !query.data?.settings) return false;
    return JSON.stringify(draft) !== JSON.stringify(query.data.settings);
  }, [draft, query.data?.settings]);

  const updateDraft = (next: WorkspaceSettingsPayload) => {
    setDraft(next);
    setJsonDraft(JSON.stringify(next, null, 2));
    setJsonError(null);
    setSaveMessage(null);
  };

  const patchDraft = (patcher: (settings: WorkspaceSettingsPayload) => void) => {
    if (!draft) return;
    const next = cloneSettings(draft);
    patcher(next);
    updateDraft(next);
  };

  const applyJson = () => {
    try {
      const parsed = JSON.parse(jsonDraft) as unknown;
      updateDraft(normalizeWorkspaceSettings(parsed));
      setJsonError(null);
    } catch (error) {
      setJsonError((error as Error)?.message || "Invalid JSON");
    }
  };

  const resetDraft = () => {
    if (!query.data?.settings) return;
    updateDraft(cloneSettings(query.data.settings));
  };

  const saveDraft = async () => {
    if (!draft) return;
    try {
      setSaveMessage(null);
      await updateSettings.mutateAsync(draft);
      setSaveMessage("Settings saved");
    } catch (error) {
      setSaveMessage((error as Error)?.message || "Settings save failed");
    }
  };

  if (query.isLoading) return <LoadingState label="Loading settings..." />;
  if (query.isError) return <ErrorState error={query.error} />;
  if (!draft || !query.data) return <LoadingState label="Preparing settings..." />;

  const versions = versionsQuery.data ?? [];
  const defaultBaseModel = modelRoutesQuery.data?.defaultBaseModel ?? "deepseek:deepseek-v4-flash";
  const registryModels = (modelRoutesQuery.data?.catalog ?? []).filter((model) => (
    model.configured || model.status === "available"
  ));
  const baseRegistryOptions = registryModels.length > 0
    ? registryModels.map((model) => ({
        value: model.model,
        label: model.provider ? `${model.model} (${model.provider})` : model.model,
      }))
    : [{ value: defaultBaseModel, label: defaultBaseModel }];
  const modelOptions = (currentModel?: string | null, allowEmpty = false) => {
    const options = allowEmpty
      ? [{ value: "", label: "Inherit base model" }, ...baseRegistryOptions]
      : [...baseRegistryOptions];
    const current = currentModel ?? "";
    if (current && !options.some((option) => option.value === current)) {
      options.push({ value: current, label: `${current} (saved)` });
    }
    return options;
  };
  const modelRouteGroups = Object.keys(modelRoutesQuery.data?.groups ?? {});
  const visibleModelRouteGroups = modelRouteGroups.length > 0
    ? modelRouteGroups
    : fallbackModelRouteGroups;
  const resolvedRoutes = objectRecords((resolveModelRoutes.data as Record<string, unknown> | undefined)?.resolved_model_matrix);
  const testAllItems = Array.isArray((testAllModels.data as Record<string, unknown> | undefined)?.items)
    ? (testAllModels.data as Record<string, unknown>).items as Record<string, unknown>[]
    : [];
  const singleTest = testModelRoute.data as Record<string, unknown> | undefined;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <PageHeader
          eyebrow="Workspace Console"
          title="Settings"
          description="Configure research defaults, model routes, QA retrieval, ingestion, and versioned workspace policy."
        />
        <div className="flex flex-wrap gap-2">
          <ActionButton
            type="button"
            icon={RotateCcw}
            variant="secondary"
            onClick={resetDraft}
            disabled={!isDirty || updateSettings.isPending}
          >
            Reset
          </ActionButton>
          <ActionButton
            type="button"
            icon={Save}
            variant="primary"
            onClick={() => void saveDraft()}
            disabled={!isDirty || updateSettings.isPending}
          >
            {updateSettings.isPending ? "Saving..." : "Save Settings"}
          </ActionButton>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2 rounded-[8px] border border-[var(--agentx-border)] bg-[var(--agentx-surface)] px-4 py-3 text-xs text-[var(--agentx-ink-muted)] shadow-[var(--agentx-shadow)]">
        <span className="rounded-[7px] border border-[var(--agentx-data)] bg-[var(--agentx-data-soft)] px-2 py-1 font-medium text-[var(--agentx-data)]">v{query.data.activeVersion}</span>
        <span className="font-mono">{query.data.activeSettingsVersionId.slice(0, 18)}</span>
        {isDirty ? <span className="rounded-[7px] border border-[var(--agentx-warning)] bg-[var(--agentx-warning-soft)] px-2 py-1 font-medium text-[var(--agentx-warning)]">Unsaved changes</span> : null}
      </div>

      {saveMessage ? (
        <div className={`flex items-center gap-2 rounded-md border px-3 py-2 text-sm ${
          saveMessage === "Settings saved"
            ? "border-[var(--agentx-accent)] bg-[var(--agentx-accent-soft)] text-[var(--agentx-accent)]"
            : "border-[var(--agentx-danger)] bg-[var(--agentx-danger-soft)] text-[var(--agentx-danger)]"
        }`}>
          {saveMessage === "Settings saved" ? <CheckCircle2 className="h-4 w-4" /> : <AlertCircle className="h-4 w-4" />}
          {saveMessage}
        </div>
      ) : null}

      <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_360px]">
        <div className="space-y-5">
          <Section title="Research Defaults" description="Default controls applied when starting new research from the workspace." icon={<FileSliders className="h-4 w-4" />}>
            <div className="grid gap-3 md:grid-cols-3">
              <SelectField
                label="Depth"
                value={draft.research_defaults.depth}
                options={depthOptions}
                onChange={(value) => patchDraft((settings) => { settings.research_defaults.depth = value; })}
              />
              <SelectField
                label="Review mode"
                value={draft.research_defaults.review_mode}
                options={reviewModeOptions}
                onChange={(value) => patchDraft((settings) => { settings.research_defaults.review_mode = value; })}
              />
              <SelectField
                label="Source scope"
                value={draft.research_defaults.source_scope}
                options={sourceScopeOptions}
                onChange={(value) => patchDraft((settings) => { settings.research_defaults.source_scope = value; })}
              />
              <SelectField
                label="Source policy"
                value={draft.research_defaults.source_policy_name}
                options={sourcePolicyOptions}
                onChange={(value) => patchDraft((settings) => { settings.research_defaults.source_policy_name = value; })}
              />
              <div className="md:col-span-3">
                <SelectField
                  label="Base model"
                  value={draft.research_defaults.model_matrix.base_model}
                  options={modelOptions(draft.research_defaults.model_matrix.base_model)}
                  onChange={(value) => patchDraft((settings) => { settings.research_defaults.model_matrix.base_model = value; })}
                />
              </div>
            </div>
          </Section>

          <Section title="Model Matrix" description="Route-specific model overrides for planning, research, writer, verifier, QA, and retrieval stages." icon={<FileSliders className="h-4 w-4" />}>
            <div className="grid gap-3 lg:grid-cols-2">
              {modelRouteGroups.map((route) => {
                const override = draft.research_defaults.model_matrix.route_overrides[route] ?? {
                  mode: "inherit" as ModelRouteMode,
                  model: null,
                };
                return (
                  <div key={route} className="rounded-[8px] border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] p-3">
                    <div className="mb-3 text-xs font-semibold uppercase text-[var(--agentx-ink-faint)]">
                      {route.replace(/_/g, " ")}
                    </div>
                    <div className="grid gap-3 sm:grid-cols-[132px_minmax(0,1fr)]">
                      <SelectField
                        label="Mode"
                        value={override.mode}
                        options={routeModeOptions}
                        onChange={(value) => patchDraft((settings) => {
                          const current = settings.research_defaults.model_matrix.route_overrides[route] ?? {};
                          settings.research_defaults.model_matrix.route_overrides[route] = {
                            ...current,
                            mode: value,
                          };
                        })}
                      />
                      <SelectField
                        label="Model"
                        value={override.model ?? ""}
                        options={modelOptions(override.model, true)}
                        onChange={(value) => patchDraft((settings) => {
                          const current = settings.research_defaults.model_matrix.route_overrides[route] ?? {};
                          settings.research_defaults.model_matrix.route_overrides[route] = {
                            ...current,
                            mode: current.mode ?? "explicit",
                            model: value || null,
                          };
                        })}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          </Section>

          <Section title="Model Diagnostics" description="Resolve effective model routes and run provider health checks without changing the saved policy." icon={<CheckCircle2 className="h-4 w-4" />}>
            <div className="space-y-4">
              <div className="flex flex-wrap gap-2">
                <ActionButton
                  type="button"
                  onClick={() => resolveModelRoutes.mutate(draft.research_defaults.model_matrix)}
                  disabled={resolveModelRoutes.isPending}
                  variant="secondary"
                >
                  {resolveModelRoutes.isPending ? "Resolving..." : "Resolve Preview"}
                </ActionButton>
                <ActionButton
                  type="button"
                  onClick={() => testModelRoute.mutate({ model: draft.research_defaults.model_matrix.base_model, route: "base" })}
                  disabled={testModelRoute.isPending}
                  variant="success"
                >
                  {testModelRoute.isPending ? "Testing..." : "Test Base Model"}
                </ActionButton>
                <ActionButton
                  type="button"
                  onClick={() => testAllModels.mutate()}
                  disabled={testAllModels.isPending}
                  variant="secondary"
                >
                  {testAllModels.isPending ? "Testing..." : "Test All"}
                </ActionButton>
              </div>

              {resolveModelRoutes.isError || testModelRoute.isError || testAllModels.isError ? (
                <div className="rounded-[7px] border border-[var(--agentx-danger)] bg-[var(--agentx-danger-soft)] px-3 py-2 text-sm text-[var(--agentx-danger)]">
                  {resolveModelRoutes.error instanceof Error ? resolveModelRoutes.error.message : null}
                  {testModelRoute.error instanceof Error ? testModelRoute.error.message : null}
                  {testAllModels.error instanceof Error ? testAllModels.error.message : null}
                </div>
              ) : null}

              {Object.keys(resolvedRoutes).length > 0 ? (
                <div className="overflow-hidden rounded-[8px] border border-[var(--agentx-border)] bg-[var(--agentx-surface)]">
                  <div className="border-b border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-3 py-2 text-xs font-semibold uppercase text-[var(--agentx-ink-faint)]">Resolved Routes</div>
                  <div className="divide-y divide-[var(--agentx-border)]">
                    {Object.entries(resolvedRoutes).map(([route, value]) => {
                      const row = value && typeof value === "object" && !Array.isArray(value)
                        ? value as Record<string, unknown>
                        : { model: value };
                      return (
                        <div key={route} className="grid gap-2 px-3 py-2 text-sm sm:grid-cols-[160px_minmax(0,1fr)_120px]">
                          <div className="font-mono text-xs text-[var(--agentx-ink-muted)]">{route}</div>
                          <div className="truncate text-[var(--agentx-ink)]">{String(row.model ?? row.resolved_model ?? "-")}</div>
                          <div className="text-xs text-[var(--agentx-ink-muted)]">{String(row.status ?? row.source ?? "-")}</div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              ) : null}

              {singleTest ? (
                <div className="rounded-[8px] border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-3 py-2 text-sm">
                  <div className="font-semibold text-[var(--agentx-ink)]">Base Model Test</div>
                  <div className="mt-1 text-xs text-[var(--agentx-ink-muted)]">
                    {String(singleTest.model ?? draft.research_defaults.model_matrix.base_model)} · {String(singleTest.status ?? "-")}
                  </div>
                  {singleTest.error ? <div className="mt-1 text-xs text-[var(--agentx-danger)]">{String(singleTest.error)}</div> : null}
                </div>
              ) : null}

              {testAllItems.length > 0 ? (
                <div className="overflow-hidden rounded-[8px] border border-[var(--agentx-border)] bg-[var(--agentx-surface)]">
                  <div className="border-b border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-3 py-2 text-xs font-semibold uppercase text-[var(--agentx-ink-faint)]">
                    Test All Results
                  </div>
                  <div className="max-h-72 divide-y divide-[var(--agentx-border)] overflow-auto">
                    {testAllItems.map((item, index) => (
                      <div key={`${String(item.model ?? "model")}:${index}`} className="grid gap-2 px-3 py-2 text-sm sm:grid-cols-[minmax(0,1fr)_100px]">
                        <div className="truncate text-[var(--agentx-ink)]">{String(item.model ?? "-")}</div>
                        <div className={String(item.status) === "passed" ? "text-xs font-medium text-[var(--agentx-accent)]" : "text-xs font-medium text-[var(--agentx-danger)]"}>
                          {String(item.status ?? "-")}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              ) : null}
            </div>
          </Section>

          <Section title="QA And Retrieval" description="Controls for workspace chat retrieval breadth, model choice, citations, and general-knowledge behavior." icon={<Database className="h-4 w-4" />}>
            <div className="grid gap-3 md:grid-cols-2">
              <SelectField
                label="Model"
                value={draft.qa_policy.model}
                options={modelOptions(draft.qa_policy.model)}
                onChange={(value) => patchDraft((settings) => { settings.qa_policy.model = value; })}
              />
              <TextField
                label="Retrieval profile"
                value={draft.qa_policy.retrieval_profile}
                onChange={(value) => patchDraft((settings) => { settings.qa_policy.retrieval_profile = value; })}
              />
              <NumberField
                label="Fusion top K"
                min={1}
                value={draft.qa_policy.fusion_top_k}
                onChange={(value) => patchDraft((settings) => { settings.qa_policy.fusion_top_k = value; })}
              />
              <NumberField
                label="Evidence chunks"
                min={1}
                value={draft.qa_policy.evidence_max_chunks}
                onChange={(value) => patchDraft((settings) => { settings.qa_policy.evidence_max_chunks = value; })}
              />
              <NumberField
                label="Temperature"
                min={0}
                step={0.1}
                value={draft.qa_policy.temperature}
                onChange={(value) => patchDraft((settings) => { settings.qa_policy.temperature = value; })}
              />
              <NumberField
                label="Answer tokens"
                min={1}
                value={draft.qa_policy.max_answer_tokens}
                onChange={(value) => patchDraft((settings) => { settings.qa_policy.max_answer_tokens = value; })}
              />
              <ToggleField
                label="Rerank"
                checked={draft.qa_policy.rerank_enabled}
                onChange={(value) => patchDraft((settings) => { settings.qa_policy.rerank_enabled = value; })}
              />
              <ToggleField
                label="General knowledge"
                checked={draft.qa_policy.allow_general_knowledge}
                onChange={(value) => patchDraft((settings) => { settings.qa_policy.allow_general_knowledge = value; })}
              />
            </div>
          </Section>

          <Section title="Ingestion" description="Parser, chunker, embedding, language, and storage policy used for newly ingested sources." icon={<Database className="h-4 w-4" />}>
            <div className="grid gap-3 md:grid-cols-2">
              <TextField
                label="Parser profile"
                value={draft.ingestion_policy.parser_profile}
                onChange={(value) => patchDraft((settings) => { settings.ingestion_policy.parser_profile = value; })}
              />
              <TextField
                label="Chunker profile"
                value={draft.ingestion_policy.chunker_profile}
                onChange={(value) => patchDraft((settings) => { settings.ingestion_policy.chunker_profile = value; })}
              />
              <TextField
                label="Embedding profile"
                value={draft.ingestion_policy.embedding_profile}
                onChange={(value) => patchDraft((settings) => { settings.ingestion_policy.embedding_profile = value; })}
              />
              <TextField
                label="Default language"
                value={draft.general.default_language}
                onChange={(value) => patchDraft((settings) => { settings.general.default_language = value; })}
              />
              <ToggleField
                label="Deduplicate by hash"
                checked={draft.ingestion_policy.deduplicate_by_hash}
                onChange={(value) => patchDraft((settings) => { settings.ingestion_policy.deduplicate_by_hash = value; })}
              />
              <ToggleField
                label="Retain deleted evidence"
                checked={draft.storage_policy.retain_deleted_source_evidence}
                onChange={(value) => patchDraft((settings) => { settings.storage_policy.retain_deleted_source_evidence = value; })}
              />
            </div>
          </Section>
        </div>

        <aside className="space-y-5">
          <Section title="Versions" icon={<CheckCircle2 className="h-4 w-4" />}>
            <div className="space-y-2">
              {versions.length === 0 ? (
                <p className="text-sm text-[var(--agentx-ink-muted)]">No settings versions found.</p>
              ) : versions.slice(0, 6).map((version) => (
                <div key={version.settingsVersionId} className="rounded-[8px] border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-3 py-2 text-sm">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-[var(--agentx-ink)]">v{version.version}</span>
                    <span className="text-xs text-[var(--agentx-ink-muted)]">{String(version.activatedAt ?? version.createdAt ?? "").slice(0, 10)}</span>
                  </div>
                  <div className="mt-1 truncate font-mono text-[11px] text-[var(--agentx-ink-faint)]">{version.settingsVersionId}</div>
                </div>
              ))}
            </div>
          </Section>

          <Section title="Advanced JSON" icon={<FileSliders className="h-4 w-4" />}>
            <textarea
              value={jsonDraft}
              onChange={(event) => {
                setJsonDraft(event.target.value);
                setJsonError(null);
                setSaveMessage(null);
              }}
              rows={18}
              className="w-full rounded-[8px] border border-[var(--agentx-border-strong)] bg-[#10211f] px-3 py-2 font-mono text-xs leading-5 text-[#edf6ef] shadow-sm focus:border-[var(--agentx-accent)] focus:outline-none focus:ring-2 focus:ring-[rgb(15_118_110_/_0.22)]"
              aria-label="Settings JSON"
            />
            {jsonError ? <div className="mt-2 text-xs text-[var(--agentx-danger)]">{jsonError}</div> : null}
            <ActionButton
              type="button"
              onClick={applyJson}
              className="mt-3 w-full"
            >
              Apply JSON
            </ActionButton>
          </Section>
        </aside>
      </div>
    </div>
  );
}
