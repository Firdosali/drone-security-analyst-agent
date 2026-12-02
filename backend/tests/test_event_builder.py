from datetime import UTC, datetime, timedelta

from app.services.event_builder import EventBuilder
from app.services.observations import Observation

BASE_TIME = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


def make_observation(
    *,
    object_type: str = "person",
    raw_label: str = "person",
    frame_number: int = 0,
    timestamp_seconds: float = 0.0,
    location_label: str | None = "main gate",
    bbox: list[float] | None = None,
) -> Observation:
    return Observation(
        object_type=object_type,
        raw_label=raw_label,
        description=f"{raw_label} detected",
        provider="simulated",
        frame_number=frame_number,
        timestamp_seconds=timestamp_seconds,
        confidence=None,
        bbox=bbox,
        location_label=location_label,
        attributes={"simulated": True},
    )


def consume(builder: EventBuilder, observations: list[Observation], frame_number: int):
    return builder.consume(
        observations=observations,
        frame_number=frame_number,
        timestamp_seconds=frame_number * 2.0,
        occurred_at=BASE_TIME + timedelta(seconds=frame_number * 2.0),
        source_type="simulated",
        image_size=(100, 100),
    )


def test_first_observation_creates_event() -> None:
    builder = EventBuilder()
    drafts = consume(builder, [make_observation()], 0)

    assert len(drafts) == 1
    event = drafts[0]
    assert event.event_type == "object_detected"
    assert event.object_type == "person"
    assert event.location_label == "main gate"
    assert event.description == "[simulated] person detected at main gate"
    assert event.confidence is None
    assert event.attributes["source_type"] == "simulated"
    assert event.attributes["simulated"] is True


def test_consecutive_same_object_does_not_duplicate_event() -> None:
    builder = EventBuilder(repeat_min_frames=3)
    builder.consume(
        observations=[make_observation()],
        frame_number=0,
        timestamp_seconds=0.0,
        occurred_at=BASE_TIME,
        source_type="simulated",
        image_size=(100, 100),
    )
    drafts = consume(builder, [make_observation(frame_number=1, timestamp_seconds=2.0)], 1)

    assert drafts == []


def test_repeated_person_emits_single_repetition_event() -> None:
    builder = EventBuilder(repeat_min_frames=3)
    all_drafts = []
    for frame_number in range(4):
        all_drafts.extend(
            consume(builder, [make_observation(frame_number=frame_number)], frame_number)
        )

    repeated = [draft for draft in all_drafts if draft.event_type == "object_repeated"]
    detected = [draft for draft in all_drafts if draft.event_type == "object_detected"]
    assert len(detected) == 1
    assert len(repeated) == 1
    assert repeated[0].attributes["consecutive_frames"] == 3
    assert repeated[0].attributes["first_frame_number"] == 0


def test_gap_breaks_streak_and_creates_new_event() -> None:
    builder = EventBuilder(repeat_min_frames=3)
    first = consume(builder, [make_observation(frame_number=0)], 0)
    second = consume(builder, [make_observation(frame_number=2, timestamp_seconds=4.0)], 2)

    assert len(first) == 1
    assert len(second) == 1
    assert second[0].event_type == "object_detected"


def test_significant_movement_creates_new_event() -> None:
    builder = EventBuilder(movement_ratio=0.25)
    first = consume(builder, [make_observation(bbox=[0, 0, 10, 10])], 0)
    second = consume(
        builder, [make_observation(frame_number=1, bbox=[85, 85, 95, 95])], 1
    )

    assert len(first) == 1
    assert len(second) == 1
    assert second[0].event_type == "object_detected"


def test_small_movement_keeps_streak() -> None:
    builder = EventBuilder(movement_ratio=0.25)
    consume(builder, [make_observation(bbox=[0, 0, 10, 10])], 0)
    drafts = consume(builder, [make_observation(frame_number=1, bbox=[2, 2, 12, 12])], 1)
    assert drafts == []


def test_location_change_creates_new_event() -> None:
    builder = EventBuilder()
    consume(builder, [make_observation(location_label="main gate")], 0)
    drafts = consume(
        builder, [make_observation(frame_number=1, location_label="parking area")], 1
    )
    assert len(drafts) == 1
    assert drafts[0].location_label == "parking area"


def test_vehicle_repetition_is_tracked_separately() -> None:
    builder = EventBuilder(repeat_min_frames=2)
    drafts = []
    drafts.extend(
        consume(
            builder,
            [
                make_observation(),
                make_observation(object_type="car", raw_label="car", location_label="parking"),
            ],
            0,
        )
    )
    drafts.extend(
        consume(builder, [make_observation(frame_number=1)], 1)
    )
    repeated = [draft for draft in drafts if draft.event_type == "object_repeated"]
    assert [draft.object_type for draft in repeated] == ["person"]
