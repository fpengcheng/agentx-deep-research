export function LoadingState({ label = "Loading..." }: { label?: string }) {
  return (
    <div className="rounded-[8px] border border-[var(--agentx-border)] bg-[var(--agentx-surface)] p-5 shadow-[var(--agentx-shadow)]">
      <div className="flex items-center gap-3">
        <span className="h-2.5 w-2.5 rounded-full bg-[var(--agentx-accent)] motion-safe:animate-pulse" />
        <div className="text-sm font-medium text-[var(--agentx-ink)]">{label}</div>
      </div>
      <div className="mt-4 grid gap-2">
        <div className="h-3 w-3/4 rounded bg-[var(--agentx-surface-muted)] motion-safe:animate-pulse" />
        <div className="h-3 w-1/2 rounded bg-[var(--agentx-surface-muted)] motion-safe:animate-pulse" />
      </div>
    </div>
  );
}
