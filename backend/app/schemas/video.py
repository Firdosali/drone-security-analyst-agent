from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class VideoRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    filename: str
    storage_path: str
    source_type: str
    status: str
    started_at: datetime | None = None
    ended_at: datetime | None = None
    duration_seconds: float | None = None
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class ProcessingJobRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    status: str
    progress_percent: int
    error_message: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None


class VideoDetail(VideoRead):
    frame_count: int = 0
    event_count: int = 0
    alert_count: int = 0
    latest_job: ProcessingJobRead | None = None


class PipelineSummaryRead(BaseModel):
    job_id: UUID
    job_status: str
    requested_mode: str
    observation_mode: str
    fallback_reason: str | None = None
    duration_seconds: float | None = None
    frame_count: int
    event_count: int
    alert_count: int
    manifest_path: str | None = None
    model_info: dict[str, Any] = Field(default_factory=dict)
    processing_seconds: float


class VideoUploadResponse(BaseModel):
    video: VideoDetail
    processing: PipelineSummaryRead
