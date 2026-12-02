"""Frame observation data structures and deterministic demo provider."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

PERSON = "person"
OTHER = "other"

VEHICLE_TYPES = frozenset({"car", "truck", "bus", "motorcycle", "bicycle", "van"})

_CATEGORY_ALIASES = {
    "person": PERSON,
    "people": PERSON,
    "pedestrian": PERSON,
    "man": PERSON,
    "woman": PERSON,
    "car": "car",
    "automobile": "car",
    "sedan": "car",
    "suv": "car",
    "pickup truck": "truck",
    "truck": "truck",
    "lorry": "truck",
    "bus": "bus",
    "van": "van",
    "minivan": "van",
    "motorcycle": "motorcycle",
    "motorbike": "motorcycle",
    "bicycle": "bicycle",
    "bike": "bicycle",
}


def normalize_label(label: str | None) -> str:
    """Normalize free-form labels for comparison (case, `_`/`-` and spacing)."""
    if not label:
        return ""
    return " ".join(label.strip().lower().replace("_", " ").replace("-", " ").split())


def categorize_object(raw_label: str) -> str:
    """Map a model label onto a small, stable set of security categories."""
    return _CATEGORY_ALIASES.get(normalize_label(raw_label), OTHER)


def is_vehicle(category: str) -> bool:
    return category in VEHICLE_TYPES


@dataclass(slots=True)
class Observation:
    """A single object observed in one sampled frame."""

    object_type: str
    raw_label: str
    description: str
    provider: str
    frame_number: int
    timestamp_seconds: float
    confidence: float | None = None
    bbox: list[float] | None = None
    location_label: str | None = None
    attributes: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class FrameAnalysis:
    """Result of analyzing one sampled frame."""

    provider: str
    observations: list[Observation] = field(default_factory=list)
    caption: str | None = None
    model_info: dict[str, Any] = field(default_factory=dict)


@runtime_checkable
class ObservationProvider(Protocol):
    name: str

    def analyze(
        self,
        image_path: str | Path,
        *,
        frame_number: int,
        timestamp_seconds: float,
        location_label: str | None = None,
    ) -> FrameAnalysis: ...


class SimulatedObservationProvider:
    """Deterministic, clearly-labelled stand-in for real vision inference.

    The pattern is intentionally simple and reproducible: people are visible in
    streaks of three sampled frames (useful for loitering rules), a car crosses
    the parking area, and a truck appears in a configured zone every seventh
    frame. No confidence scores or bounding boxes are invented.
    """

    name = "simulated"

    def __init__(
        self,
        *,
        restricted_zones: Sequence[str] = (),
        location_label: str | None = None,
    ) -> None:
        self._zones = tuple(zone.strip() for zone in restricted_zones if zone.strip())
        self._location_label = location_label

    def _zone_for(self, block_index: int) -> str | None:
        if self._location_label:
            return self._location_label
        if not self._zones:
            return None
        return self._zones[block_index % len(self._zones)]

    def _observation(
        self,
        raw_label: str,
        *,
        frame_number: int,
        timestamp_seconds: float,
        location_label: str | None,
    ) -> Observation:
        category = categorize_object(raw_label)
        return Observation(
            object_type=category,
            raw_label=raw_label,
            description=f"[simulated] {raw_label} visible near {location_label or 'unknown area'}",
            provider=self.name,
            frame_number=frame_number,
            timestamp_seconds=timestamp_seconds,
            confidence=None,
            bbox=None,
            location_label=location_label,
            attributes={"simulated": True, "pattern": "demo-v1"},
        )

    def analyze(
        self,
        image_path: str | Path,
        *,
        frame_number: int,
        timestamp_seconds: float,
        location_label: str | None = None,
    ) -> FrameAnalysis:
        zone = location_label or self._zone_for(frame_number // 5)
        observations: list[Observation] = []

        if frame_number % 5 <= 2:
            observations.append(
                self._observation(
                    "person",
                    frame_number=frame_number,
                    timestamp_seconds=timestamp_seconds,
                    location_label=zone,
                )
            )
        if frame_number % 4 == 3:
            observations.append(
                self._observation(
                    "car",
                    frame_number=frame_number,
                    timestamp_seconds=timestamp_seconds,
                    location_label=location_label or "parking area",
                )
            )
        if frame_number % 7 == 6:
            observations.append(
                self._observation(
                    "truck",
                    frame_number=frame_number,
                    timestamp_seconds=timestamp_seconds,
                    location_label=zone,
                )
            )
        if frame_number % 6 == 5:
            observations.append(
                self._observation(
                    "bicycle",
                    frame_number=frame_number,
                    timestamp_seconds=timestamp_seconds,
                    location_label=location_label or "loading dock",
                )
            )

        return FrameAnalysis(
            provider=self.name,
            observations=observations,
            caption=f"[simulated] demo frame with {len(observations)} synthetic object(s)",
            model_info={
                "provider": self.name,
                "simulated": True,
                "source_file": Path(image_path).name,
            },
        )
