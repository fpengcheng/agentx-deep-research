import { useSourceLibrary } from "@/features/sources/api";
import type { SourceItem } from "@/features/sources/types";
import type { SourceSelection } from "@/features/qa/types";

type Props = {
  workspaceId: string;
  value: SourceSelection;
  onChange: (sel: SourceSelection) => void;
};

export function SourceSelector({ workspaceId, value, onChange }: Props) {
  const query = useSourceLibrary(workspaceId);

  const sources = query.data?.sources ?? [];
  const readySources = sources.filter((source: SourceItem) => source.status === "ready" && !source.isDeleted);

  return (
    <div className="agentx-panel p-4">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h3 className="text-sm font-semibold text-[var(--agentx-ink)]">Source Scope</h3>
          <p className="mt-1 text-xs leading-5 text-[var(--agentx-ink-muted)]">{readySources.length} ready source(s)</p>
        </div>
      </div>
      <div className="mt-3 space-y-2 text-sm">
        <label className="flex min-h-10 cursor-pointer items-center gap-2 rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-3 py-2 text-[var(--agentx-ink-muted)] hover:bg-[var(--agentx-primary-soft)] hover:text-[var(--agentx-primary)]">
          <input
            type="radio"
            checked={value.mode === "all_ready"}
            onChange={() => onChange({ mode: "all_ready", workspaceSourceIds: [] })}
          />
          All ready sources
        </label>
        <label className="flex min-h-10 cursor-pointer items-center gap-2 rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-3 py-2 text-[var(--agentx-ink-muted)] hover:bg-[var(--agentx-primary-soft)] hover:text-[var(--agentx-primary)]">
          <input
            type="radio"
            checked={value.mode === "explicit"}
            onChange={() => onChange({ mode: "explicit", workspaceSourceIds: [] })}
          />
          Select sources
        </label>
      </div>

      {value.mode === "explicit" && (
        <div className="mt-3 max-h-56 space-y-1 overflow-y-auto rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] p-2">
          {readySources.length === 0 ? (
            <div className="px-2 py-3 text-xs text-[var(--agentx-ink-muted)]">No ready sources are available.</div>
          ) : null}
          {readySources
            .map((source: SourceItem) => {
              const sid = source.workspaceSourceId;
              return (
                <label key={sid} className="flex min-h-9 cursor-pointer items-center gap-2 rounded-md px-2 py-1.5 text-xs text-[var(--agentx-ink-muted)] hover:bg-[var(--agentx-surface)]">
                  <input
                    type="checkbox"
                    checked={value.workspaceSourceIds.includes(sid)}
                    onChange={() => {
                      const next = value.workspaceSourceIds.includes(sid)
                        ? value.workspaceSourceIds.filter((id) => id !== sid)
                        : [...value.workspaceSourceIds, sid];
                      onChange({ ...value, workspaceSourceIds: next });
                    }}
                  />
                  <span className="min-w-0 truncate">{source.displayName || sid}</span>
                </label>
              );
            })}
        </div>
      )}
    </div>
  );
}
