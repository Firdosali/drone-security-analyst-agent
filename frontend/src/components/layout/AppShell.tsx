import type { LucideIcon } from "lucide-react";
import {
  BellRing,
  Bot,
  ChevronsLeft,
  ChevronsRight,
  CircleDot,
  LayoutDashboard,
  Menu,
  Radar,
  Radio,
  ShieldAlert,
  Video,
  X,
} from "lucide-react";
import { useEffect, useState } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { useAsync, useInterval } from "../../hooks/useAsync";
import { API_BASE, getHealth } from "../../lib/api";
import { fmtClock } from "../../lib/format";

interface NavItem {
  to: string;
  label: string;
  code: string;
  icon: LucideIcon;
  end?: boolean;
}

const NAV: NavItem[] = [
  { to: "/", label: "Operations", code: "OPS-01", icon: LayoutDashboard, end: true },
  { to: "/videos", label: "Video Intelligence", code: "VIS-02", icon: Video },
  { to: "/events", label: "Security Events", code: "EVT-03", icon: ShieldAlert },
  { to: "/alerts", label: "Alert Console", code: "ALT-04", icon: BellRing },
  { to: "/telemetry", label: "Drone Telemetry", code: "TLM-05", icon: Radio },
  { to: "/analyst", label: "AI Analyst", code: "AGT-06", icon: Bot },
];

const PAGE_META: Record<string, { title: string; subtitle: string }> = {
  "/": { title: "Operations Overview", subtitle: "Live posture across patrols, detections and alerts" },
  "/videos": { title: "Video Intelligence", subtitle: "Ingest patrol footage and inspect processed evidence" },
  "/events": { title: "Security Events", subtitle: "Investigate structured detections and observations" },
  "/alerts": { title: "Alert Console", subtitle: "Triage rule-based alerts and review their evidence" },
  "/telemetry": { title: "Drone Telemetry", subtitle: "Flight samples, battery, altitude and route data" },
  "/analyst": { title: "AI Security Analyst", subtitle: "Grounded natural-language investigation over stored records" },
};

function metaFor(pathname: string) {
  if (pathname.startsWith("/videos/")) {
    return { title: "Video Investigation", subtitle: "Patrol evidence, timeline, frames and analyst follow-up" };
  }
  return PAGE_META[pathname] ?? { title: "Operations", subtitle: "Drone security operations console" };
}

function DroneMark({ className = "" }: { className?: string }) {
  return (
    <svg viewBox="0 0 40 40" className={className} aria-hidden="true">
      <circle cx="20" cy="20" r="18" fill="none" stroke="rgba(34,211,238,0.18)" />
      <circle cx="20" cy="20" r="13" fill="none" stroke="rgba(34,211,238,0.35)" strokeDasharray="2 4" />
      <path d="M20 6l7 6-2.6 13h-8.8L13 12z" fill="none" stroke="#22d3ee" strokeWidth="1.4" />
      <circle cx="20" cy="19" r="2.6" fill="#f5a524" />
      <path d="M8 20h5M27 20h5M20 27v7" stroke="rgba(34,211,238,0.5)" strokeWidth="1" />
    </svg>
  );
}

function Sidebar({
  collapsed,
  onToggle,
  onNavigate,
}: {
  collapsed: boolean;
  onToggle: () => void;
  onNavigate?: () => void;
}) {
  const health = useAsync((signal) => getHealth(signal), []);
  useInterval(health.reload, 20_000);
  const online = health.data?.status === "healthy";
  const statusLabel = health.loading ? "Checking" : health.error ? "Offline" : online ? "Link stable" : "Degraded";

  return (
    <aside
      className={`flex h-full shrink-0 flex-col border-r border-line/80 bg-hull/95 backdrop-blur transition-[width] duration-200 ${
        collapsed ? "w-[76px]" : "w-[248px]"
      }`}
    >
      <div className={`flex items-center gap-2.5 border-b border-line/80 px-4 py-4 ${collapsed ? "justify-center px-2" : ""}`}>
        <DroneMark className="h-9 w-9 shrink-0" />
        {!collapsed ? (
          <div className="min-w-0">
            <p className="truncate text-[12.5px] font-semibold tracking-[0.02em] text-frost">Drone Security</p>
            <p className="eyebrow mt-0.5 text-[9px] text-signal/70">ANALYST CONSOLE</p>
          </div>
        ) : null}
      </div>

      <div className={`px-3 pt-4 ${collapsed ? "px-2" : ""}`}>
        {!collapsed ? <p className="px-2 pb-2 text-[9px] font-semibold uppercase tracking-[0.2em] text-mist/50">Modules</p> : null}
        <nav className="space-y-1">
          {NAV.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                onClick={onNavigate}
                title={collapsed ? item.label : undefined}
                className={({ isActive }) =>
                  `group relative flex items-center gap-2.5 rounded-lg border px-2.5 py-2 text-[12px] transition-colors ${
                    isActive
                      ? "border-signal/25 bg-signal/[0.08] text-frost"
                      : "border-transparent text-mist hover:bg-white/[0.035] hover:text-frost/90"
                  } ${collapsed ? "justify-center" : ""}`
                }
              >
                {({ isActive }) => (
                  <>
                    {isActive ? <span className="absolute left-0 top-2 bottom-2 w-[2px] rounded-full bg-signal" /> : null}
                    <Icon size={15} className={isActive ? "text-signal" : "text-mist/80"} />
                    {!collapsed ? (
                      <span className="flex min-w-0 flex-1 items-center justify-between gap-2">
                        <span className="truncate">{item.label}</span>
                        <span className="mono text-[8.5px] tracking-[0.1em] text-mist/35">{item.code}</span>
                      </span>
                    ) : null}
                  </>
                )}
              </NavLink>
            );
          })}
        </nav>
      </div>

      <div className="mt-auto space-y-2 p-3">
        {!collapsed ? (
          <div className="rounded-lg border border-line/80 bg-panel/70 p-3">
            <div className="flex items-center justify-between">
              <span className="text-[9px] font-semibold uppercase tracking-[0.16em] text-mist/60">Backend</span>
              <span
                className={`inline-flex items-center gap-1 text-[9.5px] font-medium uppercase tracking-[0.08em] ${
                  health.error ? "text-danger" : online ? "text-ok" : "text-amber"
                }`}
              >
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    health.error ? "bg-danger" : online ? "bg-ok live-dot" : "bg-amber"
                  }`}
                />
                {statusLabel}
              </span>
            </div>
            <p className="mono mt-1.5 truncate text-[9.5px] text-mist/55" title={API_BASE || "same origin"}>
              {API_BASE || "same origin"}
            </p>
            <div className="mt-2 flex items-center justify-between border-t border-line/60 pt-2 text-[9.5px] text-mist/45">
              <span>API v0.3</span>
              <span className="mono">PG16 · PGVECTOR</span>
            </div>
          </div>
        ) : (
          <div className="grid place-items-center" title={online ? "Backend online" : "Backend unreachable"}>
            <span
              className={`h-2 w-2 rounded-full ${health.error ? "bg-danger" : online ? "bg-ok live-dot" : "bg-amber"}`}
            />
          </div>
        )}
        <button
          type="button"
          onClick={onToggle}
          className={`btn btn-ghost h-8 w-full text-[10.5px] ${collapsed ? "px-0" : "justify-between"}`}
          aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
        >
          {!collapsed ? <span>Collapse panel</span> : null}
          {collapsed ? <ChevronsRight size={14} /> : <ChevronsLeft size={14} />}
        </button>
      </div>
    </aside>
  );
}

function Clock() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const id = window.setInterval(() => setNow(new Date()), 1000);
    return () => window.clearInterval(id);
  }, []);
  return (
    <div className="hidden items-center gap-2 sm:flex">
      <Radar size={13} className="text-signal/70" />
      <div className="text-right leading-tight">
        <p className="mono text-[12px] font-medium text-frost/90">{fmtClock(now)}</p>
        <p className="text-[8.5px] uppercase tracking-[0.16em] text-mist/50">Local time</p>
      </div>
    </div>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const location = useLocation();
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem("dsa.sidebar") === "collapsed");
  const [mobileOpen, setMobileOpen] = useState(false);
  const meta = metaFor(location.pathname);

  useEffect(() => {
    localStorage.setItem("dsa.sidebar", collapsed ? "collapsed" : "expanded");
  }, [collapsed]);

  useEffect(() => {
    setMobileOpen(false);
  }, [location.pathname]);

  return (
    <div className="flex h-full min-h-screen">
      <div className="hidden lg:flex">
        <Sidebar collapsed={collapsed} onToggle={() => setCollapsed((value) => !value)} />
      </div>

      {mobileOpen ? (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div className="absolute inset-0 bg-black/70 backdrop-blur-sm" onClick={() => setMobileOpen(false)} />
          <div className="relative z-10 h-full">
            <Sidebar collapsed={false} onToggle={() => setMobileOpen(false)} onNavigate={() => setMobileOpen(false)} />
          </div>
          <button
            type="button"
            className="absolute right-3 top-3 z-20 grid h-8 w-8 place-items-center rounded-lg border border-line-bright bg-panel text-mist"
            onClick={() => setMobileOpen(false)}
            aria-label="Close navigation"
          >
            <X size={15} />
          </button>
        </div>
      ) : null}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 border-b border-line/80 bg-hull/85 backdrop-blur-md">
          <div className="flex h-14 items-center gap-3 px-4 lg:px-6">
            <button
              type="button"
              className="btn btn-ghost h-8 w-8 px-0 lg:hidden"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation"
            >
              <Menu size={17} />
            </button>

            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-2 text-[9px] uppercase tracking-[0.18em] text-mist/45">
                <span>Security Operations</span>
                <span className="text-line-bright">/</span>
                <span className="text-signal/70">{meta.title}</span>
              </div>
              <h1 className="truncate text-[15px] font-semibold tracking-[0.01em] text-frost">{meta.title}</h1>
            </div>

            <div className="hidden items-center gap-3 md:flex">
              <span className="inline-flex items-center gap-1.5 rounded-full border border-ok/25 bg-ok/[0.07] px-2 py-1 text-[9.5px] font-medium uppercase tracking-[0.1em] text-ok">
                <CircleDot size={10} /> Live
              </span>
              <span className="hairline hidden h-6 w-px bg-line-bright xl:block" />
            </div>

            <Clock />

            <div className="ml-1 flex items-center gap-2 border-l border-line/80 pl-3">
              <div className="grid h-7 w-7 place-items-center rounded-full border border-signal/25 bg-signal/10 text-[10px] font-semibold text-signal">
                OP
              </div>
              <div className="hidden leading-tight sm:block">
                <p className="text-[11px] font-medium text-frost/90">Local operator</p>
                <p className="text-[8.5px] uppercase tracking-[0.12em] text-mist/50">Unrestricted session</p>
              </div>
            </div>
          </div>
          <div className="hairline" />
        </header>

        <main className="min-w-0 flex-1 px-4 py-5 lg:px-6">{children}</main>

        <footer className="border-t border-line/60 px-4 py-3 text-[9.5px] uppercase tracking-[0.12em] text-mist/35 lg:px-6">
          Drone Security Analyst · Local deployment ·{" "}
          <span className="text-mist/55">Simulated observations are always labelled</span>
        </footer>
      </div>
    </div>
  );
}
