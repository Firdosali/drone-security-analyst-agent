"""Schemas for the security analyst agent and video summaries."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

GenerationMode = Literal["llm", "template"]
EvidenceKind = Literal["event", "alert", "video", "frame", "telemetry", "rule", "summary"]


class AgentQueryRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    conversation_id: UUID | None = Field(
        default=None, description="Continue an existing conversation; omit to create one"
    )
    video_id: UUID | None = Field(
        default=None, description="Bind this turn to a specific video (patrol context)"
    )
    user_id: UUID | None = Field(
        default=None,
        description="Caller-supplied isolation key; conversation reads enforce it",
    )
    llm_mode: Literal["auto", "ollama", "template"] | None = Field(
        default=None, description="Override the configured LLM mode for this query"
    )


class EvidenceItem(BaseModel):
    kind: EvidenceKind
    id: str
    occurred_at: datetime | None = None
    description: str
    source_type: str | None = None
    simulated: bool | None = None
    video_id: UUID | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class AgentAnswer(BaseModel):
    conversation_id: UUID
    message_id: UUID
    answer: str
    generation_mode: GenerationMode
    llm_used: bool
    model: str | None = None
    llm_fallback_reason: str | None = None
    intent: str
    tools_used: list[str] = Field(default_factory=list)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    needs_clarification: bool = False
    context: dict[str, Any] = Field(default_factory=dict)


class AgentMessageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    conversation_id: UUID
    role: str
    content: str
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class AgentConversationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID | None = None
    title: str | None = None
    context: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime
    message_count: int | None = None


class AgentConversationDetail(AgentConversationRead):
    messages: list[AgentMessageRead] = Field(default_factory=list)


class AgentConversationCreate(BaseModel):
    title: str | None = Field(default=None, max_length=255)
    user_id: UUID | None = None
    video_id: UUID | None = None


class VideoSummaryRequest(BaseModel):
    start_time: datetime | None = None
    end_time: datetime | None = None


class VideoSummaryResponse(BaseModel):
    video_id: UUID
    filename: str
    title: str
    summary: str
    observation_mode: str | None = None
    fallback_reason: str | None = None
    source_types: list[str] = Field(default_factory=list)
    simulated: bool = False
    frame_count: int
    event_count: int
    alert_count: int
    object_counts: dict[str, int] = Field(default_factory=dict)
    first_event_at: datetime | None = None
    last_event_at: datetime | None = None
    telemetry_count: int = 0
    telemetry_coverage: str | None = None
    evidence: list[EvidenceItem] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    generated_by: str = "deterministic-summary"


class ActivitySummary(BaseModel):
    start_time: datetime
    end_time: datetime
    video_id: UUID | None = None
    event_count: int
    alert_count: int
    frame_count: int
    telemetry_count: int
    object_counts: dict[str, int] = Field(default_factory=dict)
    rule_counts: dict[str, int] = Field(default_factory=dict)
    source_counts: dict[str, int] = Field(default_factory=dict)
    simulated_only: bool = False
    text: str
    evidence: list[EvidenceItem] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
