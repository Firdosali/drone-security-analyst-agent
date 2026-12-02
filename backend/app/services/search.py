"""Semantic frame retrieval backed by the existing pgvector `frames.embedding` column."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Frame

EMBEDDING_DIMENSIONS = 384


@dataclass(slots=True)
class FrameMatch:
    frame: Frame
    distance: float


def search_frames_by_embedding(
    db: Session, embedding: Sequence[float], *, limit: int = 20
) -> list[FrameMatch]:
    """Return frames ordered by cosine distance to a precomputed embedding.

    The pipeline does not ship an embedding model (that is a later phase), so this
    endpoint accepts a 384-dimension embedding produced by any compatible model.
    """
    if len(embedding) != EMBEDDING_DIMENSIONS:
        raise ValueError(f"embedding must contain {EMBEDDING_DIMENSIONS} values")

    distance: Any = Frame.embedding.cosine_distance(list(embedding))
    rows = db.execute(
        select(Frame, distance.label("distance"))
        .where(Frame.embedding.is_not(None))
        .order_by(distance)
        .limit(limit)
    ).all()
    return [FrameMatch(frame=row.Frame, distance=float(row.distance)) for row in rows]


def count_searchable_frames(db: Session) -> int:
    total = db.execute(
        select(func.count(Frame.id)).where(Frame.embedding.is_not(None))
    ).scalar_one()
    return int(total)
