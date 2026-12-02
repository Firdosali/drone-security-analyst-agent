import { AlertTriangle, Cpu, FlaskConical, Radio } from "lucide-react";
import type { AlertStatus, Severity } from "../../lib/types";
import { titleCase } from "../../lib/format";

const severityStyles: Record<Severity, string> = {
  critical: "border-danger/40 bg-danger/10 text-danger",
  high: "border-amber/40 bg-amber/10 text-amber",
  medium: "border-[#eab308]/35 bg-[#eab308]/10 text-[#facc15]",
  low: "border-sky-400/30 bg-sky-400/10 text-sky-300",
};

const severityDot: Record<Severity, string> = {
  critical: "bg-danger",
  high: "bg-amber",
  medium: "bg-[#facc15]",
  low: "bg-sky-300",
};

export function SeverityBadge({ severity, compact = false }: { severity: Severity; compact?: boolean }) {
  const style = severityStyles[severity] ?? severityStyles.low;
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-md border px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-[0.08em] ${style} ${
        compact ? "" : "min-w-[62px] justify-center"
      }`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${severityDot[severity] ?? severityDot.low}`} />
      {severity}
    </span>
  );
}

const alertStatusStyles: Record<AlertStatus, string> = {
  open: "border-danger/30 bg-danger/10 text-danger",
  acknowledged: "border-signal/30 bg-signal/10 text-signal",
  resolved: "border-ok/30 bg-ok/10 text-ok",
};

export function AlertStatusBadge({ status }: { status: AlertStatus }) {
  return (
    <span
      className={`inline-flex items-center rounded border px-1.5 py-0.5 text-[10px] font-medium uppercase tracking-[0.07em] ${
        alertStatusStyles[status] ?? "border-line-bright bg-panel text-mist"
      }`}
    >
      {status}
    </span>
  );
}

const videoStatusStyles: Record<string, string> = {
  completed: "border-ok/30 bg-ok/10 text-ok",
  completed_with_fallback: "border-amber/30 bg-amber/10 text-amber",
  processing: "border-signal/30 bg-signal/10 text-signal",
  uploaded: "border-line-bright bg-panel text-mist",
  failed: "border-danger/30 bg-danger/10 text-danger",
};

export function VideoStatusBadge({ status }: { status: string }) {
  const pulse = status === "processing" ? "live-dot" : "";
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded border px-1.5 py-0.5 text-[10px] font-medium uppercase tracking-[0.07em] ${
        videoStatusStyles[status] ?? "border-line-bright bg-panel text-mist"
      }`}
    >
      <span className={`h-1.5 w-1.5 rounded-full bg-current ${pulse}`} />
      {status.replace(/_/g, " ")}
    </span>
  );
}

export function SourceBadge({ source, simulated }: { source?: string | null; simulated?: boolean | null }) {
  const isSimulated = simulated === true || source === "simulated";
  if (!source && simulated === null) {
    return <span className="chip">source n/a</span>;
  }
  if (isSimulated) {
    return (
      <span className="inline-flex items-center gap-1 rounded border border-amber/30 bg-amber/10 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-[0.06em] text-amber">
        <FlaskConical size={10} /> Simulated
      </span>
    );
  }
  if (source === "florence2") {
    return (
      <span className="inline-flex items-center gap-1 rounded border border-signal/30 bg-signal/10 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-[0.06em] text-signal">
        <Cpu size={10} /> Florence-2
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 rounded border border-line-bright bg-panel px-1.5 py-0.5 text-[10px] font-medium uppercase tracking-[0.06em] text-mist">
      <Radio size={10} /> {titleCase(source)}
    </span>
  );
}

export function ObjectBadge({ objectType }: { objectType?: string | null }) {
  if (!objectType) return <span className="text-mist">—</span>;
  return (
    <span className="inline-flex items-center gap-1 rounded border border-line-bright/70 bg-hull/70 px-1.5 py-0.5 text-[10.5px] font-medium capitalize text-frost/90">
      {objectType}
    </span>
  );
}

export function ConfidenceBadge({ value }: { value: number | null }) {
  if (value === null || value === undefined) {
    return <span className="text-[11px] text-mist/70">not provided</span>;
  }
  const percent = Math.round(value * 100);
  const tone = percent >= 80 ? "text-ok" : percent >= 55 ? "text-amber" : "text-danger";
  return (
    <span className={`mono inline-flex items-center gap-1 text-[11.5px] font-medium ${tone}`}>
      <AlertTriangle size={11} />
      {percent}%
    </span>
  );
}
