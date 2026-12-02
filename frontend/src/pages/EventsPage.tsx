import {
  ArrowUpRight,
  CalendarRange,
  Download,
  Filter,
  ImageIcon,
  MapPin,
  RefreshCw,
  RotateCcw,
  Search,
  ShieldAlert,
  X,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { AlertStatusBadge, ConfidenceBadge, SeverityBadge, SourceBadge } from "../components/ui/Badges";
import {
  EmptyState,
  ErrorState,
  KeyValue,
  LoadingRows,
  Pagination,
  Panel,
} from "../components/ui/primitives";
import { useAsync, useDebouncedValue } from "../hooks/useAsync";
import { frameImageUrl, getEvent, listAlerts, listEvents } from "../lib/api";
import { downloadCsv } from "../lib/csv";
import {
  fmtDateTime,
  fmtUtc,
  isoDaysAgo,
  shortId,
  titleCase,
} from "../lib/format";
import type { AlertRead } from "../lib/types";

const TIME_WINDOWS = [
  { id: "all", label: "All time", days: null },
  { id: "24h", label: "Last 24 hours", days: 1 },
  { id: "7d", label: "Last 7 days", days: 7 },
  { id: "30d", label: "Last 30 days", days: 30 },
] as const;

type TimeWindow = (typeof TIME_WINDOWS)[number]["id"];

export function EventsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const focusId = searchParams.get("focus");
  const videoFilter = searchParams.get("video");

  const [page, setPage] = useState(1);
  const [objectType, setObjectType] = useState("");
  const [eventType, setEventType] = useState("");
  const [source, setSource] = useState("");
  const [windowId, setWindowId] = useState<TimeWindow>("all");
  const [locationInput, setLocationInput] = useState("");
  const location = useDebouncedValue(locationInput, 350);

  useEffect(() => {
    setPage(1);
  }, [objectType, eventType, source, windowId, location, videoFilter]);

  const days = TIME_WINDOWS.find((item) => item.id === windowId)?.days ?? null;
  const state = useAsync(
    (signal) =>
      listEvents(
        {
          page,
          pageSize: 25,
          objectType: objectType || undefined,
          eventType: eventType || undefined,
          source: source || undefined,
          location: location.trim() || undefined,
          startTime: days ? isoDaysAgo(days) : undefined,
          videoId: videoFilter || undefined,
        },
        signal,
      ),
    [page, objectType, eventType, source, location, windowId, videoFilter],
  );

  const objectOptions = useMemo(() => {
    const values = new Set(["person", "vehicle", "backpack", "drone", "animal"]);
    (state.data?.items ?? []).forEach((event) => event.object_type && values.add(event.object_type));
    return [...values].sort();
  }, [state.data]);

  const typeOptions = useMemo(() => {
    const values = new Set(["appeared", "lingering", "restricted_zone", "loitering", "movement"]);
    (state.data?.items ?? []).forEach((event) => values.add(event.event_type));
    return [...values].sort();
  }, [state.data]);

  const setFocus = (id: string | null) => {
    const next = new URLSearchParams(searchParams);
    if (id) next.set("focus", id);
    else next.delete("focus");
    setSearchParams(next, { replace: true });
  };

  const resetFilters = () => {
    setObjectType("");
    setEventType("");
    setSource("");
    setWindowId("all");
    setLocationInput("");
    setPage(1);
  };

  const exportCsv = () => {
    const items = state.data?.items ?? [];
    downloadCsv(
      `security-events-page-${page}.csv`,
      ["id", "occurred_at", "object_type", "event_type", "description", "location_label", "source_type", "video_id"],
      items.map((event) => [
        event.id,
        event.occurred_at,
        event.object_type,
        event.event_type,
        event.description,
        event.location_label,
        event.source_type,
        event.video_id,
      ]),
    );
  };

  const activeFilters =
    Boolean(objectType) || Boolean(eventType) || Boolean(source) || Boolean(location) || windowId !== "all";

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="eyebrow">Investigations</p>
          <h2 className="mt-1 text-[19px] font-semibold tracking-tight text-frost">Security event console</h2>
          <p className="mt-0.5 text-[11.5px] text-mist/75">
            {state.data ? `${state.data.total} events match the current query` : "Querying stored observations…"}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" className="btn" onClick={exportCsv} disabled={!state.data?.items.length}>
            <Download size={13} /> Export page
          </button>
          <button type="button" className="btn" onClick={state.reload} disabled={state.loading}>
            <RefreshCw size={13} className={state.loading ? "animate-spin" : ""} /> Refresh
          </button>
        </div>
      </div>

      {videoFilter ? (
        <div className="flex flex-wrap items-center gap-2 rounded-lg border border-signal/25 bg-signal/[0.05] px-3 py-2 text-[11px] text-frost/80">
          <Filter size={12} className="text-signal" />
          Scoped to video <span className="mono text-signal/90">{shortId(videoFilter, 12)}</span>
          <Link to={`/videos/${videoFilter}`} className="text-[10.5px] text-signal/80 hover:text-signal">
            open patrol
          </Link>
          <button
            type="button"
            className="btn btn-sm ml-auto"
            onClick={() => {
              const next = new URLSearchParams(searchParams);
              next.delete("video");
              setSearchParams(next, { replace: true });
            }}
          >
            <X size={11} /> Clear video scope
          </button>
        </div>
      ) : null}

      <Panel>
        <div className="flex flex-wrap items-end gap-2 border-b border-line/70 p-3">
          <div className="min-w-[170px] flex-1">
            <label className="field-label" htmlFor="event-search">
              <Search size={10} className="mr-1 inline" /> Location contains
            </label>
            <input
              id="event-search"
              className="input"
              placeholder="e.g. gate, perimeter"
              value={locationInput}
              onChange={(event) => setLocationInput(event.target.value)}
            />
          </div>
          <div>
            <label className="field-label" htmlFor="object-filter">Object</label>
            <select id="object-filter" className="input w-[130px]" value={objectType} onChange={(event) => setObjectType(event.target.value)}>
              <option value="">All objects</option>
              {objectOptions.map((option) => (
                <option key={option} value={option}>{titleCase(option)}</option>
              ))}
            </select>
          </div>
          <div>
            <label className="field-label" htmlFor="type-filter">Event type</label>
            <select id="type-filter" className="input w-[150px]" value={eventType} onChange={(event) => setEventType(event.target.value)}>
              <option value="">All types</option>
              {typeOptions.map((option) => (
                <option key={option} value={option}>{titleCase(option)}</option>
              ))}
            </select>
          </div>
          <div>
            <label className="field-label" htmlFor="source-filter">Source</label>
            <select id="source-filter" className="input w-[130px]" value={source} onChange={(event) => setSource(event.target.value)}>
              <option value="">All sources</option>
              <option value="florence2">Florence-2</option>
              <option value="simulated">Simulated</option>
            </select>
          </div>
          <div>
            <label className="field-label" htmlFor="window-filter">
              <CalendarRange size={10} className="mr-1 inline" /> Window
            </label>
            <select
              id="window-filter"
              className="input w-[150px]"
              value={windowId}
              onChange={(event) => setWindowId(event.target.value as TimeWindow)}
            >
              {TIME_WINDOWS.map((option) => (
                <option key={option.id} value={option.id}>{option.label}</option>
              ))}
            </select>
          </div>
          {activeFilters ? (
            <button type="button" className="btn btn-ghost" onClick={resetFilters}>
              <RotateCcw size={12} /> Reset
            </button>
          ) : null}
        </div>

        {state.loading ? (
          <LoadingRows rows={8} />
        ) : state.error ? (
          <ErrorState message={state.error} onRetry={state.reload} />
        ) : (state.data?.items.length ?? 0) === 0 ? (
          <EmptyState
            icon={ShieldAlert}
            title="No events match these filters"
            description="Widen the time window or clear filters. No events are fabricated to fill the table."
            action={
              <button type="button" className="btn btn-sm" onClick={resetFilters}>
                <RotateCcw size={11} /> Reset filters
              </button>
            }
          />
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="table-shell min-w-[980px]">
                <thead>
                  <tr>
                    <th>Occurred</th>
                    <th>Object</th>
                    <th>Event</th>
                    <th>Description</th>
                    <th>Location</th>
                    <th>Source</th>
                    <th>Confidence</th>
                    <th>Video</th>
                  </tr>
                </thead>
                <tbody>
                  {(state.data?.items ?? []).map((event) => (
                    <tr
                      key={event.id}
                      className={`cursor-pointer ${focusId === event.id ? "bg-signal/[0.05]" : ""}`}
                      onClick={() => setFocus(event.id)}
                    >
                      <td className="mono whitespace-nowrap text-[10.5px] text-mist">{fmtDateTime(event.occurred_at)}</td>
                      <td className="capitalize text-[11.5px]">{event.object_type ?? "—"}</td>
                      <td className="whitespace-nowrap text-[10.5px] text-mist/80">{titleCase(event.event_type)}</td>
                      <td className="max-w-[300px]"><span className="line-clamp-2 text-[11.5px]">{event.description}</span></td>
                      <td className="whitespace-nowrap text-[11px] text-mist/80">{event.location_label ?? "—"}</td>
                      <td>
                        <SourceBadge source={event.source_type} simulated={Boolean(event.attributes?.simulated)} />
                      </td>
                      <td><ConfidenceBadge value={event.confidence} /></td>
                      <td>
                        {event.video_id ? (
                          <Link
                            to={`/videos/${event.video_id}`}
                            onClick={(click) => click.stopPropagation()}
                            className="mono text-[9.5px] text-signal/80 hover:text-signal"
                          >
                            {shortId(event.video_id)}
                          </Link>
                        ) : "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {state.data ? (
              <Pagination
                page={state.data.page}
                pages={state.data.pages}
                total={state.data.total}
                pageSize={state.data.page_size}
                onPage={setPage}
              />
            ) : null}
          </>
        )}
      </Panel>

      <p className="text-[9.5px] uppercase tracking-[0.1em] text-mist/35">
        Query parameters execute server-side · description text is stored verbatim from the vision provider
      </p>

      {focusId ? <EventDrawer eventId={focusId} onClose={() => setFocus(null)} /> : null}
    </div>
  );
}

function EventDrawer({ eventId, onClose }: { eventId: string; onClose: () => void }) {
  const state = useAsync(async (signal) => {
    const event = await getEvent(eventId, signal);
    let alerts: AlertRead[] = [];
    if (event.video_id) {
      const page = await listAlerts({ videoId: event.video_id, pageSize: 100 }, signal);
      alerts = page.items.filter((alert) => alert.event_id === event.id);
    }
    return { event, alerts };
  }, [eventId]);

  useEffect(() => {
    const handler = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [onClose]);

  const event = state.data?.event;

  return (
    <div className="fixed inset-0 z-[60] flex justify-end" role="dialog" aria-modal="true">
      <div className="absolute inset-0 bg-black/70 backdrop-blur-sm" onClick={onClose} />
      <aside className="relative z-10 flex h-full w-full max-w-[520px] flex-col border-l border-line-bright bg-deck shadow-2xl">
        <div className="flex items-start justify-between gap-3 border-b border-line px-4 py-3">
          <div className="min-w-0">
            <p className="eyebrow">Event evidence</p>
            <h3 className="mt-0.5 truncate text-[14px] font-semibold text-frost">
              {event ? titleCase(event.event_type) : "Loading event…"}
            </h3>
            {event ? (
              <p className="mono mt-0.5 text-[9px] text-mist/45">{shortId(event.id, 12)}</p>
            ) : null}
          </div>
          <button type="button" className="btn btn-sm" onClick={onClose} aria-label="Close event detail">
            <X size={13} />
          </button>
        </div>

        <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-4">
          {state.loading ? (
            <LoadingRows rows={6} />
          ) : state.error || !event ? (
            <ErrorState message={state.error ?? "Event not found"} onRetry={state.reload} />
          ) : (
            <>
              <div className="flex flex-wrap items-center gap-2">
                <SourceBadge source={event.source_type} simulated={Boolean(event.attributes?.simulated)} />
                <ConfidenceBadge value={event.confidence} />
                <span className="chip capitalize">{event.object_type ?? "unknown object"}</span>
              </div>

              <p className="rounded-lg border border-line/70 bg-hull/40 p-3 text-[12.5px] leading-relaxed text-frost/90">
                {event.description}
              </p>

              <dl className="grid grid-cols-2 gap-x-4 gap-y-3">
                <KeyValue label="Occurred (local)" value={fmtDateTime(event.occurred_at)} mono />
                <KeyValue label="Occurred (UTC)" value={fmtUtc(event.occurred_at)} mono />
                <KeyValue label="Location" value={event.location_label ?? "—"} />
                <KeyValue label="Event type" value={titleCase(event.event_type)} />
                <KeyValue label="Frame" value={event.frame_id ? shortId(event.frame_id) : "—"} mono />
                <KeyValue label="Video" value={event.video_id ? shortId(event.video_id) : "—"} mono />
              </dl>

              {event.frame_id ? (
                <div className="overflow-hidden rounded-lg border border-line/80">
                  <img
                    src={frameImageUrl(event.frame_id)}
                    alt={`Evidence frame for ${titleCase(event.event_type)}`}
                    className="aspect-video w-full object-cover"
                  />
                  <p className="flex items-center gap-1.5 border-t border-line/70 px-2.5 py-1.5 text-[9.5px] text-mist/55">
                    <ImageIcon size={10} /> Stored frame evidence · captured at event time
                  </p>
                </div>
              ) : (
                <p className="text-[10.5px] text-mist/55">No frame image is linked to this event.</p>
              )}

              <div>
                <p className="mb-1.5 text-[9px] font-semibold uppercase tracking-[0.16em] text-mist/55">
                  Linked rule alerts · {state.data?.alerts.length ?? 0}
                </p>
                {state.data?.alerts.length ? (
                  <ul className="space-y-1.5">
                    {state.data.alerts.map((alert) => (
                      <li key={alert.id} className="rounded border border-line/70 bg-hull/40 px-2.5 py-2">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <SeverityBadge severity={alert.severity} compact />
                          <AlertStatusBadge status={alert.status} />
                          <span className="mono text-[9px] text-mist/50">{alert.rule_id}</span>
                        </div>
                        <p className="mt-1 text-[11.5px] text-frost/85">{alert.title}</p>
                        <Link
                          to={`/alerts?focus=${alert.id}`}
                          className="mt-0.5 inline-flex items-center gap-1 text-[10px] text-signal/80 hover:text-signal"
                        >
                          Triage alert <ArrowUpRight size={10} />
                        </Link>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="text-[10.5px] text-mist/55">No rule alert references this event.</p>
                )}
              </div>

              <details className="rounded-lg border border-line/70 bg-hull/30 px-3 py-2">
                <summary className="cursor-pointer text-[9.5px] uppercase tracking-[0.12em] text-mist/60">
                  Provider attributes (raw)
                </summary>
                <pre className="mono mt-2 max-h-56 overflow-auto whitespace-pre-wrap break-all text-[10px] leading-relaxed text-mist/80">
                  {JSON.stringify(event.attributes, null, 2)}
                </pre>
              </details>

              <div className="flex flex-wrap gap-2 border-t border-line/60 pt-3">
                {event.video_id ? (
                  <>
                    <Link to={`/videos/${event.video_id}`} className="btn btn-sm btn-primary">
                      Open patrol investigation
                    </Link>
                    <Link
                      to={`/videos/${event.video_id}${event.frame_id ? `?frame=${event.frame_id}` : ""}`}
                      className="btn btn-sm"
                    >
                      <ImageIcon size={11} /> View frame
                    </Link>
                  </>
                ) : null}
                {event.location_label ? (
                  <span className="inline-flex items-center gap-1 text-[10px] text-mist/55">
                    <MapPin size={10} /> {event.location_label}
                  </span>
                ) : null}
              </div>
            </>
          )}
        </div>
      </aside>
    </div>
  );
}
