import { Activity, AlertCircle, CheckCircle2, Clock3, RefreshCw, XCircle } from "lucide-react";
import { cn } from "@/shared/utils/cn";

export type ProcessEventLike = {
  eventId?: string;
  eventType?: string;
  createdAt?: string;
  message?: string;
  severity?: string;
  source?: string;
  stage?: string;
  payload?: Record<string, unknown>;
};

const statusTone: Record<string, string> = {
  completed: "border-[var(--agentx-accent)] bg-[var(--agentx-accent-soft)] text-[var(--agentx-accent)]",
  success: "border-[var(--agentx-accent)] bg-[var(--agentx-accent-soft)] text-[var(--agentx-accent)]",
  succeeded: "border-[var(--agentx-accent)] bg-[var(--agentx-accent-soft)] text-[var(--agentx-accent)]",
  covered: "border-[var(--agentx-accent)] bg-[var(--agentx-accent-soft)] text-[var(--agentx-accent)]",
  active: "border-[var(--agentx-accent)] bg-[var(--agentx-accent-soft)] text-[var(--agentx-accent)]",
  running: "border-[var(--agentx-data)] bg-[var(--agentx-data-soft)] text-[var(--agentx-data)]",
  generating: "border-[var(--agentx-data)] bg-[var(--agentx-data-soft)] text-[var(--agentx-data)]",
  ingesting: "border-[var(--agentx-data)] bg-[var(--agentx-data-soft)] text-[var(--agentx-data)]",
  pending: "border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] text-[var(--agentx-ink-muted)]",
  queued: "border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] text-[var(--agentx-ink-muted)]",
  weak: "border-[var(--agentx-warning)] bg-[var(--agentx-warning-soft)] text-[var(--agentx-warning)]",
  missing: "border-[var(--agentx-warning)] bg-[var(--agentx-warning-soft)] text-[var(--agentx-warning)]",
  failed: "border-[var(--agentx-danger)] bg-[var(--agentx-danger-soft)] text-[var(--agentx-danger)]",
  error: "border-[var(--agentx-danger)] bg-[var(--agentx-danger-soft)] text-[var(--agentx-danger)]",
  cancel_requested: "border-[var(--agentx-border)] bg-[var(--agentx-surface-muted)] text-[var(--agentx-ink-muted)]",
  canceled: "border-[var(--agentx-border)] bg-[var(--agentx-surface-muted)] text-[var(--agentx-ink-muted)]",
  cancelled: "border-[var(--agentx-border)] bg-[var(--agentx-surface-muted)] text-[var(--agentx-ink-muted)]",
};

function iconForStatus(status: string) {
  const normalized = status.toLowerCase();
  if (["completed", "success", "succeeded", "covered", "active"].includes(normalized)) return CheckCircle2;
  if (["failed", "error"].includes(normalized)) return AlertCircle;
  if (["cancel_requested", "canceled", "cancelled"].includes(normalized)) return XCircle;
  if (["pending", "queued"].includes(normalized)) return Clock3;
  return Activity;
}

function isLiveStatus(status: string) {
  return ["running", "generating"].includes(status.toLowerCase());
}

export function ProcessStatusBadge({
  status,
  label,
}: {
  status: string;
  label?: string;
}) {
  const normalized = status.toLowerCase();
  const Icon = iconForStatus(normalized);
  return (
    <span className={cn(
      "inline-flex items-center gap-1.5 rounded-md border px-2 py-1 text-xs font-medium transition-colors duration-150",
      statusTone[normalized] ?? "border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] text-[var(--agentx-ink-muted)]",
    )}>
      <Icon className={cn("h-3.5 w-3.5", isLiveStatus(normalized) && "motion-safe:animate-pulse")} />
      {label ?? status}
    </span>
  );
}

export function ProcessProgressBar({
  value,
  indeterminate = false,
}: {
  value?: number;
  indeterminate?: boolean;
}) {
  const normalized = Math.max(0, Math.min(100, Number(value ?? 0)));
  return (
    <div className="h-2 overflow-hidden rounded-full bg-[var(--agentx-surface-muted)]">
      <div
        className={cn(
          "h-full rounded-full bg-[var(--agentx-accent)] transition-[width] duration-500 ease-out",
          indeterminate && "w-1/3 animate-pulse",
        )}
        style={indeterminate ? undefined : { width: `${normalized}%` }}
      />
    </div>
  );
}

export function ProcessLogDrawer({
  events,
  errors = [],
  emptyLabel = "Process events will appear here as the flow advances.",
}: {
  events: ProcessEventLike[];
  errors?: ProcessEventLike[];
  emptyLabel?: string;
}) {
  const merged = [...errors, ...events].slice(0, 60);
  return (
    <div className="max-h-[520px] space-y-3 overflow-y-auto p-4">
      {merged.length === 0 && (
        <div className="rounded-md bg-[var(--agentx-surface-subtle)] p-3 text-sm text-[var(--agentx-ink-muted)]">
          {emptyLabel}
        </div>
      )}
      {merged.map((event, index) => {
        const severity = event.severity ?? "info";
        const isError = severity === "error";
        const payload = event.payload ?? {};
        return (
          <div key={event.eventId || String(index)} className={cn(
            "rounded-md border p-3",
            isError
              ? "border-[var(--agentx-danger)] bg-[var(--agentx-danger-soft)]"
              : "border-[var(--agentx-border)] bg-[var(--agentx-surface)]",
          )}>
            <div className="flex items-start gap-2">
              {isError ? (
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-[var(--agentx-danger)]" />
              ) : (
                <Activity className="mt-0.5 h-4 w-4 shrink-0 text-[var(--agentx-data)]" />
              )}
              <div className="min-w-0 flex-1">
                <div className="flex items-center justify-between gap-2">
                  <div className="truncate text-sm font-medium text-[var(--agentx-ink)]">
                    {event.message || event.eventType || "event"}
                  </div>
                  <span className="shrink-0 text-[11px] text-[var(--agentx-ink-muted)]">
                    {(event.createdAt ?? "").slice(0, 19)}
                  </span>
                </div>
                <div className="mt-1 flex flex-wrap gap-1.5 text-[11px] text-[var(--agentx-ink-muted)]">
                  <span className="rounded bg-[var(--agentx-surface-subtle)] px-1.5 py-0.5">{event.source ?? "flow"}</span>
                  {event.stage ? <span className="rounded bg-[var(--agentx-surface-subtle)] px-1.5 py-0.5">{event.stage}</span> : null}
                  <span className="rounded bg-[var(--agentx-surface-subtle)] px-1.5 py-0.5">{event.eventType ?? "event"}</span>
                </div>
                {Object.keys(payload).length > 0 && (
                  <pre className="mt-2 max-h-24 overflow-auto rounded bg-[var(--agentx-surface-subtle)] p-2 text-[11px] leading-relaxed text-[var(--agentx-ink-muted)]">
                    {JSON.stringify(payload, null, 2)}
                  </pre>
                )}
              </div>
            </div>
          </div>
        );
      })}
    </div>
  );
}

export function RetryAction({
  onClick,
  disabled,
  label = "Retry",
}: {
  onClick: () => void;
  disabled?: boolean;
  label?: string;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      className="inline-flex items-center gap-1.5 rounded-md bg-[var(--agentx-danger)] px-4 py-2 text-sm font-medium text-white hover:bg-[#8f1f17] disabled:opacity-50"
    >
      <RefreshCw className="h-4 w-4" />
      {label}
    </button>
  );
}

export function CancelAction({
  onClick,
  disabled,
  label = "Cancel",
}: {
  onClick: () => void;
  disabled?: boolean;
  label?: string;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      className="inline-flex items-center gap-1.5 rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-3 py-1.5 text-sm font-medium text-[var(--agentx-ink-muted)] hover:bg-[var(--agentx-surface-muted)] disabled:opacity-50"
    >
      <XCircle className="h-4 w-4" />
      {label}
    </button>
  );
}
