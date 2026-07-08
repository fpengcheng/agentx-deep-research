import type { ComponentType, ReactNode } from "react";
import { Link, type LinkProps } from "react-router-dom";
import { cn } from "@/shared/utils/cn";

type IconType = ComponentType<{ className?: string }>;

const buttonBase =
  "inline-flex min-h-10 cursor-pointer items-center justify-center gap-2 rounded-[7px] border font-medium transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--agentx-ring)] focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-80";

const buttonVariants = {
  primary:
    "border-[var(--agentx-primary)] bg-[var(--agentx-primary)] text-white shadow-[var(--agentx-shadow-tight)] hover:bg-[#0d302d] disabled:border-[var(--agentx-border)] disabled:bg-[var(--agentx-surface-muted)] disabled:text-[var(--agentx-ink-muted)]",
  secondary:
    "border-[var(--agentx-border)] bg-[var(--agentx-surface)] text-[var(--agentx-ink)] shadow-[var(--agentx-shadow-tight)] hover:border-[var(--agentx-accent)] hover:bg-[var(--agentx-primary-soft)] hover:text-[var(--agentx-primary)] disabled:bg-[var(--agentx-surface-subtle)] disabled:text-[var(--agentx-ink-muted)]",
  success:
    "border-[var(--agentx-accent)] bg-[var(--agentx-accent)] text-white shadow-[var(--agentx-shadow-tight)] hover:bg-[#0c615b] disabled:border-[var(--agentx-border)] disabled:bg-[var(--agentx-surface-muted)] disabled:text-[var(--agentx-ink-muted)]",
  danger:
    "border-[var(--agentx-danger)] bg-[var(--agentx-danger)] text-white shadow-[var(--agentx-shadow-tight)] hover:bg-[#8f1f17] disabled:border-[var(--agentx-border)] disabled:bg-[var(--agentx-surface-muted)] disabled:text-[var(--agentx-ink-muted)]",
  ghost:
    "border-transparent bg-transparent text-[var(--agentx-ink-muted)] shadow-none hover:bg-[var(--agentx-surface-subtle)] hover:text-[var(--agentx-ink)] disabled:text-[var(--agentx-ink-faint)]",
} as const;

export function ActionButton({
  children,
  icon: Icon,
  variant = "secondary",
  size = "md",
  className,
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & {
  children: ReactNode;
  icon?: IconType;
  variant?: "primary" | "secondary" | "success" | "danger" | "ghost";
  size?: "sm" | "md";
}) {
  return (
    <button
      {...props}
      className={cn(
        buttonBase,
        size === "sm" ? "min-h-8 px-2.5 py-1.5 text-xs" : "px-3.5 py-2 text-sm",
        buttonVariants[variant],
        className,
      )}
    >
      {Icon ? <Icon className="h-4 w-4 shrink-0" /> : null}
      {children}
    </button>
  );
}

export function ActionLink({
  children,
  icon: Icon,
  variant = "secondary",
  size = "md",
  className,
  ...props
}: React.AnchorHTMLAttributes<HTMLAnchorElement> & {
  children: ReactNode;
  icon?: IconType;
  variant?: "primary" | "secondary" | "success" | "ghost";
  size?: "sm" | "md";
}) {
  return (
    <a
      {...props}
      className={cn(
        buttonBase,
        size === "sm" ? "min-h-8 px-2.5 py-1.5 text-xs" : "px-3.5 py-2 text-sm",
        buttonVariants[variant],
        className,
      )}
    >
      {Icon ? <Icon className="h-4 w-4 shrink-0" /> : null}
      {children}
    </a>
  );
}

export function ActionRouterLink({
  children,
  icon: Icon,
  variant = "secondary",
  size = "md",
  className,
  ...props
}: LinkProps & {
  children: ReactNode;
  icon?: IconType;
  variant?: "primary" | "secondary" | "success" | "ghost";
  size?: "sm" | "md";
}) {
  return (
    <Link
      {...props}
      className={cn(
        buttonBase,
        size === "sm" ? "min-h-8 px-2.5 py-1.5 text-xs" : "px-3.5 py-2 text-sm",
        buttonVariants[variant],
        className,
      )}
    >
      {Icon ? <Icon className="h-4 w-4 shrink-0" /> : null}
      {children}
    </Link>
  );
}

export function SectionCard({
  title,
  description,
  children,
  actions,
  className,
}: {
  title: string;
  description?: string;
  children: ReactNode;
  actions?: ReactNode;
  className?: string;
}) {
  return (
    <section className={cn("overflow-hidden rounded-[8px] border border-[var(--agentx-border)] bg-[var(--agentx-surface)] shadow-[var(--agentx-shadow)]", className)}>
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-4 py-3">
        <div>
          <h2 className="text-sm font-semibold text-[var(--agentx-ink)]">{title}</h2>
          {description ? <p className="mt-1 max-w-3xl text-xs leading-5 text-[var(--agentx-ink-muted)]">{description}</p> : null}
        </div>
        {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
      </div>
      {children}
    </section>
  );
}

export function MetricCard({
  label,
  value,
  icon: Icon,
  detail,
  tone = "neutral",
}: {
  label: string;
  value: ReactNode;
  icon?: IconType;
  detail?: ReactNode;
  tone?: "neutral" | "success" | "warning" | "danger" | "info";
}) {
  const toneClass = {
    neutral: "border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] text-[var(--agentx-ink-muted)]",
    success: "border-[var(--agentx-accent)] bg-[var(--agentx-accent-soft)] text-[var(--agentx-accent)]",
    warning: "border-[var(--agentx-warning)] bg-[var(--agentx-warning-soft)] text-[var(--agentx-warning)]",
    danger: "border-[var(--agentx-danger)] bg-[var(--agentx-danger-soft)] text-[var(--agentx-danger)]",
    info: "border-[var(--agentx-data)] bg-[var(--agentx-data-soft)] text-[var(--agentx-data)]",
  }[tone];
  return (
    <div className="rounded-[8px] border border-[var(--agentx-border)] bg-[var(--agentx-surface)] p-3 shadow-[var(--agentx-shadow-tight)]">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="text-[11px] font-semibold uppercase tracking-[0.18em] text-[var(--agentx-ink-faint)]">{label}</div>
          <div className="mt-1 truncate font-mono text-2xl font-semibold tracking-tight text-[var(--agentx-ink)]">{value}</div>
        </div>
        {Icon ? (
          <div className={cn("rounded-[6px] border p-2", toneClass)}>
            <Icon className="h-4 w-4" />
          </div>
        ) : null}
      </div>
      {detail ? <div className="mt-2 text-xs leading-5 text-[var(--agentx-ink-muted)]">{detail}</div> : null}
    </div>
  );
}

export function InspectorTabs<T extends string>({
  tabs,
  active,
  onChange,
}: {
  tabs: Array<{ id: T; label: string; icon?: IconType }>;
  active: T;
  onChange: (id: T) => void;
}) {
  return (
    <div className="max-w-full overflow-x-auto rounded-[8px] border border-[var(--agentx-border)] bg-[var(--agentx-surface)] p-1 shadow-[var(--agentx-shadow-tight)] [contain:paint]">
      <div className="flex min-w-max gap-1">
        {tabs.map((tab) => {
          const Icon = tab.icon;
          const isActive = active === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => onChange(tab.id)}
              className={cn(
                "inline-flex min-h-9 cursor-pointer items-center gap-2 rounded-md px-3 py-2 text-sm font-medium transition-all",
                isActive
                  ? "bg-[var(--agentx-primary)] text-white shadow-sm"
                  : "text-[var(--agentx-ink-muted)] hover:bg-[var(--agentx-primary-soft)] hover:text-[var(--agentx-primary)]",
              )}
            >
              {Icon ? <Icon className="h-4 w-4 shrink-0" /> : null}
              {tab.label}
            </button>
          );
        })}
      </div>
    </div>
  );
}
