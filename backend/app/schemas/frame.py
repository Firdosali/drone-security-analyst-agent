from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class FrameRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    video_id: UUID
    frame_number: int
    timestamp_utc: datetime
    video_timestamp_seconds: float
    image_path: str
    width: int | None = None
    height: int | None = None
    created_at: datetime


class FrameSearchRequest(BaseModel):
    embedding: list[float] = Field(
        min_length=384,
        max_length=384,
        description="Precomputed 384-dimension embedding (e.g. CLIP/SentenceTransformers).",
    )
    limit: int = Field(default=20, ge=1, le=100)


class FrameMatchRead(BaseModel):
    frame: FrameRead
    distance: float


class FrameSearchResponse(BaseModel):
    total_indexed_frames: int
    matches: list[FrameMatchRead]
