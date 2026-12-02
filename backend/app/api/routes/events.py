"""Security event search and retrieval endpoints."""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import SecurityEvent
from app.db.session import get_db
from app.schemas.common import Page, Pagination, build_page, pagination_params
from app.schemas.event import EventRead

router = APIRouter(prefix="/api/v1/events", tags=["events"])

DbSession = Annotated[Session, Depends(get_db)]
PaginationDep = Annotated[Pagination, Depends(pagination_params)]


@router.get(
    "",
    response_model=Page[EventRead],
    summary="Search security events",
    description=(
        "Search generated events by time range, video, object category, event type, "
        "observation source (`florence2` or `simulated`) and scene location label. "
        "Results are newest first."
    ),
    responses={422: {"description": "Invalid time range"}},
)
def search_events(
    db: DbSession,
    pagination: PaginationDep,
    start_time: Annotated[
        datetime | None, Query(description="Only events at or after this UTC timestamp")
    ] = None,
    end_time: Annotated[
        datetime | None, Query(description="Only events at or before this UTC timestamp")
    ] = None,
    object_type: Annotated[
        str | None, Query(max_length=80, description="e.g. person, car, truck")
    ] = None,
    event_type: Annotated[
        str | None,
        Query(max_length=80, description="e.g. object_detected, object_repeated"),
    ] = None,
    video_id: Annotated[uuid.UUID | None, Query(description="Restrict to one video")] = None,
    source: Annotated[
        str | None, Query(pattern="^(florence2|simulated)$", description="Observation source")
    ] = None,
    location_label: Annotated[
        str | None,
        Query(max_length=255, description="Only events with this scene label"),
    ] = None,
) -> Page[EventRead]:
    if start_time and end_time and start_time > end_time:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="start_time must be earlier than or equal to end_time",
        )

    filters = []
    if start_time:
        filters.append(SecurityEvent.occurred_at >= start_time)
    if end_time:
        filters.append(SecurityEvent.occurred_at <= end_time)
    if object_type:
        filters.append(SecurityEvent.object_type == object_type)
    if event_type:
        filters.append(SecurityEvent.event_type == event_type)
    if video_id:
        filters.append(SecurityEvent.video_id == video_id)
    if source:
        filters.append(SecurityEvent.attributes.op("->>")("source_type") == source)
    if location_label:
        filters.append(
            func.lower(SecurityEvent.location_label) == location_label.strip().lower()
        )

    total = db.execute(select(func.count(SecurityEvent.id)).where(*filters)).scalar_one()
    events = (
        db.execute(
            select(SecurityEvent)
            .where(*filters)
            .order_by(SecurityEvent.occurred_at.desc(), SecurityEvent.created_at.desc())
            .offset(pagination.offset)
            .limit(pagination.page_size)
        )
        .scalars()
        .all()
    )
    items = [EventRead.model_validate(event) for event in events]
    return build_page(items, int(total), pagination)


@router.get(
    "/{event_id}",
    response_model=EventRead,
    summary="Get a security event",
    responses={404: {"description": "Event not found"}},
)
def get_event(event_id: uuid.UUID, db: DbSession) -> EventRead:
    event = db.get(SecurityEvent, event_id)
    if event is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found")
    return EventRead.model_validate(event)
