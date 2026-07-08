import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { MessageSquare } from "lucide-react";
import { useConversationDetail } from "@/features/conversations/api";
import { useSendQuestion } from "@/features/qa/mutations";
import { useCreateStrictReportFollowup } from "@/features/reports/api";
import { mapConversationDetail } from "@/features/qa/mappers";
import { MessageComposer } from "@/features/qa/components/MessageComposer";
import { MessageThread } from "@/features/qa/components/MessageThread";
import { QARunStatusPanel } from "@/features/qa/components/QARunStatusPanel";
import { useEvidenceDrawer } from "@/widgets/EvidenceDrawer";

type FollowupContext = {
  followup_context_id?: string;
  conversation_id?: string;
  scope_mode?: string;
  status?: string;
  qa_run_count?: number;
};

export function ReportFollowupPanel({
  workspaceId,
  reportVersionId,
  followupContexts,
}: {
  workspaceId: string;
  reportVersionId: string;
  followupContexts: FollowupContext[];
}) {
  const existingConversationId = useMemo(
    () => followupContexts.find((ctx) => ctx.scope_mode === "strict_report")?.conversation_id,
    [followupContexts],
  );
  const [conversationId, setConversationId] = useState<string | undefined>(existingConversationId);
  const [pendingQuestion, setPendingQuestion] = useState("");
  const createFollowup = useCreateStrictReportFollowup(workspaceId, reportVersionId);
  const sendQuestion = useSendQuestion(workspaceId);
  const detailQuery = useConversationDetail(workspaceId, conversationId);
  const { openEvidence } = useEvidenceDrawer();

  useEffect(() => {
    if (existingConversationId && !conversationId) {
      setConversationId(existingConversationId);
    }
  }, [conversationId, existingConversationId]);

  useEffect(() => {
    if (sendQuestion.isSuccess && detailQuery.refetch) {
      void detailQuery.refetch();
    }
  }, [detailQuery, sendQuestion.isSuccess]);

  const detail = mapConversationDetail(detailQuery.data);
  const strictContext = followupContexts.find((ctx) => ctx.conversation_id === conversationId) ?? followupContexts.find((ctx) => ctx.scope_mode === "strict_report");

  const handleCitationClick = (citationId: string) => {
    openEvidence(workspaceId, { kind: "message_citation", citationId });
  };

  const handleSend = async (question: string) => {
    let activeConversationId = conversationId;
    if (!activeConversationId) {
      setPendingQuestion(question);
      const created = await createFollowup.mutateAsync("Report follow-up");
      activeConversationId = String(created.conversation_id);
      setConversationId(activeConversationId);
    }
    await sendQuestion.mutateAsync({ conversationId: activeConversationId, question });
    setPendingQuestion("");
  };

  const disabled = createFollowup.isPending || sendQuestion.isPending;

  return (
    <div className="agentx-panel">
      <div className="agentx-panel-header flex items-start justify-between gap-3 px-4 py-3">
        <div className="flex items-start gap-2">
          <MessageSquare className="mt-0.5 h-4 w-4 text-[var(--agentx-data)]" />
          <div>
            <div className="text-sm font-semibold text-[var(--agentx-ink)]">Report Follow-up</div>
            <div className="mt-0.5 text-xs text-[var(--agentx-ink-muted)]">
              strict_report · current citations and report evidence only
            </div>
          </div>
        </div>
        {conversationId ? (
          <Link
            to={`/workspaces/${workspaceId}/chat/${conversationId}`}
            className="shrink-0 rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface)] px-2.5 py-1 text-xs font-medium text-[var(--agentx-ink-muted)] hover:bg-[var(--agentx-surface-subtle)]"
          >
            Open QA
          </Link>
        ) : null}
      </div>

      {strictContext ? (
        <div className="border-b border-[var(--agentx-border)] px-4 py-2 text-xs text-[var(--agentx-ink-muted)]">
          Context {String(strictContext.followup_context_id ?? "").slice(0, 16)}
          {" · "}
          {String(strictContext.status ?? "active")}
          {" · "}
          {Number(strictContext.qa_run_count ?? 0)} run(s)
        </div>
      ) : null}

      {conversationId ? (
        <div className="max-h-80 overflow-y-auto">
          <MessageThread messages={detail.messages} onCitationClick={handleCitationClick} />
        </div>
      ) : (
        <div className="px-4 py-6 text-sm text-[var(--agentx-ink-muted)]">
          Ask a follow-up grounded only in this report's citation map and evidence.
        </div>
      )}

      <div className="border-t border-[var(--agentx-border)] p-3">
        {pendingQuestion ? (
          <div className="mb-2 text-xs text-[var(--agentx-ink-muted)]">Creating strict report context...</div>
        ) : null}
        <MessageComposer disabled={disabled} onSubmit={(question) => void handleSend(question)} />
        {createFollowup.isError ? (
          <div className="mt-2 rounded border border-[var(--agentx-danger)] bg-[var(--agentx-danger-soft)] px-3 py-2 text-xs text-[var(--agentx-danger)]">
            {(createFollowup.error as Error)?.message ?? "Could not create follow-up context"}
          </div>
        ) : null}
        {sendQuestion.isError ? (
          <div className="mt-2 rounded border border-[var(--agentx-danger)] bg-[var(--agentx-danger-soft)] px-3 py-2 text-xs text-[var(--agentx-danger)]">
            {(sendQuestion.error as Error)?.message ?? "Could not send follow-up"}
          </div>
        ) : null}
      </div>

      {detail.latestQaRun ? (
        <div className="border-t border-[var(--agentx-border)] p-3">
          <QARunStatusPanel latestQaRun={detail.latestQaRun} />
        </div>
      ) : null}
    </div>
  );
}
