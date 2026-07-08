import { useEffect, useState } from "react";

export function AutoConfirmCountdown({
  deadlineAt,
  compact = false,
}: {
  deadlineAt: string | null;
  compact?: boolean;
}) {
  const [remaining, setRemaining] = useState<number | null>(null);

  useEffect(() => {
    if (!deadlineAt) return;
    const update = () => {
      const now = Date.now();
      const deadline = new Date(deadlineAt).getTime();
      setRemaining(Math.max(0, Math.floor((deadline - now) / 1000)));
    };
    update();
    const interval = setInterval(update, 1000);
    return () => clearInterval(interval);
  }, [deadlineAt]);

  if (remaining === null) return null;
  const minutes = Math.floor(remaining / 60);
  const seconds = remaining % 60;
  const urgent = remaining <= 10;
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-1 text-xs font-medium ${
      urgent
        ? "border-[var(--agentx-danger)] bg-[var(--agentx-danger-soft)] text-[var(--agentx-danger)]"
        : "border-[var(--agentx-data)] bg-[var(--agentx-data-soft)] text-[var(--agentx-data)]"
    }`}>
      {!compact ? <span className="text-[11px] uppercase tracking-wide">Auto-confirm</span> : null}
      <span className="font-mono text-sm">
        {String(minutes).padStart(2, "0")}:{String(seconds).padStart(2, "0")}
      </span>
    </span>
  );
}
