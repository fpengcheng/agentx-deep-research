import { ProcessStatusBadge } from "@/shared/ui/ProcessStatus";
import { ActionButton } from "@/shared/ui/Primitives";

type CoveragePanelProps = {
  coverageItems: Record<string, unknown>[];
};

type TaskPanelProps = {
  taskItems: Record<string, unknown>[];
  availableTaskIds: string[];
  isTaskRerunPending: boolean;
  onStartTaskRerun: (taskIds: string[]) => void;
};

export function RunCoveragePanel({ coverageItems }: CoveragePanelProps) {
  return (
    <div className="agentx-panel">
      <table className="agentx-table text-left text-sm">
        <thead>
          <tr>
            <th className="px-4 py-3">Item</th>
            <th className="px-4 py-3">Status</th>
            <th className="px-4 py-3">Evidence</th>
          </tr>
        </thead>
        <tbody>
          {coverageItems.length === 0 ? (
            <tr>
              <td colSpan={3} className="px-4 py-6 text-center text-[var(--agentx-ink-muted)]">No coverage data.</td>
            </tr>
          ) : null}
          {coverageItems.map((item, index) => {
            const coverageKey = String(
              item.coverage_item_id ?? item.item_key ?? item.title ?? `coverage-${index}`,
            ) || `coverage-${index}`;
            return (
              <tr key={coverageKey}>
                <td className="px-4 py-3 font-medium text-[var(--agentx-ink)]">{String(item.title ?? item.item_key ?? "")}</td>
                <td className="px-4 py-3"><ProcessStatusBadge status={String(item.status ?? "")} /></td>
                <td className="px-4 py-3 font-mono text-[var(--agentx-ink)]">{String(item.evidence_count ?? 0)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export function RunTaskPanel({
  taskItems,
  availableTaskIds,
  isTaskRerunPending,
  onStartTaskRerun,
}: TaskPanelProps) {
  return (
    <div className="agentx-panel">
      <table className="agentx-table text-left text-sm">
        <thead>
          <tr>
            <th className="px-4 py-3">Task</th>
            <th className="px-4 py-3">Status</th>
            <th className="px-4 py-3">Evidence</th>
            <th className="px-4 py-3">Repair</th>
          </tr>
        </thead>
        <tbody>
          {taskItems.length === 0 ? (
            <tr>
              <td colSpan={4} className="px-4 py-6 text-center text-[var(--agentx-ink-muted)]">No task data.</td>
            </tr>
          ) : null}
          {taskItems.map((task) => {
            const taskId = String(task.task_id);
            return (
              <tr key={taskId}>
                <td className="px-4 py-3 font-mono text-xs">{taskId}</td>
                <td className="px-4 py-3"><ProcessStatusBadge status={String(task.status)} /></td>
                <td className="px-4 py-3 font-mono text-[var(--agentx-ink)]">{String(task.evidence_count ?? 0)}</td>
                <td className="px-4 py-3">
                  <ActionButton
                    type="button"
                    disabled={!availableTaskIds.includes(taskId) || isTaskRerunPending}
                    onClick={() => onStartTaskRerun([taskId])}
                    size="sm"
                  >
                    Rerun Task
                  </ActionButton>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
