import {
  Area,
  AreaChart,
  CartesianGrid,
  Cell,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { MapPinOff } from "lucide-react";
import type { Severity, TelemetryRead } from "../../lib/types";
import { fmtTime } from "../../lib/format";

export const SEVERITY_COLORS: Record<Severity, string> = {
  critical: "#f87171",
  high: "#f5a524",
  medium: "#facc15",
  low: "#38bdf8",
};

export const OBJECT_COLORS = [
  "#22d3ee",
  "#f5a524",
  "#a78bfa",
  "#34d399",
  "#f87171",
  "#60a5fa",
  "#f472b6",
];

const tooltipStyle = {
  backgroundColor: "#0b1220",
  border: "1px solid #1b2637",
  borderRadius: 8,
  fontSize: 11,
  color: "#e6edf7",
  boxShadow: "0 12px 30px -12px rgba(0,0,0,0.8)",
};

const axisStyle = { fill: "#8fa1b8", fontSize: 9.5, fontFamily: "JetBrains Mono, Consolas, monospace" };

export interface TimeBucket {
  label: string;
  events: number;
  alerts: number;
}

export function EventsAreaChart({ data }: { data: TimeBucket[] }) {
  return (
    <ResponsiveContainer width="100%" height={214}>
      <AreaChart data={data} margin={{ top: 8, right: 8, left: -22, bottom: 0 }}>
        <defs>
          <linearGradient id="eventsFill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#22d3ee" stopOpacity={0.32} />
            <stop offset="100%" stopColor="#22d3ee" stopOpacity={0.02} />
          </linearGradient>
          <linearGradient id="alertsFill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#f5a524" stopOpacity={0.22} />
            <stop offset="100%" stopColor="#f5a524" stopOpacity={0.01} />
          </linearGradient>
        </defs>
        <CartesianGrid stroke="#1b2637" strokeDasharray="2 4" vertical={false} />
        <XAxis dataKey="label" tick={axisStyle} axisLine={false} tickLine={false} interval="preserveStartEnd" />
        <YAxis tick={axisStyle} axisLine={false} tickLine={false} allowDecimals={false} width={40} />
        <Tooltip contentStyle={tooltipStyle} labelStyle={{ color: "#8fa1b8", fontSize: 10 }} />
        <Area
          type="monotone"
          dataKey="events"
          name="Events"
          stroke="#22d3ee"
          strokeWidth={1.6}
          fill="url(#eventsFill)"
          dot={false}
        />
        <Area
          type="monotone"
          dataKey="alerts"
          name="Alerts"
          stroke="#f5a524"
          strokeWidth={1.2}
          fill="url(#alertsFill)"
          dot={false}
        />
      </AreaChart>
    </ResponsiveContainer>
  );
}

export function SeverityBars({ counts }: { counts: Record<Severity, number> }) {
  const order: Severity[] = ["critical", "high", "medium", "low"];
  const max = Math.max(1, ...order.map((severity) => counts[severity] ?? 0));
  return (
    <div className="space-y-3 p-4">
      {order.map((severity) => {
        const value = counts[severity] ?? 0;
        const width = value === 0 ? 0 : Math.max(4, (value / max) * 100);
        return (
          <div key={severity}>
            <div className="mb-1 flex items-center justify-between text-[10.5px]">
              <span className="uppercase tracking-[0.1em] text-mist/80">{severity}</span>
              <span className="mono text-frost/80">{value}</span>
            </div>
            <div className="h-1.5 w-full overflow-hidden rounded-full bg-hull">
              <div
                className="h-full rounded-full transition-[width] duration-500"
                style={{ width: `${width}%`, backgroundColor: SEVERITY_COLORS[severity] }}
              />
            </div>
          </div>
        );
      })}
    </div>
  );
}

export function ObjectDonut({ data }: { data: { name: string; value: number }[] }) {
  return (
    <div className="flex items-center gap-2">
      <div className="h-[150px] w-[136px] shrink-0">
        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <Pie
              data={data}
              dataKey="value"
              nameKey="name"
              innerRadius={38}
              outerRadius={60}
              paddingAngle={2}
              stroke="#0d1626"
              strokeWidth={2}
            >
              {data.map((entry, index) => (
                <Cell key={entry.name} fill={OBJECT_COLORS[index % OBJECT_COLORS.length]} />
              ))}
            </Pie>
            <Tooltip contentStyle={tooltipStyle} />
          </PieChart>
        </ResponsiveContainer>
      </div>
      <ul className="min-w-0 flex-1 space-y-1.5">
        {data.map((entry, index) => (
          <li key={entry.name} className="flex items-center justify-between gap-2 text-[11px]">
            <span className="flex min-w-0 items-center gap-1.5">
              <span
                className="h-1.5 w-1.5 shrink-0 rounded-full"
                style={{ backgroundColor: OBJECT_COLORS[index % OBJECT_COLORS.length] }}
              />
              <span className="truncate capitalize text-mist/85">{entry.name}</span>
            </span>
            <span className="mono text-frost/80">{entry.value}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function TelemetryChart({
  data,
  dataKey,
  label,
  color,
  unit,
}: {
  data: { time: string; value: number | null }[];
  dataKey?: string;
  label: string;
  color: string;
  unit: string;
}) {
  const key = dataKey ?? "value";
  return (
    <div>
      <div className="flex items-center justify-between px-4 pt-3">
        <p className="text-[10px] font-semibold uppercase tracking-[0.14em] text-mist">{label}</p>
        <span className="mono text-[9.5px] text-mist/50">{unit}</span>
      </div>
      <ResponsiveContainer width="100%" height={150}>
        <LineChart data={data} margin={{ top: 10, right: 12, left: -26, bottom: 0 }}>
          <CartesianGrid stroke="#1b2637" strokeDasharray="2 4" vertical={false} />
          <XAxis dataKey="time" tick={axisStyle} axisLine={false} tickLine={false} minTickGap={26} />
          <YAxis tick={axisStyle} axisLine={false} tickLine={false} width={42} domain={["auto", "auto"]} />
          <Tooltip contentStyle={tooltipStyle} labelStyle={{ color: "#8fa1b8", fontSize: 10 }} />
          <Line
            type="monotone"
            dataKey={key}
            name={label}
            stroke={color}
            strokeWidth={1.7}
            dot={false}
            connectNulls
          />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

interface RoutePoint {
  lat: number;
  lon: number;
  recorded_at: string;
}

export function RoutePlot({ points, simulated }: { points: RoutePoint[]; simulated: boolean }) {
  if (points.length === 0) {
    return (
      <div className="flex h-[240px] flex-col items-center justify-center gap-2 text-center">
        <span className="grid h-9 w-9 place-items-center rounded-lg border border-line-bright bg-hull text-mist/60">
          <MapPinOff size={16} />
        </span>
        <p className="text-[12px] text-mist">No GPS samples available</p>
        <p className="max-w-[260px] text-[10.5px] leading-relaxed text-mist/55">
          Start and end coordinates are shown when the drone reports them. Nothing is fabricated.
        </p>
      </div>
    );
  }

  const lats = points.map((point) => point.lat);
  const lons = points.map((point) => point.lon);
  const minLat = Math.min(...lats);
  const maxLat = Math.max(...lats);
  const minLon = Math.min(...lons);
  const maxLon = Math.max(...lons);
  const spanLat = Math.max(maxLat - minLat, 0.0004);
  const spanLon = Math.max(maxLon - minLon, 0.0004);
  const width = 420;
  const height = 220;
  const pad = 26;
  const project = (point: RoutePoint) => ({
    x: pad + ((point.lon - minLon) / spanLon) * (width - pad * 2),
    y: height - pad - ((point.lat - minLat) / spanLat) * (height - pad * 2),
  });
  const projected = points.map(project);
  const path = projected.map((point, index) => `${index === 0 ? "M" : "L"}${point.x.toFixed(1)},${point.y.toFixed(1)}`).join(" ");
  const first = projected[0];
  const last = projected[projected.length - 1];
  const lastPoint = points[points.length - 1];

  return (
    <div className="p-3">
      <svg viewBox={`0 0 ${width} ${height}`} className="w-full" role="img" aria-label="Stored GPS route plot">
        <rect x="0" y="0" width={width} height={height} rx="8" fill="#070c16" />
        {Array.from({ length: 7 }).map((_, index) => (
          <line
            key={`v${index}`}
            x1={pad + (index * (width - pad * 2)) / 6}
            y1={pad}
            x2={pad + (index * (width - pad * 2)) / 6}
            y2={height - pad}
            stroke="#132033"
            strokeWidth="1"
          />
        ))}
        {Array.from({ length: 5 }).map((_, index) => (
          <line
            key={`h${index}`}
            x1={pad}
            y1={pad + (index * (height - pad * 2)) / 4}
            x2={width - pad}
            y2={pad + (index * (height - pad * 2)) / 4}
            stroke="#132033"
            strokeWidth="1"
          />
        ))}
        <path d={path} fill="none" stroke="#22d3ee" strokeOpacity="0.35" strokeWidth="1.4" strokeDasharray="3 3" />
        {projected.map((point, index) => (
          <circle key={index} cx={point.x} cy={point.y} r={index === projected.length - 1 ? 4 : 2.2} fill={index === projected.length - 1 ? "#f5a524" : "#22d3ee"} />
        ))}
        <circle cx={first.x} cy={first.y} r="5" fill="none" stroke="#34d399" strokeWidth="1.5" />
        <text x={first.x + 8} y={first.y - 7} fill="#34d399" fontSize="8.5" fontFamily="Consolas, monospace">
          START
        </text>
        <text x={last.x + 8} y={last.y + 12} fill="#f5a524" fontSize="8.5" fontFamily="Consolas, monospace">
          LATEST
        </text>
        <text x={pad} y={height - 8} fill="#5b6b80" fontSize="8" fontFamily="Consolas, monospace">
          {minLat.toFixed(5)}, {minLon.toFixed(5)}
        </text>
        <text x={width - pad} y={height - 8} textAnchor="end" fill="#5b6b80" fontSize="8" fontFamily="Consolas, monospace">
          {maxLat.toFixed(5)}, {maxLon.toFixed(5)}
        </text>
      </svg>
      <div className="mt-1 flex items-center justify-between text-[9px] uppercase tracking-[0.1em] text-mist/50">
        <span>Stored GPS plot · no basemap</span>
        <span className="mono">{points.length} samples · latest {fmtTime(lastPoint.recorded_at)}</span>
      </div>
      {simulated ? (
        <p className="mt-1.5 rounded border border-amber/20 bg-amber/[0.06] px-2 py-1 text-[10px] text-amber/90">
          Simulated telemetry — positions are demonstrative samples, not a live flight.
        </p>
      ) : null}
    </div>
  );
}

export function telemetrySeries(records: TelemetryRead[], key: "battery_percent" | "altitude_m" | "speed_mps") {
  return records
    .slice()
    .reverse()
    .map((record) => ({ time: fmtTime(record.recorded_at), value: record[key] }));
}
