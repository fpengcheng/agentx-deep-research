import { NavLink, Outlet, useParams } from "react-router-dom";
import {
  Bot,
  Boxes,
  CheckCircle2,
  FileText,
  History,
  PlayCircle,
  ScrollText,
  Settings,
  ShieldCheck,
  UploadCloud,
} from "lucide-react";

const navItems = [
  { label: "Research", to: "research", icon: PlayCircle },
  { label: "Sources", to: "sources", icon: UploadCloud },
  { label: "QA", to: "qa", icon: Bot },
  { label: "Runs", to: "runs", icon: ScrollText },
  { label: "Reports", to: "reports", icon: FileText },
  { label: "Verifier", to: "verifier", icon: ShieldCheck },
  { label: "History", to: "history", icon: History },
  { label: "Settings", to: "settings", icon: Settings },
];

export function WorkspaceLayout() {
  const { workspaceId } = useParams();

  return (
    <div className="grid min-w-0 gap-5 lg:grid-cols-[268px_minmax(0,1fr)]">
      <aside className="min-w-0 w-full self-start overflow-hidden rounded-[8px] border border-[var(--agentx-border)] bg-[var(--agentx-surface)] p-2 shadow-[var(--agentx-shadow)] lg:sticky lg:top-[88px] lg:p-3">
        <div className="mb-3 hidden rounded-[7px] border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-3 py-3 lg:block">
          <div className="flex items-center gap-2">
            <div className="flex h-8 w-8 items-center justify-center rounded-[7px] bg-[var(--agentx-primary)] text-white">
              <Boxes className="h-4 w-4" />
            </div>
            <div className="min-w-0">
              <div className="text-[11px] font-semibold uppercase tracking-[0.18em] text-[var(--agentx-ink-faint)]">Workspace ledger</div>
              <div className="mt-0.5 truncate font-mono text-[11px] text-[var(--agentx-ink-muted)]">{workspaceId}</div>
            </div>
          </div>
        </div>

        <nav className="grid max-w-full grid-cols-4 gap-1 lg:grid-cols-1" aria-label="Workspace console">
          {navItems.map((item) => (
            <NavLink
              key={item.label}
              to={item.to}
              end={item.to === ""}
              className={({ isActive }) =>
                [
                  "group flex min-h-12 min-w-0 flex-col items-center justify-center gap-1 rounded-[7px] px-1.5 py-2 text-xs font-medium transition-all lg:min-h-10 lg:flex-row lg:justify-start lg:gap-2 lg:px-3 lg:text-sm",
                  isActive
                    ? "bg-[var(--agentx-primary)] text-white shadow-[var(--agentx-shadow-tight)]"
                    : "text-[var(--agentx-ink-muted)] hover:bg-[var(--agentx-primary-soft)] hover:text-[var(--agentx-primary)]",
                ].join(" ")
              }
            >
              <item.icon className="h-4 w-4 shrink-0 opacity-80 transition-opacity group-hover:opacity-100" />
              <span className="max-w-full truncate">{item.label}</span>
            </NavLink>
          ))}
        </nav>

        <div className="mt-3 hidden rounded-[7px] border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] p-3 lg:block">
          <div className="text-[11px] font-semibold uppercase tracking-[0.18em] text-[var(--agentx-ink-faint)]">Research chain</div>
          <ol className="agentx-ledger mt-3 space-y-3 pl-8 text-xs text-[var(--agentx-ink-muted)]">
            {["Sources", "Coverage", "DAG", "Evidence", "Report", "Verify"].map((step) => (
              <li key={step} className="relative">
                <span className="agentx-step-marker absolute -left-[1.94rem] top-0.5 flex h-4 w-4 items-center justify-center rounded-full border border-[var(--agentx-accent)] bg-[var(--agentx-surface)] text-[var(--agentx-accent)]">
                  <CheckCircle2 className="h-2.5 w-2.5" />
                </span>
                {step}
              </li>
            ))}
          </ol>
        </div>
      </aside>

      <section className="min-w-0 overflow-x-hidden pb-10">
        <Outlet />
      </section>
    </div>
  );
}
