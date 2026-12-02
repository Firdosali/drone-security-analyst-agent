"""Controlled, read-only tools used by the security analyst agent.

Every tool queries structured records through SQLAlchemy; the agent never runs
arbitrary SQL, Python or shell commands. Each result carries the evidence
records that support it so answers can cite timestamps and IDs.
"""

import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import (
    AlertStatus,
    Frame,
    SecurityAlert,
    SecurityEvent,
    TelemetryRecord,
    Video,
)
from app.schemas.agent import ActivitySummary, EvidenceItem, VideoSummaryResponse
from app.schemas.telemetry import TelemetryRead
from app.services.rules import RULE_CATALOG
from app.services.telemetry import correlate_event, telemetry_count, video_drone_id


@dataclass(slots=True)
class ToolOutcome:
    name: str
    data: dict[str, Any]
    evidence: list[EvidenceItem] = field(default_factory=list)


def iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def event_evidence(event: SecurityEvent) -> EvidenceItem:
    return EvidenceItem(
        kind="event",
        id=str(event.id),
        occurred_at=event.occurred_at,
        description=event.description,
        source_type=event.source_type,
        simulated=bool((event.attributes or {}).get("simulated")),
        video_id=event.video_id,
        metadata={
            "event_type": event.event_type,
            "object_type": event.object_type,
            "location_label": event.location_label,
            "frame_id": str(event.frame_id) if event.frame_id else None,
            "frame_number": (event.attributes or {}).get("frame_number"),
            "video_timestamp_seconds": (event.attributes or {}).get("video_timestamp_seconds"),
        },
    )


def alert_evidence(alert: SecurityAlert, event: SecurityEvent | None = None) -> EvidenceItem:
    return EvidenceItem(
        kind="alert",
        id=str(alert.id),
        occurred_at=event.occurred_at if event else alert.created_at,
        description=f"[{alert.severity}] {alert.title} ({alert.rule_id})",
        source_type=event.source_type if event else None,
        simulated=bool((event.attributes or {}).get("simulated")) if event else None,
        video_id=event.video_id if event else None,
        metadata={
            "rule_id": alert.rule_id,
            "severity": alert.severity,
            "status": alert.status.value if hasattr(alert.status, "value") else alert.status,
            "event_id": str(alert.event_id) if alert.event_id else None,
            "message": alert.message,
        },
    )


def video_evidence(video: Video) -> EvidenceItem:
    return EvidenceItem(
        kind="video",
        id=str(video.id),
        occurred_at=video.started_at or video.created_at,
        description=f"Video '{video.filename}' ({video.status})",
        source_type=(video.metadata_json or {}).get("observation_mode"),
        simulated=(video.metadata_json or {}).get("observation_mode") == "simulated",
        video_id=video.id,
        metadata={
            "filename": video.filename,
            "status": video.status,
            "duration_seconds": video.duration_seconds,
            "drone_id": video_drone_id(video),
            "observation_mode": (video.metadata_json or {}).get("observation_mode"),
        },
    )


def frame_evidence(frame: Frame) -> EvidenceItem:
    return EvidenceItem(
        kind="frame",
        id=str(frame.id),
        occurred_at=frame.timestamp_utc,
        description=f"Frame {frame.frame_number} of video {frame.video_id}",
        video_id=frame.video_id,
        metadata={
            "frame_number": frame.frame_number,
            "video_timestamp_seconds": frame.video_timestamp_seconds,
            "image_path": frame.image_path,
        },
    )


def telemetry_evidence(record: TelemetryRecord) -> EvidenceItem:
    read = TelemetryRead.from_record(record)
    position = (
        f" at {read.latitude:.5f},{read.longitude:.5f}"
        if read.latitude is not None and read.longitude is not None
        else " (no GPS fix)"
    )
    return EvidenceItem(
        kind="telemetry",
        id=str(record.id),
        occurred_at=record.recorded_at,
        description=f"Telemetry from {record.drone_id}{position}",
        source_type="simulated" if read.simulated else "recorded",
        simulated=read.simulated,
        metadata=read.model_dump(mode="json"),
    )


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------


def search_events(
    db: Session,
    *,
    start_time: datetime | None = None,
    end_time: datetime | None = None,
    object_types: list[str] | None = None,
    event_type: str | None = None,
    video_id: uuid.UUID | None = None,
    source: str | None = None,
    location_label: str | None = None,
    limit: int = 50,
    ascending: bool = False,
) -> ToolOutcome:
    filters = []
    if start_time:
        filters.append(SecurityEvent.occurred_at >= start_time)
    if end_time:
        filters.append(SecurityEvent.occurred_at <= end_time)
    if object_types:
        filters.append(SecurityEvent.object_type.in_(object_types))
    if event_type:
        filters.append(SecurityEvent.event_type == event_type)
    if video_id:
        filters.append(SecurityEvent.video_id == video_id)
    if source:
        filters.append(SecurityEvent.attributes.op("->>")("source_type") == source)
    if location_label:
        filters.append(
            func.lower(SecurityEvent.location_label) == location_label.strip().lower()
        )

    ordering = (
        SecurityEvent.occurred_at.asc() if ascending else SecurityEvent.occurred_at.desc()
    )
    events = (
        db.execute(
            select(SecurityEvent)
            .where(*filters)
            .order_by(ordering)
            .limit(max(1, min(limit, 200)))
        )
        .scalars()
        .all()
    )
    total = int(db.execute(select(func.count(SecurityEvent.id)).where(*filters)).scalar_one())
    return ToolOutcome(
        name="search_events",
        data={
            "total": total,
            "events": [
                {
                    "id": str(event.id),
                    "event_type": event.event_type,
                    "object_type": event.object_type,
                    "occurred_at": iso(event.occurred_at),
                    "location_label": event.location_label,
                    "description": event.description,
                    "source_type": event.source_type,
                    "frame_id": str(event.frame_id) if event.frame_id else None,
                    "frame_number": (event.attributes or {}).get("frame_number"),
                    "consecutive_frames": (event.attributes or {}).get("consecutive_frames"),
                    "video_id": str(event.video_id) if event.video_id else None,
                }
                for event in events
            ],
        },
        evidence=[event_evidence(event) for event in events],
    )


def search_alerts(
    db: Session,
    *,
    start_time: datetime | None = None,
    end_time: datetime | None = None,
    severity: str | None = None,
    status: AlertStatus | None = None,
    rule_id: str | None = None,
    video_id: uuid.UUID | None = None,
    limit: int = 50,
) -> ToolOutcome:
    stmt = select(SecurityAlert)
    joins_event = video_id is not None or start_time is not None or end_time is not None
    if joins_event:
        stmt = stmt.join(SecurityEvent, SecurityAlert.event_id == SecurityEvent.id)
    if start_time:
        stmt = stmt.where(SecurityEvent.occurred_at >= start_time)
    if end_time:
        stmt = stmt.where(SecurityEvent.occurred_at <= end_time)
    if severity:
        stmt = stmt.where(SecurityAlert.severity == severity)
    if status:
        stmt = stmt.where(SecurityAlert.status == status)
    if rule_id:
        stmt = stmt.where(SecurityAlert.rule_id == rule_id)
    if video_id:
        stmt = stmt.where(SecurityEvent.video_id == video_id)

    total = int(db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    alerts = (
        db.execute(
            stmt.order_by(SecurityAlert.created_at.desc())
            .limit(max(1, min(limit, 200)))
        )
        .scalars()
        .all()
    )
    event_ids = [alert.event_id for alert in alerts if alert.event_id]
    events = {
        event.id: event
        for event in (
            db.execute(select(SecurityEvent).where(SecurityEvent.id.in_(event_ids)))
            .scalars()
            .all()
            if event_ids
            else []
        )
    }
    return ToolOutcome(
        name="search_alerts",
        data={
            "total": total,
            "alerts": [
                {
                    "id": str(alert.id),
                    "severity": alert.severity,
                    "rule_id": alert.rule_id,
                    "title": alert.title,
                    "status": alert.status.value
                    if hasattr(alert.status, "value")
                    else str(alert.status),
                    "event_id": str(alert.event_id) if alert.event_id else None,
                    "occurred_at": iso(events[alert.event_id].occurred_at)
                    if alert.event_id in events
                    else None,
                    "message": alert.message,
                }
                for alert in alerts
            ],
        },
        evidence=[alert_evidence(alert, events.get(alert.event_id)) for alert in alerts],
    )


def get_video(db: Session, video_id: uuid.UUID) -> ToolOutcome:
    video = db.get(Video, video_id)
    if video is None:
        return ToolOutcome(name="get_video", data={"found": False, "video_id": str(video_id)})
    frame_count = int(
        db.execute(select(func.count(Frame.id)).where(Frame.video_id == video_id)).scalar_one()
    )
    event_count = int(
        db.execute(
            select(func.count(SecurityEvent.id)).where(SecurityEvent.video_id == video_id)
        ).scalar_one()
    )
    return ToolOutcome(
        name="get_video",
        data={
            "found": True,
            "video": {
                "id": str(video.id),
                "filename": video.filename,
                "status": video.status,
                "duration_seconds": video.duration_seconds,
                "started_at": iso(video.started_at),
                "ended_at": iso(video.ended_at),
                "drone_id": video_drone_id(video),
                "observation_mode": (video.metadata_json or {}).get("observation_mode"),
                "fallback_reason": (video.metadata_json or {}).get("fallback_reason"),
                "frame_count": frame_count,
                "event_count": event_count,
            },
        },
        evidence=[video_evidence(video)],
    )


def list_recent_videos(db: Session, *, limit: int = 10) -> ToolOutcome:
    videos = (
        db.execute(select(Video).order_by(Video.created_at.desc()).limit(limit)).scalars().all()
    )
    return ToolOutcome(
        name="list_videos",
        data={
            "videos": [
                {
                    "id": str(video.id),
                    "filename": video.filename,
                    "status": video.status,
                    "created_at": iso(video.created_at),
                    "observation_mode": (video.metadata_json or {}).get("observation_mode"),
                }
                for video in videos
            ]
        },
        evidence=[video_evidence(video) for video in videos],
    )


def get_video_frames(
    db: Session,
    *,
    video_id: uuid.UUID,
    frame_numbers: list[int] | None = None,
    limit: int = 20,
) -> ToolOutcome:
    stmt = select(Frame).where(Frame.video_id == video_id)
    if frame_numbers:
        stmt = stmt.where(Frame.frame_number.in_(frame_numbers))
    frames = (
        db.execute(stmt.order_by(Frame.frame_number).limit(max(1, min(limit, 200))))
        .scalars()
        .all()
    )
    total = int(
        db.execute(select(func.count(Frame.id)).where(Frame.video_id == video_id)).scalar_one()
    )
    return ToolOutcome(
        name="get_video_frames",
        data={
            "total": total,
            "frames": [
                {
                    "id": str(frame.id),
                    "frame_number": frame.frame_number,
                    "timestamp_utc": iso(frame.timestamp_utc),
                    "video_timestamp_seconds": frame.video_timestamp_seconds,
                    "width": frame.width,
                    "height": frame.height,
                }
                for frame in frames
            ],
        },
        evidence=[frame_evidence(frame) for frame in frames],
    )


def query_telemetry(
    db: Session,
    *,
    drone_id: str | None = None,
    start_time: datetime | None = None,
    end_time: datetime | None = None,
    limit: int = 50,
) -> ToolOutcome:
    from app.services.telemetry import query_telemetry as query_records

    rows, total = query_records(
        db,
        drone_id=drone_id,
        start_time=start_time,
        end_time=end_time,
        limit=limit,
        ascending=True,
    )
    return ToolOutcome(
        name="query_telemetry",
        data={
            "total": total,
            "records": [TelemetryRead.from_record(row).model_dump(mode="json") for row in rows],
        },
        evidence=[telemetry_evidence(row) for row in rows],
    )


def correlate_event_telemetry(
    db: Session,
    *,
    event_id: uuid.UUID,
    tolerance_seconds: float | None = None,
) -> ToolOutcome:
    event = db.get(SecurityEvent, event_id)
    if event is None:
        return ToolOutcome(
            name="correlate_event_telemetry",
            data={"found": False, "event_id": str(event_id)},
        )
    correlation = correlate_event(db, event, tolerance_seconds=tolerance_seconds)
    evidence = [event_evidence(event)]
    if correlation.telemetry is not None:
        record = db.get(TelemetryRecord, correlation.telemetry.id)
        if record is not None:
            evidence.append(telemetry_evidence(record))
    return ToolOutcome(
        name="correlate_event_telemetry",
        data={
            "found": True,
            "correlation": correlation.model_dump(mode="json"),
            "event": {
                "id": str(event.id),
                "occurred_at": iso(event.occurred_at),
                "description": event.description,
                "object_type": event.object_type,
                "video_id": str(event.video_id) if event.video_id else None,
            },
        },
        evidence=evidence,
    )


def explain_alert(
    db: Session, *, alert_id: uuid.UUID, tolerance_seconds: float | None = None
) -> ToolOutcome:
    alert = db.get(SecurityAlert, alert_id)
    if alert is None:
        return ToolOutcome(name="explain_alert", data={"found": False, "alert_id": str(alert_id)})
    event = db.get(SecurityEvent, alert.event_id) if alert.event_id else None
    rule = RULE_CATALOG.get(alert.rule_id, {})
    evidence = [alert_evidence(alert, event)]
    correlation = None
    frames: list[Frame] = []
    if event is not None:
        evidence.append(event_evidence(event))
        correlation = correlate_event(db, event, tolerance_seconds=tolerance_seconds)
        if event.frame_id:
            frame = db.get(Frame, event.frame_id)
            if frame is not None:
                frames.append(frame)
                evidence.append(frame_evidence(frame))
    return ToolOutcome(
        name="explain_alert",
        data={
            "found": True,
            "alert": {
                "id": str(alert.id),
                "rule_id": alert.rule_id,
                "severity": alert.severity,
                "status": alert.status.value
                if hasattr(alert.status, "value")
                else str(alert.status),
                "title": alert.title,
                "message": alert.message,
                "created_at": iso(alert.created_at),
            },
            "rule": {
                "rule_id": alert.rule_id,
                "name": rule.get("name", "Unknown rule"),
                "trigger": rule.get("trigger"),
                "explanation": rule.get("explanation"),
            },
            "event": (
                {
                    "id": str(event.id),
                    "event_type": event.event_type,
                    "object_type": event.object_type,
                    "description": event.description,
                    "occurred_at": iso(event.occurred_at),
                    "location_label": event.location_label,
                    "source_type": event.source_type,
                    "frame_id": str(event.frame_id) if event.frame_id else None,
                    "frame_number": (event.attributes or {}).get("frame_number"),
                    "video_timestamp_seconds": (event.attributes or {}).get(
                        "video_timestamp_seconds"
                    ),
                }
                if event
                else None
            ),
            "frames": [
                {
                    "id": str(frame.id),
                    "frame_number": frame.frame_number,
                    "timestamp_utc": iso(frame.timestamp_utc),
                }
                for frame in frames
            ],
            "telemetry_correlation": correlation.model_dump(mode="json")
            if correlation
            else None,
        },
        evidence=evidence,
    )


def summarize_window(
    db: Session,
    *,
    start_time: datetime,
    end_time: datetime,
    video_id: uuid.UUID | None = None,
    object_types: list[str] | None = None,
) -> ToolOutcome:
    events_outcome = search_events(
        db,
        start_time=start_time,
        end_time=end_time,
        object_types=object_types,
        video_id=video_id,
        limit=200,
        ascending=True,
    )
    event_rows = (
        db.execute(
            select(SecurityEvent)
            .where(
                SecurityEvent.occurred_at >= start_time,
                SecurityEvent.occurred_at <= end_time,
                *([SecurityEvent.object_type.in_(object_types)] if object_types else []),
                *([SecurityEvent.video_id == video_id] if video_id else []),
            )
            .order_by(SecurityEvent.occurred_at)
            .limit(200)
        )
        .scalars()
        .all()
    )
    event_ids = [event.id for event in event_rows]
    alerts = (
        db.execute(
            select(SecurityAlert)
            .where(SecurityAlert.event_id.in_(event_ids))
            .order_by(SecurityAlert.created_at)
        )
        .scalars()
        .all()
        if event_ids
        else []
    )
    object_counts = Counter(event.object_type or "unknown" for event in event_rows)
    rule_counts = Counter(alert.rule_id for alert in alerts)
    source_counts = Counter(event.source_type or "unknown" for event in event_rows)
    frame_count = int(
        db.execute(
            select(func.count(Frame.id)).where(
                Frame.timestamp_utc >= start_time, Frame.timestamp_utc <= end_time
            )
        ).scalar_one()
    )
    event_video_ids = {event.video_id for event in event_rows if event.video_id}
    telemetry_total = telemetry_count(db, start_time=start_time, end_time=end_time)

    evidence = [event_evidence(event) for event in event_rows[:10]]
    evidence += [alert_evidence(alert) for alert in alerts[:5]]
    simulated_only = bool(event_rows) and all(
        event.source_type == "simulated" for event in event_rows
    )

    missing: list[str] = []
    if not event_rows:
        missing.append("No security events were stored in this time window.")
    if telemetry_total == 0:
        missing.append("No telemetry records were stored in this time window.")

    summary = ActivitySummary(
        start_time=start_time,
        end_time=end_time,
        video_id=video_id,
        event_count=len(event_rows),
        alert_count=len(alerts),
        frame_count=frame_count,
        telemetry_count=telemetry_total,
        object_counts=dict(object_counts),
        rule_counts=dict(rule_counts),
        source_counts=dict(source_counts),
        simulated_only=simulated_only,
        text="",
        evidence=evidence,
        missing_information=missing,
    )
    summary.text = render_activity_summary(
        summary, event_rows=event_rows, alerts=alerts, video_count=len(event_video_ids)
    )
    return ToolOutcome(
        name="summarize_activity",
        data={
            "summary": summary.model_dump(mode="json"),
            "events_considered": len(events_outcome.data.get("events", [])),
        },
        evidence=evidence,
    )


def render_activity_summary(
    summary: ActivitySummary,
    *,
    event_rows: list[SecurityEvent],
    alerts: list[SecurityAlert],
    video_count: int,
) -> str:
    start = iso(summary.start_time)
    end = iso(summary.end_time)
    header = f"Between {start} and {end} UTC"
    if video_count:
        header += f", across {video_count} video(s)"
    header += f", the stored records contain {summary.event_count} security event(s)"
    if summary.frame_count:
        header += f" from {summary.frame_count} sampled frame(s)"
    header += "."

    lines = [header]
    if summary.object_counts:
        counts = ", ".join(
            f"{count} {category}" for category, count in sorted(summary.object_counts.items())
        )
        lines.append(f"Observations by category: {counts}.")
    if summary.event_count and summary.alert_count:
        lines.append(
            f"{summary.alert_count} rule-based alert(s) were generated: "
            + ", ".join(
                f"{rule} x{count}" for rule, count in sorted(summary.rule_counts.items())
            )
            + "."
        )
    elif summary.event_count:
        lines.append("No alert rules fired for these events.")

    if summary.simulated_only:
        lines.append(
            "All observations in this window are simulated demo observations, "
            "not Florence-2 model output."
        )
    elif summary.source_counts:
        lines.append(
            "Observation sources: "
            + ", ".join(
                f"{source} x{count}" for source, count in sorted(summary.source_counts.items())
            )
            + "."
        )

    for event in event_rows[:8]:
        frame_number = (event.attributes or {}).get("frame_number")
        place = f" at {event.location_label}" if event.location_label else ""
        frame_text = f", frame {frame_number}" if frame_number is not None else ""
        lines.append(
            f"- {iso(event.occurred_at)} — {event.description}{place} "
            f"[event {event.id}{frame_text}]"
        )
    if len(event_rows) > 8:
        lines.append(f"- ... {len(event_rows) - 8} further event(s) are stored and searchable.")

    for alert in alerts[:5]:
        lines.append(
            f"- ALERT {alert.severity.upper()} {alert.rule_id}: {alert.message} "
            f"[alert {alert.id}]"
        )

    if not event_rows:
        lines.append(
            "No event records support a conclusion for this window; "
            "nothing is inferred beyond the stored data."
        )
    if summary.telemetry_count == 0:
        lines.append("Telemetry is unavailable for this window, so no flight data is reported.")
    return "\n".join(lines)


def build_video_summary(
    db: Session,
    video: Video,
    *,
    start_time: datetime | None = None,
    end_time: datetime | None = None,
) -> VideoSummaryResponse:
    frames = (
        db.execute(
            select(Frame).where(Frame.video_id == video.id).order_by(Frame.frame_number)
        )
        .scalars()
        .all()
    )
    events = (
        db.execute(
            select(SecurityEvent)
            .where(SecurityEvent.video_id == video.id)
            .order_by(SecurityEvent.occurred_at)
        )
        .scalars()
        .all()
    )
    event_ids = [event.id for event in events]
    alerts = (
        db.execute(
            select(SecurityAlert)
            .where(SecurityAlert.event_id.in_(event_ids))
            .order_by(SecurityAlert.created_at)
        )
        .scalars()
        .all()
        if event_ids
        else []
    )
    object_counts = Counter(event.object_type or "unknown" for event in events)
    source_types = sorted({event.source_type for event in events if event.source_type})
    simulated = bool(events) and all(event.source_type == "simulated" for event in events)

    window_start = start_time or video.started_at
    window_end = end_time or video.ended_at
    drone_id = video_drone_id(video)
    telemetry_total = telemetry_count(
        db, drone_id=drone_id, start_time=window_start, end_time=window_end
    )

    earliest = events[0] if events else None
    latest = events[-1] if events else None
    title = f"Patrol summary: {video.filename}"
    lines = [
        f"{title} (video {video.id}, status {video.status}).",
        f"{len(frames)} frames were sampled and {len(events)} security events were stored.",
    ]
    if object_counts:
        lines.append(
            "Objects observed: "
            + ", ".join(
                f"{count} {category}" for category, count in sorted(object_counts.items())
            )
            + "."
        )
    else:
        lines.append("No object observations were stored for this video.")
    if earliest is not None:
        frame_number = (earliest.attributes or {}).get("frame_number")
        frame_text = f" in frame {frame_number}" if frame_number is not None else ""
        lines.append(
            f"The earliest supporting event is {iso(earliest.occurred_at)}"
            f"{frame_text}: {earliest.description} [event {earliest.id}]."
        )
    if alerts:
        lines.append(
            f"{len(alerts)} rule-based alert(s): "
            + "; ".join(
                f"{alert.severity} {alert.rule_id} [alert {alert.id}]" for alert in alerts[:5]
            )
            + "."
        )
    else:
        lines.append("No alert rules fired for this video.")

    if simulated:
        lines.append(
            "All observations for this video are simulated demo observations, "
            "not Florence-2 model output."
        )
    elif source_types:
        lines.append(f"Observation source(s): {', '.join(source_types)}.")

    missing: list[str] = []
    if telemetry_total:
        lines.append(
            f"{telemetry_total} telemetry sample(s) from drone {drone_id or 'unknown'} "
            "fall inside the video window."
        )
    else:
        lines.append(
            "No telemetry overlaps the video window, so altitude, speed and position "
            "are not reported."
        )
        missing.append("No telemetry overlaps this video's processed time window.")
    if not events:
        missing.append("No security events were stored for this video.")
    if (video.metadata_json or {}).get("fallback_reason"):
        missing.append(
            "Observation fallback: " + str((video.metadata_json or {}).get("fallback_reason"))
        )

    evidence = [video_evidence(video)]
    evidence += [event_evidence(event) for event in events[:10]]
    evidence += [alert_evidence(alert) for alert in alerts[:5]]
    evidence += [frame_evidence(frame) for frame in frames[:3]]

    return VideoSummaryResponse(
        video_id=video.id,
        filename=video.filename,
        title=title,
        summary="\n".join(lines),
        observation_mode=(video.metadata_json or {}).get("observation_mode"),
        fallback_reason=(video.metadata_json or {}).get("fallback_reason"),
        source_types=source_types,
        simulated=simulated,
        frame_count=len(frames),
        event_count=len(events),
        alert_count=len(alerts),
        object_counts=dict(object_counts),
        first_event_at=earliest.occurred_at if earliest else None,
        last_event_at=latest.occurred_at if latest else None,
        telemetry_count=telemetry_total,
        telemetry_coverage=(
            "telemetry available" if telemetry_total else "no telemetry in video window"
        ),
        evidence=evidence,
        missing_information=missing,
    )


def first_event_for_object(
    db: Session,
    *,
    object_type: str | None,
    video_id: uuid.UUID | None,
    start_time: datetime | None,
    end_time: datetime | None,
) -> SecurityEvent | None:
    filters = []
    if object_type:
        filters.append(SecurityEvent.object_type == object_type)
    if video_id:
        filters.append(SecurityEvent.video_id == video_id)
    if start_time:
        filters.append(SecurityEvent.occurred_at >= start_time)
    if end_time:
        filters.append(SecurityEvent.occurred_at <= end_time)
    return (
        db.execute(
            select(SecurityEvent)
            .where(*filters)
            .order_by(SecurityEvent.occurred_at.asc())
            .limit(1)
        )
        .scalars()
        .first()
    )


def build_alert_rule_table() -> list[dict[str, Any]]:
    return [{"rule_id": rule_id, **details} for rule_id, details in RULE_CATALOG.items()]
