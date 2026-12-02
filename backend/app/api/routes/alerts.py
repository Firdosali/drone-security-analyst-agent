"""Security alert retrieval and acknowledgement endpoints."""

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import AlertStatus, SecurityAlert, SecurityEvent, User
from app.db.session import get_db
from app.schemas.alert import AcknowledgeRequest, AlertRead
from app.schemas.common import Page, Pagination, build_page, pagination_params

router = APIRouter(prefix="/api/v1/alerts", tags=["alerts"])

DbSession = Annotated[Session, Depends(get_db)]
PaginationDep = Annotated[Pagination, Depends(pagination_params)]


def _apply_filters(
    stmt,
    *,
    status_filter: AlertStatus | None,
    severity: str | None,
    rule_id: str | None,
    video_id: uuid.UUID | None,
):
    if video_id is not None:
        stmt = stmt.join(SecurityEvent, SecurityAlert.event_id == SecurityEvent.id)
    if status_filter is not None:
        stmt = stmt.where(SecurityAlert.status == status_filter)
    if severity:
        stmt = stmt.where(SecurityAlert.severity == severity)
    if rule_id:
        stmt = stmt.where(SecurityAlert.rule_id == rule_id)
    if video_id is not None:
        stmt = stmt.where(SecurityEvent.video_id == video_id)
    return stmt


@router.get(
    "",
    response_model=Page[AlertRead],
    summary="List security alerts",
    description="Paginated alerts, newest first, filterable by status, severity, rule and video.",
)
def list_alerts(
    db: DbSession,
    pagination: PaginationDep,
    status_filter: Annotated[
        AlertStatus | None, Query(alias="status", description="open, acknowledged or resolved")
    ] = None,
    severity: Annotated[
        str | None, Query(pattern="^(low|medium|high|critical)$", description="Alert severity")
    ] = None,
    rule_id: Annotated[str | None, Query(max_length=100, description="Rule identifier")] = None,
    video_id: Annotated[uuid.UUID | None, Query(description="Restrict to one video")] = None,
) -> Page[AlertRead]:
    base = _apply_filters(
        select(SecurityAlert),
        status_filter=status_filter,
        severity=severity,
        rule_id=rule_id,
        video_id=video_id,
    )
    total = db.execute(select(func.count()).select_from(base.subquery())).scalar_one()
    alerts = (
        db.execute(
            base.order_by(SecurityAlert.created_at.desc())
            .offset(pagination.offset)
            .limit(pagination.page_size)
        )
        .scalars()
        .all()
    )
    items = [AlertRead.model_validate(alert) for alert in alerts]
    return build_page(items, int(total), pagination)


@router.get(
    "/{alert_id}",
    response_model=AlertRead,
    summary="Get an alert",
    responses={404: {"description": "Alert not found"}},
)
def get_alert(alert_id: uuid.UUID, db: DbSession) -> AlertRead:
    alert = db.get(SecurityAlert, alert_id)
    if alert is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alert not found")
    return AlertRead.model_validate(alert)


@router.post(
    "/{alert_id}/acknowledge",
    response_model=AlertRead,
    summary="Acknowledge an alert",
    description=(
        "Marks an open alert as acknowledged. Alerts are stateful; acknowledging an alert "
        "that is already acknowledged returns 409."
    ),
    responses={
        404: {"description": "Alert or acknowledging user not found"},
        409: {"description": "Alert is not open"},
    },
)
def acknowledge_alert(
    alert_id: uuid.UUID,
    db: DbSession,
    body: Annotated[AcknowledgeRequest | None, Body()] = None,
) -> AlertRead:
    alert = db.get(SecurityAlert, alert_id)
    if alert is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alert not found")
    if alert.status != AlertStatus.open:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Alert is already {alert.status.value}",
        )

    acknowledged_by = body.acknowledged_by if body else None
    if acknowledged_by is not None and db.get(User, acknowledged_by) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Acknowledging user not found"
        )

    alert.status = AlertStatus.acknowledged
    alert.acknowledged_by = acknowledged_by
    alert.acknowledged_at = datetime.now(UTC)
    db.commit()
    db.refresh(alert)
    return AlertRead.model_validate(alert)
