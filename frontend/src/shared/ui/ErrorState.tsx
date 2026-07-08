export function ErrorState({
  title = "Something went wrong",
  error,
}: {
  title?: string;
  error?: unknown;
}) {
  return (
    <div className="rounded-[8px] border border-[var(--agentx-danger)] bg-[var(--agentx-danger-soft)] p-5 shadow-[var(--agentx-shadow-tight)]">
      <h2 className="font-semibold text-[var(--agentx-danger)]">{title}</h2>
      <pre className="mt-3 max-h-72 overflow-auto whitespace-pre-wrap rounded-[7px] border border-[var(--agentx-danger)] bg-[var(--agentx-surface)] p-3 text-xs leading-5 text-[var(--agentx-danger)]">
        {error instanceof Error ? error.message : String(error ?? "")}
      </pre>
    </div>
  );
}
