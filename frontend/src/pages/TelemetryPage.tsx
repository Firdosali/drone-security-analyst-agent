import {
  Battery,
  Camera,
  Compass,
  Gauge,
  MapPin,
  Navigation,
  Radio,
  RefreshCw,
  Satellite,
  Signal,
} from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { RoutePlot, TelemetryChart, telemetrySeries } from "../components/charts/Charts";
import { SourceBadge } from "../components/ui/Badges";
import {
  EmptyState,
  ErrorState,
  KeyValue,
  Notice,
  Panel,
  PanelHeader,
  StatCard,
} from "../components/ui/primitives";
import { useAsync } from "../hooks/useAsync";
import { listTelemetry, replayTelemetry } from "../lib/api";
import {
  fmtDateTime,
  fmtDecimal,
  fmtNumber,
  fmtUtc,
  isoDaysAgo,
  timeAgo,
  titleCase,
} from "../lib/format";
import type { TelemetryRead } from "../lib/types";

const RANGES = [
  { id: "1h", label: "Last hour", hours: 1 },
  { id: "24h", label: "Last 24 hours", hours: 24 },
  { id: "7d", label: "Last 7 days", hours: 24 * 7 },
  { id: "all", label: "All samples", hours: null },
] as const;

type RangeId = (typeof RANGES)[number]["id"];

function rangeStart(range: RangeId): string | undefined {
  const found = RANGES.find((item) => item.id === range);
  return found?.hours ? isoDaysAgo(found.hours / 24) : undefined;
}

function latestRecord(records: TelemetryRead[]): TelemetryRead | null {
  if (records.length === 0) return null;
  return records.reduce((latest, record) =>
    new Date(record.recorded_at).getTime() > new Date(latest.recorded_at).getTime() ? record : latest,
  );
}

export function TelemetryPage() {
  const [droneId, setDroneId] = useState("");
  const [range, setRange] = useState<RangeId>("all");

  const drones = useAsync((signal) => listTelemetry({ pageSize: 200 }, signal), []);
  const state = useAsync(
    (signal) =>
      replayTelemetry(
        { droneId: droneId || undefined, startTime: rangeStart(range), limit: 2000 },
        signal,
      ),
    [droneId, range],
  );

  const records = useMemo(
    () =>
      [...(state.data?.records ?? [])].sort(
        (a, b) => new Date(a.recorded_at).getTime() - new Date(b.recorded_at).getTime(),
      ),
    [state.data],
  );

  const droneOptions = useMemo(() => {
    const ids = new Set<string>();
    (drones.data?.items ?? []).forEach((record) => ids.add(record.drone_id));
    (state.data?.records ?? []).forEach((record) => ids.add(record.drone_id));
    return [...ids].sort();
  }, [drones.data, state.data]);

  const latest = latestRecord(records);

  const fleetLatestRecords = useMemo(() => {
    const latestByDrone = new Map<string, TelemetryRead>();
    records.forEach((record) => {
      const previous = latestByDrone.get(record.drone_id);
      if (!previous || new Date(record.recorded_at).getTime() >
        new Date(previous.recorded_at).getTime()) {
        latestByDrone.set(record.drone_id, record);
      }
    });
    return [...latestByDrone.values()];
  }, [records]);

  const batteryReadings = fleetLatestRecords
    .map((record) => record.battery_percent)
    .filter((value): value is number => value !== null);

  const fleetAverageBattery = batteryReadings.length
    ? batteryReadings.reduce((sum, value) => sum + value, 0) / batteryReadings.length
    : null;
  const routePoints = records
    .filter((record) => record.latitude !== null && record.longitude !== null)
    .map((record) => ({
      lat: record.latitude as number,
      lon: record.longitude as number,
      recorded_at: record.recorded_at,
    }));

  const batterySeries = useMemo(() => telemetrySeries(records, "battery_percent"), [records]);
  const altitudeSeries = useMemo(() => telemetrySeries(records, "altitude_m"), [records]);
  const speedSeries = useMemo(() => telemetrySeries(records, "speed_mps"), [records]);
  const tableRecords = [...records].reverse().slice(0, 25);
  const simulated = state.data?.all_simulated ?? false;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="eyebrow">Flight data</p>
          <h2 className="mt-1 text-[19px] font-semibold tracking-tight text-frost">Drone telemetry</h2>
          <p className="mt-0.5 text-[11.5px] text-mist/75">
            Stored flight samples for battery, altitude, speed and GPS route reconstruction.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" className="btn" onClick={() => { state.reload(); drones.reload(); }} disabled={state.loading}>
            <RefreshCw size={13} className={state.loading ? "animate-spin" : ""} /> Refresh
          </button>
          <Link to="/videos" className="btn btn-primary">
            <Radio size={13} /> Patrol library
          </Link>
        </div>
      </div>

      {simulated ? (
        <Notice tone="warning" title="Simulated telemetry">
          Every record in this view is marked simulated. Route positions and flight values are demonstrative
          samples, not a live aircraft.
        </Notice>
      ) : null}

      <Panel>
        <div className="flex flex-wrap items-end gap-2 p-3">
          <div>
            <label className="field-label" htmlFor="drone-filter">Drone</label>
            <select
              id="drone-filter"
              className="input w-[190px]"
              value={droneId}
              onChange={(event) => setDroneId(event.target.value)}
            >
              <option value="">All drones</option>
              {droneOptions.map((id) => (
                <option key={id} value={id}>{id}</option>
              ))}
            </select>
          </div>
          <div>
            <label className="field-label" htmlFor="range-filter">Window</label>
            <select
              id="range-filter"
              className="input w-[170px]"
              value={range}
              onChange={(event) => setRange(event.target.value as RangeId)}
            >
              {RANGES.map((option) => (
                <option key={option.id} value={option.id}>{option.label}</option>
              ))}
            </select>
          </div>
          <div className="ml-auto flex flex-wrap items-center gap-2 text-[10px] text-mist/60">
            <span className="mono">{state.data?.count ?? 0} replay samples</span>
            {state.data?.first_recorded_at ? (
              <span className="mono">
                {fmtDateTime(state.data.first_recorded_at)} → {fmtDateTime(state.data.last_recorded_at)}
              </span>
            ) : null}
          </div>
        </div>
      </Panel>

      {state.loading ? (
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-6">
          {Array.from({ length: 6 }).map((_, index) => (
            <div key={index} className="skeleton h-[104px] rounded-xl" />
          ))}
        </div>
      ) : state.error ? (
        <Panel>
          <ErrorState message={state.error} onRetry={state.reload} />
        </Panel>
      ) : !latest ? (
        <Panel>
          <EmptyState
            icon={Radio}
            title="No telemetry in this window"
            description="Ingest a CSV/JSON sample through the telemetry API or widen the window. No synthetic positions are generated by the dashboard."
            action={
              <button type="button" className="btn btn-sm" onClick={() => setRange("all")}>
                Show all samples
              </button>
            }
          />
        </Panel>
      ) : (
        <>
          {droneId ? (
            <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
              <StatCard label="Battery" value={latest.battery_percent === null ? "—" : `${fmtDecimal(latest.battery_percent, 0)}%`} hint={`latest ${timeAgo(latest.recorded_at)}`} icon={Battery} tone={(latest.battery_percent ?? 100) < 25 ? "danger" : "ok"} />
              <StatCard label="Altitude" value={latest.altitude_m === null ? "—" : `${fmtDecimal(latest.altitude_m)} m`} hint="barometric / GPS sample" icon={Navigation} tone="signal" />
              <StatCard label="Ground speed" value={latest.speed_mps === null ? "—" : `${fmtDecimal(latest.speed_mps)} m/s`} hint="latest stored sample" icon={Gauge} tone="neutral" />
              <StatCard label="Heading" value={latest.heading_deg === null ? "—" : `${fmtDecimal(latest.heading_deg, 0)}°`} hint="0° = north" icon={Compass} tone="neutral" />
              <StatCard label="Flight status" value={titleCase(latest.flight_status)} hint={`GPS ${latest.gps_status ?? "unknown"} · camera ${latest.camera_status ?? "unknown"}`} icon={Satellite} tone={latest.flight_status === "in_flight" ? "ok" : "neutral"} />
              <StatCard label="Drone" value={<span className="text-[18px]">{latest.drone_id}</span>} hint={latest.location_label ? `scene: ${latest.location_label}` : `last contact ${timeAgo(latest.recorded_at)}`} icon={MapPin} tone="signal" />
            </div>
          ) : (
            <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
              <StatCard label="Drones reporting" value={fleetLatestRecords.length} hint="with stored telemetry" icon={Radio} tone="signal" />
              <StatCard label="Average battery" value={fleetAverageBattery === null ? "—" : `${fmtDecimal(fleetAverageBattery, 0)}%`} hint={`${batteryReadings.length} available readings`} icon={Battery} tone={fleetAverageBattery !== null && fleetAverageBattery < 25 ? "danger" : "ok"} />
              <StatCard label="Low battery" value={fleetLatestRecords.filter(r => r.battery_percent !== null && r.battery_percent < 25).length} hint="below 25%" icon={Battery} tone="danger" />
              <StatCard label="In flight" value={fleetLatestRecords.filter(r => r.flight_status === "in_flight").length} hint="latest status per drone" icon={Navigation} tone="ok" />
              <StatCard label="Returning" value={fleetLatestRecords.filter(r => r.flight_status === "returning").length} hint="latest status per drone" icon={Compass} tone="signal" />
              <StatCard label="Telemetry samples" value={records.length} hint="in selected time window" icon={Signal} tone="neutral" />
            </div>
          )}

          {droneId ? (
            <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
              <Panel className="xl:col-span-6">
                <PanelHeader
                  icon={MapPin}
                  title="GPS route history"
                  subtitle={`${routePoints.length} positioned samples · schematic, not a basemap`}
                  actions={<SourceBadge source={simulated ? "simulated" : "telemetry"} simulated={simulated} />}
                />
                <RoutePlot points={routePoints} simulated={simulated} />
              </Panel>

              <div className="space-y-4 xl:col-span-6">
                <Panel>
                  <TelemetryChart data={batterySeries} label="Battery remaining" color="#34d399" unit="percent" />
                </Panel>
                <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                  <Panel>
                    <TelemetryChart data={altitudeSeries} label="Altitude" color="#22d3ee" unit="metres" />
                  </Panel>
                  <Panel>
                    <TelemetryChart data={speedSeries} label="Ground speed" color="#f5a524" unit="m/s" />
                  </Panel>
                </div>
              </div>
            </div>
          ) : (
            <Panel>
              <div className="flex items-start gap-3 p-4">
                <Signal size={18} className="mt-1 text-cyan-300" />
                <div>
                  <h3 className="text-sm font-semibold text-frost">Fleet telemetry overview</h3>
                  <p className="mt-1 text-xs text-mist/70">
                    Select an individual drone above to view its GPS route, battery,
                    altitude and speed charts. This keeps data from different drones
                    separate and avoids combining unrelated flight paths.
                  </p>
                </div>
              </div>
            </Panel>
          )}

          <Panel>
            <PanelHeader
              icon={Signal}
              title="Recent flight samples"
              subtitle="Newest first · stored telemetry only"
              actions={
                <span className="inline-flex items-center gap-1 text-[10px] text-mist/55">
                  <Camera size={11} /> {latest.camera_status ?? "camera unknown"}
                </span>
              }
            />
            <div className="overflow-x-auto">
              <table className="table-shell min-w-[980px]">
                <thead>
                  <tr>
                    <th>Recorded (local)</th>
                    <th>Recorded (UTC)</th>
                    <th>Drone</th>
                    <th>Flight</th>
                    <th>Lat / Lon</th>
                    <th>Alt</th>
                    <th>Speed</th>
                    <th>Heading</th>
                    <th>Battery</th>
                    <th>GPS</th>
                    <th>Source</th>
                  </tr>
                </thead>
                <tbody>
                  {tableRecords.map((record) => (
                    <tr key={record.id}>
                      <td className="mono whitespace-nowrap text-[10.5px] text-mist/85">{fmtDateTime(record.recorded_at)}</td>
                      <td className="mono whitespace-nowrap text-[9.5px] text-mist/50">{fmtUtc(record.recorded_at)}</td>
                      <td className="mono text-[10.5px]">{record.drone_id}</td>
                      <td className="text-[10.5px] text-mist/80">{titleCase(record.flight_status)}</td>
                      <td className="mono whitespace-nowrap text-[10px] text-mist/70">
                        {record.latitude === null || record.longitude === null
                          ? "—"
                          : `${record.latitude.toFixed(5)}, ${record.longitude.toFixed(5)}`}
                      </td>
                      <td className="mono text-[10.5px]">{fmtDecimal(record.altitude_m)}</td>
                      <td className="mono text-[10.5px]">{fmtDecimal(record.speed_mps)}</td>
                      <td className="mono text-[10.5px]">{fmtDecimal(record.heading_deg, 0)}</td>
                      <td className="mono text-[10.5px]">{fmtDecimal(record.battery_percent, 0)}</td>
                      <td className="text-[10px] text-mist/70">{record.gps_status ?? "—"}</td>
                      <td><SourceBadge source={record.simulated ? "simulated" : "telemetry"} simulated={record.simulated} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line/70 px-3 py-2 text-[9.5px] text-mist/45">
              <span>Showing {tableRecords.length} of {records.length} filtered samples (max 2,000 replayed).</span>
              <span className="mono">{fmtNumber(records.length)} total in window</span>
            </div>
          </Panel>

          <Panel>
            <PanelHeader icon={Compass} title="Latest sample detail" subtitle="Raw stored values, no derived estimates" />
            <div className="grid grid-cols-2 gap-x-4 gap-y-3 p-4 sm:grid-cols-3 lg:grid-cols-6">
              <KeyValue label="Recorded" value={fmtUtc(latest.recorded_at)} mono />
              <KeyValue label="Drone" value={latest.drone_id} mono />
              <KeyValue label="Location label" value={latest.location_label ?? "—"} />
              <KeyValue label="Latitude" value={fmtDecimal(latest.latitude, 6)} mono />
              <KeyValue label="Longitude" value={fmtDecimal(latest.longitude, 6)} mono />
              <KeyValue label="GPS status" value={latest.gps_status ?? "—"} />
              <KeyValue label="Camera status" value={latest.camera_status ?? "—"} />
              <KeyValue label="Flight status" value={titleCase(latest.flight_status)} />
              <KeyValue label="Altitude" value={latest.altitude_m === null ? "—" : `${fmtDecimal(latest.altitude_m)} m`} mono />
              <KeyValue label="Speed" value={latest.speed_mps === null ? "—" : `${fmtDecimal(latest.speed_mps)} m/s`} mono />
              <KeyValue label="Battery" value={latest.battery_percent === null ? "—" : `${fmtDecimal(latest.battery_percent, 0)}%`} mono />
              <KeyValue label="Sample ID" value={latest.id.slice(0, 12)} mono />
            </div>
          </Panel>
        </>
      )}
    </div>
  );
}
