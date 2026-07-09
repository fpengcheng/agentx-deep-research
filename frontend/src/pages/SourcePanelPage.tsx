import { useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import {
  AlertCircle,
  Archive,
  CheckCircle2,
  Database,
  Eye,
  FileText,
  Link as LinkIcon,
  RefreshCw,
  Search,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import {
  useRetrievalTest,
  useSourceChunkDetail,
  useSourceChunks,
  useSourceDetail,
  useSourceLibrary,
} from "@/features/sources/api";
import {
  StructuredChunkContentRenderer,
  chunkPreviewText,
} from "@/features/chunks/ChunkContentRenderer";
import { PdfPagePreview } from "@/features/chunks/PdfPagePreview";
import {
  useAddTextSource,
  useAddUrlSource,
  useDeleteWorkspaceSource,
  useReingestSource,
  useUploadFileSource,
} from "@/features/sources/mutations";
import type {
  ChunkDetailView,
  ChunkListItem,
  EvidencePreviewItem,
  IngestionEventItem,
  IngestionJobItem,
  RetrievalResultItem,
  SourceItem,
} from "@/features/sources/types";
import { ErrorState } from "@/shared/ui/ErrorState";
import { LoadingState } from "@/shared/ui/LoadingState";
import { MarkdownContent } from "@/shared/markdown/MarkdownContent";
import { NormalizationMetadataPanel } from "@/shared/ui/NormalizationMetadataPanel";
import {
  ProcessLogDrawer,
  ProcessProgressBar,
  ProcessStatusBadge,
} from "@/shared/ui/ProcessStatus";
import { ActionButton, MetricCard, SectionCard } from "@/shared/ui/Primitives";

function formatDate(value: unknown) {
  if (!value) return "-";
  const date = new Date(String(value));
  if (Number.isNaN(date.getTime())) return "-";
  return date.toLocaleString();
}

function objectValue(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value)
    ? value as Record<string, unknown>
    : {};
}

function stringArray(value: unknown): string[] {
  return Array.isArray(value)
    ? value.map((item) => String(item)).filter(Boolean)
    : [];
}

function sourceIcon(type: string) {
  if (type === "url") return <LinkIcon className="h-4 w-4" />;
  if (type === "pdf") return <FileText className="h-4 w-4" />;
  return <FileText className="h-4 w-4" />;
}

function healthTone(status: string) {
  if (status === "healthy") return "border-[var(--agentx-accent)] bg-[var(--agentx-accent-soft)] text-[var(--agentx-accent)]";
  if (status === "attention_needed") return "border-[var(--agentx-danger)] bg-[var(--agentx-danger-soft)] text-[var(--agentx-danger)]";
  if (status === "ingesting") return "border-[var(--agentx-data)] bg-[var(--agentx-data-soft)] text-[var(--agentx-data)]";
  return "border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] text-[var(--agentx-ink-muted)]";
}

function DialogFrame({
  open,
  title,
  onClose,
  children,
}: {
  open: boolean;
  title: string;
  onClose: () => void;
  children: ReactNode;
}) {
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-[60] bg-black/25" onClick={onClose}>
      <div
        className="agentx-panel absolute left-1/2 top-1/2 w-[min(520px,calc(100vw-32px))] -translate-x-1/2 -translate-y-1/2 p-5"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between gap-3">
          <h2 className="text-base font-semibold text-[var(--agentx-ink)]">{title}</h2>
          <button
            className="rounded-md p-1.5 text-[var(--agentx-ink-muted)] hover:bg-[var(--agentx-surface-subtle)] hover:text-[var(--agentx-ink)]"
            onClick={onClose}
            aria-label="Close"
            title="Close"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}

function AddUrlDialog({
  open,
  onClose,
  onSubmit,
  pending,
}: {
  open: boolean;
  onClose: () => void;
  onSubmit: (url: string, title?: string) => void;
  pending: boolean;
}) {
  const [url, setUrl] = useState("");
  const [title, setTitle] = useState("");
  return (
    <DialogFrame open={open} title="Add URL Source" onClose={onClose}>
      <input
        className="agentx-input mt-4 px-3 py-2 text-sm"
        placeholder="https://..."
        value={url}
        onChange={(e) => setUrl(e.target.value)}
      />
      <input
        className="agentx-input mt-2 px-3 py-2 text-sm"
        placeholder="Title"
        value={title}
        onChange={(e) => setTitle(e.target.value)}
      />
      <div className="mt-4 flex justify-end gap-2">
        <button className="rounded-md border border-[var(--agentx-border)] px-3 py-1.5 text-sm text-[var(--agentx-ink-muted)] hover:bg-[var(--agentx-surface-subtle)]" onClick={onClose}>
          Cancel
        </button>
        <button
          className="rounded-md bg-[var(--agentx-primary)] px-3 py-1.5 text-sm text-white disabled:opacity-50"
          disabled={!url || pending}
          onClick={() => {
            onSubmit(url, title || undefined);
            setUrl("");
            setTitle("");
            onClose();
          }}
        >
          Add
        </button>
      </div>
    </DialogFrame>
  );
}

function AddTextDialog({
  open,
  onClose,
  onSubmit,
  pending,
}: {
  open: boolean;
  onClose: () => void;
  onSubmit: (title: string, body: string) => void;
  pending: boolean;
}) {
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  return (
    <DialogFrame open={open} title="Add Text Source" onClose={onClose}>
      <input
        className="agentx-input mt-4 px-3 py-2 text-sm"
        placeholder="Title"
        value={title}
        onChange={(e) => setTitle(e.target.value)}
      />
      <textarea
        className="agentx-input mt-2 h-48 resize-none px-3 py-2 text-sm"
        placeholder="Content"
        value={body}
        onChange={(e) => setBody(e.target.value)}
      />
      <div className="mt-4 flex justify-end gap-2">
        <button className="rounded-md border border-[var(--agentx-border)] px-3 py-1.5 text-sm text-[var(--agentx-ink-muted)] hover:bg-[var(--agentx-surface-subtle)]" onClick={onClose}>
          Cancel
        </button>
        <button
          className="rounded-md bg-[var(--agentx-primary)] px-3 py-1.5 text-sm text-white disabled:opacity-50"
          disabled={!title || !body || pending}
          onClick={() => {
            onSubmit(title, body);
            setTitle("");
            setBody("");
            onClose();
          }}
        >
          Add
        </button>
      </div>
    </DialogFrame>
  );
}

const SOURCE_FILE_ACCEPT = [
  ".pdf",
  ".docx",
  ".html",
  ".htm",
  ".md",
  ".markdown",
  ".txt",
  ".csv",
  ".xlsx",
  "application/pdf",
  "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  "text/html",
  "text/markdown",
  "text/plain",
  "text/csv",
].join(",");

function UploadFileDialog({
  open,
  onClose,
  onSubmit,
  pending,
}: {
  open: boolean;
  onClose: () => void;
  onSubmit: (file: File, title?: string) => Promise<unknown>;
  pending: boolean;
}) {
  const [title, setTitle] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  useEffect(() => {
    if (!open) {
      setTitle("");
      setFile(null);
      setMessage(null);
    }
  }, [open]);
  const chooseFile = () => fileInputRef.current?.click();
  const setSelectedFile = (nextFile: File | null) => {
    setFile(nextFile);
    setMessage(null);
    if (nextFile && !title.trim()) {
      setTitle(nextFile.name.replace(/\.(pdf|docx|html|htm|md|markdown|txt|csv|xlsx)$/i, ""));
    }
  };
  const handleUpload = async () => {
    if (!file) {
      setMessage("Choose a supported document before uploading.");
      chooseFile();
      return;
    }
    try {
      await onSubmit(file, title.trim() || undefined);
      onClose();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Upload failed.");
    }
  };
  return (
    <DialogFrame open={open} title="Upload File" onClose={onClose}>
      <input
        className="mt-4 w-full rounded-md border px-3 py-2 text-sm"
        placeholder="Title"
        value={title}
        onChange={(e) => setTitle(e.target.value)}
      />
      <input
        ref={fileInputRef}
        className="sr-only"
        type="file"
        accept={SOURCE_FILE_ACCEPT}
        onChange={(e) => setSelectedFile(e.target.files?.[0] ?? null)}
      />
      <button
        type="button"
        className="mt-3 flex min-h-28 w-full cursor-pointer items-center justify-between gap-3 rounded-[8px] border-2 border-dashed border-[var(--agentx-data)] bg-[var(--agentx-data-soft)] px-4 py-4 text-left text-sm shadow-sm hover:border-[var(--agentx-accent)] hover:bg-[var(--agentx-primary-soft)]"
        onClick={chooseFile}
      >
        <span className="min-w-0">
          <span className="block font-medium text-[var(--agentx-ink)]">
            {file ? file.name : "Choose document"}
          </span>
          <span className="mt-1 block text-xs leading-5 text-[var(--agentx-ink-muted)]">
            {file
              ? `${Math.max(1, Math.round(file.size / 1024))} KB selected`
              : "PDF, DOCX, HTML, Markdown, TXT, CSV, and XLSX are supported."}
          </span>
        </span>
        <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-md bg-[var(--agentx-surface)] text-[var(--agentx-data)] shadow-sm">
          <Upload className="h-5 w-5" />
        </span>
      </button>
      {message && (
        <div className="mt-3 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-800">
          {message}
        </div>
      )}
      <div className="mt-4 flex justify-end gap-2">
        <button className="min-h-10 rounded-md border border-[var(--agentx-border)] px-3 py-2 text-sm font-medium hover:bg-[var(--agentx-surface-subtle)]" onClick={onClose}>
          Cancel
        </button>
        <ActionButton
          type="button"
          icon={Upload}
          variant="primary"
          disabled={pending}
          onClick={handleUpload}
        >
          {file ? "Upload" : "Choose File"}
        </ActionButton>
      </div>
    </DialogFrame>
  );
}

function MetricTile({
  label,
  value,
  tone = "text-[var(--agentx-ink)]",
}: {
  label: string;
  value: number | string;
  tone?: string;
}) {
  return (
    <div className="rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface)] p-3 shadow-[var(--agentx-shadow-tight)]">
      <div className="text-xs font-medium uppercase text-[var(--agentx-ink-muted)]">{label}</div>
      <div className={`mt-1 text-xl font-semibold ${tone}`}>{value}</div>
    </div>
  );
}

function lifecycleStageTone(stage: "discovered" | "run" | "workspace") {
  if (stage === "discovered") return "border-[var(--agentx-data)] bg-[var(--agentx-data-soft)] text-[var(--agentx-data)]";
  if (stage === "run") return "border-[var(--agentx-warning)] bg-[var(--agentx-warning-soft)] text-[var(--agentx-warning)]";
  return "border-[var(--agentx-accent)] bg-[var(--agentx-accent-soft)] text-[var(--agentx-accent)]";
}

function SourceLifecycleStrip({
  workspaceCount,
  readyCount,
  chunkCount,
}: {
  workspaceCount: number;
  readyCount: number;
  chunkCount: number;
}) {
  const stages = [
    {
      key: "discovered" as const,
      title: "Discovered Sources",
      label: "Research Run only",
      description: "Web search, active search, iterative retrieval, and direct URL candidates live on run detail.",
      value: "not auto-saved",
    },
    {
      key: "run" as const,
      title: "Run Evidence",
      label: "Evidence DB",
      description: "Fetched, parsed, chunked, and cited evidence belongs to a specific research run.",
      value: `${chunkCount} workspace chunks`,
    },
    {
      key: "workspace" as const,
      title: "Workspace Library",
      label: "Long-term library",
      description: "Only uploaded or promoted sources are managed here as reusable workspace knowledge.",
      value: `${workspaceCount} saved · ${readyCount} ready`,
    },
  ];

  return (
    <section className="grid gap-3 lg:grid-cols-3">
      {stages.map((stage, index) => (
        <div key={stage.key} className={`rounded-[8px] border p-4 ${lifecycleStageTone(stage.key)}`}>
          <div className="flex items-center justify-between gap-3">
            <div className="text-xs font-semibold uppercase tracking-wide">{stage.label}</div>
            <div className="flex h-6 w-6 items-center justify-center rounded-full bg-white/75 text-xs font-semibold">
              {index + 1}
            </div>
          </div>
          <h2 className="mt-3 text-sm font-semibold">{stage.title}</h2>
          <p className="mt-1 text-xs leading-5 opacity-90">{stage.description}</p>
          <div className="mt-3 rounded-md bg-white/70 px-2 py-1 text-xs font-medium">{stage.value}</div>
        </div>
      ))}
    </section>
  );
}

function SourceInventoryEmptyState({
  onUpload,
  onAddUrl,
  onAddText,
}: {
  onUpload: () => void;
  onAddUrl: () => void;
  onAddText: () => void;
}) {
  return (
    <div className="mx-auto max-w-lg text-center">
      <div className="mx-auto flex h-10 w-10 items-center justify-center rounded-md bg-[var(--agentx-data-soft)] text-[var(--agentx-data)]">
        <Upload className="h-5 w-5" />
      </div>
      <h3 className="mt-3 text-sm font-semibold text-[var(--agentx-ink)]">No workspace sources yet</h3>
      <p className="mt-1 text-sm leading-6 text-[var(--agentx-ink-muted)]">
        Upload a document, add a URL, or paste text. Once ingestion finishes, ready sources can be used by workspace-only research.
      </p>
      <div className="mt-4 flex flex-wrap justify-center gap-2">
        <ActionButton
          type="button"
          icon={Upload}
          variant="primary"
          onClick={onUpload}
        >
          Upload File
        </ActionButton>
        <ActionButton
          type="button"
          icon={LinkIcon}
          onClick={onAddUrl}
        >
          Add URL
        </ActionButton>
        <ActionButton
          type="button"
          icon={FileText}
          onClick={onAddText}
        >
          Add Text
        </ActionButton>
      </div>
    </div>
  );
}

export function RetrievalTestPanel({
  workspaceId,
  sources,
  defaultSourceId,
  lockSource = false,
}: {
  workspaceId: string;
  sources: SourceItem[];
  defaultSourceId?: string;
  lockSource?: boolean;
}) {
  const readySources = sources.filter((source) => source.status === "ready");
  const [queryText, setQueryText] = useState("");
  const [sourceScope, setSourceScope] = useState(defaultSourceId || "__all__");
  const retrievalTest = useRetrievalTest(workspaceId);
  const result = retrievalTest.data;
  const results = result?.results ?? [];
  const trace = result?.trace;

  const runTest = (event: FormEvent) => {
    event.preventDefault();
    const value = queryText.trim();
    if (!value) return;
    const scopedId = lockSource ? defaultSourceId : sourceScope;
    retrievalTest.mutate({
      query: value,
      workspace_source_ids: scopedId && scopedId !== "__all__" ? [scopedId] : [],
      profile: "fts_only",
      top_k: 8,
      rerank: false,
    });
  };

  return (
    <section className="agentx-panel p-4">
      <div className="flex items-center gap-2">
        <Search className="h-4 w-4 text-[var(--agentx-data)]" />
        <h3 className="text-sm font-semibold text-[var(--agentx-ink)]">Retrieval Test</h3>
      </div>
      <form onSubmit={runTest} className="mt-3 space-y-2">
        <input
          value={queryText}
          onChange={(event) => setQueryText(event.target.value)}
          className="agentx-input px-3 py-2 text-sm"
          placeholder="Test a retrieval query..."
        />
        <div className="flex gap-2">
          {!lockSource && (
            <select
              value={sourceScope}
              onChange={(event) => setSourceScope(event.target.value)}
              className="agentx-input min-w-0 flex-1 px-2 py-1.5 text-sm"
            >
              <option value="__all__">All ready sources</option>
              {readySources.map((source) => (
                <option key={source.workspaceSourceId} value={source.workspaceSourceId}>
                  {source.displayName}
                </option>
              ))}
            </select>
          )}
          <ActionButton
            type="submit"
            disabled={!queryText.trim() || retrievalTest.isPending}
            icon={Search}
            variant="primary"
            size="sm"
          >
            {retrievalTest.isPending ? "Testing" : "Run"}
          </ActionButton>
        </div>
      </form>

      {retrievalTest.isError && (
        <div className="mt-3 rounded-md border border-[var(--agentx-danger)] bg-[var(--agentx-danger-soft)] px-3 py-2 text-sm text-[var(--agentx-danger)]">
          {(retrievalTest.error as Error)?.message || "Retrieval test failed"}
        </div>
      )}

      {result && (
        <div className="mt-3 space-y-3">
          <div className="grid grid-cols-3 gap-2 text-center text-xs">
            <div className="rounded bg-[var(--agentx-surface-subtle)] p-2">
              <div className="font-semibold text-[var(--agentx-ink)]">{trace?.selectedCount ?? results.length}</div>
              <div className="text-[var(--agentx-ink-muted)]">selected</div>
            </div>
            <div className="rounded bg-[var(--agentx-surface-subtle)] p-2">
              <div className="font-semibold text-[var(--agentx-ink)]">{trace?.fusionCandidates ?? 0}</div>
              <div className="text-[var(--agentx-ink-muted)]">candidates</div>
            </div>
            <div className="rounded bg-[var(--agentx-surface-subtle)] p-2">
              <div className="font-semibold text-[var(--agentx-ink)]">{trace?.latencyMs ?? 0}ms</div>
              <div className="text-[var(--agentx-ink-muted)]">latency</div>
            </div>
          </div>
          {trace && trace.warnings.length > 0 && (
            <div className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">
              {trace.warnings.join(", ")}
            </div>
          )}
          <div className="space-y-2">
            {results.length === 0 ? (
              <div className="rounded-md border border-[var(--agentx-border)] px-3 py-4 text-sm text-[var(--agentx-ink-muted)]">No retrieval hits</div>
            ) : (
              results.map((item: RetrievalResultItem, index) => {
                return (
                  <div key={`${item.chunkId}-${index}`} className="rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface)] p-3">
                    <div className="flex items-start justify-between gap-2 text-xs text-[var(--agentx-ink-muted)]">
                      <span className="truncate font-medium text-[var(--agentx-ink)]">{item.sourceTitle}</span>
                      <span>{item.finalScore.toFixed(2)}</span>
                    </div>
                    <div className="mt-1 flex flex-wrap gap-1.5 text-[11px] text-[var(--agentx-ink-muted)]">
                      <span className="rounded bg-[var(--agentx-surface-subtle)] px-1.5 py-0.5">{item.sourceType}</span>
                      <span className="rounded bg-[var(--agentx-surface-subtle)] px-1.5 py-0.5">{item.chunkId.slice(0, 16)}</span>
                      {item.sectionTitle ? <span className="rounded bg-[var(--agentx-surface-subtle)] px-1.5 py-0.5">{item.sectionTitle}</span> : null}
                    </div>
                    <p className="mt-2 line-clamp-4 whitespace-pre-wrap text-sm leading-6 text-[var(--agentx-ink-muted)]">
                      {item.text}
                    </p>
                  </div>
                );
              })
            )}
          </div>
        </div>
      )}
    </section>
  );
}

function chunkKindLabel(chunk: ChunkListItem) {
  if (chunk.hasTable) return "table";
  if (chunk.hasVisual) return "visual";
  if (chunk.hasEquation) return "equation";
  if (chunk.hasCode) return "code";
  return chunk.blockTypes[0] ?? chunk.layoutTypes[0] ?? "text";
}

function isPdfDocument(detail: ChunkDetailView): boolean {
  const contentType = detail.document.contentType?.toLowerCase() ?? "";
  const fileKind = detail.document.fileKind?.toLowerCase() ?? "";
  const sourceUrl = detail.document.sourceUrl?.toLowerCase() ?? "";
  return contentType.includes("pdf") || fileKind === "pdf" || sourceUrl.endsWith(".pdf");
}

function StructuredPayloadPanel({ detail }: { detail: ChunkDetailView }) {
  const payload = detail.structuredPayload;
  const table = objectValue(payload.table);
  const visual = objectValue(payload.visual);
  const equation = payload.equation;
  const hasPayload =
    Object.keys(table).length > 0 ||
    Object.keys(visual).length > 0 ||
    Boolean(equation) ||
    Boolean(payload.code);
  if (!hasPayload) {
    return (
      <div className="rounded-md border border-dashed border-[var(--agentx-border-strong)] bg-[var(--agentx-surface-subtle)] px-3 py-2 text-xs text-[var(--agentx-ink-muted)]">
        No structured table, visual, equation, or code payload recorded for this chunk.
      </div>
    );
  }
  return (
    <div className="space-y-3">
      {Object.keys(table).length > 0 ? (
        <div className="rounded-md border border-[var(--agentx-accent)] bg-[var(--agentx-accent-soft)] p-3">
          <div className="text-xs font-semibold uppercase text-[var(--agentx-accent)]">Table Payload</div>
          {detail.markdown ? (
            <div className="mt-2 overflow-x-auto rounded bg-[var(--agentx-surface)] p-2 text-xs">
              <MarkdownContent>{detail.markdown}</MarkdownContent>
            </div>
          ) : null}
          <pre className="mt-2 max-h-48 overflow-auto rounded bg-[var(--agentx-surface)] p-2 text-[11px] text-[var(--agentx-ink-muted)]">
            {JSON.stringify(table, null, 2)}
          </pre>
        </div>
      ) : null}
      {Object.keys(visual).length > 0 ? (
        <div className="rounded-md border border-[var(--agentx-data)] bg-[var(--agentx-data-soft)] p-3">
          <div className="text-xs font-semibold uppercase text-[var(--agentx-data)]">Visual Payload</div>
          <pre className="mt-2 max-h-48 overflow-auto rounded bg-[var(--agentx-surface)] p-2 text-[11px] text-[var(--agentx-ink-muted)]">
            {JSON.stringify(visual, null, 2)}
          </pre>
        </div>
      ) : null}
      {equation ? (
        <div className="rounded-md border border-[var(--agentx-data)] bg-[var(--agentx-data-soft)] p-3">
          <div className="text-xs font-semibold uppercase text-[var(--agentx-data)]">Equation</div>
          <div className="mt-2 rounded bg-[var(--agentx-surface)] p-2 text-sm">
            <MarkdownContent>{String(equation)}</MarkdownContent>
          </div>
        </div>
      ) : null}
    </div>
  );
}

function SourceChunkInspector({
  workspaceId,
  sourceId,
  focusChunkId,
}: {
  workspaceId: string;
  sourceId: string;
  focusChunkId?: string;
}) {
  const chunksQuery = useSourceChunks(workspaceId, sourceId);
  const chunks = chunksQuery.data?.chunks ?? [];
  const summary = chunksQuery.data?.summary;
  const document = chunksQuery.data?.document;
  const [selectedChunkId, setSelectedChunkId] = useState<string | undefined>();
  const [kindFilter, setKindFilter] = useState("all");
  const [flagFilter, setFlagFilter] = useState("all");

  useEffect(() => {
    if (focusChunkId && chunks.some((chunk) => chunk.chunkId === focusChunkId)) {
      setSelectedChunkId(focusChunkId);
      return;
    }
    if (!selectedChunkId && chunks[0]?.chunkId) {
      setSelectedChunkId(chunks[0].chunkId);
    }
    if (selectedChunkId && chunks.length > 0 && !chunks.some((chunk) => chunk.chunkId === selectedChunkId)) {
      setSelectedChunkId(chunks[0].chunkId);
    }
  }, [chunks, focusChunkId, selectedChunkId]);

  const kinds = useMemo(
    () => Array.from(new Set(chunks.map(chunkKindLabel))).sort(),
    [chunks],
  );
  const flags = useMemo(
    () => Array.from(new Set(chunks.flatMap((chunk) => chunk.qualityFlags))).sort(),
    [chunks],
  );
  const filteredChunks = useMemo(
    () =>
      chunks.filter((chunk) => {
        const kind = chunkKindLabel(chunk);
        const kindOk = kindFilter === "all" || kind === kindFilter;
        const flagOk = flagFilter === "all" || chunk.qualityFlags.includes(flagFilter);
        return kindOk && flagOk;
      }),
    [chunks, kindFilter, flagFilter],
  );
  const selectedChunk = chunks.find((chunk) => chunk.chunkId === selectedChunkId);
  const detailQuery = useSourceChunkDetail(workspaceId, sourceId, selectedChunk?.chunkId);
  const detail = detailQuery.data;

  if (chunksQuery.isLoading) return <LoadingState label="Loading chunks..." />;
  if (chunksQuery.isError) return <ErrorState error={chunksQuery.error} />;

  return (
    <section className="agentx-panel p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="text-sm font-semibold text-[var(--agentx-ink)]">Parsed Chunks</h3>
          <p className="mt-1 text-xs text-[var(--agentx-ink-muted)]">
            {document?.fileKind ?? document?.sourceType ?? "source"} · {document?.chunkCount ?? 0} chunks
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <select
            className="rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface)] px-2 py-1.5 text-xs text-[var(--agentx-ink)]"
            value={kindFilter}
            onChange={(event) => setKindFilter(event.target.value)}
          >
            <option value="all">All types</option>
            {kinds.map((kind) => (
              <option key={kind} value={kind}>{kind}</option>
            ))}
          </select>
          <select
            className="rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface)] px-2 py-1.5 text-xs text-[var(--agentx-ink)]"
            value={flagFilter}
            onChange={(event) => setFlagFilter(event.target.value)}
          >
            <option value="all">All flags</option>
            {flags.map((flag) => (
              <option key={flag} value={flag}>{flag}</option>
            ))}
          </select>
        </div>
      </div>

      {summary ? (
        <div className="mt-3 grid gap-2 text-center text-xs sm:grid-cols-4">
          <div className="rounded-md bg-[var(--agentx-surface-subtle)] p-2">
            <div className="font-semibold text-[var(--agentx-ink)]">{summary.totalChunks}</div>
            <div className="text-[var(--agentx-ink-muted)]">chunks</div>
          </div>
          <div className="rounded-md bg-[var(--agentx-surface-subtle)] p-2">
            <div className="font-semibold text-[var(--agentx-ink)]">{summary.avgTokens}</div>
            <div className="text-[var(--agentx-ink-muted)]">avg tokens</div>
          </div>
          <div className="rounded-md bg-[var(--agentx-accent-soft)] p-2">
            <div className="font-semibold text-[var(--agentx-accent)]">{summary.tableChunks}</div>
            <div className="text-[var(--agentx-accent)]">tables</div>
          </div>
          <div className="rounded-md bg-[var(--agentx-data-soft)] p-2">
            <div className="font-semibold text-[var(--agentx-data)]">{summary.visualChunks}</div>
            <div className="text-[var(--agentx-data)]">visuals</div>
          </div>
        </div>
      ) : null}

      <div className="mt-4 grid min-h-0 gap-4 lg:grid-cols-[minmax(0,0.9fr)_minmax(0,1.1fr)]">
        <div className="max-h-[640px] min-h-0 overflow-y-auto overscroll-contain rounded-md border border-[var(--agentx-border)]">
          {filteredChunks.length === 0 ? (
            <div className="px-3 py-4 text-sm text-[var(--agentx-ink-muted)]">No chunks match this filter.</div>
          ) : (
            filteredChunks.map((chunk) => {
              const selected = chunk.chunkId === selectedChunk?.chunkId;
              return (
                <button
                  key={chunk.chunkId}
                  type="button"
                  className={`block w-full border-b px-3 py-3 text-left last:border-b-0 ${
                    selected ? "bg-[var(--agentx-accent-soft)]" : "hover:bg-[var(--agentx-surface-subtle)]"
                  }`}
                  onClick={() => setSelectedChunkId(chunk.chunkId)}
                >
                  <div className="flex items-center justify-between gap-2 text-xs">
                    <span className="font-mono text-[var(--agentx-ink-muted)]">#{chunk.chunkIndex + 1}</span>
                    <span className="rounded bg-[var(--agentx-surface-subtle)] px-1.5 py-0.5 text-[var(--agentx-ink-muted)]">
                      {chunkKindLabel(chunk)}
                    </span>
                  </div>
                  <div className="mt-1 line-clamp-3 text-sm leading-5 text-[var(--agentx-ink)]">
                    {chunkPreviewText(chunk.textPreview)}
                  </div>
                  <div className="mt-2 flex flex-wrap gap-1.5 text-[11px] text-[var(--agentx-ink-muted)]">
                    {chunk.sectionTitle ? <span>{chunk.sectionTitle}</span> : null}
                    {chunk.pageNum ? <span>p.{chunk.pageNum}</span> : null}
                    <span>{chunk.tokenCount} tokens</span>
                  </div>
                  {chunk.qualityFlags.length > 0 ? (
                    <div className="mt-2 flex flex-wrap gap-1">
                      {chunk.qualityFlags.slice(0, 3).map((flag) => (
                        <span key={flag} className="rounded bg-[var(--agentx-warning-soft)] px-1.5 py-0.5 text-[11px] text-[var(--agentx-warning)]">
                          {flag}
                        </span>
                      ))}
                    </div>
                  ) : null}
                </button>
              );
            })
          )}
        </div>

        <div className="max-h-[640px] min-w-0 overflow-y-auto overscroll-contain rounded-md border border-[var(--agentx-border)] p-3">
          {!selectedChunk ? (
            <div className="text-sm text-[var(--agentx-ink-muted)]">Select a chunk to inspect.</div>
          ) : detailQuery.isLoading ? (
            <LoadingState label="Loading chunk detail..." />
          ) : detailQuery.isError ? (
            <ErrorState error={detailQuery.error} />
          ) : detail ? (
            <div className="space-y-4">
              <div>
                <div className="flex flex-wrap items-center gap-2 text-xs text-[var(--agentx-ink-muted)]">
                  <span className="font-mono">{detail.chunk.chunkId}</span>
                  <span>{detail.chunk.tokenCount} tokens</span>
                  {detail.chunk.pageRange.length ? <span>pages {detail.chunk.pageRange.join(", ")}</span> : null}
                </div>
                <div className="mt-2 rounded-md bg-[var(--agentx-surface-subtle)] p-3 text-sm leading-6 text-[var(--agentx-ink)]">
                  <StructuredChunkContentRenderer
                    text={detail.text}
                    structuredPayload={detail.structuredPayload}
                  />
                </div>
              </div>

              {isPdfDocument(detail) ? (
                <PdfPagePreview
                  workspaceId={workspaceId}
                  sourceId={sourceId}
                  documentId={detail.document.documentId}
                  pageNum={detail.chunk.pageNum ?? detail.chunk.pageRange[0] ?? null}
                  positions={detail.chunk.positions}
                />
              ) : null}

              <StructuredPayloadPanel detail={detail} />

              <div className="grid gap-2 text-xs sm:grid-cols-2">
                <div className="rounded bg-[var(--agentx-surface-subtle)] p-2">
                  <div className="font-medium text-[var(--agentx-ink)]">Section</div>
                  <div className="mt-1 text-[var(--agentx-ink-muted)]">
                    {detail.chunk.sectionPath.length
                      ? detail.chunk.sectionPath.join(" / ")
                      : detail.chunk.sectionTitle ?? "-"}
                  </div>
                </div>
                <div className="rounded bg-[var(--agentx-surface-subtle)] p-2">
                  <div className="font-medium text-[var(--agentx-ink)]">Neighbors</div>
                  <div className="mt-1 font-mono text-[11px] text-[var(--agentx-ink-muted)]">
                    prev {detail.neighbors.previousChunkId?.slice(0, 12) ?? "-"} · next {detail.neighbors.nextChunkId?.slice(0, 12) ?? "-"}
                  </div>
                </div>
              </div>

              <NormalizationMetadataPanel metadata={detail.metadata} compact />
            </div>
          ) : null}
        </div>
      </div>
    </section>
  );
}

function SourceDetailDrawer({
  sourceId,
  workspaceId,
  focusChunkId,
  onClose,
  onDelete,
  onReingest,
  deleting,
  reingesting,
}: {
  sourceId: string;
  workspaceId: string;
  focusChunkId?: string;
  onClose: () => void;
  onDelete: (source: SourceItem) => void;
  onReingest: (sourceId: string) => void;
  deleting: boolean;
  reingesting: boolean;
}) {
  const query = useSourceDetail(workspaceId, sourceId);
  const data = query.data;
  const source = data?.source ?? null;
  const drawerSources = source ? [source] : [];
  const jobs = data?.ingestionJobs ?? [];
  const events = data?.ingestionEvents ?? [];
  const evidencePreview = data?.evidencePreview ?? [];
  const lifecycleSummary = data?.lifecycleSummary;
  const historicalRuns = data?.historicalRuns ?? [];
  const metadata = source?.metadata ?? {};
  const sourceLocator = objectValue(metadata.source_locator);
  const promotionMetadata = objectValue(sourceLocator.promotion_metadata);
  const hasPromotionLineage = Object.keys(promotionMetadata).length > 0;
  const promotedFromRunId = promotionMetadata.promoted_from_run_id
    ? String(promotionMetadata.promoted_from_run_id)
    : "";
  const promotedFromRunSourceId = promotionMetadata.promoted_from_run_source_id
    ? String(promotionMetadata.promoted_from_run_source_id)
    : "";
  const promotionMode = promotionMetadata.promotion_mode
    ? String(promotionMetadata.promotion_mode)
    : "";
  const promotionStatus = promotionMetadata.promotion_status
    ? String(promotionMetadata.promotion_status)
    : "";
  const promotedTaskIds = stringArray(promotionMetadata.task_ids);
  const promotedCoverageIds = stringArray(promotionMetadata.coverage_ids);
  const errorMessage = metadata.error_message ? String(metadata.error_message) : "";

  return (
    <div className="fixed inset-0 z-50 bg-black/25" onClick={onClose}>
      <aside
        className="absolute right-0 top-0 flex h-full w-full max-w-[680px] flex-col bg-[var(--agentx-surface)] shadow-xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="agentx-panel-header border-b border-[var(--agentx-border)] px-5 py-4">
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0">
              <div className="flex items-center gap-2 text-xs font-medium uppercase text-[var(--agentx-ink-muted)]">
                {sourceIcon(source?.sourceType ?? "source")}
                {source?.sourceType ?? "source"}
              </div>
              <h2 className="mt-1 truncate text-lg font-semibold text-[var(--agentx-ink)]">
                {source?.displayName ?? "Source Detail"}
              </h2>
            </div>
            <button
              className="rounded-md p-1.5 text-[var(--agentx-ink-muted)] hover:bg-[var(--agentx-surface-subtle)] hover:text-[var(--agentx-ink)]"
              onClick={onClose}
              aria-label="Close"
              title="Close"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
          <div className="mt-4 flex flex-wrap items-center gap-2">
            <ProcessStatusBadge status={source?.status ?? "unknown"} />
            <span className="rounded-md bg-[var(--agentx-surface-subtle)] px-2 py-1 text-xs text-[var(--agentx-ink-muted)]">
              {source?.chunkCount ?? 0} chunks
            </span>
            <button
              className="inline-flex items-center gap-1.5 rounded-md border border-[var(--agentx-border)] px-2.5 py-1.5 text-xs font-medium text-[var(--agentx-ink-muted)] hover:bg-[var(--agentx-surface-subtle)] disabled:opacity-50"
              disabled={reingesting}
              onClick={() => onReingest(sourceId)}
            >
              <RefreshCw className={`h-3.5 w-3.5 ${reingesting ? "animate-spin" : ""}`} />
              Reingest
            </button>
            {source ? (
              <button
                className="inline-flex items-center gap-1.5 rounded-md border border-[var(--agentx-danger)] px-2.5 py-1.5 text-xs font-medium text-[var(--agentx-danger)] hover:bg-[var(--agentx-danger-soft)] disabled:opacity-50"
                disabled={deleting}
                onClick={() => onDelete(source)}
              >
                <Trash2 className="h-3.5 w-3.5" />
                {deleting ? "Deleting" : "Delete"}
              </button>
            ) : null}
          </div>
        </div>

        <div className="flex-1 space-y-5 overflow-y-auto px-5 py-4">
          {query.isLoading && <LoadingState label="Loading source detail..." />}
          {query.isError && <ErrorState error={query.error} />}

          {query.data && (
            <>
              {errorMessage && (
                <div className="rounded-md border border-[var(--agentx-danger)] bg-[var(--agentx-danger-soft)] p-3 text-sm text-[var(--agentx-danger)]">
                  <div className="flex items-center gap-2 font-medium">
                    <AlertCircle className="h-4 w-4" />
                    {metadata.error_code ? String(metadata.error_code) : "Ingestion error"}
                  </div>
                  <p className="mt-1">{errorMessage}</p>
                </div>
              )}

              {hasPromotionLineage && (
                <section className="rounded-md border border-[var(--agentx-accent)] bg-[var(--agentx-accent-soft)] p-4">
                  <div className="flex items-center justify-between gap-3">
                    <h3 className="text-sm font-semibold text-[var(--agentx-ink)]">Promotion Lineage</h3>
                    <span className="rounded-md bg-[var(--agentx-surface)] px-2 py-1 text-xs font-medium text-[var(--agentx-accent)]">
                      Saved from run
                    </span>
                  </div>
                  <div className="mt-3 grid gap-3 text-sm sm:grid-cols-2">
                    <div>
                      <div className="text-xs font-medium uppercase text-[var(--agentx-ink-muted)]">Research Run</div>
                      {promotedFromRunId ? (
                        <Link
                          className="agentx-link mt-1 block truncate font-mono text-xs"
                          to={`/workspaces/${workspaceId}/runs/${promotedFromRunId}`}
                        >
                          {promotedFromRunId}
                        </Link>
                      ) : (
                        <div className="mt-1 text-[var(--agentx-ink-muted)]">Not recorded</div>
                      )}
                    </div>
                    <div>
                      <div className="text-xs font-medium uppercase text-[var(--agentx-ink-muted)]">Run Source</div>
                      <div className="mt-1 truncate font-mono text-xs text-[var(--agentx-ink-muted)]">
                        {promotedFromRunSourceId || "Not recorded"}
                      </div>
                    </div>
                    <div>
                      <div className="text-xs font-medium uppercase text-[var(--agentx-ink-muted)]">Evidence</div>
                      <div className="mt-1 text-[var(--agentx-ink-muted)]">
                        {String(promotionMetadata.evidence_count ?? 0)} evidence / {String(promotionMetadata.citation_count ?? 0)} citations
                      </div>
                    </div>
                    <div>
                      <div className="text-xs font-medium uppercase text-[var(--agentx-ink-muted)]">Origin</div>
                      <div className="mt-1 text-[var(--agentx-ink-muted)]">
                        {String(promotionMetadata.source_origin ?? "unknown")}
                        {promotionMetadata.source_family ? ` · ${String(promotionMetadata.source_family)}` : ""}
                      </div>
                    </div>
                    {promotionMode ? (
                      <div>
                        <div className="text-xs font-medium uppercase text-[var(--agentx-ink-muted)]">Mode</div>
                        <div className="mt-1 text-[var(--agentx-ink-muted)]">{promotionMode}</div>
                      </div>
                    ) : null}
                    {promotionStatus ? (
                      <div>
                        <div className="text-xs font-medium uppercase text-[var(--agentx-ink-muted)]">Status</div>
                        <div className="mt-1 text-[var(--agentx-ink-muted)]">{promotionStatus}</div>
                      </div>
                    ) : null}
                  </div>
                  <div className="mt-3 space-y-1 text-xs text-[var(--agentx-ink-muted)]">
                    {promotedTaskIds.length ? <div>Tasks: {promotedTaskIds.join(", ")}</div> : null}
                    {promotedCoverageIds.length ? <div>Coverage: {promotedCoverageIds.join(", ")}</div> : null}
                    {promotionMetadata.reason ? <div>Reason: {String(promotionMetadata.reason)}</div> : null}
                  </div>
                </section>
              )}

              <section className="agentx-panel p-4">
                <div className="flex items-center justify-between gap-3">
                  <h3 className="text-sm font-semibold text-[var(--agentx-ink)]">Source Lifecycle</h3>
                  {lifecycleSummary?.trustScore !== null && lifecycleSummary?.trustScore !== undefined ? (
                    <span className="rounded-md bg-[var(--agentx-danger-soft)] px-2 py-1 text-xs font-medium text-[var(--agentx-danger)]">
                      trust {lifecycleSummary.trustScore.toFixed(2)}
                    </span>
                  ) : null}
                </div>
                <div className="mt-3 grid gap-2 text-center text-xs sm:grid-cols-4">
                  <div className="rounded-md bg-[var(--agentx-surface-subtle)] p-2">
                    <div className="font-semibold text-[var(--agentx-ink)]">{lifecycleSummary?.promotionCount ?? 0}</div>
                    <div className="text-[var(--agentx-ink-muted)]">promotions</div>
                  </div>
                  <div className="rounded-md bg-[var(--agentx-surface-subtle)] p-2">
                    <div className="font-semibold text-[var(--agentx-ink)]">{lifecycleSummary?.historicalRunCount ?? 0}</div>
                    <div className="text-[var(--agentx-ink-muted)]">runs used</div>
                  </div>
                  <div className="rounded-md bg-[var(--agentx-surface-subtle)] p-2">
                    <div className="font-semibold text-[var(--agentx-ink)]">{lifecycleSummary?.reusedRunCount ?? 0}</div>
                    <div className="text-[var(--agentx-ink-muted)]">reuse runs</div>
                  </div>
                  <div className="rounded-md bg-[var(--agentx-surface-subtle)] p-2">
                    <div className="font-semibold text-[var(--agentx-ink)]">{lifecycleSummary?.verifiedPromotionCount ?? 0}</div>
                    <div className="text-[var(--agentx-ink-muted)]">verified saves</div>
                  </div>
                </div>
                <div className="mt-3 grid gap-2 text-xs text-[var(--agentx-ink-muted)] sm:grid-cols-2">
                  <div>Evidence: {lifecycleSummary?.totalEvidenceCount ?? 0}</div>
                  <div>Citations: {lifecycleSummary?.totalCitationCount ?? 0}</div>
                  <div>Last used: {formatDate(lifecycleSummary?.lastUsedAt)}</div>
                  <div>Last saved: {formatDate(lifecycleSummary?.lastPromotedAt)}</div>
                </div>
                {lifecycleSummary?.urlDedupeKeys.length ? (
                  <div className="mt-3 rounded-md bg-[var(--agentx-surface-subtle)] p-2">
                    <div className="text-xs font-medium uppercase text-[var(--agentx-ink-muted)]">URL Dedupe</div>
                    <div className="mt-1 space-y-1">
                      {lifecycleSummary.urlDedupeKeys.slice(0, 4).map((key) => (
                        <div key={key} className="truncate font-mono text-[11px] text-[var(--agentx-ink-muted)]">
                          {key}
                        </div>
                      ))}
                    </div>
                  </div>
                ) : null}
              </section>

              <section>
                <div className="flex items-center justify-between gap-3">
                  <h3 className="text-sm font-semibold text-[var(--agentx-ink)]">Historical Runs</h3>
                  <span className="text-xs text-[var(--agentx-ink-muted)]">{historicalRuns.length} records</span>
                </div>
                <div className="mt-2 overflow-hidden rounded-md border border-[var(--agentx-border)]">
                  {historicalRuns.length === 0 ? (
                    <div className="px-3 py-4 text-sm text-[var(--agentx-ink-muted)]">No run history</div>
                  ) : (
                    historicalRuns.slice(0, 12).map((run) => (
                      <div
                        key={`${run.researchRunId}-${run.runSourceId ?? "source"}`}
                        className="border-b px-3 py-3 last:border-b-0"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <Link
                            className="agentx-link font-mono text-xs"
                            to={`/workspaces/${workspaceId}/runs/${run.researchRunId}`}
                          >
                            {run.researchRunId}
                          </Link>
                          <div className="flex flex-wrap gap-1.5 text-[11px]">
                            <span className="rounded bg-[var(--agentx-surface-subtle)] px-1.5 py-0.5 text-[var(--agentx-ink-muted)]">
                              {run.relationship.replace(/_/g, " ")}
                            </span>
                            {run.promotionMode ? (
                              <span className="rounded bg-[var(--agentx-accent-soft)] px-1.5 py-0.5 text-[var(--agentx-accent)]">
                                {run.promotionMode}
                              </span>
                            ) : null}
                            {run.verified ? (
                              <span className="rounded bg-[var(--agentx-danger-soft)] px-1.5 py-0.5 text-[var(--agentx-danger)]">
                                verified
                              </span>
                            ) : null}
                          </div>
                        </div>
                        <div className="mt-2 grid gap-2 text-xs text-[var(--agentx-ink-muted)] sm:grid-cols-3">
                          <span>{run.evidenceCount} evidence / {run.citationCount} citations</span>
                          <span>{run.sourceFamily ?? run.sourceOrigin ?? "unknown source"}</span>
                          <span>{formatDate(run.updatedAt ?? run.createdAt)}</span>
                        </div>
                        {run.trustScore !== null ? (
                          <div className="mt-1 text-xs text-[var(--agentx-danger)]">
                            trust {run.trustScore.toFixed(2)}
                          </div>
                        ) : null}
                      </div>
                    ))
                  )}
                </div>
              </section>

              <RetrievalTestPanel
                workspaceId={workspaceId}
                sources={drawerSources}
                defaultSourceId={sourceId}
                lockSource
              />

              <SourceChunkInspector
                workspaceId={workspaceId}
                sourceId={sourceId}
                focusChunkId={focusChunkId}
              />

              <section>
                <h3 className="text-sm font-semibold text-[var(--agentx-ink)]">Ingestion Jobs</h3>
                <div className="mt-2 overflow-hidden rounded-md border border-[var(--agentx-border)]">
                  {jobs.length === 0 ? (
                    <div className="px-3 py-4 text-sm text-[var(--agentx-ink-muted)]">No jobs</div>
                  ) : (
                    jobs.map((job) => (
                      <div
                        key={job.jobId}
                        className="border-b px-3 py-3 text-sm last:border-b-0"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="font-mono text-xs text-[var(--agentx-ink-muted)]">
                            {job.jobId.slice(0, 20)}
                          </span>
                          <ProcessStatusBadge status={job.status} />
                        </div>
                        <div className="mt-2">
                          <ProcessProgressBar
                            value={job.progressTotal ? (job.progressCurrent / job.progressTotal) * 100 : 0}
                            indeterminate={job.status === "running" && !job.progressTotal}
                          />
                        </div>
                        <div className="mt-2 grid gap-2 text-xs text-[var(--agentx-ink-muted)] sm:grid-cols-3">
                          <span>Stage: {job.currentStage ?? "-"}</span>
                          <span>Created: {formatDate(job.createdAt)}</span>
                          <span>Done: {formatDate(job.completedAt)}</span>
                        </div>
                        {job.errorMessage ? (
                          <p className="mt-2 text-xs text-[var(--agentx-danger)]">{job.errorMessage}</p>
                        ) : null}
                      </div>
                    ))
                  )}
                </div>
              </section>

              <section>
                <h3 className="text-sm font-semibold text-[var(--agentx-ink)]">Process Log</h3>
                <ProcessLogDrawer
                  events={events.map((event: IngestionEventItem) => ({
                    eventId: event.eventId,
                    eventType: event.eventType,
                    createdAt: event.createdAt ?? "",
                    message: event.message ?? undefined,
                    severity: event.severity,
                    source: "ingestion",
                    stage: event.stage ?? event.jobId.slice(0, 18),
                    payload: event.payload,
                  }))}
                  emptyLabel="No ingestion events"
                />
              </section>

              <section>
                <div className="flex items-center justify-between gap-3">
                  <h3 className="text-sm font-semibold text-[var(--agentx-ink)]">Evidence Preview</h3>
                  <span className="text-xs text-[var(--agentx-ink-muted)]">{evidencePreview.length} samples</span>
                </div>
                <div className="mt-2 space-y-3">
                  {evidencePreview.length === 0 ? (
                    <div className="rounded-md border border-[var(--agentx-border)] px-3 py-4 text-sm text-[var(--agentx-ink-muted)]">
                      No evidence preview
                    </div>
                  ) : (
                    evidencePreview.map((item: EvidencePreviewItem) => (
                      <div
                        key={item.chunkId}
                        className="rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] p-3"
                      >
                        <div className="flex flex-wrap items-center gap-2 text-xs text-[var(--agentx-ink-muted)]">
                          <span className="inline-flex items-center gap-1 font-medium text-[var(--agentx-ink)]">
                            <Eye className="h-3.5 w-3.5" />
                            {item.sourceTitle ?? source?.displayName ?? "Evidence"}
                          </span>
                          {item.sourceFamily ? (
                            <span className="rounded-md bg-[var(--agentx-surface)] px-1.5 py-0.5">
                              {item.sourceFamily}
                            </span>
                          ) : null}
                          <span
                            className={`rounded-md px-1.5 py-0.5 ${
                              item.citationSafe
                                ? "bg-[var(--agentx-accent-soft)] text-[var(--agentx-accent)]"
                                : "bg-[var(--agentx-warning-soft)] text-[var(--agentx-warning)]"
                            }`}
                          >
                            {item.citationSafe ? "citation safe" : "needs review"}
                          </span>
                          {item.sectionTitle ? <span>{item.sectionTitle}</span> : null}
                          {item.pageNumber ? <span>p.{item.pageNumber}</span> : null}
                          {item.tokenCount ? <span>{item.tokenCount} tokens</span> : null}
                        </div>
                        <p className="mt-2 whitespace-pre-wrap text-sm leading-6 text-[var(--agentx-ink)]">
                          {item.textPreview}
                        </p>
                        <NormalizationMetadataPanel metadata={item.metadata} compact />
                        <div className="mt-2 font-mono text-[11px] text-[var(--agentx-ink-muted)]">
                          {item.chunkId.slice(0, 32)}
                        </div>
                      </div>
                    ))
                  )}
                </div>
              </section>

            </>
          )}
        </div>
      </aside>
    </div>
  );
}

export function SourcePanelPage() {
  const { workspaceId } = useParams();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const query = useSourceLibrary(workspaceId);
  const addUrl = useAddUrlSource(workspaceId!);
  const addText = useAddTextSource(workspaceId!);
  const uploadFile = useUploadFileSource(workspaceId!);
  const reingest = useReingestSource(workspaceId!);
  const deleteSource = useDeleteWorkspaceSource(workspaceId!);

  const [showUrl, setShowUrl] = useState(false);
  const [showText, setShowText] = useState(false);
  const [showFile, setShowFile] = useState(false);
  const [selectedSourceId, setSelectedSourceId] = useState<string | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<SourceItem | null>(null);
  const [deleteMessage, setDeleteMessage] = useState<string | null>(null);
  const [sourceSearch, setSourceSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [typeFilter, setTypeFilter] = useState("all");
  const [sourceNotice, setSourceNotice] = useState<string | null>(null);
  const appliedSourceParamRef = useRef<string | null>(null);
  const [reingestingSourceIds, setReingestingSourceIds] = useState<Set<string>>(
    () => new Set(),
  );

  const data = query.data;
  const sources = data?.sources ?? [];
  const activeJobs = data?.activeJobs ?? [];
  const recentEvents = data?.recentEvents ?? [];
  const totals = data?.totals;
  const healthStatus = totals?.healthStatus ?? "empty";

  const handleReingest = (sourceId: string) => {
    setReingestingSourceIds((current) => new Set(current).add(sourceId));
    reingest.mutate(sourceId, {
      onSettled: () => {
        setReingestingSourceIds((current) => {
          const next = new Set(current);
          next.delete(sourceId);
          return next;
        });
      },
    });
  };

  const sortedSources = useMemo(
    () =>
      [...sources].sort((a, b) =>
        (b.updatedAt ?? "").localeCompare(a.updatedAt ?? ""),
      ),
    [sources],
  );
  const statusOptions = useMemo(
    () => Array.from(new Set(sortedSources.map((source) => source.status).filter(Boolean))).sort(),
    [sortedSources],
  );
  const typeOptions = useMemo(
    () => Array.from(new Set(sortedSources.map((source) => source.sourceType).filter(Boolean))).sort(),
    [sortedSources],
  );
  const filteredSources = useMemo(() => {
    const term = sourceSearch.trim().toLowerCase();
    return sortedSources.filter((source) => {
      const matchesSearch = !term || [
        source.displayName,
        source.workspaceSourceId,
        source.sourceType,
        source.status,
      ].some((value) => String(value ?? "").toLowerCase().includes(term));
      const matchesStatus = statusFilter === "all" || source.status === statusFilter;
      const matchesType = typeFilter === "all" || source.sourceType === typeFilter;
      return matchesSearch && matchesStatus && matchesType;
    });
  }, [sortedSources, sourceSearch, statusFilter, typeFilter]);
  const failedSources = sortedSources.filter(
    (source) =>
      source.status === "failed" ||
      source.ingestionStatus === "failed" ||
      Boolean(source.metadata.error_message),
  );
  const activeSourceById = useMemo(
    () => new Map(sortedSources.map((source) => [source.workspaceSourceId, source])),
    [sortedSources],
  );
  const requestedSourceId = searchParams.get("source");
  const requestedChunkId = searchParams.get("chunk") || undefined;
  const closeSourceDetail = () => {
    if (requestedSourceId) {
      appliedSourceParamRef.current = requestedSourceId;
    }
    setSelectedSourceId(null);
    if (requestedSourceId && workspaceId) {
      navigate(`/workspaces/${workspaceId}/sources`, { replace: true });
    }
  };

  useEffect(() => {
    if (!requestedSourceId) {
      appliedSourceParamRef.current = null;
      return;
    }
    if (
      requestedSourceId !== selectedSourceId
      && requestedSourceId !== appliedSourceParamRef.current
      && activeSourceById.has(requestedSourceId)
    ) {
      appliedSourceParamRef.current = requestedSourceId;
      setSelectedSourceId(requestedSourceId);
    }
  }, [activeSourceById, requestedSourceId, selectedSourceId]);

  if (query.isLoading) return <LoadingState label="Loading source library..." />;
  if (query.isError) return <ErrorState error={query.error} />;

  const confirmDeleteSource = async () => {
    if (!deleteTarget) return;
    try {
      setDeleteMessage(null);
      await deleteSource.mutateAsync(deleteTarget.workspaceSourceId);
      setSelectedSourceId(null);
      setDeleteTarget(null);
    } catch (error) {
      setDeleteMessage(error instanceof Error ? error.message : "Delete source failed");
    }
  };

  return (
    <div className="space-y-5">
      <div className="agentx-panel">
        <div className="agentx-panel-header flex flex-wrap items-start justify-between gap-4 px-5 py-4">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--agentx-accent)]">Source Lifecycle</p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-[var(--agentx-ink)]">Workspace Sources</h1>
          <p className="mt-2 max-w-3xl text-sm leading-6 text-[var(--agentx-ink-muted)]">
            Manage long-term reusable sources. Research-run discoveries and run evidence stay attached to each run unless you explicitly save them here.
          </p>
          <div
            className={`mt-2 inline-flex items-center gap-2 rounded-[8px] border px-2.5 py-1.5 text-sm ${healthTone(healthStatus)}`}
          >
            {healthStatus === "healthy" ? (
              <CheckCircle2 className="h-4 w-4" />
            ) : healthStatus === "attention_needed" ? (
              <AlertCircle className="h-4 w-4" />
            ) : (
              <Database className="h-4 w-4" />
            )}
            {healthStatus.split("_").join(" ")}
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          <ActionButton
            type="button"
            icon={LinkIcon}
            onClick={() => setShowUrl(true)}
          >
            Add URL
          </ActionButton>
          <ActionButton
            type="button"
            icon={FileText}
            onClick={() => setShowText(true)}
          >
            Add Text
          </ActionButton>
          <ActionButton
            type="button"
            icon={Upload}
            variant="primary"
            onClick={() => setShowFile(true)}
          >
            Upload File
          </ActionButton>
        </div>
        </div>
        {sourceNotice ? (
          <div className="border-b border-[var(--agentx-border)] bg-[var(--agentx-data-soft)] px-5 py-3 text-sm leading-6 text-[var(--agentx-data)]" role="status">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span>{sourceNotice}</span>
              <button
                type="button"
                className="rounded-md px-2 py-1 text-xs font-medium hover:bg-[var(--agentx-surface)]"
                onClick={() => setSourceNotice(null)}
              >
                Dismiss
              </button>
            </div>
          </div>
        ) : null}
        <div className="grid grid-cols-2 gap-3 p-4 xl:grid-cols-6">
          <MetricCard label="Workspace" value={totals?.totalSources ?? 0} icon={Archive} detail="saved sources" />
          <MetricCard label="Ready" value={totals?.readySources ?? 0} icon={CheckCircle2} tone="success" detail="retrievable" />
          <MetricCard
            label="Ingesting"
            value={(totals?.ingestingSources ?? 0) + (totals?.runningJobs ?? 0)}
            icon={RefreshCw}
            tone="info"
            detail="processing"
          />
          <MetricCard
            label="Failed"
            value={totals?.failedSources ?? 0}
            icon={AlertCircle}
            tone={(totals?.failedSources ?? 0) > 0 ? "danger" : "neutral"}
            detail="needs attention"
          />
          <MetricCard label="Chunks" value={totals?.totalChunks ?? 0} icon={Database} detail="workspace index" />
          <MetricCard label="Active Jobs" value={activeJobs.length} icon={RefreshCw} tone={activeJobs.length > 0 ? "info" : "neutral"} detail="ingestion queue" />
        </div>
      </div>

      <SourceLifecycleStrip
        workspaceCount={totals?.totalSources ?? sortedSources.length}
        readyCount={totals?.readySources ?? 0}
        chunkCount={totals?.totalChunks ?? 0}
      />

      {activeJobs.length > 0 && (
        <section className="agentx-panel p-4">
          <h2 className="text-sm font-semibold text-[var(--agentx-ink)]">Active Ingestion</h2>
          <div className="mt-3 grid gap-2 lg:grid-cols-2">
            {activeJobs.map((job: IngestionJobItem) => (
              <div key={job.jobId} className="rounded-[8px] border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-3 py-2">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono text-xs text-[var(--agentx-ink-muted)]">
                    {job.jobId.slice(0, 18)}
                  </span>
                  <ProcessStatusBadge status={job.status} />
                </div>
                <div className="mt-2 text-xs text-[var(--agentx-ink-muted)]">
                  {job.currentStage ?? "stage pending"}
                </div>
                <div className="mt-2">
                  <ProcessProgressBar
                    value={job.progressTotal ? (job.progressCurrent / job.progressTotal) * 100 : 0}
                    indeterminate={job.status === "running" && !job.progressTotal}
                  />
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      <div className="grid min-w-0 gap-5 xl:grid-cols-[minmax(0,1fr)_340px]">
        <SectionCard
          title="Workspace Source Inventory"
          description="Only user-uploaded, manually added, or promoted sources are listed here."
          actions={(
            <span className="agentx-chip px-2 py-1">
              {filteredSources.length} of {sortedSources.length}
            </span>
          )}
          className="min-w-0 overflow-hidden"
        >
          <div className="border-b border-[var(--agentx-border)] px-4 py-3">
            <div className="flex items-center justify-between gap-3">
              <div className="text-xs leading-5 text-[var(--agentx-ink-muted)]">
                Search and filter reusable workspace sources. Run-only evidence is inspected from each Research Run.
              </div>
            </div>
            <div className="mt-3 grid gap-2 md:grid-cols-[minmax(0,1fr)_160px_150px]">
              <label className="relative block">
                <Search className="pointer-events-none absolute left-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-[var(--agentx-ink-faint)]" />
                <input
                  aria-label="Search sources"
                  value={sourceSearch}
                  onChange={(event) => setSourceSearch(event.target.value)}
                  className="agentx-input py-2 pl-8 pr-3 text-sm"
                  placeholder="Search sources"
                />
              </label>
              <select
                aria-label="Filter sources by status"
                value={statusFilter}
                onChange={(event) => setStatusFilter(event.target.value)}
                className="agentx-input px-2 py-2 text-sm"
              >
                <option value="all">All statuses</option>
                {statusOptions.map((status) => (
                  <option key={status} value={status}>
                    {status}
                  </option>
                ))}
              </select>
              <select
                aria-label="Filter sources by type"
                value={typeFilter}
                onChange={(event) => setTypeFilter(event.target.value)}
                className="agentx-input px-2 py-2 text-sm"
              >
                <option value="all">All types</option>
                {typeOptions.map((type) => (
                  <option key={type} value={type}>
                    {type}
                  </option>
                ))}
              </select>
            </div>
          </div>
          <div className="space-y-3 p-4 md:hidden">
            {sortedSources.length === 0 ? (
              <SourceInventoryEmptyState
                onUpload={() => setShowFile(true)}
                onAddUrl={() => setShowUrl(true)}
                onAddText={() => setShowText(true)}
              />
            ) : null}
            {sortedSources.length > 0 && filteredSources.length === 0 ? (
              <div className="rounded-[8px] border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-3 py-4 text-center text-sm text-[var(--agentx-ink-muted)]">
                No matching sources
              </div>
            ) : null}
            {filteredSources.map((source) => {
              const sourceId = source.workspaceSourceId;
              const isReingestingSource = reingestingSourceIds.has(sourceId);
              return (
                <article key={sourceId} className="rounded-[8px] border border-[var(--agentx-border)] bg-[var(--agentx-surface)] p-3 shadow-[var(--agentx-shadow-tight)]">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <h3 className="truncate text-sm font-semibold text-[var(--agentx-ink)]">{source.displayName}</h3>
                      <div className="mt-1 truncate font-mono text-[11px] text-[var(--agentx-ink-faint)]">
                        {sourceId.slice(0, 24)}
                      </div>
                    </div>
                    <ProcessStatusBadge status={source.status} />
                  </div>
                  <div className="mt-3 grid grid-cols-2 gap-2 text-xs">
                    <div className="agentx-kv-row">
                      <span className="text-[var(--agentx-ink-muted)]">Type</span>
                      <span className="inline-flex items-center gap-1 font-medium text-[var(--agentx-ink)]">
                        {sourceIcon(source.sourceType)}
                        {source.sourceType}
                      </span>
                    </div>
                    <div className="agentx-kv-row">
                      <span className="text-[var(--agentx-ink-muted)]">Chunks</span>
                      <span className="font-mono font-semibold text-[var(--agentx-ink)]">{source.chunkCount}</span>
                    </div>
                    <div className="agentx-kv-row col-span-2">
                      <span className="text-[var(--agentx-ink-muted)]">Updated</span>
                      <span className="truncate text-[var(--agentx-ink)]">{formatDate(source.updatedAt)}</span>
                    </div>
                  </div>
                  <div className="mt-3 flex gap-2">
                    <ActionButton
                      type="button"
                      size="sm"
                      icon={Eye}
                      onClick={() => setSelectedSourceId(sourceId)}
                    >
                      Preview
                    </ActionButton>
                    <ActionButton
                      type="button"
                      size="sm"
                      icon={RefreshCw}
                      disabled={isReingestingSource}
                      onClick={() => handleReingest(sourceId)}
                    >
                      {isReingestingSource ? "Reingesting" : "Reingest"}
                    </ActionButton>
                  </div>
                </article>
              );
            })}
          </div>
          <div className="hidden overflow-x-auto md:block">
            <table aria-label="Source inventory table" className="agentx-table min-w-[640px] text-left text-sm">
              <thead>
                <tr>
                  <th className="px-4 py-3">Name</th>
                  <th className="px-4 py-3">Type</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Chunks</th>
                  <th className="px-4 py-3">Updated</th>
                  <th className="px-4 py-3">Actions</th>
                </tr>
              </thead>
              <tbody>
                {sortedSources.length === 0 && (
                  <tr>
                    <td colSpan={6} className="px-4 py-10">
                      <SourceInventoryEmptyState
                        onUpload={() => setShowFile(true)}
                        onAddUrl={() => setShowUrl(true)}
                        onAddText={() => setShowText(true)}
                      />
                    </td>
                  </tr>
                )}
                {sortedSources.length > 0 && filteredSources.length === 0 && (
                  <tr>
                    <td colSpan={6} className="px-4 py-8 text-center text-sm text-[var(--agentx-ink-muted)]">
                      No matching sources
                    </td>
                  </tr>
                )}
                {filteredSources.map((source) => {
                  const sourceId = source.workspaceSourceId;
                  const isReingestingSource = reingestingSourceIds.has(sourceId);
                  return (
                    <tr key={sourceId}>
                      <td className="px-4 py-3">
                        <div className="max-w-[360px] truncate font-medium text-[var(--agentx-ink)]">
                          {source.displayName}
                        </div>
                        <div className="mt-1 font-mono text-[11px] text-[var(--agentx-ink-faint)]">
                          {sourceId.slice(0, 24)}
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        <span className="agentx-chip px-2 py-1">
                          {sourceIcon(source.sourceType)}
                          {source.sourceType}
                        </span>
                      </td>
                      <td className="px-4 py-3">
                        <ProcessStatusBadge status={source.status} />
                      </td>
                      <td className="px-4 py-3 text-[var(--agentx-ink)]">{source.chunkCount}</td>
                      <td className="px-4 py-3 text-xs text-[var(--agentx-ink-muted)]">{formatDate(source.updatedAt)}</td>
                      <td className="px-4 py-3">
                        <div className="flex items-center gap-1">
                          <button
                            className="min-h-9 min-w-9 rounded-md p-1.5 text-[var(--agentx-ink-muted)] hover:bg-[var(--agentx-data-soft)] hover:text-[var(--agentx-data)]"
                            onClick={() => setSelectedSourceId(sourceId)}
                            aria-label="Preview"
                            title="Preview"
                          >
                            <Eye className="h-4 w-4" />
                          </button>
                          <button
                            className="min-h-9 min-w-9 rounded-md p-1.5 text-[var(--agentx-ink-muted)] hover:bg-[var(--agentx-data-soft)] hover:text-[var(--agentx-data)] disabled:opacity-50"
                            disabled={isReingestingSource}
                            onClick={() => handleReingest(sourceId)}
                            aria-label="Reingest"
                            title="Reingest"
                          >
                            <RefreshCw className={`h-4 w-4 ${isReingestingSource ? "animate-spin" : ""}`} />
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </SectionCard>

        <aside className="min-w-0 space-y-5">
          <section className="agentx-panel p-4">
            <div className="flex items-center justify-between gap-3">
              <h2 className="text-sm font-semibold text-[var(--agentx-ink)]">Knowledge Health</h2>
              <span className={`rounded-md border px-2 py-1 text-xs ${healthTone(healthStatus)}`}>
                {healthStatus.split("_").join(" ")}
              </span>
            </div>
            <div className="mt-3 grid grid-cols-2 gap-2 text-xs">
              <div className="rounded-md bg-[var(--agentx-accent-soft)] px-3 py-2 text-[var(--agentx-accent)]">
                <div className="font-semibold">{totals?.readySources ?? 0}</div>
                <div>ready sources</div>
              </div>
              <div className="rounded-md bg-[var(--agentx-data-soft)] px-3 py-2 text-[var(--agentx-data)]">
                <div className="font-semibold">{activeJobs.length}</div>
                <div>active jobs</div>
              </div>
              <div className="rounded-md bg-[var(--agentx-danger-soft)] px-3 py-2 text-[var(--agentx-danger)]">
                <div className="font-semibold">{failedSources.length}</div>
                <div>needs attention</div>
              </div>
              <div className="rounded-md bg-[var(--agentx-surface-subtle)] px-3 py-2 text-[var(--agentx-ink-muted)]">
                <div className="font-semibold">{totals?.totalChunks ?? 0}</div>
                <div>chunks indexed</div>
              </div>
            </div>

            {(failedSources.length > 0 || activeJobs.length > 0) && (
              <div className="mt-4 space-y-2">
                {failedSources.slice(0, 4).map((source) => {
                  const error = source.metadata.error_message
                    ? String(source.metadata.error_message)
                    : "Ingestion failed";
                  return (
                    <button
                      key={source.workspaceSourceId}
                      type="button"
                      className="w-full rounded-md border border-[var(--agentx-danger)] bg-[var(--agentx-danger-soft)] px-3 py-2 text-left hover:bg-[var(--agentx-surface)]"
                      onClick={() => setSelectedSourceId(source.workspaceSourceId)}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="truncate text-sm font-medium text-[var(--agentx-danger)]">
                          {source.displayName}
                        </span>
                        <AlertCircle className="h-4 w-4 shrink-0 text-[var(--agentx-danger)]" />
                      </div>
                      <div className="mt-1 line-clamp-2 text-xs text-[var(--agentx-danger)]">{error}</div>
                    </button>
                  );
                })}
                {activeJobs.slice(0, 4).map((job) => {
                  const activeSource = job.workspaceSourceId
                    ? activeSourceById.get(job.workspaceSourceId)
                    : null;
                  return (
                    <button
                      key={job.jobId}
                      type="button"
                      className="w-full rounded-md border border-[var(--agentx-border)] px-3 py-2 text-left hover:bg-[var(--agentx-surface-subtle)]"
                      onClick={() => {
                        if (job.workspaceSourceId) setSelectedSourceId(job.workspaceSourceId);
                      }}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="truncate text-sm font-medium text-[var(--agentx-ink)]">
                          {activeSource?.displayName ?? job.jobId.slice(0, 18)}
                        </span>
                        <ProcessStatusBadge status={job.status} />
                      </div>
                      <div className="mt-2">
                        <ProcessProgressBar
                          value={job.progressTotal ? (job.progressCurrent / job.progressTotal) * 100 : 0}
                          indeterminate={job.status === "running" && !job.progressTotal}
                        />
                      </div>
                      <div className="mt-1 text-xs text-[var(--agentx-ink-muted)]">
                        {job.currentStage ?? "stage pending"}
                      </div>
                    </button>
                  );
                })}
              </div>
            )}
          </section>

          <RetrievalTestPanel workspaceId={workspaceId!} sources={sortedSources} />
          <section className="agentx-panel p-4">
            <h2 className="text-sm font-semibold text-[var(--agentx-ink)]">Recent Process Log</h2>
            <ProcessLogDrawer
              events={recentEvents.slice(0, 12).map((event: IngestionEventItem) => ({
                eventId: event.eventId,
                eventType: event.eventType,
                createdAt: event.createdAt ?? "",
                message: event.message ?? undefined,
                severity: event.severity,
                source: "ingestion",
                stage: event.stage ?? event.jobId.slice(0, 18),
                payload: event.payload,
              }))}
              emptyLabel="No ingestion events"
            />
          </section>
        </aside>
      </div>

      <AddUrlDialog
        open={showUrl}
        onClose={() => setShowUrl(false)}
        onSubmit={(url, title) => addUrl.mutate(
          { url, title },
          {
            onSuccess: () => setSourceNotice("URL source added. Ingestion status will appear in Active Ingestion and the source inventory."),
            onError: (error) => setSourceNotice(error instanceof Error ? error.message : "URL source could not be added."),
          },
        )}
        pending={addUrl.isPending}
      />
      <AddTextDialog
        open={showText}
        onClose={() => setShowText(false)}
        onSubmit={(title, body) => addText.mutate(
          { title, text: body },
          {
            onSuccess: () => setSourceNotice("Text source added. It will become available for research after ingestion finishes."),
            onError: (error) => setSourceNotice(error instanceof Error ? error.message : "Text source could not be added."),
          },
        )}
        pending={addText.isPending}
      />
      <UploadFileDialog
        open={showFile}
        onClose={() => setShowFile(false)}
        onSubmit={async (file, title) => {
          await uploadFile.mutateAsync(
            { file, title },
            {
              onSuccess: () => setSourceNotice("File uploaded. Parsing, cleaning, chunking, and indexing will show in Active Ingestion."),
              onError: (error) => setSourceNotice(error instanceof Error ? error.message : "File upload failed."),
            },
          );
        }}
        pending={uploadFile.isPending}
      />
      <DialogFrame
        open={Boolean(deleteTarget)}
        title="Delete Source"
        onClose={() => {
          if (!deleteSource.isPending) setDeleteTarget(null);
        }}
      >
        {deleteTarget ? (
          <div className="mt-4 space-y-3">
            <div className="rounded-[7px] border border-[var(--agentx-danger)] bg-[var(--agentx-danger-soft)] px-3 py-2 text-sm text-[var(--agentx-danger)]">
              This removes the source from the workspace library. Historical run evidence remains available from run-scoped evidence.
            </div>
            <div className="rounded-[7px] border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-3 py-2 text-sm">
              <div className="font-semibold text-[var(--agentx-ink)]">{deleteTarget.displayName}</div>
              <div className="mt-1 text-xs text-[var(--agentx-ink-muted)]">
                {deleteTarget.status} · {deleteTarget.chunkCount} chunks · {deleteTarget.sourceType}
              </div>
            </div>
            {deleteMessage ? <div className="text-sm text-[var(--agentx-danger)]">{deleteMessage}</div> : null}
            <div className="flex justify-end gap-2">
              <ActionButton
                type="button"
                disabled={deleteSource.isPending}
                size="sm"
                variant="secondary"
                onClick={() => setDeleteTarget(null)}
              >
                Cancel
              </ActionButton>
              <ActionButton
                type="button"
                disabled={deleteSource.isPending}
                size="sm"
                variant="danger"
                onClick={() => void confirmDeleteSource()}
              >
                {deleteSource.isPending ? "Deleting..." : "Delete Source"}
              </ActionButton>
            </div>
          </div>
        ) : null}
      </DialogFrame>
      {selectedSourceId && workspaceId && (
        <SourceDetailDrawer
          sourceId={selectedSourceId}
          workspaceId={workspaceId}
          focusChunkId={requestedChunkId}
          onClose={closeSourceDetail}
          onDelete={(source) => {
            setDeleteMessage(null);
            setDeleteTarget(source);
          }}
          onReingest={handleReingest}
          deleting={deleteSource.isPending && deleteTarget?.workspaceSourceId === selectedSourceId}
          reingesting={reingestingSourceIds.has(selectedSourceId)}
        />
      )}
    </div>
  );
}
