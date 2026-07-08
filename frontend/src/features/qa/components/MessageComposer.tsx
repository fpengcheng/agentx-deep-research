import { useState, type FormEvent, type KeyboardEvent } from "react";
import { SendHorizontal } from "lucide-react";

type Props = { disabled?: boolean; onSubmit: (question: string) => void };

export function MessageComposer({ disabled, onSubmit }: Props) {
  const [text, setText] = useState("");

  const handleSubmit = (e?: FormEvent) => {
    e?.preventDefault();
    if (!text.trim() || disabled) return;
    onSubmit(text.trim());
    setText("");
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) handleSubmit();
  };

  return (
    <form onSubmit={handleSubmit} className="border-t border-[var(--agentx-border)] bg-[var(--agentx-surface)] p-4">
      <label className="sr-only" htmlFor="qa-message-composer">Question</label>
      <textarea
        id="qa-message-composer"
        className="agentx-input min-h-24 resize-none px-3 py-2 text-sm leading-6 placeholder:text-[var(--agentx-ink-faint)] disabled:cursor-not-allowed disabled:bg-[var(--agentx-surface-muted)]"
        rows={3}
        placeholder="Ask a question about your workspace sources..."
        value={text}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={handleKeyDown}
        disabled={disabled}
      />
      <div className="mt-3 flex flex-wrap items-center justify-between gap-3 text-xs text-[var(--agentx-ink-muted)]">
        <span>Cmd/Ctrl + Enter to send</span>
        <button
          type="submit"
          disabled={!text.trim() || disabled}
          className="inline-flex min-h-10 cursor-pointer items-center gap-2 rounded-md border border-[var(--agentx-primary)] bg-[var(--agentx-primary)] px-3.5 py-2 text-sm font-medium text-white shadow-[var(--agentx-shadow-tight)] hover:bg-[#0d302d] disabled:cursor-not-allowed disabled:opacity-50"
        >
          <SendHorizontal className="h-4 w-4" />
          Send
        </button>
      </div>
    </form>
  );
}
