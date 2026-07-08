export function normalizeStatus(status?: string | null) {
  return String(status ?? "").toLowerCase();
}

export function isRunningStatus(status?: string | null) {
  return ["queued", "pending", "running", "resolving", "generating"].includes(
    normalizeStatus(status),
  );
}

export function isQARunningStatus(status?: string | null) {
  return [
    "pending", "resolving_context", "rewriting_query", "retrieving",
    "assembling_context", "calling_llm", "repairing_citations",
    "running", "queued",
  ].includes(normalizeStatus(status));
}

export function isTerminalStatus(status?: string | null) {
  return [
    "succeeded", "completed", "failed", "insufficient_evidence", "cancelled",
  ].includes(normalizeStatus(status));
}
