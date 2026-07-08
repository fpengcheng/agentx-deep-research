import { useState, useEffect } from "react";
import { useParams, useNavigate } from "react-router-dom";
import { useConversations, useConversationDetail } from "@/features/conversations/api";
import { useCreateConversation } from "@/features/conversations/mutations";
import { useSendQuestion } from "@/features/qa/mutations";
import { mapConversationDetail, mapConversationList } from "@/features/qa/mappers";
import { useEvidenceDrawer } from "@/widgets/EvidenceDrawer";
import { MessageThread } from "@/features/qa/components/MessageThread";
import { MessageComposer } from "@/features/qa/components/MessageComposer";
import { SourceSelector } from "@/features/qa/components/SourceSelector";
import { QARunStatusPanel } from "@/features/qa/components/QARunStatusPanel";
import { LoadingState } from "@/shared/ui/LoadingState";
import { ErrorState } from "@/shared/ui/ErrorState";
import { ActionButton, SectionCard } from "@/shared/ui/Primitives";
import { PageHeader } from "@/shared/ui/PageHeader";
import type { MessageContextRef, SourceSelection } from "@/features/qa/types";
import { Bot, MessageSquarePlus } from "lucide-react";

export function WorkspaceQAPage() {
  const { workspaceId, conversationId } = useParams();
  const navigate = useNavigate();
  const convQuery = useConversations(workspaceId);
  const detailQuery = useConversationDetail(workspaceId, conversationId);
  const createConv = useCreateConversation(workspaceId!);
  const sendQuestion = useSendQuestion(workspaceId!);
  const { openEvidence } = useEvidenceDrawer();

  const [sourceSelection, setSourceSelection] = useState<SourceSelection>({
    mode: "all_ready",
    workspaceSourceIds: [],
  });

  useEffect(() => {
    if (sendQuestion.isSuccess && detailQuery.refetch) {
      detailQuery.refetch();
    }
  }, [sendQuestion.isSuccess]);

  const conversations = mapConversationList(convQuery.data);
  const detail = mapConversationDetail(detailQuery.data);

  const handleSend = (question: string) => {
    if (!conversationId) return;
    const contextRefs: MessageContextRef[] =
      sourceSelection.mode === "explicit"
        ? sourceSelection.workspaceSourceIds.map((sourceId) => ({
            resource_type: "workspace_source",
            resource_id: sourceId,
          }))
        : [];
    sendQuestion.mutate({ conversationId, question, contextRefs });
  };

  const handleCitationClick = (citationId: string) => {
    if (workspaceId) {
      openEvidence(workspaceId, { kind: "message_citation", citationId });
    }
  };

  if (convQuery.isLoading) return <LoadingState label="Loading conversations..." />;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <PageHeader
          eyebrow="Workspace QA"
          title="Research Chat"
          description="Ask follow-up questions against workspace sources and previous research evidence."
        />
        <ActionButton
          type="button"
          icon={MessageSquarePlus}
          variant="primary"
          onClick={() => createConv.mutate(undefined)}
          disabled={createConv.isPending}
        >
          New Chat
        </ActionButton>
      </div>

      <div className="grid min-h-[640px] min-w-0 gap-4 xl:h-[calc(100vh-13rem)] xl:min-h-[620px] xl:grid-cols-[220px_minmax(0,1fr)] 2xl:grid-cols-[220px_minmax(0,1fr)_280px]">
        <SectionCard title="Chats" description="Conversation history for this workspace." className="flex min-h-[220px] min-w-0 flex-col xl:min-h-0">
          <div className="flex-1 overflow-y-auto">
            {conversations.length === 0 ? (
              <div className="p-4 text-sm text-[var(--agentx-ink-muted)]">No conversations yet.</div>
            ) : null}
            {conversations.map((c) => {
              const isActive = c.conversationId === conversationId;
              return (
                <button
                  key={c.conversationId}
                  className={`w-full cursor-pointer border-b border-[var(--agentx-border)] px-4 py-3 text-left text-sm transition-colors last:border-b-0 ${
                    isActive ? "bg-[var(--agentx-data-soft)] text-[var(--agentx-data)]" : "text-[var(--agentx-ink-muted)] hover:bg-[var(--agentx-surface-subtle)]"
                  }`}
                  onClick={() => navigate(`/workspaces/${workspaceId}/chat/${c.conversationId}`)}
                >
                  <div className="truncate font-medium">{c.title}</div>
                  <div className="mt-1 text-xs opacity-75">{c.status}</div>
                </button>
              );
            })}
          </div>
        </SectionCard>

        <div className="agentx-panel flex min-h-[520px] min-w-0 flex-col xl:min-h-0">
          {!conversationId ? (
            <div className="flex flex-1 items-center justify-center p-6">
              <div className="max-w-sm rounded-[8px] border border-dashed border-[var(--agentx-border-strong)] bg-[var(--agentx-surface-subtle)] px-4 py-5 text-center">
                <Bot className="mx-auto h-6 w-6 text-[var(--agentx-data)]" />
                <div className="mt-2 text-sm font-semibold text-[var(--agentx-ink)]">Select or create a chat</div>
                <p className="mt-1 text-sm leading-6 text-[var(--agentx-ink-muted)]">
                  Choose a conversation on the left, or start a new one for follow-up research questions.
                </p>
              </div>
            </div>
          ) : detailQuery.isLoading ? (
            <LoadingState label="Loading messages..." />
          ) : detailQuery.isError ? (
            <ErrorState error={detailQuery.error} />
          ) : (
            <>
              <MessageThread
                messages={detail.messages}
                onCitationClick={handleCitationClick}
              />
              <MessageComposer
                disabled={sendQuestion.isPending}
                onSubmit={handleSend}
              />
            </>
          )}
        </div>

        <div className="min-w-0 space-y-4 xl:col-span-2 xl:grid xl:grid-cols-2 xl:gap-4 xl:space-y-0 2xl:col-span-1 2xl:block 2xl:space-y-4">
          {workspaceId && (
            <SourceSelector
              workspaceId={workspaceId}
              value={sourceSelection}
              onChange={setSourceSelection}
            />
          )}
          <QARunStatusPanel latestQaRun={detail.latestQaRun} />
        </div>
      </div>
    </div>
  );
}
