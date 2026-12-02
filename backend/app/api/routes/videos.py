"""Video ingestion, processing and retrieval endpoints."""

import logging
import mimetypes
import uuid
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.models import Frame, ProcessingJob, SecurityAlert, SecurityEvent, Video
from app.db.session import get_db
from app.schemas.agent import VideoSummaryResponse
from app.schemas.common import Page, Pagination, build_page, pagination_params
from app.schemas.frame import FrameRead
from app.schemas.video import (
    PipelineSummaryRead,
    ProcessingJobRead,
    VideoDetail,
    VideoRead,
    VideoUploadResponse,
)
from app.services.agent_tools import build_video_summary
from app.services.frame_extraction import InvalidVideoError, probe_video
from app.services.pipeline import PipelineSummary, VideoPipelineError, run_video_pipeline
from app.services.telemetry import assign_drone_to_video

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/videos", tags=["videos"])

DbSession = Annotated[Session, Depends(get_db)]
PaginationDep = Annotated[Pagination, Depends(pagination_params)]


def _video_detail(db: Session, video: Video) -> VideoDetail:
    frame_count = db.execute(
        select(func.count(Frame.id)).where(Frame.video_id == video.id)
    ).scalar_one()
    event_count = db.execute(
        select(func.count(SecurityEvent.id)).where(SecurityEvent.video_id == video.id)
    ).scalar_one()
    alert_count = db.execute(
        select(func.count(SecurityAlert.id))
        .join(SecurityEvent, SecurityAlert.event_id == SecurityEvent.id)
        .where(SecurityEvent.video_id == video.id)
    ).scalar_one()
    latest_job = db.execute(
        select(ProcessingJob)
        .where(ProcessingJob.video_id == video.id)
        .order_by(ProcessingJob.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()

    return VideoDetail(
        **VideoRead.model_validate(video).model_dump(),
        frame_count=int(frame_count),
        event_count=int(event_count),
        alert_count=int(alert_count),
        latest_job=ProcessingJobRead.model_validate(latest_job) if latest_job else None,
    )


def _summary_response(summary: PipelineSummary) -> PipelineSummaryRead:
    return PipelineSummaryRead(
        job_id=summary.job_id,
        job_status=summary.job_status,
        requested_mode=summary.requested_mode,
        observation_mode=summary.observation_mode,
        fallback_reason=summary.fallback_reason,
        duration_seconds=summary.duration_seconds,
        frame_count=summary.frame_count,
        event_count=summary.event_count,
        alert_count=summary.alert_count,
        manifest_path=summary.manifest_path,
        model_info=summary.model_info,
        processing_seconds=summary.processing_seconds,
    )


def _save_upload(file: UploadFile, suffix: str) -> tuple[uuid.UUID, Path, int, str]:
    """Stream an upload to disk in bounded chunks and return its metadata."""
    content_type = file.content_type or "application/octet-stream"
    video_id = uuid.uuid4()
    video_dir = Path(settings.video_storage_dir).resolve()
    video_dir.mkdir(parents=True, exist_ok=True)
    target = video_dir / f"{video_id}{suffix}"
    max_bytes = settings.max_upload_size_bytes
    chunk_size = max(64 * 1024, settings.upload_chunk_size_bytes)
    received = 0

    try:
        with target.open("wb") as sink:
            while chunk := file.file.read(chunk_size):
                received += len(chunk)
                if received > max_bytes:
                    raise HTTPException(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        detail=f"Video exceeds the upload limit of {max_bytes} bytes",
                    )
                sink.write(chunk)
    except HTTPException:
        target.unlink(missing_ok=True)
        raise
    except OSError as exc:
        target.unlink(missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Could not store uploaded video: {exc}",
        ) from exc

    if received == 0:
        target.unlink(missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded file is empty"
        )
    return video_id, target, received, content_type


@router.post(
    "",
    response_model=VideoUploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload and process a video",
    description=(
        "Accepts MP4, MOV, MKV, AVI or WEBM, stores the file locally, samples frames "
        "with PyAV and runs the configured observation provider. In `demo` mode a "
        "deterministic simulated provider is used and every observation is marked as "
        "simulated. In `auto` mode Florence-2 is used only when torch/transformers are "
        "installed; otherwise the response reports the fallback reason."
    ),
    responses={
        400: {"description": "Empty upload"},
        413: {"description": "Upload exceeds size limit"},
        415: {"description": "Unsupported video format"},
        422: {"description": "Corrupt video or processing failure"},
    },
)
def upload_video(
    db: DbSession,
    file: Annotated[UploadFile, File(description="Video file to ingest and analyze")],
    interval_seconds: Annotated[
        float | None,
        Query(gt=0, le=600, description="Frame sampling interval in seconds (default 2.0)"),
    ] = None,
    max_frames: Annotated[
        int | None,
        Query(ge=1, le=5000, description="Maximum sampled frames to keep"),
    ] = None,
    vision_mode: Annotated[
        Literal["auto", "florence2", "demo"] | None,
        Query(description="Observation provider: auto, florence2 or demo"),
    ] = None,
    location_label: Annotated[
        str | None,
        Query(
            max_length=255,
            description="Operator-supplied scene label (e.g. 'main gate') used by zone rules",
        ),
    ] = None,
    drone_id: Annotated[
        str | None,
        Query(
            max_length=100,
            description=(
                "Operator-supplied drone identifier recorded with the video so "
                "telemetry can be correlated by drone and timestamp"
            ),
        ),
    ] = None,
) -> VideoUploadResponse:
    filename = Path(file.filename or "upload").name
    suffix = Path(filename).suffix.lower()
    if suffix not in settings.allowed_extensions:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=(
                f"Unsupported video format '{suffix or 'unknown'}'. "
                f"Allowed extensions: {', '.join(sorted(settings.allowed_extensions))}"
            ),
        )

    video_id, target, size_bytes, content_type = _save_upload(file, suffix)
    try:
        probe_video(target)
    except InvalidVideoError as exc:
        target.unlink(missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Uploaded file is not a readable video: {exc}",
        ) from exc

    video = Video(
        id=video_id,
        filename=filename,
        storage_path=str(target),
        source_type="upload",
        status="uploaded",
        metadata_json={"content_type": content_type, "size_bytes": size_bytes},
    )
    assign_drone_to_video(video, drone_id)
    db.add(video)
    db.commit()

    try:
        probe = probe_video(target)
        logger.info(
            "Stored upload %s (%s, %.1f s, %sx%s)",
            video.id,
            video.filename,
            probe.duration_seconds or 0,
            probe.width,
            probe.height,
        )
        summary = run_video_pipeline(
            db,
            video,
            interval_seconds=interval_seconds,
            max_frames=max_frames,
            vision_mode=vision_mode,
            location_label=location_label,
        )
    except VideoPipelineError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"message": str(exc), "video_id": str(video.id)},
        ) from exc
    finally:
        file.file.close()

    db.refresh(video)
    return VideoUploadResponse(
        video=_video_detail(db, video), processing=_summary_response(summary)
    )


@router.get(
    "",
    response_model=Page[VideoRead],
    summary="List processed videos",
    description="Paginated list of videos, newest first. Filter by processing status.",
)
def list_videos(
    db: DbSession,
    pagination: PaginationDep,
    status_filter: Annotated[
        str | None, Query(alias="status", max_length=24, description="Processing status")
    ] = None,
) -> Page[VideoRead]:
    filters = []
    if status_filter:
        filters.append(Video.status == status_filter)

    total = db.execute(select(func.count(Video.id)).where(*filters)).scalar_one()
    videos = (
        db.execute(
            select(Video)
            .where(*filters)
            .order_by(Video.created_at.desc())
            .offset(pagination.offset)
            .limit(pagination.page_size)
        )
        .scalars()
        .all()
    )
    items = [VideoRead.model_validate(video) for video in videos]
    return build_page(items, int(total), pagination)


@router.get(
    "/{video_id}",
    response_model=VideoDetail,
    summary="Get video details",
    responses={404: {"description": "Video not found"}},
)
def get_video(video_id: uuid.UUID, db: DbSession) -> VideoDetail:
    video = db.get(Video, video_id)
    if video is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Video not found")
    return _video_detail(db, video)


@router.get(
    "/{video_id}/media",
    response_class=FileResponse,
    summary="Stream the stored video file",
    description=(
        "Serves the original uploaded video for in-dashboard playback. The path is "
        "read from the stored video record; no caller-supplied paths are accepted."
    ),
    responses={404: {"description": "Video or media file not found"}},
)
def get_video_media(video_id: uuid.UUID, db: DbSession) -> FileResponse:
    video = db.get(Video, video_id)
    if video is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Video not found")
    path = Path(video.storage_path)
    if not path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Video file is no longer available on disk",
        )
    media_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    return FileResponse(path, media_type=media_type, filename=video.filename)


@router.get(
    "/{video_id}/summary",
    response_model=VideoSummaryResponse,
    summary="Summarise stored activity for one video",
    description=(
        "Builds a deterministic patrol summary from the stored frames, events, alerts "
        "and telemetry for this video. Every statement is backed by a record ID; "
        "simulated observations and missing telemetry are called out explicitly."
    ),
    responses={404: {"description": "Video not found"}},
)
def get_video_summary(
    video_id: uuid.UUID,
    db: DbSession,
    start_time: Annotated[
        datetime | None, Query(description="Optional window start (UTC)")
    ] = None,
    end_time: Annotated[
        datetime | None, Query(description="Optional window end (UTC)")
    ] = None,
) -> VideoSummaryResponse:
    video = db.get(Video, video_id)
    if video is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Video not found")
    if start_time and end_time and start_time > end_time:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="start_time must be earlier than or equal to end_time",
        )
    return build_video_summary(db, video, start_time=start_time, end_time=end_time)


@router.get(
    "/{video_id}/frames",
    response_model=Page[FrameRead],
    summary="List extracted frames",
    responses={404: {"description": "Video not found"}},
)
def list_video_frames(
    video_id: uuid.UUID,
    db: DbSession,
    pagination: PaginationDep,
) -> Page[FrameRead]:
    if db.get(Video, video_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Video not found")

    total = db.execute(
        select(func.count(Frame.id)).where(Frame.video_id == video_id)
    ).scalar_one()
    frames = (
        db.execute(
            select(Frame)
            .where(Frame.video_id == video_id)
            .order_by(Frame.frame_number)
            .offset(pagination.offset)
            .limit(pagination.page_size)
        )
        .scalars()
        .all()
    )
    items = [FrameRead.model_validate(frame) for frame in frames]
    return build_page(items, int(total), pagination)
