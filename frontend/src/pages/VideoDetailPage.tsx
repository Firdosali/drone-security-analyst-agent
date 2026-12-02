import {
  ArrowLeft,
  BellRing,
  Bot,
  CheckCircle2,
  Clock,
  Film,
  Image as ImageIcon,
  MapPin,
  RefreshCw,
  ScanLine,
  ShieldAlert,
  Sparkles,
  TriangleAlert,
  X,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { AnalystChat } from "../components/chat/AnalystChat";
import {
  AlertStatusBadge,
  SeverityBadge,
  SourceBadge,
  VideoStatusBadge,
} from "../components/ui/Badges";
import {
  EmptyState,
  ErrorState,
  KeyValue,
  Notice,
  Panel,
  StatCard,
  Tabs,
} from "../components/ui/primitives";
import { useAsync } from "../hooks/useAsync";
import {
  acknowledgeAlert,
  frameImageUrl,
  getVideo,
  getVideoSummary,
  listAlerts,
  listEvents,
  listVideoFrames,
  videoMediaUrl,
} from "../lib/api";
import {
  fmtDateTime,
  fmtDuration,
  fmtNumber,
  fmtUtc,
  shortId,
  timeAgo,
  titleCase,
} from "../lib/format";
import type { AlertRead, EventRead, FrameRead } from "../lib/types";

type TabId = "overview" | "timeline" | "frames" | "alerts" | "analyst";

export function VideoDetailPage() {
  const { videoId = "" } = useParams();
  const [searchParams, setSearchParams] = useSearchParams();
  const initialTab = (searchParams.get("tab") as TabId | null) ?? "overview";
  const [tab, setTab] = useState<TabId>(
    ["overview", "timeline", "frames", "alerts", "analyst"].includes(initialTab) ? initialTab : "overview",
  );
  const [activeFrame, setActiveFrame] = useState<FrameRead | null>(null);
  const [acknowledging, setAcknowledging] = useState<string | null>(null);
  const [ackError, setAckError] = useState<string | null>(null);

  const state = useAsync(async (signal) => {
    const [video, summary, frames, events, alerts] = await Promise.all([
      getVideo(videoId, signal),
      getVideoSummary(videoId, signal),
      listVideoFrames(videoId, 1, 60, signal),
      listEvents({ videoId, pageSize: 200 }, signal),
      listAlerts({ videoId, pageSize: 100 }, signal),
    ]);
    return { video, summary, frames, events, alerts };
  }, [videoId]);

  const timeline = useMemo(
    () =>
      [...(state.data?.events.items ?? [])].sort(
        (a, b) => new Date(a.occurred_at).getTime() - new Date(b.occurred_at).getTime(),
      ),
    [state.data],
  );

  const frameParam = searchParams.get("frame");
  useEffect(() => {
    if (!frameParam || !state.data) return;
    const frame = state.data.frames.items.find((item) => item.id === frameParam);
    if (frame) {
      setActiveFrame(frame);
      setTab("frames");
    }
  }, [frameParam, state.data]);

  const closeFrame = () => {
    setActiveFrame(null);
    if (frameParam) {
      const next = new URLSearchParams(searchParams);
      next.delete("frame");
      setSearchParams(next, { replace: true });
    }
  };

  const acknowledge = async (alertId: string) => {
    setAcknowledging(alertId);
    setAckError(null);
    try {
      await acknowledgeAlert(alertId);
      state.reload();
    } catch (reason) {
      setAckError(reason instanceof Error ? reason.message : "Acknowledgement failed");
    } finally {
      setAcknowledging(null);
    }
  };

  if (state.loading) {
    return (
      <div className="space-y-4">
        <div className="skeleton h-16 rounded-xl" />
        <div className="skeleton h-[420px] rounded-xl" />
      </div>
    );
  }

  if (state.error || !state.data) {
    return (
      <Panel>
        <ErrorState message={state.error ?? "Video not found"} onRetry={state.reload} />
        <div className="pb-4 text-center">
          <Link to="/videos" className="btn btn-sm">
            <ArrowLeft size={12} /> Back to patrol library
          </Link>
        </div>
      </Panel>
    );
  }

  const { video, summary, frames, alerts } = state.data;
  const droneId = video.metadata_json.drone_id ? String(video.metadata_json.drone_id) : "—";
  const fallback = summary.fallback_reason;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <Link to="/videos" className="inline-flex items-center gap-1 text-[10.5px] text-mist/65 hover:text-frost">
            <ArrowLeft size={11} /> Patrol library
          </Link>
          <div className="mt-1 flex flex-wrap items-center gap-2">
            <h2 className="truncate text-[19px] font-semibold tracking-tight text-frost">{video.filename}</h2>
            <VideoStatusBadge status={video.status} />
            <SourceBadge source={summary.observation_mode} simulated={summary.simulated} />
          </div>
          <p className="mono mt-1 text-[9.5px] uppercase tracking-[0.1em] text-mist/45">
            video {shortId(video.id, 12)} · ingested {fmtDateTime(video.created_at)} · drone {droneId}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button type="button" className="btn" onClick={state.reload}>
            <RefreshCw size={13} /> Refresh
          </button>
          <button type="button" className="btn btn-primary" onClick={() => setTab("analyst")}>
            <Bot size={13} /> Ask about this patrol
          </button>
        </div>
      </div>

      {fallback ? (
        <Notice tone="warning" title="Observation fallback recorded">
          {fallback}
        </Notice>
      ) : null}

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatCard label="Frames sampled" value={fmtNumber(summary.frame_count)} icon={ImageIcon} loading={false} />
        <StatCard label="Security events" value={fmtNumber(summary.event_count)} icon={ShieldAlert} tone="neutral" />
        <StatCard label="Rule alerts" value={fmtNumber(summary.alert_count)} icon={BellRing} tone="amber" />
        <StatCard
          label="Telemetry overlap"
          value={fmtNumber(summary.telemetry_count)}
          hint={summary.telemetry_coverage ?? undefined}
          icon={ScanLine}
          tone="ok"
        />
      </div>

      <Panel>
        <Tabs
          active={tab}
          onChange={setTab}
          items={[
            { id: "overview", label: "Overview" },
            { id: "timeline", label: "Event timeline", count: timeline.length },
            { id: "frames", label: "Frames", count: frames.total },
            { id: "alerts", label: "Alerts", count: alerts.total },
            { id: "analyst", label: "Analyst follow-up" },
          ]}
        />

        {tab === "overview" ? (
          <div className="grid grid-cols-1 gap-4 p-4 xl:grid-cols-12">
            <div className="space-y-4 xl:col-span-5">
              <div className="overflow-hidden rounded-lg border border-line/80 bg-black/50">
                <video
                  controls
                  preload="metadata"
                  className="aspect-video w-full bg-black"
                  src={videoMediaUrl(video.id)}
                />
              </div>
              <dl className="grid grid-cols-2 gap-x-4 gap-y-3">
                <KeyValue label="Started" value={fmtDateTime(video.started_at)} />
                <KeyValue label="Ended" value={fmtDateTime(video.ended_at)} />
                <KeyValue label="Duration" value={fmtDuration(video.duration_seconds)} mono />
                <KeyValue label="Frames" value={fmtNumber(video.frame_count)} mono />
                <KeyValue label="Events" value={fmtNumber(video.event_count)} mono />
                <KeyValue label="Alerts" value={fmtNumber(video.alert_count)} mono />
                <KeyValue label="Drone" value={droneId} mono />
                <KeyValue label="Source type" value={video.source_type} />
                <KeyValue
                  label="Requested mode"
                  value={String(video.metadata_json.requested_mode ?? "—")}
                />
                <KeyValue
                  label="Observation mode"
                  value={String(video.metadata_json.observation_mode ?? "—")}
                />
              </dl>
              <div className="flex flex-wrap gap-1.5">
                {summary.source_types.map((sourceType) => (
                  <SourceBadge
                    key={sourceType}
                    source={sourceType}
                    simulated={sourceType === "simulated"}
                  />
                ))}
                {Object.entries(summary.object_counts).map(([name, count]) => (
                  <span key={name} className="chip capitalize">
                    {name} · {count}
                  </span>
                ))}
              </div>
            </div>

            <div className="space-y-3 xl:col-span-7">
              <div className="flex items-center justify-between">
                <p className="text-[9px] font-semibold uppercase tracking-[0.16em] text-mist/55">
                  Backend patrol summary
                </p>
                <span className="mono text-[9px] uppercase tracking-[0.08em] text-mist/40">
                  {summary.generated_by}
                </span>
              </div>
              <p className="whitespace-pre-wrap rounded-lg border border-line/70 bg-hull/40 p-3 text-[12px] leading-relaxed text-frost/85">
                {summary.summary}
              </p>
              {summary.missing_information.length ? (
                <div className="space-y-1.5">
                  {summary.missing_information.map((item, index) => (
                    <p key={index} className="flex items-start gap-1.5 text-[10.5px] text-amber/85">
                      <TriangleAlert size={11} className="mt-0.5 shrink-0" /> {item}
                    </p>
                  ))}
                </div>
              ) : null}
              <div className="grid grid-cols-2 gap-2">
                <button type="button" className="btn justify-start" onClick={() => setTab("timeline")}>
                  <Clock size={13} /> Event timeline
                </button>
                <button type="button" className="btn justify-start" onClick={() => setTab("frames")}>
                  <ImageIcon size={13} /> Frame gallery
                </button>
              </div>
            </div>
          </div>
        ) : null}

        {tab === "timeline" ? (
          <div className="p-4">
            {timeline.length === 0 ? (
              <EmptyState
                title="No events for this video"
                description="The pipeline stored no object observations for the sampled frames."
                icon={ShieldAlert}
              />
            ) : (
              <ol className="relative space-y-2 border-l border-line/80 pl-4">
                {timeline.map((event) => (
                  <TimelineItem
                    key={event.id}
                    event={event}
                    onOpenFrame={() => {
                      const frame = frames.items.find((item) => item.id === event.frame_id);
                      if (frame) setActiveFrame(frame);
                    }}
                  />
                ))}
              </ol>
            )}
            {timeline.length > 40 ? (
              <p className="mt-3 text-[10.5px] text-mist/50">
                Showing all {timeline.length} stored events for this patrol.
              </p>
            ) : null}
          </div>
        ) : null}

        {tab === "frames" ? (
          <div className="p-4">
            {frames.items.length === 0 ? (
              <EmptyState
                title="No frames extracted"
                description="Frame images are written by the pipeline under the local data directory."
                icon={ImageIcon}
              />
            ) : (
              <>
                <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-6">
                  {frames.items.map((frame) => (
                    <button
                      key={frame.id}
                      type="button"
                      onClick={() => setActiveFrame(frame)}
                      className="group relative overflow-hidden rounded-lg border border-line/80 bg-hull text-left transition-colors hover:border-signal/40"
                    >
                      <img
                        src={frameImageUrl(frame.id)}
                        alt={`Frame ${frame.frame_number} at ${fmtDateTime(frame.timestamp_utc)}`}
                        loading="lazy"
                        className="aspect-video w-full object-cover opacity-90 transition-opacity group-hover:opacity-100"
                      />
                      <span className="absolute left-1.5 top-1.5 rounded bg-black/70 px-1 py-0.5 text-[9px] font-medium text-frost/90">
                        #{frame.frame_number}
                      </span>
                      <span className="absolute bottom-0 left-0 right-0 bg-gradient-to-t from-black/85 to-transparent px-1.5 pb-1 pt-3 text-[8.5px] text-frost/80">
                        {fmtDateTime(frame.timestamp_utc)}
                      </span>
                    </button>
                  ))}
                </div>
                {frames.total > frames.items.length ? (
                  <p className="mt-3 text-[10.5px] text-mist/50">
                    Showing {frames.items.length} of {frames.total} sampled frames.
                  </p>
                ) : null}
              </>
            )}
          </div>
        ) : null}

        {tab === "alerts" ? (
          <div className="space-y-2 p-4">
            {ackError ? <Notice tone="danger">{ackError}</Notice> : null}
            {alerts.items.length === 0 ? (
              <EmptyState
                title="No rule alerts for this patrol"
                description="No restricted-zone or loitering rule fired on the stored events."
                icon={BellRing}
              />
            ) : (
              alerts.items.map((alert) => (
                <AlertRow
                  key={alert.id}
                  alert={alert}
                  acknowledging={acknowledging === alert.id}
                  onAcknowledge={() => void acknowledge(alert.id)}
                />
              ))
            )}
          </div>
        ) : null}

        {tab === "analyst" ? (
          <div>
            <div className="flex items-center gap-2 border-b border-line/60 px-4 py-2 text-[10.5px] text-mist/65">
              <Sparkles size={12} className="text-signal" />
              Follow-up questions are scoped to this video and its stored records.
            </div>
            <AnalystChat
              videoId={video.id}
              heightClass="h-[520px]"
              emptyHint="Ask about this patrol's detections, alerts, frames or summary. Answers cite stored records only."
            />
          </div>
        ) : null}
      </Panel>

      {activeFrame ? <FrameModal frame={activeFrame} onClose={closeFrame} /> : null}
    </div>
  );
}

function TimelineItem({ event, onOpenFrame }: { event: EventRead; onOpenFrame: () => void }) {
  const frameNumber = event.attributes?.frame_number;
  return (
    <li className="relative rounded-lg border border-line/70 bg-hull/35 px-3 py-2.5">
      <span className="absolute -left-[21px] top-3.5 h-2 w-2 rounded-full border border-signal/60 bg-abyss" />
      <div className="flex flex-wrap items-center gap-2">
        <span className="mono text-[10px] text-mist/70">{fmtDateTime(event.occurred_at)}</span>
        <span className="chip capitalize">{event.object_type ?? "unknown"}</span>
        <span className="text-[10px] uppercase tracking-[0.08em] text-mist/50">
          {titleCase(event.event_type)}
        </span>
        <SourceBadge source={event.source_type} simulated={Boolean(event.attributes?.simulated)} />
        {event.location_label ? (
          <span className="inline-flex items-center gap-1 text-[10px] text-mist/70">
            <MapPin size={10} /> {event.location_label}
          </span>
        ) : null}
      </div>
      <p className="mt-1 text-[11.5px] text-frost/85">{event.description}</p>
      <div className="mt-1 flex flex-wrap items-center gap-2 text-[9.5px] text-mist/50">
        <span className="mono">event {shortId(event.id)}</span>
        {frameNumber !== undefined && frameNumber !== null ? (
          <button
            type="button"
            onClick={onOpenFrame}
            className="inline-flex items-center gap-1 text-signal/80 hover:text-signal"
          >
            <ImageIcon size={10} /> frame {String(frameNumber)}
          </button>
        ) : null}
        <Link to={`/events?focus=${event.id}`} className="hover:text-frost">
          open in event console
        </Link>
        {event.confidence !== null ? (
          <span>confidence {Math.round(event.confidence * 100)}%</span>
        ) : (
          <span>confidence: not provided</span>
        )}
      </div>
    </li>
  );
}

function AlertRow({
  alert,
  acknowledging,
  onAcknowledge,
}: {
  alert: AlertRead;
  acknowledging: boolean;
  onAcknowledge: () => void;
}) {
  return (
    <div className="rounded-lg border border-line/75 bg-hull/35 p-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <SeverityBadge severity={alert.severity} />
          <AlertStatusBadge status={alert.status} />
          <span className="mono text-[9.5px] text-mist/55">{alert.rule_id}</span>
          <span className="mono text-[9.5px] text-mist/45">{fmtDateTime(alert.created_at)}</span>
        </div>
        {alert.status === "open" ? (
          <button type="button" className="btn btn-sm" disabled={acknowledging} onClick={onAcknowledge}>
            {acknowledging ? "Acknowledging…" : "Acknowledge"}
          </button>
        ) : (
          <span className="inline-flex items-center gap-1 text-[9.5px] text-mist/50">
            <CheckCircle2 size={11} /> {alert.acknowledged_at ? timeAgo(alert.acknowledged_at) : "recorded"}
          </span>
        )}
      </div>
      <p className="mt-1.5 text-[12px] font-medium text-frost/90">{alert.title}</p>
      <p className="mt-0.5 text-[11px] leading-relaxed text-mist/80">{alert.message}</p>
      <Link to={`/alerts?focus=${alert.id}`} className="mt-1 inline-block text-[10px] text-signal/80 hover:text-signal">
        Open in alert console →
      </Link>
    </div>
  );
}

function FrameModal({ frame, onClose }: { frame: FrameRead; onClose: () => void }) {
  useEffect(() => {
    const handler = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [onClose]);

  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center p-4" role="dialog" aria-modal="true">
      <div className="absolute inset-0 bg-black/80 backdrop-blur-sm" onClick={onClose} />
      <div className="relative z-10 w-full max-w-4xl overflow-hidden rounded-xl border border-line-bright bg-deck shadow-2xl">
        <div className="flex items-center justify-between border-b border-line px-4 py-2.5">
          <div>
            <p className="text-[12px] font-medium text-frost">Frame {frame.frame_number}</p>
            <p className="mono text-[9.5px] text-mist/55">
              {fmtUtc(frame.timestamp_utc)} · video time {frame.video_timestamp_seconds.toFixed(2)}s
            </p>
          </div>
          <button type="button" className="btn btn-sm" onClick={onClose} aria-label="Close frame">
            <X size={13} />
          </button>
        </div>
        <div className="bg-black">
          <img src={frameImageUrl(frame.id)} alt={`Frame ${frame.frame_number}`} className="max-h-[70vh] w-full object-contain" />
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 text-[10px] text-mist/60">
          <span className="mono">
            {frame.width ?? "?"}×{frame.height ?? "?"} · {shortId(frame.id, 12)}
          </span>
          <Link to={`/events?video=${frame.video_id}`} className="btn btn-sm btn-ghost">
            <Film size={11} /> Related events
          </Link>
        </div>
      </div>
    </div>
  );
}
