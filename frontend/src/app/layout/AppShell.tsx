import { Link, Outlet, useParams } from "react-router-dom";
import { ChevronLeft, GitBranch, Network, Search, ShieldCheck } from "lucide-react";
import { EvidenceDrawer } from "@/widgets/EvidenceDrawer";

export function AppShell() {
  const { workspaceId } = useParams();

  return (
    <div className="min-h-screen text-[var(--agentx-ink)]">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-[80] focus:rounded-md focus:bg-[var(--agentx-primary)] focus:px-3 focus:py-2 focus:text-sm focus:font-medium focus:text-white"
      >
        Skip to main content
      </a>
      <header className="sticky top-0 z-40 border-b border-[var(--agentx-border)] bg-[var(--agentx-surface)]/92 backdrop-blur supports-[backdrop-filter]:bg-[var(--agentx-surface)]/82">
        <div className="mx-auto flex min-h-[68px] max-w-[1540px] items-center justify-between gap-4 px-4 sm:px-6 lg:px-8">
          <div className="flex min-w-0 items-center gap-3">
            <Link
              to="/workspaces"
              className="inline-flex h-9 w-9 items-center justify-center rounded-[7px] border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] text-[var(--agentx-ink-muted)] shadow-[var(--agentx-shadow-tight)] hover:border-[var(--agentx-accent)] hover:bg-[var(--agentx-primary-soft)] hover:text-[var(--agentx-primary)]"
              aria-label="Back to workspaces"
              title="Back to workspaces"
            >
              <ChevronLeft className="h-4 w-4" />
            </Link>
            <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-[8px] border border-[var(--agentx-primary)] bg-[var(--agentx-primary)] text-white shadow-[var(--agentx-shadow-tight)]">
              <Network className="h-5 w-5" />
            </div>
            <div className="min-w-0">
              <div className="truncate text-sm font-semibold tracking-tight text-[var(--agentx-ink)]">
                AgentX Evidence Workbench
              </div>
              <div className="mt-0.5 truncate text-xs text-[var(--agentx-ink-muted)]">
                Source to report, every claim traceable
              </div>
            </div>
          </div>
          <div className="hidden items-center gap-2 md:flex">
            <span className="inline-flex items-center gap-1.5 rounded-[7px] border border-[var(--agentx-accent)] bg-[var(--agentx-accent-soft)] px-2.5 py-1 text-xs font-medium text-[var(--agentx-accent)]">
              <GitBranch className="h-3.5 w-3.5" />
              DAG native
            </span>
            <span className="inline-flex items-center gap-1.5 rounded-[7px] border border-[var(--agentx-accent)] bg-[var(--agentx-accent-soft)] px-2.5 py-1 text-xs font-medium text-[var(--agentx-accent)]">
              <ShieldCheck className="h-3.5 w-3.5" />
              Evidence bound
            </span>
            <span className="inline-flex items-center gap-1.5 rounded-[7px] border border-[var(--agentx-data)] bg-[var(--agentx-data-soft)] px-2.5 py-1 text-xs font-medium text-[var(--agentx-data)]">
              <Search className="h-3.5 w-3.5" />
              Run traceable
            </span>
          </div>
          {workspaceId ? (
            <div className="hidden max-w-[220px] truncate rounded-[7px] border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-2.5 py-1.5 font-mono text-[11px] text-[var(--agentx-ink-muted)] xl:block">
              {workspaceId}
            </div>
          ) : null}
        </div>
      </header>

      <main id="main-content" className="mx-auto max-w-[1540px] px-4 py-5 sm:px-6 lg:px-8">
        <Outlet />
      </main>

      <EvidenceDrawer />
    </div>
  );
}
