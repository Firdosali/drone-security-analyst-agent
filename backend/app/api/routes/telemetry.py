"""Telemetry upload, replay and query endpoints."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import get_db
from app.schemas.common import Page, Pagination, build_page, pagination_params
from app.schemas.telemetry import (
    TelemetryIngestResponse,
    TelemetryRead,
    TelemetryReplayRequest,
    TelemetryReplayResponse,
)
from app.services.telemetry import (
    TelemetryFormatError,
    ingest_bytes,
    query_telemetry,
    replay_telemetry,
)

router = APIRouter(prefix="/api/v1/telemetry", tags=["telemetry"])

DbSession = Annotated[Session, Depends(get_db)]
PaginationDep = Annotated[Pagination, Depends(pagination_params)]


@router.post(
    "/upload",
    response_model=TelemetryIngestResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload CSV or JSON telemetry",
    description=(
        "Accepts a CSV file or a JSON file (an array, a single object or "
        "`{\"records\": [...]}`). Every record is validated with Pydantic, timestamps "
        "are normalised to UTC, and malformed rows are rejected with a reason instead "
        "of failing the upload. Records that duplicate a stored sample from the same "
        "drone within the duplicate window are skipped."
    ),
    responses={
        400: {"description": "Empty upload"},
        413: {"description": "Upload exceeds the telemetry size limit"},
        415: {"description": "Unsupported telemetry file type"},
        422: {"description": "The file could not be parsed"},
    },
)
async def upload_telemetry(
    db: DbSession,
    file: Annotated[UploadFile, File(description="CSV or JSON telemetry file")],
) -> TelemetryIngestResponse:
    filename = (file.filename or "telemetry.csv").lower()
    allowed = (".csv", ".json")
    if not filename.endswith(allowed):
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Telemetry uploads must be .csv or .json files",
        )

    data = await file.read(settings.telemetry_max_upload_bytes + 1)
    await file.close()
    if not data.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Telemetry file is empty"
        )
    if len(data) > settings.telemetry_max_upload_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=(
                "Telemetry file exceeds the limit of "
                f"{settings.telemetry_max_upload_bytes} bytes"
            ),
        )

    try:
        return ingest_bytes(
            db, data, filename=file.filename, content_type=file.content_type
        )
    except TelemetryFormatError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc


@router.post(
    "/replay",
    response_model=TelemetryReplayResponse,
    summary="Replay stored historical telemetry",
    description=(
        "Returns already-stored telemetry records in chronological order for the given "
        "window, without generating or interpolating any samples. Optional filters: "
        "drone_id, start_time, end_time and limit."
    ),
    responses={422: {"description": "Invalid time range"}},
)
def replay(body: TelemetryReplayRequest, db: DbSession) -> TelemetryReplayResponse:
    return replay_telemetry(db, body)


@router.get(
    "",
    response_model=Page[TelemetryRead],
    summary="Query telemetry",
    description=(
        "Paginated telemetry records, newest first, filterable by drone and UTC time "
        "window. Records are returned exactly as stored; nothing is interpolated."
    ),
    responses={422: {"description": "Invalid time range"}},
)
def list_telemetry(
    db: DbSession,
    pagination: PaginationDep,
    drone_id: Annotated[
        str | None, Query(max_length=100, description="Filter by drone identifier")
    ] = None,
    start_time: Annotated[
        datetime | None, Query(description="Only records at or after this UTC timestamp")
    ] = None,
    end_time: Annotated[
        datetime | None, Query(description="Only records at or before this UTC timestamp")
    ] = None,
) -> Page[TelemetryRead]:
    if start_time and end_time and start_time > end_time:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="start_time must be earlier than or equal to end_time",
        )
    rows, total = query_telemetry(
        db,
        drone_id=drone_id,
        start_time=start_time,
        end_time=end_time,
        limit=pagination.page_size,
        offset=pagination.offset,
    )
    items = [TelemetryRead.from_record(row) for row in rows]
    return build_page(items, total, pagination)
