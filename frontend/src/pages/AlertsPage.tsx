import {
  BellRing,
  CheckCircle2,
  Flame,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
  ShieldAlert,
  X,
} from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  AlertStatusBadge,
  SeverityBadge,
  SourceBadge,
} from "../components/ui/Badges";
import {
  EmptyState,
  ErrorState,
  KeyValue,
  LoadingRows,
  Notice,
  Pagination,
  Panel,
  StatCard,
} from "../components/ui/primitives";
import { useAsync } from "../hooks/useAsync";
import { acknowledgeAlert, frameImageUrl, getAlert, getEvent, listAlerts } from "../lib/api";
import {
  fmtDateTime,
  fmtNumber,
  shortId,
  timeAgo,
  titleCase,
} from "../lib/format";
import type { AlertStatus, Severity } from "../lib/types";

export function AlertsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const focusId = searchParams.get("focus");
  const [page, setPage] = useState(1);
  const [severity, setSeverity] = useState<Severity | "">("");
  const [status, setStatus] = useState<AlertStatus | "">("open");
  const [acknowledging, setAcknowledging] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionSuccess, setActionSuccess] = useState<string | null>(null);

  useEffect(() => {
    setPage(1);
  }, [severity, status]);

  const alerts = useAsync(
    (signal) => listAlerts({ page, pageSize: 25, severity, status }, signal),
    [page, severity, status],
  );

  const summary = useAsync(async (signal) => {
    const results = await Promise.allSettled([
      listAlerts({ pageSize: 1, status: "open" }, signal),
      listAlerts({ pageSize: 1, status: "open", severity: "critical" }, signal),
      listAlerts({ pageSize: 1, status: "open", severity: "high" }, signal),
      listAlerts({ pageSize: 1, status: "acknowledged" }, signal),
    ]);
    const total = (index: number) => {
      const result = results[index];
      return result.status === "fulfilled" ? result.value.total : null;
    };
    return {
      open: total(0),
      criticalOpen: total(1),
      highOpen: total(2),
      acknowledged: total(3),
    };
  }, []);

  const reloadAll = () => {
    alerts.reload();
    summary.reload();
  };

  const acknowledge = async (alertId: string) => {
    setAcknowledging(alertId);
    setActionError(null);
    setActionSuccess(null);
    try {
      await acknowledgeAlert(alertId);
      setActionSuccess(`Alert ${shortId(alertId)} acknowledged.`);
      reloadAll();
    } catch (reason) {
      setActionError(reason instanceof Error ? reason.message : "Acknowledgement failed");
    } finally {
      setAcknowledging(null);
    }
  };

  const setFocus = (id: string | null) => {
    const next = new URLSearchParams(searchParams);
    if (id) next.set("focus", id);
    else next.delete("focus");
    setSearchParams(next, { replace: true });
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="eyebrow">Triage queue</p>
          <h2 className="mt-1 text-[19px] font-semibold tracking-tight text-frost">Alert console</h2>
          <p className="mt-0.5 text-[11.5px] text-mist/75">
            Deterministic rules over stored observations · acknowledgement records triage only.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button type="button" className="btn" onClick={reloadAll} disabled={alerts.loading}>
            <RefreshCw size={13} className={alerts.loading ? "animate-spin" : ""} /> Refresh
          </button>
          <Link to="/analyst" className="btn btn-primary">
            <ShieldAlert size={13} /> Ask analyst
          </Link>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatCard
          label="Open alerts"
          value={fmtNumber(summary.data?.open ?? null)}
          icon={BellRing}
          tone="danger"
          loading={summary.loading}
          unavailable={!summary.data || summary.data.open === null}
          hint="Awaiting triage"
        />
        <StatCard
          label="Critical open"
          value={fmtNumber(summary.data?.criticalOpen ?? null)}
          icon={Flame}
          tone="amber"
          loading={summary.loading}
          hint="Highest severity"
        />
        <StatCard
          label="High open"
          value={fmtNumber(summary.data?.highOpen ?? null)}
          icon={ShieldAlert}
          tone="amber"
          loading={summary.loading}
          hint="Elevated priority"
        />
        <StatCard
          label="Acknowledged"
          value={fmtNumber(summary.data?.acknowledged ?? null)}
          icon={ShieldCheck}
          tone="ok"
          loading={summary.loading}
          hint="Reviewed by an operator"
        />
      </div>

      {actionError ? <Notice tone="danger" title="Acknowledgement failed">{actionError}</Notice> : null}
      {actionSuccess ? <Notice tone="success" title="Alert acknowledged">{actionSuccess}</Notice> : null}

      <Panel>
        <div className="flex flex-wrap items-end gap-2 border-b border-line/70 p-3">
          <div>
            <label className="field-label" htmlFor="status-filter">Status</label>
            <select
              id="status-filter"
              className="input w-[160px]"
              value={status}
              onChange={(event) => setStatus(event.target.value as AlertStatus | "")}
            >
              <option value="">All statuses</option>
              <option value="open">Open</option>
              <option value="acknowledged">Acknowledged</option>
              <option value="resolved">Resolved</option>
            </select>
          </div>
          <div>
            <label className="field-label" htmlFor="severity-filter">Severity</label>
            <select
              id="severity-filter"
              className="input w-[160px]"
              value={severity}
              onChange={(event) => setSeverity(event.target.value as Severity | "")}
            >
              <option value="">All severities</option>
              <option value="critical">Critical</option>
              <option value="high">High</option>
              <option value="medium">Medium</option>
              <option value="low">Low</option>
            </select>
          </div>
          {severity || status !== "open" ? (
            <button
              type="button"
              className="btn btn-ghost"
              onClick={() => {
                setSeverity("");
                setStatus("open");
              }}
            >
              <RotateCcw size={12} /> Reset
            </button>
          ) : null}
          <span className="mono ml-auto text-[10px] uppercase tracking-[0.1em] text-mist/50">
            {alerts.data ? `${alerts.data.total} matching` : "querying…"}
          </span>
        </div>

        {alerts.loading ? (
          <LoadingRows rows={7} />
        ) : alerts.error ? (
          <ErrorState message={alerts.error} onRetry={alerts.reload} />
        ) : (alerts.data?.items.length ?? 0) === 0 ? (
          <EmptyState
            icon={BellRing}
            title={status === "open" ? "No open alerts" : "No alerts match these filters"}
            description={
              status === "open"
                ? "Every stored alert has been reviewed. New rule matches appear here after processing."
                : "Try a different severity or status. Nothing is fabricated to fill the queue."
            }
          />
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="table-shell min-w-[1000px]">
                <thead>
                  <tr>
                    <th>Created</th>
                    <th>Severity</th>
                    <th>Rule</th>
                    <th>Alert</th>
                    <th>Evidence</th>
                    <th>Status</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {(alerts.data?.items ?? []).map((alert) => (
                    <tr
                      key={alert.id}
                      className={`cursor-pointer ${focusId === alert.id ? "bg-signal/[0.05]" : ""}`}
                      onClick={() => setFocus(alert.id)}
                    >
                      <td className="mono whitespace-nowrap text-[10.5px] text-mist/85">{fmtDateTime(alert.created_at)}</td>
                      <td><SeverityBadge severity={alert.severity} /></td>
                      <td className="mono text-[10px] text-mist/70">{alert.rule_id}</td>
                      <td className="max-w-[330px]">
                        <p className="truncate text-[11.5px] font-medium text-frost/90">{alert.title}</p>
                        <p className="line-clamp-1 text-[10.5px] text-mist/65">{alert.message}</p>
                      </td>
                      <td className="text-[10.5px]">
                        {alert.event_id ? (
                          <Link
                            to={`/events?focus=${alert.event_id}`}
                            onClick={(event) => event.stopPropagation()}
                            className="mono text-signal/80 hover:text-signal"
                          >
                            {shortId(alert.event_id)}
                          </Link>
                        ) : "—"}
                      </td>
                      <td><AlertStatusBadge status={alert.status} /></td>
                      <td>
                        {alert.status === "open" ? (
                          <button
                            type="button"
                            className="btn btn-sm btn-primary"
                            disabled={acknowledging === alert.id}
                            onClick={(event) => {
                              event.stopPropagation();
                              void acknowledge(alert.id);
                            }}
                          >
                            {acknowledging === alert.id ? "…" : "Acknowledge"}
                          </button>
                        ) : (
                          <span className="inline-flex items-center gap-1 text-[9.5px] text-mist/50">
                            <CheckCircle2 size={11} /> {alert.acknowledged_at ? timeAgo(alert.acknowledged_at) : "closed"}
                          </span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {alerts.data ? (
              <Pagination
                page={alerts.data.page}
                pages={alerts.data.pages}
                total={alerts.data.total}
                pageSize={alerts.data.page_size}
                onPage={setPage}
              />
            ) : null}
          </>
        )}
      </Panel>

      {focusId ? (
        <AlertDrawer
          alertId={focusId}
          onClose={() => setFocus(null)}
          onAcknowledged={() => {
            setActionSuccess(`Alert ${shortId(focusId)} acknowledged.`);
            reloadAll();
          }}
        />
      ) : null}
    </div>
  );
}

function AlertDrawer({
  alertId,
  onClose,
  onAcknowledged,
}: {
  alertId: string;
  onClose: () => void;
  onAcknowledged: () => void;
}) {
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const state = useAsync(async (signal) => {
    const alert = await getAlert(alertId, signal);
    const event = alert.event_id ? await getEvent(alert.event_id, signal) : null;
    return { alert, event };
  }, [alertId]);

  useEffect(() => {
    const handler = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [onClose]);

  const acknowledge = async () => {
    setSubmitting(true);
    setError(null);
    try {
      await acknowledgeAlert(alertId);
      onAcknowledged();
      state.reload();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Acknowledgement failed");
    } finally {
      setSubmitting(false);
    }
  };

  const alert = state.data?.alert;
  const event = state.data?.event;

  return (
    <div className="fixed inset-0 z-[60] flex justify-end" role="dialog" aria-modal="true">
      <div className="absolute inset-0 bg-black/70 backdrop-blur-sm" onClick={onClose} />
      <aside className="relative z-10 flex h-full w-full max-w-[520px] flex-col border-l border-line-bright bg-deck shadow-2xl">
        <div className="flex items-start justify-between gap-3 border-b border-line px-4 py-3">
          <div className="min-w-0">
            <p className="eyebrow">Alert triage</p>
            <h3 className="mt-0.5 truncate text-[14px] font-semibold text-frost">
              {alert ? alert.title : "Loading alert…"}
            </h3>
            {alert ? <p className="mono mt-0.5 text-[9px] text-mist/45">{shortId(alert.id, 12)}</p> : null}
          </div>
          <button type="button" className="btn btn-sm" onClick={onClose} aria-label="Close alert detail">
            <X size={13} />
          </button>
        </div>

        <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-4">
          {state.loading ? (
            <LoadingRows rows={6} />
          ) : state.error || !alert ? (
            <ErrorState message={state.error ?? "Alert not found"} onRetry={state.reload} />
          ) : (
            <>
              <div className="flex flex-wrap items-center gap-2">
                <SeverityBadge severity={alert.severity} />
                <AlertStatusBadge status={alert.status} />
                <span className="mono text-[9.5px] text-mist/55">{alert.rule_id}</span>
              </div>

              <p className="rounded-lg border border-line/70 bg-hull/40 p-3 text-[12.5px] leading-relaxed text-frost/90">
                {alert.message}
              </p>

              <dl className="grid grid-cols-2 gap-x-4 gap-y-3">
                <KeyValue label="Created" value={fmtDateTime(alert.created_at)} mono />
                <KeyValue label="Detected" value={event ? fmtDateTime(event.occurred_at) : "—"} mono />
                <KeyValue label="Acknowledged" value={alert.acknowledged_at ? fmtDateTime(alert.acknowledged_at) : "Not yet"} />
                <KeyValue label="Operator" value={alert.acknowledged_by ?? "—"} mono />
                <KeyValue label="Rule" value={alert.rule_id} mono />
                <KeyValue label="Alert ID" value={shortId(alert.id)} mono />
              </dl>

              {event ? (
                <div className="space-y-2 rounded-lg border border-line/70 bg-hull/30 p-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-[9px] font-semibold uppercase tracking-[0.14em] text-mist/55">
                      Source observation
                    </span>
                    <SourceBadge
                      source={event.source_type}
                      simulated={Boolean(event.attributes?.simulated)}
                    />
                    <span className="chip capitalize">{event.object_type ?? "unknown"}</span>
                  </div>
                  <p className="text-[12px] text-frost/85">{event.description}</p>
                  {event.frame_id ? (
                    <img
                      src={frameImageUrl(event.frame_id)}
                      alt="Linked alert evidence frame"
                      className="aspect-video w-full rounded border border-line/80 object-cover"
                    />
                  ) : null}
                  <div className="flex flex-wrap gap-2">
                    <Link to={`/events?focus=${event.id}`} className="btn btn-sm">Open event</Link>
                    {event.video_id ? (
                      <Link to={`/videos/${event.video_id}`} className="btn btn-sm">Open patrol</Link>
                    ) : null}
                    <span className="inline-flex items-center text-[10px] text-mist/55">
                      {titleCase(event.event_type)}
                    </span>
                  </div>
                </div>
              ) : (
                <p className="text-[10.5px] text-mist/55">This alert is not linked to a stored event.</p>
              )}

              {error ? <Notice tone="danger">{error}</Notice> : null}

              {alert.status === "open" ? (
                <button
                  type="button"
                  className="btn btn-primary w-full"
                  disabled={submitting}
                  onClick={() => void acknowledge()}
                >
                  <CheckCircle2 size={13} /> {submitting ? "Acknowledging…" : "Acknowledge alert"}
                </button>
              ) : (
                <Notice tone="success" title="Reviewed">
                  Acknowledged {alert.acknowledged_at ? fmtDateTime(alert.acknowledged_at) : ""} by{" "}
                  {alert.acknowledged_by ?? "operator"}.
                </Notice>
              )}

              <p className="text-[10px] leading-relaxed text-mist/45">
                Acknowledgement confirms an operator reviewed the detection. It does not delete evidence or
                change the underlying event.
              </p>
            </>
          )}
        </div>
      </aside>
    </div>
  );
}
