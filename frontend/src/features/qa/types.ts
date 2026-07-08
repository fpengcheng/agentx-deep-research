export type SourceSelection =
  | { mode: "all_ready"; workspaceSourceIds: string[] }
  | { mode: "explicit"; workspaceSourceIds: string[] };

export type MessageContextRef = {
  resource_type: string;
  resource_id: string;
};

export type ConversationListItem = {
  conversationId: string;
  title: string;
  status: string;
};

export type MessageCitationView = {
  citationId: string;
  marker: string;
};

export type MessageView = {
  messageId: string;
  role: string;
  content: string;
  citations: MessageCitationView[];
};

export type QARunSummaryView = {
  status: string;
  insufficientEvidence: boolean;
  errorCode: string;
  errorMessage: string;
  citationCount: number;
};

export type ConversationDetailView = {
  messages: MessageView[];
  latestQaRun: QARunSummaryView | null;
};
