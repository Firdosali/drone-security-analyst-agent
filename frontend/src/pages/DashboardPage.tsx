import {
  Activity,
  ArrowRight,
  BellRing,
  Bot,
  CircleAlert,
  Flame,
  Radio,
  RefreshCw,
  ShieldAlert,
  Video,
} from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { EventsAreaChart, ObjectDonut, SeverityBars, type TimeBucket } from "../components/charts/Charts";
import { AlertStatusBadge, SeverityBadge, SourceBadge, VideoStatusBadge } from "../components/ui/Badges";
import {
  EmptyState,
  ErrorState,
  LoadingRows,
  Notice,
  Panel,
  PanelHeader,
  StatCard,
} from "../components/ui/primitives";
import { useAsync, useInterval } from "../hooks/useAsync";
import {
  acknowledgeAlert,
  listAlerts,
  listEvents,
  listVideos,
  replayTelemetry,
} from "../lib/api";
import {
  fmtDateTime,
  fmtNumber,
  isoDaysAgo,
  shortId,
  titleCase,
} from "../lib/format";
import type { AlertRead, EventRead, Page, Severity, TelemetryRead, VideoRead } from "../lib/types";

interface Settled<T> {
  value: T | null;
  failed: boolean;
}

async function settle<T>(promise: Promise<T>): Promise<Settled<T>> {
  try {
    return { value: await promise, failed: false };
  } catch {
    return { value: null, failed: true };
  }
}

interface DashboardData {
  videos: Settled<Page<VideoRead>>;
  completed: Settled<Page<VideoRead>>;
  fallback: Settled<Page<VideoRead>>;
  eventsTotal: Settled<Page<EventRead>>;
  openAlerts: Settled<Page<AlertRead>>;
  highOpen: Settled<Page<AlertRead>>;
  criticalOpen: Settled<Page<AlertRead>>;
  events24h: Settled<Page<EventRead>>;
  recentEvents: Settled<Page<EventRead>>;
  alertsRecent: Settled<Page<AlertRead>>;
  severity: Record<Severity, Settled<Page<AlertRead>>>;
  telemetry: Settled<{ records: TelemetryRead[] }>;
}

async function loadDashboard(signal: AbortSignal): Promise<DashboardData> {
  const [
    videos,
    completed,
    fallback,
    eventsTotal,
    openAlerts,
    highOpen,
    criticalOpen,
    events24h,
    recentEvents,
    alertsRecent,
    low,
    medium,
    high,
    critical,
    telemetry,
  ] = await Promise.all([
    settle(listVideos({ pageSize: 100 }, signal)),
    settle(listVideos({ pageSize: 1, status: "completed" }, signal)),
    settle(listVideos({ pageSize: 1, status: "completed_with_fallback" }, signal)),
    settle(listEvents({ pageSize: 1 }, signal)),
    settle(listAlerts({ pageSize: 1, status: "open" }, signal)),
    settle(listAlerts({ pageSize: 1, status: "open", severity: "high" }, signal)),
    settle(listAlerts({ pageSize: 1, status: "open", severity: "critical" }, signal)),
    settle(listEvents({ pageSize: 200, startTime: isoDaysAgo(1) }, signal)),
    settle(listEvents({ pageSize: 8 }, signal)),
    settle(listAlerts({ pageSize: 100 }, signal)),
    settle(listAlerts({ pageSize: 1, severity: "low" }, signal)),
    settle(listAlerts({ pageSize: 1, severity: "medium" }, signal)),
    settle(listAlerts({ pageSize: 1, severity: "high" }, signal)),
    settle(listAlerts({ pageSize: 1, severity: "critical" }, signal)),
    settle(replayTelemetry({ limit: 2000 }, signal)),
  ]);
  return {
    videos,
    completed,
    fallback,
    eventsTotal,
    openAlerts,
    highOpen,
    criticalOpen,
    events24h,
    recentEvents,
    alertsRecent,
    severity: { low, medium, high, critical },
    telemetry,
  };
}

function buildBuckets(events: EventRead[], alerts: AlertRead[]): TimeBucket[] {
  const now = Date.now();
  const bucketMs = 2 * 3600 * 1000;
  const start = now - 12 * bucketMs;
  const buckets = Array.from({ length: 12 }, (_, index) => {
    const from = start + index * bucketMs;
    const date = new Date(from);
    return {
      label: `${String(date.getHours()).padStart(2, "0")}:00`,
      events: 0,
      alerts: 0,
      from,
      to: from + bucketMs,
    };
  });
  for (const event of events) {
    const ts = new Date(event.occurred_at).getTime();
    const bucket = buckets.find((item) => ts >= item.from && ts < item.to);
    if (bucket) bucket.events += 1;
  }
  for (const alert of alerts) {
    const ts = new Date(alert.created_at).getTime();
    const bucket = buckets.find((item) => ts >= item.from && ts < item.to);
    if (bucket) bucket.alerts += 1;
  }
  return buckets.map(({ label, events: eventCount, alerts: alertCount }) => ({
    label,
    events: eventCount,
    alerts: alertCount,
  }));
}

function droneSummary(records: TelemetryRead[] | null) {
  if (!records) return { unique: null, active: null, simulated: false };
  const latest = new Map<string, number>();
  for (const record of records) {
    const ts = new Date(record.recorded_at).getTime();
    latest.set(record.drone_id, Math.max(latest.get(record.drone_id) ?? 0, ts));
  }
  const cutoff = Date.now() - 15 * 60 * 1000;
  return {
    unique: latest.size,
    active: [...latest.values()].filter((ts) => ts >= cutoff).length,
    simulated: records.length > 0 && records.every((record) => record.simulated),
  };
}

export function DashboardPage() {
  const { data, loading, reload } = useAsync(loadDashboard, []);
  const [acknowledging, setAcknowledging] = useState<string | null>(null);
  const [ackError, setAckError] = useState<string | null>(null);

  useInterval(reload, 45_000);

  const processed = useMemo(() => {
    if (!data) return null;
    if (data.completed.failed && data.fallback.failed) return null;
    return (data.completed.value?.total ?? 0) + (data.fallback.value?.total ?? 0);
  }, [data]);

  const drones = useMemo(
    () => droneSummary(data?.telemetry.value?.records ?? null),
    [data],
  );

  const buckets = useMemo(
    () => buildBuckets(data?.events24h.value?.items ?? [], data?.alertsRecent.value?.items ?? []),
    [data],
  );

  const objectData = useMemo(() => {
    const counts = new Map<string, number>();
    for (const event of data?.events24h.value?.items ?? []) {
      const key = event.object_type ?? event.event_type ?? "unknown";
      counts.set(key, (counts.get(key) ?? 0) + 1);
    }
    return [...counts.entries()]
      .map(([name, value]) => ({ name, value }))
      .sort((a, b) => b.value - a.value)
      .slice(0, 6);
  }, [data]);

  const severityCounts = useMemo<Record<Severity, number>>(() => {
    const read = (value: Settled<Page<AlertRead>> | undefined) => value?.value?.total ?? 0;
    return {
      critical: read(data?.severity.critical),
      high: read(data?.severity.high),
      medium: read(data?.severity.medium),
      low: read(data?.severity.low),
    };
  }, [data]);

  const criticalQueue = useMemo(() => {
    const items = data?.alertsRecent.value?.items ?? [];
    return items
      .filter((alert) => alert.status === "open" && (alert.severity === "high" || alert.severity === "critical"))
      .sort((a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime())
      .slice(0, 4);
  }, [data]);

  const allPrimaryFailed =
    data !== null &&
    data.videos.failed &&
    data.eventsTotal.failed &&
    data.openAlerts.failed &&
    data.telemetry.failed;

  const acknowledge = async (alertId: string) => {
    setAcknowledging(alertId);
    setAckError(null);
    try {
      await acknowledgeAlert(alertId);
      reload();
    } catch (reason) {
      setAckError(reason instanceof Error ? reason.message : "Acknowledgement failed");
    } finally {
      setAcknowledging(null);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="eyebrow">Sector status · local deployment</p>
          <h2 className="mt-1 text-[19px] font-semibold tracking-tight text-frost">
            Drone security overview
          </h2>
          <p className="mt-0.5 text-[11.5px] text-mist/75">
            Recorded patrol intelligence, deterministic rule alerts and telemetry coverage.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span className="mono text-[9.5px] uppercase tracking-[0.1em] text-mist/45">
            auto-refresh 45s
          </span>
          <button type="button" className="btn" onClick={reload} disabled={loading}>
            <RefreshCw size={13} className={loading ? "animate-spin" : ""} /> Refresh
          </button>
          <Link to="/videos" className="btn btn-primary">
            <Video size={13} /> Ingest footage
          </Link>
          <Link to="/analyst" className="btn">
            <Bot size={13} /> Ask analyst
          </Link>
        </div>
      </div>

      {allPrimaryFailed ? (
        <Notice tone="danger" title="Backend unreachable">
          The dashboard could not reach the FastAPI service. Start the backend on port 8000 and retry; no
          placeholder metrics are shown.
          <button type="button" className="btn btn-sm ml-2" onClick={reload}>
            Retry
          </button>
        </Notice>
      ) : null}

      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5">
        <StatCard
          label="Videos processed"
          value={fmtNumber(processed)}
          hint={`${fmtNumber(data?.videos.value?.total ?? null)} patrol records ingested`}
          icon={Video}
          tone="signal"
          loading={loading}
          unavailable={processed === null}
          unavailableReason="Video service unavailable"
        />
        <StatCard
          label="Detected events"
          value={fmtNumber(data?.eventsTotal.value?.total ?? null)}
          hint="Structured observations across all patrols"
          icon={ShieldAlert}
          tone="neutral"
          loading={loading}
          unavailable={!data || data.eventsTotal.failed}
          unavailableReason="Event service unavailable"
        />
        <StatCard
          label="Open alerts"
          value={fmtNumber(data?.openAlerts.value?.total ?? null)}
          hint="Awaiting operator triage"
          icon={BellRing}
          tone="amber"
          loading={loading}
          unavailable={!data || data.openAlerts.failed}
          unavailableReason="Alert service unavailable"
        />
        <StatCard
          label="High priority"
          value={fmtNumber(
            data && !data.highOpen.failed && !data.criticalOpen.failed
              ? (data.highOpen.value?.total ?? 0) + (data.criticalOpen.value?.total ?? 0)
              : null,
          )}
          hint="Open high + critical alerts"
          icon={Flame}
          tone="danger"
          loading={loading}
          unavailable={!data || data.highOpen.failed || data.criticalOpen.failed}
          unavailableReason="Priority counts unavailable"
        />
        <StatCard
          label="Drones reporting"
          value={drones.unique === null ? null : `${drones.active ?? 0}/${drones.unique}`}
          hint={
            drones.simulated
              ? "Simulated telemetry · active in last 15 min"
              : "Active in last 15 min / unique drones"
          }
          icon={Radio}
          tone="ok"
          loading={loading}
          unavailable={drones.unique === null}
          unavailableReason="Telemetry service unavailable"
        />
      </div>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
        <Panel className="xl:col-span-8">
          <PanelHeader
            icon={Activity}
            title="Security events over time"
            subtitle="2-hour buckets · last 24 hours"
            actions={
              <div className="flex items-center gap-3 text-[9.5px] text-mist/60">
                <span className="inline-flex items-center gap-1">
                  <span className="h-1.5 w-1.5 rounded-full bg-signal" /> events
                </span>
                <span className="inline-flex items-center gap-1">
                  <span className="h-1.5 w-1.5 rounded-full bg-amber" /> alerts created
                </span>
              </div>
            }
          />
          {loading ? (
            <div className="p-4">
              <div className="skeleton h-[214px] rounded-lg" />
            </div>
          ) : data?.events24h.failed || data?.events24h.value === null ? (
            <ErrorState message="The events time series could not be loaded." onRetry={reload} compact />
          ) : (data?.events24h.value.total ?? 0) === 0 ? (
            <EmptyState
              title="No events in the last 24 hours"
              description="Process a patrol video to populate the detection timeline. Historical events remain searchable."
              icon={Activity}
              compact
            />
          ) : (
            <>
              <EventsAreaChart data={buckets} />
              <div className="flex items-center justify-between border-t border-line/60 px-4 py-2 text-[10px] text-mist/55">
                <span>Window start {fmtDateTime(new Date(Date.now() - 24 * 3600 * 1000).toISOString())}</span>
                <span className="mono">{data?.events24h.value?.total ?? 0} events</span>
              </div>
            </>
          )}
        </Panel>

        <Panel className="xl:col-span-4">
          <PanelHeader icon={Flame} title="Alerts by severity" subtitle="All stored alerts" />
          {loading ? (
            <LoadingRows rows={4} />
          ) : Object.values(data?.severity ?? {}).every((entry) => entry.failed) ? (
            <ErrorState message="Severity counts could not be loaded." compact />
          ) : (
            <SeverityBars counts={severityCounts} />
          )}
        </Panel>

        <Panel className="xl:col-span-4">
          <PanelHeader icon={ShieldAlert} title="Object categories" subtitle="Last 24 hours" />
          {loading ? (
            <LoadingRows rows={3} />
          ) : objectData.length === 0 ? (
            <EmptyState title="No observations yet" description="Object categories appear after a video is processed." compact />
          ) : (
            <div className="p-2">
              <ObjectDonut data={objectData} />
            </div>
          )}
        </Panel>

        <Panel className="xl:col-span-4">
          <PanelHeader
            icon={Video}
            title="Recent patrol activity"
            subtitle="Latest ingested footage"
            actions={
              <Link to="/videos" className="btn btn-sm btn-ghost">
                All <ArrowRight size={11} />
              </Link>
            }
          />
          {loading ? (
            <LoadingRows rows={4} />
          ) : (data?.videos.value?.items.length ?? 0) === 0 ? (
            <EmptyState title="No patrols ingested" description="Upload footage to begin analysis." compact />
          ) : (
            <ul className="divide-y divide-line/50">
              {(data?.videos.value?.items ?? []).slice(0, 4).map((video) => (
                <li key={video.id}>
                  <Link
                    to={`/videos/${video.id}`}
                    className="flex items-center gap-3 px-4 py-2.5 transition-colors hover:bg-white/[0.025]"
                  >
                    <span className="grid h-8 w-9 shrink-0 place-items-center rounded border border-line-bright/60 bg-hull text-signal/70">
                      <Video size={13} />
                    </span>
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-[11.5px] font-medium text-frost/90">{video.filename}</p>
                      <p className="text-[9.5px] text-mist/55">
                        {fmtDateTime(video.created_at)} · {String(video.metadata_json.observation_mode ?? "—")}
                      </p>
                    </div>
                    <VideoStatusBadge status={video.status} />
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Panel>

        <Panel className="xl:col-span-4">
          <PanelHeader
            icon={Flame}
            title="Open high & critical alerts"
            subtitle="Requires operator triage"
            actions={
              <Link to="/alerts" className="btn btn-sm btn-ghost">
                Console <ArrowRight size={11} />
              </Link>
            }
          />
          {ackError ? (
            <div className="border-b border-danger/20 bg-danger/[0.06] px-3 py-2 text-[10.5px] text-danger">
              {ackError}
            </div>
          ) : null}
          {loading ? (
            <LoadingRows rows={3} />
          ) : criticalQueue.length === 0 ? (
            <EmptyState title="No open priority alerts" description="High and critical alerts are clear." icon={BellRing} compact />
          ) : (
            <ul className="divide-y divide-line/50">
              {criticalQueue.map((alert) => (
                <li key={alert.id} className="px-3 py-2.5">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex items-center gap-1.5">
                        <SeverityBadge severity={alert.severity} />
                        <span className="mono text-[9px] text-mist/45">{alert.rule_id}</span>
                      </div>
                      <p className="mt-1 line-clamp-2 text-[11.5px] leading-snug text-frost/90">{alert.title}</p>
                      <p className="mt-0.5 text-[9.5px] text-mist/50">{fmtDateTime(alert.created_at)}</p>
                    </div>
                    <button
                      type="button"
                      className="btn btn-sm shrink-0"
                      onClick={() => void acknowledge(alert.id)}
                      disabled={acknowledging === alert.id}
                    >
                      {acknowledging === alert.id ? "…" : "Ack"}
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Panel>

        <Panel className="xl:col-span-12">
          <PanelHeader
            icon={ShieldAlert}
            title="Recent security events"
            subtitle="Newest structured observations"
            actions={
              <Link to="/events" className="btn btn-sm btn-ghost">
                Investigate <ArrowRight size={11} />
              </Link>
            }
          />
          {loading ? (
            <LoadingRows rows={5} />
          ) : data?.recentEvents.failed ? (
            <ErrorState message="Recent events could not be loaded." onRetry={reload} compact />
          ) : (data?.recentEvents.value?.items.length ?? 0) === 0 ? (
            <EmptyState
              title="No security events stored"
              description="Events appear after the video pipeline analyzes sampled frames."
              icon={ShieldAlert}
              compact
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="table-shell min-w-[900px]">
                <thead>
                  <tr>
                    <th>Time</th>
                    <th>Object</th>
                    <th>Event</th>
                    <th>Description</th>
                    <th>Location</th>
                    <th>Source</th>
                    <th>Video</th>
                  </tr>
                </thead>
                <tbody>
                  {(data?.recentEvents.value?.items ?? []).map((event) => (
                    <tr key={event.id}>
                      <td className="mono whitespace-nowrap text-[10.5px] text-mist">
                        {fmtDateTime(event.occurred_at)}
                      </td>
                      <td className="capitalize">{event.object_type ?? "—"}</td>
                      <td className="whitespace-nowrap text-[10.5px] text-mist/80">
                        {titleCase(event.event_type)}
                      </td>
                      <td className="max-w-[280px]">
                        <Link to={`/events?focus=${event.id}`} className="line-clamp-2 hover:text-signal">
                          {event.description}
                        </Link>
                      </td>
                      <td className="whitespace-nowrap text-[11px] text-mist/80">
                        {event.location_label ?? "—"}
                      </td>
                      <td>
                        <SourceBadge source={event.source_type} simulated={Boolean(event.attributes?.simulated)} />
                      </td>
                      <td>
                        {event.video_id ? (
                          <Link
                            to={`/videos/${event.video_id}`}
                            className="mono text-[9.5px] text-signal/80 hover:text-signal"
                          >
                            {shortId(event.video_id)}
                          </Link>
                        ) : (
                          "—"
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 text-[9.5px] uppercase tracking-[0.1em] text-mist/35">
        <span className="inline-flex items-center gap-1">
          <CircleAlert size={11} /> Metrics derived from live API totals, not sample data
        </span>
        <span className="inline-flex items-center gap-1">
          <AlertStatusBadge status="open" /> Acknowledgement records triage, not resolution
        </span>
      </div>
    </div>
  );
}
