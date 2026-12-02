from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class EventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    video_id: UUID | None = None
    frame_id: UUID | None = None
    event_type: str
    object_type: str | None = None
    description: str
    confidence: float | None = None
    occurred_at: datetime
    location_label: str | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)
    source_type: str | None = None
    created_at: datetime
