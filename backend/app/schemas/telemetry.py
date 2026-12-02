"""Telemetry ingestion, query and replay schemas."""

import json
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import (
    AliasChoices,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

FlightStatus = Literal[
    "idle", "armed", "in_flight", "hovering", "returning", "landing", "landed", "error", "unknown"
]
CameraStatus = Literal["ok", "degraded", "unavailable", "unknown"]
GpsStatus = Literal["ok", "degraded", "no_fix", "unknown"]


def normalize_timestamp(value: datetime) -> datetime:
    """Return a timezone-aware UTC datetime; naive input is interpreted as UTC."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class TelemetryIn(BaseModel):
    """One validated telemetry sample.

    `payload` carries the identifiers and status fields that the existing
    TelemetryRecord table stores in its JSON column, so no schema migration is
    needed.
    """

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    drone_id: str = Field(
        min_length=1,
        max_length=100,
        validation_alias=AliasChoices("drone_id", "droneId", "drone"),
    )
    recorded_at: datetime = Field(
        validation_alias=AliasChoices("recorded_at", "timestamp", "time", "ts")
    )
    latitude: float | None = Field(
        default=None, ge=-90, le=90, validation_alias=AliasChoices("latitude", "lat")
    )
    longitude: float | None = Field(
        default=None,
        ge=-180,
        le=180,
        validation_alias=AliasChoices("longitude", "lon", "lng"),
    )
    altitude_m: float | None = Field(
        default=None,
        ge=-100,
        le=10000,
        validation_alias=AliasChoices("altitude_m", "altitude", "alt"),
    )
    speed_mps: float | None = Field(
        default=None,
        ge=0,
        le=120,
        validation_alias=AliasChoices("speed_mps", "speed"),
    )
    heading_deg: float | None = Field(
        default=None,
        ge=0,
        lt=360,
        validation_alias=AliasChoices("heading_deg", "heading", "heading_degrees"),
    )
    battery_percent: float | None = Field(
        default=None,
        ge=0,
        le=100,
        validation_alias=AliasChoices("battery_percent", "battery", "battery_pct"),
    )
    flight_status: FlightStatus | None = Field(
        default=None, validation_alias=AliasChoices("flight_status", "status")
    )
    camera_status: CameraStatus | None = None
    gps_status: GpsStatus | None = None
    simulated: bool = False
    location_label: str | None = Field(default=None, max_length=255)

    @field_validator("recorded_at", mode="after")
    @classmethod
    def _utc(cls, value: datetime) -> datetime:
        return normalize_timestamp(value)

    @field_validator("drone_id", mode="before")
    @classmethod
    def _clean_drone_id(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("flight_status", "camera_status", "gps_status", mode="before")
    @classmethod
    def _normalize_status(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().lower().replace(" ", "_").replace("-", "_")
        return value

    @model_validator(mode="after")
    def _coordinates_pair(self) -> "TelemetryIn":
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("latitude and longitude must be provided together")
        return self

    @property
    def payload_fields(self) -> dict[str, Any]:
        """Non-column fields persisted in `telemetry_records.payload`."""
        data: dict[str, Any] = {
            "heading_deg": self.heading_deg,
            "flight_status": self.flight_status,
            "camera_status": self.camera_status,
            "gps_status": self.gps_status,
            "simulated": self.simulated,
        }
        if self.location_label:
            data["location_label"] = self.location_label
        for key, value in self.model_extra.items() if self.model_extra else []:
            data.setdefault(key, value)
        return {key: value for key, value in data.items() if value is not None}


class TelemetryRead(BaseModel):
    id: UUID
    drone_id: str
    recorded_at: datetime
    latitude: float | None = None
    longitude: float | None = None
    altitude_m: float | None = None
    speed_mps: float | None = None
    heading_deg: float | None = None
    battery_percent: float | None = None
    flight_status: str | None = None
    camera_status: str | None = None
    gps_status: str | None = None
    simulated: bool = False
    location_label: str | None = None
    created_at: datetime

    @classmethod
    def from_record(cls, record: Any) -> "TelemetryRead":
        payload = record.payload or {}
        return cls(
            id=record.id,
            drone_id=record.drone_id,
            recorded_at=record.recorded_at,
            latitude=record.latitude,
            longitude=record.longitude,
            altitude_m=record.altitude_m,
            speed_mps=record.speed_mps,
            heading_deg=payload.get("heading_deg"),
            battery_percent=record.battery_percent,
            flight_status=payload.get("flight_status"),
            camera_status=payload.get("camera_status"),
            gps_status=payload.get("gps_status"),
            simulated=bool(payload.get("simulated", False)),
            location_label=payload.get("location_label"),
            created_at=record.created_at,
        )


class TelemetryRejection(BaseModel):
    row: int = Field(description="1-based record index in the uploaded source")
    reason: str


class TelemetryIngestResponse(BaseModel):
    source_format: Literal["csv", "json", "mqtt"]
    received: int
    accepted: int
    duplicates: int
    rejected: int
    all_simulated: bool
    records: list[TelemetryRead] = Field(default_factory=list)
    rejections: list[TelemetryRejection] = Field(default_factory=list)


class TelemetryReplayRequest(BaseModel):
    """Replay already-stored historical telemetry in chronological order."""

    drone_id: str | None = Field(default=None, max_length=100)
    start_time: datetime | None = None
    end_time: datetime | None = None
    limit: int = Field(default=500, ge=1, le=5000)

    @field_validator("start_time", "end_time", mode="after")
    @classmethod
    def _utc(cls, value: datetime | None) -> datetime | None:
        return normalize_timestamp(value) if value is not None else None

    @model_validator(mode="after")
    def _range(self) -> "TelemetryReplayRequest":
        if self.start_time and self.end_time and self.start_time > self.end_time:
            raise ValueError("start_time must be earlier than or equal to end_time")
        return self


class TelemetryReplayResponse(BaseModel):
    count: int
    drone_id: str | None = None
    first_recorded_at: datetime | None = None
    last_recorded_at: datetime | None = None
    all_simulated: bool
    records: list[TelemetryRead]


class TelemetryCorrelationRead(BaseModel):
    event_id: UUID
    event_occurred_at: datetime
    matched: bool
    tolerance_seconds: float
    delta_seconds: float | None = None
    match_basis: str
    telemetry: TelemetryRead | None = None


def telemetry_json_default(value: Any) -> str:
    return json.dumps(value, default=str)
