"""Deterministic, explainable security rules over generated events."""

import logging
from collections.abc import Sequence
from dataclasses import dataclass

from app.services.event_builder import EventDraft
from app.services.observations import PERSON, is_vehicle, normalize_label

logger = logging.getLogger(__name__)

VALID_SEVERITIES = frozenset({"low", "medium", "high", "critical"})

RULE_PERSON_IN_RESTRICTED_ZONE = "RESTRICTED_ZONE_PERSON"
RULE_VEHICLE_IN_RESTRICTED_ZONE = "RESTRICTED_ZONE_VEHICLE"
RULE_LOITERING = "LOITERING_PERSON"

# Human-readable explainability for the agent. These describe the deterministic
# rules above; they never add facts that are not in the stored alert/event.
RULE_CATALOG: dict[str, dict[str, str]] = {
    RULE_PERSON_IN_RESTRICTED_ZONE: {
        "name": "Person in restricted zone",
        "trigger": (
            "A person object_detected event whose location label matches a configured "
            "restricted zone."
        ),
        "explanation": (
            "The video pipeline labelled the scene with an operator-supplied location "
            "label. When that label matches an entry in RESTRICTED_ZONES and a person was "
            "detected in that frame, this rule raises an alert. It does not identify the "
            "person, and it cannot tell whether they were authorised to be there."
        ),
    },
    RULE_VEHICLE_IN_RESTRICTED_ZONE: {
        "name": "Vehicle in restricted zone",
        "trigger": (
            "A vehicle object_detected event (car, truck, bus, van, motorcycle or "
            "bicycle) whose location label matches a configured restricted zone."
        ),
        "explanation": (
            "Vehicle categories are mapped from detections using the same operator "
            "location label as the person rule. A vehicle detected in a restricted zone "
            "raises an alert with the configured vehicle severity."
        ),
    },
    RULE_LOITERING: {
        "name": "Possible loitering",
        "trigger": (
            "A person visible in at least LOITERING_MIN_CONSECUTIVE_FRAMES consecutive "
            "sampled frames, recorded as an object_repeated event."
        ),
        "explanation": (
            "The event builder emits one object_repeated event when the same object "
            "category persists across consecutive sampled frames without a gap, location "
            "change or meaningful movement. Reaching the configured threshold raises this "
            "alert. It indicates repeated visible presence only; it does not identify "
            "the person and is not identity recognition or intent detection."
        ),
    },
}


@dataclass(slots=True)
class AlertDraft:
    rule_id: str
    severity: str
    title: str
    message: str
    event: EventDraft


class SecurityRulesEngine:
    """Evaluate event drafts and explain which rule fired and why."""

    def __init__(
        self,
        *,
        restricted_zones: Sequence[str] = (),
        person_zone_severity: str = "high",
        vehicle_zone_severity: str = "medium",
        loitering_min_consecutive_frames: int = 3,
    ) -> None:
        self._zones = {normalize_label(zone): zone.strip() for zone in restricted_zones}
        self.person_zone_severity = self._severity(person_zone_severity, "high")
        self.vehicle_zone_severity = self._severity(vehicle_zone_severity, "medium")
        self.loitering_min_consecutive_frames = max(2, loitering_min_consecutive_frames)

    @staticmethod
    def _severity(value: str, fallback: str) -> str:
        normalized = value.strip().lower()
        if normalized not in VALID_SEVERITIES:
            logger.warning("Unknown severity %r; using %r", value, fallback)
            return fallback
        return normalized

    def restricted_zone(self, location_label: str | None) -> str | None:
        """Return the configured zone label when `location_label` matches one."""
        if not location_label:
            return None
        return self._zones.get(normalize_label(location_label))

    def evaluate(self, event: EventDraft) -> list[AlertDraft]:
        alerts: list[AlertDraft] = []
        zone = self.restricted_zone(event.location_label)

        if event.event_type == "object_detected" and zone is not None:
            if event.object_type == PERSON:
                alerts.append(
                    self._zone_alert(
                        event,
                        zone=zone,
                        rule_id=RULE_PERSON_IN_RESTRICTED_ZONE,
                        severity=self.person_zone_severity,
                        title=f"Person detected in restricted zone: {zone}",
                        subject="person",
                    )
                )
            elif is_vehicle(event.object_type):
                alerts.append(
                    self._zone_alert(
                        event,
                        zone=zone,
                        rule_id=RULE_VEHICLE_IN_RESTRICTED_ZONE,
                        severity=self.vehicle_zone_severity,
                        title=f"Vehicle detected in restricted zone: {zone}",
                        subject=event.object_type,
                    )
                )

        if (
            event.event_type == "object_repeated"
            and event.object_type == PERSON
            and int(event.attributes.get("consecutive_frames", 0))
            >= self.loitering_min_consecutive_frames
        ):
            alerts.append(self._loitering_alert(event))

        return alerts

    def _zone_alert(
        self,
        event: EventDraft,
        *,
        zone: str,
        rule_id: str,
        severity: str,
        title: str,
        subject: str,
    ) -> AlertDraft:
        return AlertDraft(
            rule_id=rule_id,
            severity=severity,
            title=title,
            message=(
                f"Rule {rule_id} fired: {self._source_text(event)} {subject} "
                f"was detected in the configured restricted zone '{zone}' at video time "
                f"{event.timestamp_seconds:.2f}s (frame {event.frame_number})."
            ),
            event=event,
        )

    def _loitering_alert(self, event: EventDraft) -> AlertDraft:
        frames = int(event.attributes.get("consecutive_frames", 0))
        first_frame = event.attributes.get("first_frame_number", event.frame_number)
        first_timestamp = float(
            event.attributes.get("first_timestamp_seconds", event.timestamp_seconds)
        )
        place = f" near '{event.location_label}'" if event.location_label else ""
        return AlertDraft(
            rule_id=RULE_LOITERING,
            severity="medium",
            title="Possible loitering detected",
            message=(
                f"Rule {RULE_LOITERING} fired: {self._source_text(event)} person was visible "
                f"in {frames} consecutive sampled frames{place} (frames {first_frame}-"
                f"{event.frame_number}, video time {first_timestamp:.2f}s-"
                f"{event.timestamp_seconds:.2f}s). This indicates repeated presence only; "
                "it does not identify the person."
            ),
            event=event,
        )

    @staticmethod
    def _source_text(event: EventDraft) -> str:
        if event.source_type == "simulated":
            return "a simulated observation indicated that a"
        return "a Florence-2 observation indicated that a"
