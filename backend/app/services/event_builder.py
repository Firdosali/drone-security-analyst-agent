"""Deterministic conversion of frame observations into security events."""

import math
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from app.services.observations import Observation, normalize_label


@dataclass(slots=True)
class EventDraft:
    event_type: str
    object_type: str
    description: str
    occurred_at: datetime
    frame_number: int
    timestamp_seconds: float
    source_type: str
    confidence: float | None = None
    location_label: str | None = None
    attributes: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class _Track:
    streak: int
    first_frame_number: int
    first_timestamp_seconds: float
    last_frame_number: int
    location_label: str | None
    last_center: tuple[float, float] | None
    repeated_emitted: bool


class EventBuilder:
    """Turns per-frame observations into de-duplicated event drafts.

    An object category produces a new ``object_detected`` event when it appears
    after a gap, after a location change, or after meaningful movement. Once the
    same category persists across ``repeat_min_frames`` consecutive sampled
    frames, a single ``object_repeated`` event is emitted for that streak.
    """

    def __init__(
        self,
        *,
        repeat_min_frames: int = 3,
        movement_ratio: float = 0.25,
    ) -> None:
        if repeat_min_frames < 2:
            raise ValueError("repeat_min_frames must be at least 2")
        self._repeat_min_frames = repeat_min_frames
        self._movement_ratio = movement_ratio
        self._tracks: dict[str, _Track] = {}

    def consume(
        self,
        *,
        observations: list[Observation],
        frame_number: int,
        timestamp_seconds: float,
        occurred_at: datetime,
        source_type: str,
        image_size: tuple[int, int] | None = None,
    ) -> list[EventDraft]:
        drafts: list[EventDraft] = []
        simulated = source_type == "simulated"

        for observation in observations:
            category = observation.object_type
            center = _bbox_center(observation.bbox, image_size)
            track = self._tracks.get(category)
            started_new = (
                track is None
                or frame_number - track.last_frame_number > 1
                or normalize_label(observation.location_label)
                != normalize_label(track.location_label)
                or _moved_significantly(track.last_center, center, self._movement_ratio)
            )

            if started_new:
                drafts.append(
                    self._detected_draft(
                        observation,
                        occurred_at=occurred_at,
                        simulated=simulated,
                        source_type=source_type,
                    )
                )
                self._tracks[category] = _Track(
                    streak=1,
                    first_frame_number=frame_number,
                    first_timestamp_seconds=observation.timestamp_seconds,
                    last_frame_number=frame_number,
                    location_label=observation.location_label,
                    last_center=center,
                    repeated_emitted=False,
                )
                continue

            track.streak += 1
            track.last_frame_number = frame_number
            if center is not None:
                track.last_center = center
            if track.streak == self._repeat_min_frames and not track.repeated_emitted:
                drafts.append(
                    self._repeated_draft(
                        observation,
                        track=track,
                        occurred_at=occurred_at,
                        simulated=simulated,
                        source_type=source_type,
                    )
                )
                track.repeated_emitted = True

        return drafts

    def _detected_draft(
        self,
        observation: Observation,
        *,
        occurred_at: datetime,
        simulated: bool,
        source_type: str,
    ) -> EventDraft:
        place = f" at {observation.location_label}" if observation.location_label else ""
        prefix = "[simulated] " if simulated else ""
        return EventDraft(
            event_type="object_detected",
            object_type=observation.object_type,
            description=f"{prefix}{observation.raw_label} detected{place}",
            occurred_at=occurred_at,
            confidence=observation.confidence,
            location_label=observation.location_label,
            frame_number=observation.frame_number,
            timestamp_seconds=observation.timestamp_seconds,
            source_type=source_type,
            attributes=self._attributes(observation, simulated=simulated, source_type=source_type),
        )

    def _repeated_draft(
        self,
        observation: Observation,
        *,
        track: _Track,
        occurred_at: datetime,
        simulated: bool,
        source_type: str,
    ) -> EventDraft:
        place = f" near {observation.location_label}" if observation.location_label else ""
        prefix = "[simulated] " if simulated else ""
        attributes = self._attributes(
            observation, simulated=simulated, source_type=source_type
        )
        attributes.update(
            {
                "consecutive_frames": track.streak,
                "first_frame_number": track.first_frame_number,
                "first_timestamp_seconds": round(track.first_timestamp_seconds, 3),
            }
        )
        return EventDraft(
            event_type="object_repeated",
            object_type=observation.object_type,
            description=(
                f"{prefix}{observation.raw_label} observed in {track.streak} consecutive "
                f"sampled frames{place}"
            ),
            occurred_at=occurred_at,
            confidence=observation.confidence,
            location_label=observation.location_label,
            frame_number=observation.frame_number,
            timestamp_seconds=observation.timestamp_seconds,
            source_type=source_type,
            attributes=attributes,
        )

    @staticmethod
    def _attributes(
        observation: Observation, *, simulated: bool, source_type: str
    ) -> dict[str, Any]:
        attributes = dict(observation.attributes)
        attributes.update(
            {
                "source_type": source_type,
                "provider": source_type,
                "simulated": simulated,
                "raw_label": observation.raw_label,
                "frame_number": observation.frame_number,
                "video_timestamp_seconds": observation.timestamp_seconds,
            }
        )
        if observation.bbox is not None:
            attributes["bbox"] = observation.bbox
        return attributes


def _bbox_center(
    bbox: list[float] | None, image_size: tuple[int, int] | None
) -> tuple[float, float] | None:
    if bbox is None or len(bbox) < 4:
        return None
    width, height = image_size if image_size else (1, 1)
    if width <= 0 or height <= 0:
        return None
    return (
        ((bbox[0] + bbox[2]) / 2) / width,
        ((bbox[1] + bbox[3]) / 2) / height,
    )


def _moved_significantly(
    previous: tuple[float, float] | None,
    current: tuple[float, float] | None,
    threshold: float,
) -> bool:
    if previous is None or current is None:
        return False
    return math.dist(previous, current) > threshold
