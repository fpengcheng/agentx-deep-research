const toneByStatus: Record<string, string> = {
  active: "bg-green-100 text-green-800",
  completed: "bg-green-100 text-green-800",
  succeeded: "bg-green-100 text-green-800",
  running: "bg-blue-100 text-blue-800",
  queued: "bg-blue-100 text-blue-800",
  pending: "bg-blue-100 text-blue-800",
  failed: "bg-red-100 text-red-800",
  deleted: "bg-red-100 text-red-800",
  archived: "bg-gray-100 text-gray-800",
  cancelled: "bg-gray-100 text-gray-800",
};

export function StatusBadge({ status }: { status?: string | null }) {
  if (!status) {
    return null;
  }

  const tone = toneByStatus[status.toLowerCase()] ?? "bg-gray-100 text-gray-800";

  return (
    <span className={`inline-flex rounded-full px-2 py-0.5 text-xs font-medium ${tone}`}>
      {status}
    </span>
  );
}
