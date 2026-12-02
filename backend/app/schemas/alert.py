from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class AlertRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    event_id: UUID | None = None
    severity: str
    rule_id: str
    title: str
    message: str
    status: str
    acknowledged_by: UUID | None = None
    acknowledged_at: datetime | None = None
    created_at: datetime


class AcknowledgeRequest(BaseModel):
    acknowledged_by: UUID | None = Field(
        default=None,
        description="Optional user ID recording who acknowledged the alert.",
    )
