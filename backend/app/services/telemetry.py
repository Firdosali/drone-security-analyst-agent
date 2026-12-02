"""Telemetry validation, ingestion, querying, replay and video-event correlation.

The existing `telemetry_records` table is reused unchanged: the core columns
store drone/time/position/speed/battery, and heading plus the flight, camera and
GPS status flags live in the existing `payload` JSON column. No migration is
required.
"""

import csv
import io
import json
import logging
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.config import settings as default_settings
from app.db.models import SecurityEvent, TelemetryRecord, Video
from app.schemas.telemetry import (
    TelemetryCorrelationRead,
    TelemetryIn,
    TelemetryIngestResponse,
    TelemetryRead,
    TelemetryRejection,
    TelemetryReplayRequest,
    TelemetryReplayResponse,
)

logger = logging.getLogger(__name__)

SUPPORTED_FORMATS = ("csv", "json")


class TelemetryFormatError(ValueError):
    """Raised when an uploaded telemetry file cannot be parsed at all."""


@dataclass(slots=True)
class ParsedTelemetry:
    source_format: str
    records: list[TelemetryIn] = field(default_factory=list)
    rejections: list[TelemetryRejection] = field(default_factory=list)


@dataclass(slots=True)
class IngestResult:
    accepted: int
    duplicates: int
    created: list[TelemetryRecord]


def _clean_cell(value: Any) -> Any:
    if isinstance(value, str):
        cleaned = value.strip()
        return cleaned if cleaned else None
    return value


def _rejection_reason(row: int, exc: ValidationError) -> TelemetryRejection:
    error = exc.errors()[0]
    location = ".".join(str(part) for part in error.get("loc", ())) or "record"
    return TelemetryRejection(row=row, reason=f"{location}: {error.get('msg', 'invalid value')}")


def parse_telemetry_csv(text: str) -> ParsedTelemetry:
    parsed = ParsedTelemetry(source_format="csv")
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise TelemetryFormatError("CSV telemetry needs a header row")

    for row_number, raw_row in enumerate(reader, start=1):
        if not any(str(value).strip() for value in raw_row.values() if value is not None):
            continue
        values = {key: _clean_cell(value) for key, value in raw_row.items() if key}
        try:
            parsed.records.append(TelemetryIn.model_validate(values))
        except ValidationError as exc:
            parsed.rejections.append(_rejection_reason(row_number, exc))
    return parsed


def parse_telemetry_json(text: str) -> ParsedTelemetry:
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise TelemetryFormatError(f"Invalid JSON telemetry: {exc}") from exc

    parsed = ParsedTelemetry(source_format="json")
    default_simulated = False
    if isinstance(payload, dict) and "records" in payload:
        default_simulated = bool(payload.get("simulated", False))
        rows = payload["records"]
    elif isinstance(payload, list):
        rows = payload
    elif isinstance(payload, dict):
        rows = [payload]
    else:
        raise TelemetryFormatError("JSON telemetry must be an object, a list, or {records: [...]}")

    if not isinstance(rows, list):
        raise TelemetryFormatError("JSON telemetry 'records' must be a list")

    for row_number, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            parsed.rejections.append(
                TelemetryRejection(row=row_number, reason="record must be a JSON object")
            )
            continue
        values = {key: _clean_cell(value) for key, value in row.items()}
        values.setdefault("simulated", default_simulated)
        try:
            parsed.records.append(TelemetryIn.model_validate(values))
        except ValidationError as exc:
            parsed.rejections.append(_rejection_reason(row_number, exc))
    return parsed


def detect_format(filename: str | None, content_type: str | None, data: bytes) -> str:
    suffix = Path(filename or "").suffix.lower()
    if suffix == ".csv":
        return "csv"
    if suffix in {".json", ".ndjson"}:
        return "json"
    if content_type and "csv" in content_type:
        return "csv"
    if content_type and "json" in content_type:
        return "json"
    stripped = data.lstrip()
    if stripped.startswith((b"{", b"[")):
        return "json"
    return "csv"


def parse_telemetry_bytes(
    data: bytes, *, filename: str | None = None, content_type: str | None = None
) -> ParsedTelemetry:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = data.decode("latin-1")
        except UnicodeDecodeError as exc:  # pragma: no cover - latin-1 never fails
            raise TelemetryFormatError(f"Telemetry file is not valid text: {exc}") from exc

    source_format = detect_format(filename, content_type, data)
    if source_format == "json":
        return parse_telemetry_json(text)
    return parse_telemetry_csv(text)


def _existing_timestamps(
    db: Session, records: list[TelemetryIn], window_seconds: float
) -> list[tuple[str, float]]:
    drone_ids = {record.drone_id for record in records}
    earliest = min(record.recorded_at for record in records) - timedelta(seconds=window_seconds)
    latest = max(record.recorded_at for record in records) + timedelta(seconds=window_seconds)
    rows = db.execute(
        select(TelemetryRecord.drone_id, TelemetryRecord.recorded_at).where(
            TelemetryRecord.drone_id.in_(drone_ids),
            TelemetryRecord.recorded_at >= earliest,
            TelemetryRecord.recorded_at <= latest,
        )
    ).all()
    return [(drone_id, recorded_at.timestamp()) for drone_id, recorded_at in rows]


def ingest_telemetry(
    db: Session, records: list[TelemetryIn], *, cfg: Settings | None = None
) -> IngestResult:
    """Persist validated records, skipping rows that duplicate a stored sample.

    A record is a duplicate when the same drone already has a sample within
    `telemetry_duplicate_window_seconds`; this makes re-uploading the same file
    idempotent without inventing a unique constraint.
    """
    cfg = cfg or default_settings
    if not records:
        return IngestResult(accepted=0, duplicates=0, created=[])

    window = max(0.0, cfg.telemetry_duplicate_window_seconds)
    known = _existing_timestamps(db, records, window)
    created: list[TelemetryRecord] = []
    duplicates = 0

    for record in records:
        recorded_ts = record.recorded_at.timestamp()
        duplicate = any(
            drone_id == record.drone_id and abs(existing_ts - recorded_ts) <= window
            for drone_id, existing_ts in known
        )
        if duplicate:
            duplicates += 1
            continue

        record_row = TelemetryRecord(
            drone_id=record.drone_id,
            recorded_at=record.recorded_at,
            latitude=record.latitude,
            longitude=record.longitude,
            altitude_m=record.altitude_m,
            speed_mps=record.speed_mps,
            battery_percent=record.battery_percent,
            payload=record.payload_fields,
        )
        db.add(record_row)
        created.append(record_row)
        known.append((record.drone_id, recorded_ts))

    if created:
        db.flush()
    return IngestResult(accepted=len(created), duplicates=duplicates, created=created)


def ingest_bytes(
    db: Session,
    data: bytes,
    *,
    filename: str | None = None,
    content_type: str | None = None,
    cfg: Settings | None = None,
) -> TelemetryIngestResponse:
    parsed = parse_telemetry_bytes(data, filename=filename, content_type=content_type)
    result = ingest_telemetry(db, parsed.records, cfg=cfg)
    db.commit()
    accepted_records = [TelemetryRead.from_record(row) for row in result.created]
    return TelemetryIngestResponse(
        source_format=parsed.source_format,  # type: ignore[arg-type]
        received=len(parsed.records) + len(parsed.rejections),
        accepted=result.accepted,
        duplicates=result.duplicates,
        rejected=len(parsed.rejections),
        all_simulated=bool(accepted_records) and all(row.simulated for row in accepted_records),
        records=accepted_records,
        rejections=parsed.rejections,
    )


def query_telemetry(
    db: Session,
    *,
    drone_id: str | None = None,
    start_time: datetime | None = None,
    end_time: datetime | None = None,
    limit: int = 100,
    offset: int = 0,
    ascending: bool = False,
) -> tuple[list[TelemetryRecord], int]:
    filters = []
    if drone_id:
        filters.append(TelemetryRecord.drone_id == drone_id)
    if start_time:
        filters.append(TelemetryRecord.recorded_at >= start_time)
    if end_time:
        filters.append(TelemetryRecord.recorded_at <= end_time)

    total = db.execute(select(func.count(TelemetryRecord.id)).where(*filters)).scalar_one()
    ordering = (
        TelemetryRecord.recorded_at.asc() if ascending else TelemetryRecord.recorded_at.desc()
    )
    rows = (
        db.execute(
            select(TelemetryRecord)
            .where(*filters)
            .order_by(ordering, TelemetryRecord.drone_id)
            .offset(offset)
            .limit(limit)
        )
        .scalars()
        .all()
    )
    return list(rows), int(total)


def telemetry_count(
    db: Session,
    *,
    drone_id: str | None = None,
    start_time: datetime | None = None,
    end_time: datetime | None = None,
) -> int:
    filters = []
    if drone_id:
        filters.append(TelemetryRecord.drone_id == drone_id)
    if start_time:
        filters.append(TelemetryRecord.recorded_at >= start_time)
    if end_time:
        filters.append(TelemetryRecord.recorded_at <= end_time)
    return int(db.execute(select(func.count(TelemetryRecord.id)).where(*filters)).scalar_one())


def replay_telemetry(
    db: Session, request: TelemetryReplayRequest
) -> TelemetryReplayResponse:
    rows, total = query_telemetry(
        db,
        drone_id=request.drone_id,
        start_time=request.start_time,
        end_time=request.end_time,
        limit=request.limit,
        ascending=True,
    )
    records = [TelemetryRead.from_record(row) for row in rows]
    return TelemetryReplayResponse(
        count=total,
        drone_id=request.drone_id,
        first_recorded_at=records[0].recorded_at if records else None,
        last_recorded_at=records[-1].recorded_at if records else None,
        all_simulated=bool(records) and all(record.simulated for record in records),
        records=records,
    )


def video_drone_id(video: Video | None) -> str | None:
    if video is None:
        return None
    value = (video.metadata_json or {}).get("drone_id")
    return str(value) if value else None


def correlate_event(
    db: Session,
    event: SecurityEvent,
    *,
    tolerance_seconds: float | None = None,
    cfg: Settings | None = None,
) -> TelemetryCorrelationRead:
    """Find the nearest stored telemetry sample for an event timestamp.

    When the event's video carries a `drone_id`, only that drone's telemetry is
    considered. No coordinates or samples are synthesised when none match.
    """
    cfg = cfg or default_settings
    tolerance = float(
        tolerance_seconds
        if tolerance_seconds is not None
        else cfg.telemetry_correlation_tolerance_seconds
    )
    video = db.get(Video, event.video_id) if event.video_id else None
    drone_id = video_drone_id(video)
    start = event.occurred_at - timedelta(seconds=tolerance)
    end = event.occurred_at + timedelta(seconds=tolerance)

    filters = [TelemetryRecord.recorded_at >= start, TelemetryRecord.recorded_at <= end]
    if drone_id:
        filters.append(TelemetryRecord.drone_id == drone_id)
    candidates = db.execute(select(TelemetryRecord).where(*filters)).scalars().all()

    if not candidates:
        return TelemetryCorrelationRead(
            event_id=event.id,
            event_occurred_at=event.occurred_at,
            matched=False,
            tolerance_seconds=tolerance,
            match_basis=(
                f"drone_id {drone_id} + timestamp" if drone_id else "timestamp"
            )
            + "; no telemetry inside tolerance",
        )

    nearest = min(
        candidates,
        key=lambda row: abs((row.recorded_at - event.occurred_at).total_seconds()),
    )
    delta = (nearest.recorded_at - event.occurred_at).total_seconds()
    return TelemetryCorrelationRead(
        event_id=event.id,
        event_occurred_at=event.occurred_at,
        matched=True,
        tolerance_seconds=tolerance,
        delta_seconds=round(delta, 3),
        match_basis=f"drone_id {drone_id} + nearest timestamp" if drone_id else "nearest timestamp",
        telemetry=TelemetryRead.from_record(nearest),
    )


def assign_drone_to_video(video: Video, drone_id: str | None) -> None:
    if not drone_id:
        return
    video.metadata_json = {**(video.metadata_json or {}), "drone_id": drone_id.strip()}


def telemetry_coverage_text(count: int, start: datetime | None, end: datetime | None) -> str:
    if count == 0:
        return "no telemetry records in this window"
    if start and end:
        return (
            f"{count} telemetry sample(s) between "
            f"{start.astimezone(UTC).isoformat()} and {end.astimezone(UTC).isoformat()}"
        )
    return f"{count} telemetry sample(s)"


def save_raw_telemetry(
    data: bytes, filename: str | None, *, cfg: Settings | None = None
) -> Path:
    """Keep an uploaded telemetry file for auditability (gitignored data dir)."""
    cfg = cfg or default_settings
    root = Path(cfg.telemetry_storage_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    suffix = Path(filename or "telemetry.csv").suffix.lower() or ".csv"
    target = root / f"{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}_{uuid.uuid4().hex[:8]}{suffix}"
    target.write_bytes(data)
    return target
