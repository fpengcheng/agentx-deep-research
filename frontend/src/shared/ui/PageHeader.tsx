export function PageHeader({
  title,
  description,
  eyebrow,
}: {
  title: string;
  description?: string;
  eyebrow?: string;
}) {
  return (
    <div className="min-w-0">
      {eyebrow ? (
        <p className="text-[11px] font-semibold uppercase tracking-[0.2em] text-[var(--agentx-accent)]">{eyebrow}</p>
      ) : null}
      <h1 className="mt-1 break-words text-2xl font-semibold tracking-tight text-[var(--agentx-ink)]">{title}</h1>
      {description ? (
        <p className="mt-2 max-w-3xl text-sm leading-6 text-[var(--agentx-ink-muted)]">{description}</p>
      ) : null}
    </div>
  );
}
