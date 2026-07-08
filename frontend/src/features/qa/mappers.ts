import type {
  ConversationDetailView,
  ConversationListItem,
  MessageCitationView,
  MessageView,
  QARunSummaryView,
} from "./types";

function record(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value)
    ? value as Record<string, unknown>
    : {};
}

function records(value: unknown): Record<string, unknown>[] {
  return Array.isArray(value)
    ? value.filter((item): item is Record<string, unknown> => Boolean(item) && typeof item === "object" && !Array.isArray(item))
    : [];
}

function stringValue(value: unknown, fallback = ""): string {
  return value === null || value === undefined ? fallback : String(value);
}

function numberValue(value: unknown, fallback = 0): number {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : fallback;
}

export function mapConversationListItem(raw: unknown): ConversationListItem {
  const data = record(raw);
  const conversationId = stringValue(data.conversation_id || data.conversationId || data.id);
  return {
    conversationId,
    title: stringValue(data.title, `Chat ${conversationId.slice(0, 8)}`),
    status: stringValue(data.status),
  };
}

export function mapConversationList(raw: unknown): ConversationListItem[] {
  return records(record(raw).items)
    .map(mapConversationListItem)
    .filter((conversation) => conversation.conversationId);
}

export function mapMessageCitation(raw: unknown): MessageCitationView {
  const data = record(raw);
  const citationId = stringValue(data.citation_id || data.citationId || data.id);
  const metadata = record(data.metadata);
  const citationIndex = data.citation_index ?? data.citationIndex ?? metadata.citation_index ?? metadata.citationIndex;
  const fallbackMarker = citationIndex !== undefined && citationIndex !== null && String(citationIndex)
    ? `[${String(citationIndex)}]`
    : "cite";
  return {
    citationId,
    marker: stringValue(data.marker || data.citation_marker || data.citationMarker, fallbackMarker),
  };
}

export function mapMessage(raw: unknown): MessageView {
  const data = record(raw);
  return {
    messageId: stringValue(data.message_id || data.messageId || data.id),
    role: stringValue(data.role),
    content: stringValue(data.content),
    citations: records(data.citations).map(mapMessageCitation),
  };
}

export function mapQARunSummary(raw: unknown): QARunSummaryView | null {
  const data = record(raw);
  if (!Object.keys(data).length) return null;
  return {
    status: stringValue(data.status),
    insufficientEvidence: Boolean(data.insufficient_evidence ?? data.insufficientEvidence),
    errorCode: stringValue(data.error_code || data.errorCode),
    errorMessage: stringValue(data.error_message || data.errorMessage),
    citationCount: numberValue(data.citation_count ?? data.citationCount),
  };
}

export function mapConversationDetail(raw: unknown): ConversationDetailView {
  const data = record(raw);
  return {
    messages: records(data.messages).map(mapMessage),
    latestQaRun: mapQARunSummary(data.latest_qa_run || data.latestQaRun),
  };
}
