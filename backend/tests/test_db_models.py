from sqlalchemy.dialects import postgresql

from app.db import models  # noqa: F401
from app.db.base import Base


def test_expected_tables_registered():
    expected = {
        "videos",
        "frames",
        "telemetry_records",
        "security_events",
        "security_alerts",
        "processing_jobs",
        "users",
        "agent_conversations",
        "agent_messages",
    }
    assert expected.issubset(set(Base.metadata.tables))


def test_frame_embedding_is_384_dimensions():
    assert Base.metadata.tables["frames"].c.embedding.type.dim == 384


def test_frame_number_is_unique_per_video():
    constraints = Base.metadata.tables["frames"].constraints
    assert any(getattr(c, "name", None) == "uq_frames_video_frame_number" for c in constraints)


def test_postgres_schema_compiles():
    for table in Base.metadata.sorted_tables:
        str(table.compile(dialect=postgresql.dialect()))
