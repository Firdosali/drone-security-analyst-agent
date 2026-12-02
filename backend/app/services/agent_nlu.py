"""Deterministic question understanding for the security analyst agent.

This module is the always-available planner: it extracts time ranges, object
categories, locations, identifiers and the intended operation from natural
language. It is intentionally rule-based so the agent works without any LLM and
so filters are never invented by a model.
"""

import re
import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import SecurityAlert, SecurityEvent, Video
from app.services.observations import VEHICLE_TYPES

UUID_RE = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
)
ISO_DATE_RE = re.compile(r"\b(20\d{2}-\d{2}-\d{2})\b")
RELATIVE_HOURS_RE = re.compile(r"\b(?:last|past|previous)\s+(\d{1,2})\s+hours?\b")
CLOCK_RE = re.compile(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b")
RANGE_RE = re.compile(
    r"\b(?:between|from)\s+(.+?)\s+(?:and|to|-)\s+(.+?)(?:\s+utc)?(?:[?.]|$)"
)
PLACE_SUFFIXES = (
    "gate",
    "warehouse",
    "area",
    "lot",
    "dock",
    "perimeter",
    "entrance",
    "building",
    "yard",
    "pad",
)

OBJECT_KEYWORDS: dict[str, str | None] = {
    "person": "person",
    "people": "person",
    "anyone": "person",
    "intruder": "person",
    "human": "person",
    "car": "car",
    "truck": "truck",
    "van": "van",
    "bus": "bus",
    "motorcycle": "motorcycle",
    "motorbike": "motorcycle",
    "bicycle": "bicycle",
    "bike": "bicycle",
    "vehicle": None,
}

UNSUPPORTED_HINTS = (
    "face recognition",
    "identify the person",
    "identify who",
    "weapon",
    "license plate",
    "number plate",
)


@dataclass(slots=True)
class QuestionUnderstanding:
    intent: str
    time_start: datetime | None = None
    time_end: datetime | None = None
    time_label: str | None = None
    time_from_video: bool = False
    object_types: list[str] = field(default_factory=list)
    event_type: str | None = None
    severity: str | None = None
    source: str | None = None
    location_label: str | None = None
    video_id: uuid.UUID | None = None
    alert_id: uuid.UUID | None = None
    event_id: uuid.UUID | None = None
    rule_id: str | None = None
    focus: str | None = None
    needs_clarification: bool = False
    clarification: str | None = None
    assumptions: list[str] = field(default_factory=list)
    wants_frames: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "intent": self.intent,
            "time_start": self.time_start.isoformat() if self.time_start else None,
            "time_end": self.time_end.isoformat() if self.time_end else None,
            "time_label": self.time_label,
            "time_from_video": self.time_from_video,
            "object_types": self.object_types,
            "event_type": self.event_type,
            "severity": self.severity,
            "source": self.source,
            "location_label": self.location_label,
            "video_id": str(self.video_id) if self.video_id else None,
            "alert_id": str(self.alert_id) if self.alert_id else None,
            "event_id": str(self.event_id) if self.event_id else None,
            "rule_id": self.rule_id,
            "focus": self.focus,
            "needs_clarification": self.needs_clarification,
            "wants_frames": self.wants_frames,
        }


def day_bounds(value: date) -> tuple[datetime, datetime]:
    start = datetime.combine(value, time.min, tzinfo=UTC)
    return start, start + timedelta(days=1) - timedelta(microseconds=1)


def _parse_clock(token: str, fallback: time | None = None) -> time | None:
    token = token.strip().lower()
    match = CLOCK_RE.search(token)
    if match:
        hour = int(match.group(1)) % 12
        minute = int(match.group(2) or 0)
        if match.group(3) == "pm":
            hour += 12
        return time(hour=hour, minute=minute, tzinfo=UTC)
    match = re.fullmatch(r"(\d{1,2}):(\d{2})", token)
    if match:
        return time(hour=int(match.group(1)) % 24, minute=int(match.group(2)), tzinfo=UTC)
    match = re.fullmatch(r"(\d{1,2})", token)
    if match and int(match.group(1)) <= 23:
        return time(hour=int(match.group(1)), tzinfo=UTC)
    return fallback


def parse_time_range(
    text: str, now: datetime
) -> tuple[datetime, datetime, str, list[str]] | None:
    """Return (start, end, human label, assumptions) or None."""
    now = now.astimezone(UTC)
    assumptions: list[str] = []
    iso_dates = ISO_DATE_RE.findall(text)
    if len(iso_dates) >= 2:
        try:
            start_day = date.fromisoformat(iso_dates[0])
            end_day = date.fromisoformat(iso_dates[1])
        except ValueError:
            return None
        start, _ = day_bounds(start_day)
        _, end = day_bounds(end_day)
        return start, end, f"{iso_dates[0]} to {iso_dates[1]} (UTC days)", assumptions
    if len(iso_dates) == 1:
        try:
            start, end = day_bounds(date.fromisoformat(iso_dates[0]))
        except ValueError:
            return None
        return start, end, f"the UTC day {iso_dates[0]}", assumptions

    if "yesterday" in text:
        start, end = day_bounds((now - timedelta(days=1)).date())
        return start, end, "yesterday (UTC)", assumptions
    if "today" in text or "so far today" in text:
        start, _ = day_bounds(now.date())
        return start, now, "today so far (UTC)", assumptions

    relative = RELATIVE_HOURS_RE.search(text)
    if relative:
        hours = max(1, int(relative.group(1)))
        return now - timedelta(hours=hours), now, f"the last {hours} hours", assumptions
    if "last hour" in text or "past hour" in text or "last 60 minutes" in text:
        return now - timedelta(hours=1), now, "the last hour", assumptions

    if "this morning" in text:
        start, end = day_bounds(now.date())
        return start, min(end, start + timedelta(hours=12)), "this morning (UTC)", assumptions
    if "this afternoon" in text:
        start = datetime.combine(now.date(), time(12, 0), tzinfo=UTC)
        return start, now, "this afternoon (UTC)", assumptions
    if "tonight" in text:
        start = datetime.combine(now.date(), time(18, 0), tzinfo=UTC)
        return start, now, "tonight (UTC)", assumptions

    match = RANGE_RE.search(text)
    if match:
        start_clock = _parse_clock(match.group(1))
        end_clock = _parse_clock(match.group(2))
        if start_clock and end_clock:
            start = datetime.combine(now.date(), start_clock, tzinfo=UTC)
            end = datetime.combine(now.date(), end_clock, tzinfo=UTC)
            if end <= start:
                end += timedelta(days=1)
            assumptions.append(
                "The question gave clock times without a date; today's UTC date was used."
            )
            label = (
                f"{start.strftime('%H:%M')}-{end.strftime('%H:%M')} UTC on {now.date().isoformat()}"
            )
            return start, end, label, assumptions
    return None


def known_locations(db: Session) -> list[str]:
    rows = db.execute(
        select(SecurityEvent.location_label)
        .where(SecurityEvent.location_label.is_not(None))
        .distinct()
    ).scalars()
    return sorted({str(row) for row in rows if row}, key=len, reverse=True)


def extract_location(text: str, db: Session, cfg: Settings) -> str | None:
    candidates = list(cfg.restricted_zone_labels) + known_locations(db)
    lowered = text.lower()
    for candidate in sorted(set(candidates), key=len, reverse=True):
        if candidate and candidate.lower() in lowered:
            return candidate
    match = re.search(r"\b(?:near|at|around)\s+(?:the\s+)?([a-z][a-z0-9 _-]{1,40})", lowered)
    if match:
        phrase = match.group(1).strip(" .,?")
        words = phrase.split()
        while words and words[-1] not in PLACE_SUFFIXES:
            words.pop()
        if words:
            return " ".join(words)
    return None


def extract_object_types(text: str) -> tuple[list[str], bool]:
    """Return (object categories, generic_vehicle_requested)."""
    found: list[str] = []
    generic_vehicle = False
    for keyword, category in OBJECT_KEYWORDS.items():
        if re.search(rf"\b{re.escape(keyword)}\b", text):
            if category is None:
                generic_vehicle = True
            elif category not in found:
                found.append(category)
    if generic_vehicle:
        found.extend(sorted(VEHICLE_TYPES - set(found)))
    return found, generic_vehicle


def _latest_video(db: Session) -> Video | None:
    return (
        db.execute(
            select(Video)
            .where(Video.status.in_(["completed", "completed_with_fallback"]))
            .order_by(Video.created_at.desc())
            .limit(1)
        )
        .scalars()
        .first()
    )


def _resolve_uuid(
    db: Session, value: uuid.UUID, understanding: QuestionUnderstanding
) -> None:
    if db.get(SecurityAlert, value) is not None:
        understanding.alert_id = value
    elif db.get(SecurityEvent, value) is not None:
        understanding.event_id = value
    elif db.get(Video, value) is not None:
        understanding.video_id = value


def understand_question(
    question: str,
    *,
    db: Session,
    cfg: Settings,
    now: datetime,
    context: dict[str, Any] | None = None,
) -> QuestionUnderstanding:
    context = context or {}
    text = question.strip().lower()
    understanding = QuestionUnderstanding(intent="activity_summary")

    for raw_id in UUID_RE.findall(question):
        try:
            _resolve_uuid(db, uuid.UUID(raw_id), understanding)
        except ValueError:  # pragma: no cover - regex guarantees a UUID
            continue

    for hint in UNSUPPORTED_HINTS:
        if hint in text:
            understanding.intent = "clarify"
            understanding.needs_clarification = True
            understanding.clarification = (
                "I can only reason over stored object detections, events, alerts and "
                "telemetry. I cannot identify people, read plates or detect weapons, so I "
                "cannot answer that from this system's records. Ask about observed activity, "
                "alerts, frames or drone telemetry instead."
            )
            return understanding

    # Context references ("this alert", "that video", "the latest patrol").
    if re.search(r"\b(this|that|the)\s+alert\b", text) and not understanding.alert_id:
        alert_context = context.get("last_alert_id")
        if alert_context:
            understanding.alert_id = uuid.UUID(str(alert_context))
    if (
        re.search(
            r"\b(this|that|the)\b(?:\s+\w+){0,3}\s+(video|patrol|footage|clip)\b", text
        )
        and not understanding.video_id
    ):
        video_context = context.get("last_video_id") or context.get("video_id")
        if video_context:
            understanding.video_id = uuid.UUID(str(video_context))
    if re.search(r"\b(this|that|the)\s+event\b", text) and not understanding.event_id:
        event_context = (context.get("last_event_ids") or [None])[0]
        if event_context:
            understanding.event_id = uuid.UUID(str(event_context))

    time_range = parse_time_range(text, now)
    if time_range:
        understanding.time_start, understanding.time_end, understanding.time_label, extra = (
            time_range
        )
        understanding.assumptions.extend(extra)

    understanding.object_types, _ = extract_object_types(text)
    understanding.location_label = extract_location(text, db, cfg)
    if understanding.location_label:
        understanding.assumptions.append(
            f"Location filter interpreted from the question: '{understanding.location_label}'."
        )

    if re.search(r"\b(high[- ]priority|high[- ]severity|high)\b", text) and "alert" in text:
        understanding.severity = "high"
    elif "critical" in text:
        understanding.severity = "critical"
    elif "medium" in text and "alert" in text:
        understanding.severity = "medium"
    elif "low" in text and "alert" in text:
        understanding.severity = "low"

    if "simulated" in text:
        understanding.source = "simulated"
    elif "florence" in text:
        understanding.source = "florence2"

    if re.search(r"\b(repeated|repeat|multiple frames|same object|loiter)", text):
        understanding.event_type = "object_repeated"
    if re.search(r"\b(first|earliest|initial)\b", text):
        understanding.focus = "earliest"
    elif re.search(r"\b(latest|last|most recent)\b", text):
        understanding.focus = "latest"
    understanding.wants_frames = "frame" in text

    mentions_video = bool(
        re.search(r"\b(video|patrol|footage|recording)\b", text)
    ) or "clip" in text
    mentions_telemetry = bool(
        re.search(r"\b(telemetry|altitude|battery|gps|flight path|heading|speed)\b", text)
    )
    mentions_calendar_day = "today" in text or "yesterday" in text or "this morning" in text

    # Rule explanation without a concrete alert ID.
    if re.search(r"\b(loiter|restricted zone|rule)\b", text) and re.search(
        r"\b(why|explain|fire|fired|trigger)\b", text
    ):
        if "loiter" in text:
            understanding.rule_id = "LOITERING_PERSON"
        elif "vehicle" in text:
            understanding.rule_id = "RESTRICTED_ZONE_VEHICLE"
        else:
            understanding.rule_id = "RESTRICTED_ZONE_PERSON"
        if not understanding.alert_id:
            understanding.intent = "explain_rule"

    # 1. Alert explanation (needs a concrete alert).
    if re.search(r"\b(why|explain)\b", text) and "alert" in text:
        if understanding.alert_id:
            understanding.intent = "explain_alert"
        elif understanding.rule_id is None:
            understanding.intent = "clarify"
            understanding.needs_clarification = True
            understanding.clarification = (
                "Which alert should I explain? Give an alert ID, or ask about a specific "
                "rule (for example: 'why did the loitering rule fire?')."
            )
            return understanding

    # 2. Video summary.
    if re.search(r"\b(summar\w*|what happened|overview|recap)\b", text) and (
        mentions_video or understanding.video_id
    ):
        understanding.intent = "video_summary"
        if not understanding.video_id:
            video_context = context.get("last_video_id") or context.get("video_id")
            if video_context:
                understanding.video_id = uuid.UUID(str(video_context))
            else:
                latest = _latest_video(db)
                if latest is not None:
                    understanding.video_id = latest.id
                    understanding.assumptions.append(
                        "No video was specified; the most recently processed video was used."
                    )
            if understanding.video_id is None:
                understanding.intent = "clarify"
                understanding.needs_clarification = True
                understanding.clarification = (
                    "There are no processed videos yet. Upload a video first, then ask for a "
                    "patrol summary."
                )
                return understanding
        if not time_range:
            understanding.time_from_video = True

    # 3. Explicit correlation request.
    if re.search(r"\bcorrelat", text):
        understanding.intent = "correlation"

    # 4. Telemetry-only questions.
    if mentions_telemetry and understanding.intent not in {
        "explain_alert",
        "explain_rule",
        "video_summary",
        "correlation",
    }:
        understanding.intent = "telemetry"

    # 5. Alerts listing.
    if "alert" in text and understanding.intent not in {
        "explain_alert",
        "explain_rule",
        "clarify",
    }:
        understanding.intent = "alert_list"
        if not time_range and not mentions_calendar_day and "all" not in text:
            understanding.time_end = now
            understanding.time_start = now - timedelta(hours=24)
            understanding.time_label = "the last 24 hours"

    # 6. Repeated-presence questions are event searches, not frame lookups.
    if understanding.event_type and understanding.intent == "activity_summary":
        understanding.intent = "event_search"

    # 7. Frame metadata questions.
    if (
        understanding.wants_frames
        and "frame" in text
        and not understanding.event_type
        and understanding.intent in {"activity_summary", "video_summary"}
    ):
        understanding.intent = "frame_lookup"

    # 8. Event / activity search (default).
    if understanding.intent == "activity_summary" and re.search(
        r"\b(suspicious|activity|activities|unusual|detected|seen|observe|observed|"
        r"observation|vehicle|person|anyone|when|which|show|list|how many|same object)\b",
        text,
    ):
        if re.search(
            r"\b(summar\w*|what suspicious activity|activities occurred|activity between)\b",
            text,
        ):
            understanding.intent = "activity_summary"
        else:
            understanding.intent = "event_search"

    if understanding.intent in {"activity_summary", "event_search"} and mentions_video:
        if not understanding.video_id:
            video_context = context.get("last_video_id") or context.get("video_id")
            if video_context:
                understanding.video_id = uuid.UUID(str(video_context))
            elif re.search(r"\b(patrol|latest|last)\b", text):
                latest = _latest_video(db)
                if latest is not None:
                    understanding.video_id = latest.id
                    understanding.assumptions.append(
                        "'Latest patrol' was resolved to the most recently processed video "
                        f"({latest.filename})."
                    )

    # Follow-up questions inherit the conversation's video unless the user gave an
    # explicit time range or asked about all videos.
    if (
        not understanding.video_id
        and understanding.intent
        in {"event_search", "activity_summary", "telemetry", "correlation", "frame_lookup"}
        and not time_range
        and "all videos" not in text
    ):
        video_context = context.get("last_video_id") or context.get("video_id")
        if video_context:
            understanding.video_id = uuid.UUID(str(video_context))
            understanding.assumptions.append(
                "The question did not name a video, so the conversation's current video "
                "was used."
            )

    if understanding.intent in {"activity_summary", "event_search"}:
        if not time_range and not understanding.video_id:
            understanding.time_end = now
            understanding.time_start = now - timedelta(hours=24)
            understanding.time_label = "the last 24 hours"
            understanding.assumptions.append(
                "No time range was given; the last 24 hours were searched."
            )
        elif not time_range and understanding.video_id:
            understanding.time_from_video = True

    return understanding
