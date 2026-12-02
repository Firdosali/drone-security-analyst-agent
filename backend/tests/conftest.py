import uuid
from pathlib import Path
from typing import Any

import av
import numpy as np
import pytest
from sqlalchemy import delete, select, text

from app.core.config import settings


def write_test_video(
    path: Path,
    *,
    seconds: float = 6.0,
    fps: int = 10,
    width: int = 160,
    height: int = 120,
) -> Path:
    """Encode a tiny synthetic MP4 with a moving rectangle (no external assets)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    container = av.open(str(path), mode="w", format="mp4")
    try:
        stream = container.add_stream("mpeg4", rate=fps)
        stream.width = width
        stream.height = height
        stream.pix_fmt = "yuv420p"
        total_frames = max(1, int(seconds * fps))
        for index in range(total_frames):
            image = np.full((height, width, 3), (30, 40, 50), dtype=np.uint8)
            x = int((index / max(total_frames - 1, 1)) * (width - 40))
            image[height // 2 - 20 : height // 2 + 20, x : x + 40] = (200, 180, 120)
            frame = av.VideoFrame.from_ndarray(image, format="rgb24")
            for packet in stream.encode(frame):
                container.mux(packet)
        for packet in stream.encode(None):
            container.mux(packet)
    finally:
        container.close()
    return path


@pytest.fixture(scope="session")
def sample_video(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return write_test_video(tmp_path_factory.mktemp("videos") / "sample.mp4")


@pytest.fixture(scope="session")
def sample_video_bytes(sample_video: Path) -> bytes:
    return sample_video.read_bytes()


def database_available() -> bool:
    from app.db.session import engine

    try:
        with engine.connect() as connection:
            connection.execute(text("select 1"))
        return True
    except Exception:  # noqa: BLE001 - any connection failure means "skip DB tests"
        return False


DB_AVAILABLE = database_available()
requires_db = pytest.mark.skipif(not DB_AVAILABLE, reason="PostgreSQL is not reachable")


@pytest.fixture()
def storage_dirs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    video_dir = tmp_path / "videos"
    frame_dir = tmp_path / "frames"
    monkeypatch.setattr(settings, "video_storage_dir", str(video_dir))
    monkeypatch.setattr(settings, "frame_storage_dir", str(frame_dir))
    return {"videos": video_dir, "frames": frame_dir}


@pytest.fixture()
def created_videos() -> Any:
    """Collect video IDs so DB-backed tests can remove their own rows."""
    videos: list[Any] = []
    yield videos

    if not DB_AVAILABLE or not videos:
        return

    from app.db.models import Frame, ProcessingJob, SecurityAlert, SecurityEvent, Video
    from app.db.session import SessionLocal

    with SessionLocal() as db:
        for video_id in videos:
            event_ids = select(SecurityEvent.id).where(SecurityEvent.video_id == video_id)
            db.execute(delete(SecurityAlert).where(SecurityAlert.event_id.in_(event_ids)))
            db.execute(delete(SecurityEvent).where(SecurityEvent.video_id == video_id))
            db.execute(delete(ProcessingJob).where(ProcessingJob.video_id == video_id))
            db.execute(delete(Frame).where(Frame.video_id == video_id))
            db.execute(delete(Video).where(Video.id == video_id))
        db.commit()


@pytest.fixture()
def telemetry_drone_id() -> Any:
    """A unique drone identifier whose telemetry rows are removed afterwards."""
    drone_id = f"TEST-{uuid.uuid4().hex[:10]}"
    yield drone_id

    if not DB_AVAILABLE:
        return

    from app.db.models import TelemetryRecord
    from app.db.session import SessionLocal

    with SessionLocal() as db:
        db.execute(delete(TelemetryRecord).where(TelemetryRecord.drone_id == drone_id))
        db.commit()


@pytest.fixture()
def agent_user() -> Any:
    """Create a disposable user used as a conversation isolation key."""
    from app.db.models import User
    from app.db.session import SessionLocal

    with SessionLocal() as db:
        user = User(username=f"test-agent-{uuid.uuid4().hex[:10]}", password_hash="x")
        db.add(user)
        db.commit()
        user_id = user.id
    yield user_id

    with SessionLocal() as db:
        db.execute(delete(User).where(User.id == user_id))
        db.commit()


@pytest.fixture()
def created_conversations() -> Any:
    """Collect conversation IDs so DB-backed tests can remove their own rows."""
    conversations: list[Any] = []
    yield conversations

    if not DB_AVAILABLE or not conversations:
        return

    from app.db.models import AgentConversation, AgentMessage
    from app.db.session import SessionLocal

    with SessionLocal() as db:
        for conversation_id in conversations:
            db.execute(
                delete(AgentMessage).where(
                    AgentMessage.conversation_id == conversation_id
                )
            )
            db.execute(
                delete(AgentConversation).where(AgentConversation.id == conversation_id)
            )
        db.commit()


@pytest.fixture()
def demo_video(sample_video_bytes: bytes, storage_dirs, created_videos) -> Any:
    """Process a synthetic demo video labelled 'main gate' and return its payload."""
    from fastapi.testclient import TestClient

    from app.main import app

    drone_id = f"TEST-DRONE-{uuid.uuid4().hex[:8]}"
    client = TestClient(app)
    response = client.post(
        "/api/v1/videos",
        files={"file": ("patrol.mp4", sample_video_bytes, "video/mp4")},
        params={
            "vision_mode": "demo",
            "interval_seconds": 2.0,
            "max_frames": 10,
            "location_label": "main gate",
            "drone_id": drone_id,
        },
    )
    assert response.status_code == 201, response.text
    payload = response.json()
    payload["test_drone_id"] = drone_id
    created_videos.append(payload["video"]["id"])
    yield payload

    if not DB_AVAILABLE:
        return

    from app.db.models import TelemetryRecord
    from app.db.session import SessionLocal

    with SessionLocal() as db:
        db.execute(delete(TelemetryRecord).where(TelemetryRecord.drone_id == drone_id))
        db.commit()
