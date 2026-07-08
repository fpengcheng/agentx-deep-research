import type { MessageView } from "@/features/qa/types";
import { MarkdownContent } from "@/shared/markdown/MarkdownContent";
import { cn } from "@/shared/utils/cn";

type Props = {
  messages: MessageView[];
  onCitationClick: (citationId: string) => void;
};

export function MessageThread({ messages, onCitationClick }: Props) {
  if (messages.length === 0) {
    return (
      <div className="flex flex-1 items-center justify-center p-6">
        <div className="max-w-sm rounded-[8px] border border-dashed border-[var(--agentx-border-strong)] bg-[var(--agentx-surface-subtle)] px-4 py-5 text-center">
          <div className="text-sm font-semibold text-[var(--agentx-ink)]">No messages yet</div>
          <p className="mt-1 text-sm leading-6 text-[var(--agentx-ink-muted)]">
            Ask a question against selected workspace sources or previous research evidence.
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="flex-1 space-y-4 overflow-y-auto bg-[var(--agentx-surface-subtle)]/60 px-4 py-4">
      {messages.map((msg, index) => (
        <div
          key={msg.messageId || `${msg.role}-${index}`}
          className={cn("flex", msg.role === "user" ? "justify-end" : "justify-start")}
        >
          <div
            className={cn(
              "max-w-[88%] rounded-[8px] px-4 py-3 text-sm leading-6 shadow-[var(--agentx-shadow-tight)] sm:max-w-[78%]",
              msg.role === "user"
                ? "bg-[var(--agentx-primary)] text-white"
                : "border border-[var(--agentx-border)] bg-[var(--agentx-surface)] text-[var(--agentx-ink)]",
            )}
          >
            {msg.role === "assistant" ? (
              <MarkdownContent>{String(msg.content ?? "")}</MarkdownContent>
            ) : (
              <div className="whitespace-pre-wrap">{String(msg.content ?? "")}</div>
            )}

            {msg.citations.length > 0 && (
              <div className="mt-2 flex flex-wrap gap-1">
                {msg.citations.map((cit, citationIndex) => (
                  <button
                    key={cit.citationId || `${cit.marker}-${citationIndex}`}
                    type="button"
                    className="inline-flex min-h-7 cursor-pointer items-center rounded-md border border-[var(--agentx-data)] bg-[var(--agentx-data-soft)] px-2 py-1 text-xs font-medium text-[var(--agentx-data)] hover:bg-[var(--agentx-surface)]"
                    onClick={() => onCitationClick(cit.citationId)}
                  >
                    {cit.marker}
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>
      ))}
    </div>
  );
}
