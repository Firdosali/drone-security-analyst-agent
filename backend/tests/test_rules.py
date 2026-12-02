from datetime import UTC, datetime
from typing import Any

from app.services.event_builder import EventDraft
from app.services.rules import (
    RULE_LOITERING,
    RULE_PERSON_IN_RESTRICTED_ZONE,
    RULE_VEHICLE_IN_RESTRICTED_ZONE,
    SecurityRulesEngine,
)

OCCURRED_AT = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


def make_event(
    *,
    event_type: str = "object_detected",
    object_type: str = "person",
    location_label: str | None = "main gate",
    source_type: str = "florence2",
    attributes: dict[str, Any] | None = None,
) -> EventDraft:
    return EventDraft(
        event_type=event_type,
        object_type=object_type,
        description=f"{object_type} event",
        occurred_at=OCCURRED_AT,
        frame_number=4,
        timestamp_seconds=8.0,
        source_type=source_type,
        confidence=None,
        location_label=location_label,
        attributes=attributes or {},
    )


def make_engine(**overrides) -> SecurityRulesEngine:
    kwargs = {
        "restricted_zones": ["main gate", "warehouse"],
        "person_zone_severity": "high",
        "vehicle_zone_severity": "medium",
        "loitering_min_consecutive_frames": 3,
    }
    kwargs.update(overrides)
    return SecurityRulesEngine(**kwargs)


def test_person_in_restricted_zone_triggers_high_alert() -> None:
    alerts = make_engine().evaluate(make_event())

    assert len(alerts) == 1
    alert = alerts[0]
    assert alert.rule_id == RULE_PERSON_IN_RESTRICTED_ZONE
    assert alert.severity == "high"
    assert "main gate" in alert.message
    assert RULE_PERSON_IN_RESTRICTED_ZONE in alert.message
    assert alert.event.frame_number == 4


def test_person_outside_restricted_zone_does_not_alert() -> None:
    alerts = make_engine().evaluate(make_event(location_label="parking area"))
    assert alerts == []


def test_zone_matching_is_case_and_separator_insensitive() -> None:
    alerts = make_engine(restricted_zones=["Main_Gate"]).evaluate(
        make_event(location_label="main gate")
    )
    assert len(alerts) == 1


def test_vehicle_in_restricted_zone_uses_configured_severity() -> None:
    alerts = make_engine(vehicle_zone_severity="high").evaluate(
        make_event(object_type="truck", location_label="warehouse")
    )

    assert len(alerts) == 1
    assert alerts[0].rule_id == RULE_VEHICLE_IN_RESTRICTED_ZONE
    assert alerts[0].severity == "high"


def test_loitering_rule_requires_threshold() -> None:
    repeated = make_event(
        event_type="object_repeated",
        attributes={"consecutive_frames": 3, "first_frame_number": 0,
                    "first_timestamp_seconds": 0.0},
    )
    below_threshold = make_event(
        event_type="object_repeated",
        attributes={"consecutive_frames": 2, "first_frame_number": 0,
                    "first_timestamp_seconds": 0.0},
    )

    alerts = make_engine().evaluate(repeated)
    assert [alert.rule_id for alert in alerts] == [RULE_LOITERING]
    assert alerts[0].severity == "medium"
    assert "does not identify the person" in alerts[0].message
    assert make_engine().evaluate(below_threshold) == []


def test_loitering_threshold_is_configurable() -> None:
    repeated = make_event(
        event_type="object_repeated",
        attributes={"consecutive_frames": 4, "first_frame_number": 0,
                    "first_timestamp_seconds": 0.0},
    )
    assert make_engine(loitering_min_consecutive_frames=5).evaluate(repeated) == []
    assert make_engine(loitering_min_consecutive_frames=4).evaluate(repeated)


def test_simulated_source_is_disclosed_in_alert_message() -> None:
    alerts = make_engine().evaluate(make_event(source_type="simulated"))
    assert "simulated observation" in alerts[0].message


def test_unknown_severity_falls_back_to_safe_default() -> None:
    engine = make_engine(person_zone_severity="urgent")
    assert engine.person_zone_severity == "high"
