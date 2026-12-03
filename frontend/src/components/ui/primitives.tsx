import type { LucideIcon } from "lucide-react";
import {
  AlertCircle,
  ChevronLeft,
  ChevronRight,
  Inbox,
  Loader2,
  RefreshCw,
  ShieldQuestion,
} from "lucide-react";
import type { ReactNode } from "react";

export function Panel({ className = "", children }: { className?: string; children: ReactNode }) {
  return <section className={`panel ${className}`}>{children}</section>;
}

export function PanelHeader({
  title,
  subtitle,
  actions,
  icon: Icon,
}: {
  title: ReactNode;
  subtitle?: ReactNode;
  actions?: ReactNode;
  icon?: LucideIcon;
}) {
  return (
    <header className="panel-head">
      <div className="flex min-w-0 items-start gap-2.5">
        {Icon ? (
          <span className="mt-0.5 grid h-6 w-6 shrink-0 place-items-center rounded border border-line-bright/60 bg-hull text-signal">
            <Icon size={13} />
          </span>
        ) : null}
        <div className="min-w-0">
          <h2 className="panel-title">{title}</h2>
          {subtitle ? <p className="mt-0.5 truncate text-[11.5px] text-mist/80">{subtitle}</p> : null}
        </div>
      </div>
      {actions ? <div className="flex shrink-0 items-center gap-1.5">{actions}</div> : null}
    </header>
  );
}

const statTones = {
  signal: { bar: "from-signal/80", icon: "text-signal border-signal/25 bg-signal/10", value: "text-frost" },
  amber: { bar: "from-amber/80", icon: "text-amber border-amber/25 bg-amber/10", value: "text-frost" },
  danger: { bar: "from-danger/80", icon: "text-danger border-danger/25 bg-danger/10", value: "text-frost" },
  ok: { bar: "from-ok/80", icon: "text-ok border-ok/25 bg-ok/10", value: "text-frost" },
  neutral: { bar: "from-line-bright", icon: "text-mist border-line-bright bg-panel-2", value: "text-frost" },
} as const;

export function StatCard({
  label,
  value,
  hint,
  icon: Icon,
  tone = "signal",
  loading = false,
  unavailable = false,
  unavailableReason,
}: {
  label: string;
  value: ReactNode;
  hint?: ReactNode;
  icon: LucideIcon;
  tone?: keyof typeof statTones;
  loading?: boolean;
  unavailable?: boolean;
  unavailableReason?: string;
}) {
  const style = statTones[tone];
  return (
    <div className="panel relative overflow-hidden p-4" title={unavailable ? unavailableReason : undefined}>
      <div className={`absolute inset-x-0 top-0 h-px bg-gradient-to-r to-transparent ${style.bar}`} />
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-[10px] font-semibold uppercase tracking-[0.16em] text-mist">{label}</p>
          {loading ? (
            <div className="skeleton mt-2.5 h-8 w-20 rounded" />
          ) : (
            <p className={`mono mt-1 text-[30px] font-semibold leading-none tracking-tight ${style.value}`}>
              {unavailable ? "—" : value}
            </p>
          )}
          <p className="mt-2 truncate text-[11px] text-mist/75">
            {unavailable ? unavailableReason ?? "Unavailable" : hint}
          </p>
        </div>
        <span className={`grid h-8 w-8 place-items-center rounded-lg border ${style.icon}`}>
          <Icon size={15} />
        </span>
      </div>
    </div>
  );
}

export function EmptyState({
  title,
  description,
  icon: Icon = Inbox,
  action,
  compact = false,
}: {
  title: string;
  description?: string;
  icon?: LucideIcon;
  action?: ReactNode;
  compact?: boolean;
}) {
  return (
    <div className={`flex flex-col items-center justify-center text-center ${compact ? "gap-1.5 p-6" : "gap-2 p-10"}`}>
      <span className="grid h-10 w-10 place-items-center rounded-xl border border-line-bright/60 bg-hull text-mist/70">
        <Icon size={18} />
      </span>
      <p className="text-[13px] font-medium text-frost/90">{title}</p>
      {description ? <p className="max-w-sm text-[11.5px] leading-relaxed text-mist/75">{description}</p> : null}
      {action ? <div className="mt-2">{action}</div> : null}
    </div>
  );
}

export function ErrorState({
  message,
  onRetry,
  compact = false,
}: {
  message: string;
  onRetry?: () => void;
  compact?: boolean;
}) {
  return (
    <div className={`flex flex-col items-center justify-center text-center ${compact ? "gap-1.5 p-6" : "gap-2 p-10"}`}>
      <span className="grid h-10 w-10 place-items-center rounded-xl border border-danger/30 bg-danger/10 text-danger">
        <AlertCircle size={18} />
      </span>
      <p className="text-[13px] font-medium text-frost/90">Could not load data</p>
      <p className="max-w-md text-[11.5px] leading-relaxed text-mist/80">{message}</p>
      <p className="text-[10.5px] text-mist/55">
        The dashboard never substitutes sample data for a failed request.
      </p>
      {onRetry ? (
        <button type="button" className="btn btn-sm mt-1" onClick={onRetry}>
          <RefreshCw size={11} /> Retry
        </button>
      ) : null}
    </div>
  );
}

export function LoadingRows({ rows = 5, className = "" }: { rows?: number; className?: string }) {
  return (
    <div className={`space-y-2 p-4 ${className}`} aria-label="Loading">
      {Array.from({ length: rows }).map((_, index) => (
        <div key={index} className="skeleton h-9 rounded-md" />
      ))}
    </div>
  );
}

export function Spinner({ size = 14, className = "" }: { size?: number; className?: string }) {
  return <Loader2 size={size} className={`animate-spin ${className}`} />;
}

export function Pagination({
  page,
  pages,
  total,
  pageSize,
  onPage,
}: {
  page: number;
  pages: number;
  total: number;
  pageSize: number;
  onPage: (page: number) => void;
}) {
  const start = total === 0 ? 0 : (page - 1) * pageSize + 1;
  const end = Math.min(page * pageSize, total);
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line/70 px-3 py-2.5">
      <p className="mono text-[10.5px] uppercase tracking-[0.08em] text-mist/70">
        {start}–{end} of {total}
      </p>
      <div className="flex items-center gap-1.5">
        <button
          type="button"
          className="btn btn-sm"
          disabled={page <= 1}
          onClick={() => onPage(page - 1)}
          aria-label="Previous page"
        >
          <ChevronLeft size={13} /> Prev
        </button>
        <span className="mono px-1 text-[11px] text-mist">
          {page} / {Math.max(pages, 1)}
        </span>
        <button
          type="button"
          className="btn btn-sm"
          disabled={page >= pages}
          onClick={() => onPage(page + 1)}
          aria-label="Next page"
        >
          Next <ChevronRight size={13} />
        </button>
      </div>
    </div>
  );
}

export function KeyValue({
  label,
  value,
  mono = false,
}: {
  label: string;
  value: ReactNode;
  mono?: boolean;
}) {
  return (
    <div className="min-w-0">
      <dt className="text-[10px] font-medium uppercase tracking-[0.12em] text-mist/70">{label}</dt>
      <dd className={`mt-0.5 break-words text-[12.5px] text-frost/90 ${mono ? "mono" : ""}`}>{value}</dd>
    </div>
  );
}

export function Notice({
  tone = "info",
  title,
  children,
  icon: Icon,
}: {
  tone?: "info" | "warning" | "danger" | "success";
  title?: string;
  children: ReactNode;
  icon?: LucideIcon;
}) {
  const tones = {
    info: "border-signal/25 bg-signal/[0.06] text-signal",
    warning: "border-amber/30 bg-amber/[0.07] text-amber",
    danger: "border-danger/30 bg-danger/[0.07] text-danger",
    success: "border-ok/30 bg-ok/[0.07] text-ok",
  } as const;
  const FallbackIcon = tone === "danger" ? AlertCircle : tone === "warning" ? ShieldQuestion : AlertCircle;
  const IconComponent = Icon ?? FallbackIcon;
  return (
    <div className={`rounded-lg border px-3 py-2.5 ${tones[tone]}`}>
      <div className="flex items-start gap-2">
        <IconComponent size={14} className="mt-0.5 shrink-0" />
        <div className="min-w-0 text-[11.5px] leading-relaxed">
          {title ? <p className="font-semibold">{title}</p> : null}
          <div className="text-frost/75">{children}</div>
        </div>
      </div>
    </div>
  );
}

export function Tabs<T extends string>({
  items,
  active,
  onChange,
}: {
  items: { id: T; label: string; count?: number }[];
  active: T;
  onChange: (id: T) => void;
}) {
  return (
    <div className="flex flex-wrap gap-1 border-b border-line/80 px-3">
      {items.map((item) => {
        const selected = item.id === active;
        return (
          <button
            key={item.id}
            type="button"
            onClick={() => {
  console.log("[Tabs] clicked:", item.id);
  onChange(item.id);
}}
            className={`relative -mb-px flex items-center gap-1.5 border-b-2 px-3 py-2.5 text-[11.5px] font-medium transition-colors ${
              selected
                ? "border-signal text-frost"
                : "border-transparent text-mist hover:text-frost/80"
            }`}
          >
            {item.label}
            {item.count !== undefined ? (
              <span className="mono rounded bg-panel-2 px-1 py-px text-[9.5px] text-mist">{item.count}</span>
            ) : null}
          </button>
        );
      })}
    </div>
  );
}
