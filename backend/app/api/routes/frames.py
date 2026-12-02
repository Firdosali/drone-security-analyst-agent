"""Semantic frame search and extracted frame image serving."""

import uuid
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.db.models import Frame
from app.db.session import get_db
from app.schemas.frame import FrameMatchRead, FrameRead, FrameSearchRequest, FrameSearchResponse
from app.services.search import count_searchable_frames, search_frames_by_embedding

router = APIRouter(prefix="/api/v1/frames", tags=["frames"])

DbSession = Annotated[Session, Depends(get_db)]


@router.get(
    "/{frame_id}/image",
    response_class=FileResponse,
    summary="Get an extracted frame image",
    description=(
        "Serves the JPEG sampled by the video pipeline for this frame. The path is "
        "read from the stored frame record; no caller-supplied paths are accepted."
    ),
    responses={404: {"description": "Frame or image file not found"}},
)
def get_frame_image(frame_id: uuid.UUID, db: DbSession) -> FileResponse:
    frame = db.get(Frame, frame_id)
    if frame is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Frame not found")
    path = Path(frame.image_path)
    if not path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Frame image is no longer available on disk",
        )
    return FileResponse(path, media_type="image/jpeg", filename=path.name)


@router.post(
    "/search",
    response_model=FrameSearchResponse,
    summary="Semantic frame search",
    description=(
        "Rank frames by cosine distance to a precomputed 384-dimension embedding. "
        "Frames are only searchable once an embedding pipeline (a later phase) fills "
        "`frames.embedding`; keyword/time-range search of events works today."
    ),
    responses={422: {"description": "Embedding has the wrong dimensions"}},
)
def search_frames(body: FrameSearchRequest, db: DbSession) -> FrameSearchResponse:
    try:
        matches = search_frames_by_embedding(db, body.embedding, limit=body.limit)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    return FrameSearchResponse(
        total_indexed_frames=count_searchable_frames(db),
        matches=[
            FrameMatchRead(frame=FrameRead.model_validate(match.frame), distance=match.distance)
            for match in matches
        ],
    )
