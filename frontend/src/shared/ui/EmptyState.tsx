export function EmptyState({
  title,
  description,
}: {
  title: string;
  description?: string;
}) {
  return (
    <div className="rounded-[8px] border border-dashed border-[var(--agentx-border-strong)] bg-[var(--agentx-surface)] p-8 text-center shadow-[var(--agentx-shadow-tight)]">
      <h2 className="font-semibold text-[var(--agentx-ink)]">{title}</h2>
      {description ? (
        <p className="mx-auto mt-2 max-w-xl text-sm leading-6 text-[var(--agentx-ink-muted)]">{description}</p>
      ) : null}
    </div>
  );
}
