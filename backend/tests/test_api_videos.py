import importlib.util
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from tests.conftest import requires_db

client = TestClient(app)

TORCH_INSTALLED = importlib.util.find_spec("torch") is not None and (
    importlib.util.find_spec("transformers") is not None
)


def upload(
    sample_video_bytes: bytes,
    *,
    filename: str = "sample.mp4",
    params: dict | None = None,
):
    return client.post(
        "/api/v1/videos",
        files={"file": (filename, sample_video_bytes, "video/mp4")},
        params=params or {},
    )


def test_upload_rejects_unsupported_extension(storage_dirs) -> None:
    response = upload(b"not a video", filename="clip.txt")
    assert response.status_code == 415
    assert "Unsupported video format" in response.json()["detail"]


def test_upload_rejects_empty_file(storage_dirs) -> None:
    response = upload(b"", filename="empty.mp4")
    assert response.status_code == 400
    assert "empty" in response.json()["detail"].lower()


def test_upload_rejects_corrupt_video(storage_dirs) -> None:
    response = upload(b"garbage bytes pretending to be mp4", filename="corrupt.mp4")

    assert response.status_code == 422
    assert "not a readable video" in response.json()["detail"]
    assert list(storage_dirs["videos"].glob("*")) == []


def test_health_endpoint_still_works() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "healthy",
        "service": "drone-security-analyst",
    }


@requires_db
def test_upload_and_process_demo_pipeline(
    sample_video_bytes: bytes, storage_dirs, created_videos
) -> None:
    response = upload(
        sample_video_bytes,
        params={"vision_mode": "demo", "interval_seconds": 2.0, "max_frames": 10},
    )
    assert response.status_code == 201, response.text
    payload = response.json()
    created_videos.append(payload["video"]["id"])

    video = payload["video"]
    processing = payload["processing"]
    assert video["status"] == "completed"
    assert video["frame_count"] == processing["frame_count"] >= 3
    assert video["event_count"] == processing["event_count"] > 0
    assert video["alert_count"] == processing["alert_count"] > 0
    assert processing["observation_mode"] == "simulated"
    assert processing["requested_mode"] == "demo"
    assert processing["fallback_reason"] is None
    assert processing["job_status"] == "completed"
    assert Path(processing["manifest_path"]).is_file()
    assert video["duration_seconds"] == pytest.approx(6.0, abs=0.3)

    detail = client.get(f"/api/v1/videos/{video['id']}")
    assert detail.status_code == 200
    assert detail.json()["latest_job"]["status"] == "completed"

    listed = client.get("/api/v1/videos", params={"page_size": 5})
    assert listed.status_code == 200
    assert listed.json()["total"] >= 1
    assert any(item["id"] == video["id"] for item in listed.json()["items"])

    frames = client.get(f"/api/v1/videos/{video['id']}/frames")
    assert frames.status_code == 200
    frame_items = frames.json()["items"]
    assert len(frame_items) == video["frame_count"]
    assert [frame["frame_number"] for frame in frame_items] == sorted(
        frame["frame_number"] for frame in frame_items
    )
    for frame in frame_items:
        assert frame["width"] == 160
        assert frame["height"] == 120
        assert datetime.fromisoformat(frame["timestamp_utc"]).tzinfo is not None
        assert Path(frame["image_path"]).is_file()

    events = client.get(
        "/api/v1/events",
        params={"video_id": video["id"], "object_type": "person", "source": "simulated"},
    )
    assert events.status_code == 200
    event_items = events.json()["items"]
    assert event_items
    assert all(event["object_type"] == "person" for event in event_items)
    assert all(event["source_type"] == "simulated" for event in event_items)
    assert all(event["attributes"]["simulated"] is True for event in event_items)
    assert any(event["event_type"] == "object_repeated" for event in event_items)
    assert all(
        "frame_number" in event["attributes"]
        and "video_timestamp_seconds" in event["attributes"]
        for event in event_items
    )

    alerts = client.get("/api/v1/alerts", params={"video_id": video["id"]})
    assert alerts.status_code == 200
    alert_items = alerts.json()["items"]
    assert alert_items
    rule_ids = {alert["rule_id"] for alert in alert_items}
    assert "RESTRICTED_ZONE_PERSON" in rule_ids
    assert any(alert["severity"] == "high" for alert in alert_items)
    assert all("Rule" in alert["message"] for alert in alert_items)

    alert_id = alert_items[0]["id"]
    acknowledged = client.post(
        f"/api/v1/alerts/{alert_id}/acknowledge", json={"acknowledged_by": None}
    )
    assert acknowledged.status_code == 200, acknowledged.text
    assert acknowledged.json()["status"] == "acknowledged"
    assert acknowledged.json()["acknowledged_at"] is not None

    duplicate = client.post(f"/api/v1/alerts/{alert_id}/acknowledge")
    assert duplicate.status_code == 409

    start = datetime.now(UTC) + timedelta(days=1)
    end = datetime.now(UTC)
    invalid_range = client.get(
        "/api/v1/events",
        params={"start_time": start.isoformat(), "end_time": end.isoformat()},
    )
    assert invalid_range.status_code == 422

    semantic = client.post(
        "/api/v1/frames/search", json={"embedding": [0.0] * 384, "limit": 5}
    )
    assert semantic.status_code == 200
    assert semantic.json()["matches"] == []

    wrong_dimensions = client.post("/api/v1/frames/search", json={"embedding": [0.0] * 10})
    assert wrong_dimensions.status_code == 422


@pytest.mark.skipif(
    TORCH_INSTALLED, reason="torch/transformers are installed, so auto mode uses Florence-2"
)
@requires_db
def test_auto_mode_reports_demo_fallback(
    sample_video_bytes: bytes, storage_dirs, created_videos
) -> None:
    response = upload(sample_video_bytes, params={"max_frames": 3})
    assert response.status_code == 201, response.text
    payload = response.json()
    created_videos.append(payload["video"]["id"])

    processing = payload["processing"]
    assert processing["observation_mode"] == "simulated"
    assert processing["fallback_reason"]
    assert "torch" in processing["fallback_reason"]
    assert payload["video"]["status"] == "completed_with_fallback"


@requires_db
def test_missing_video_returns_404() -> None:
    response = client.get(f"/api/v1/videos/{uuid.uuid4()}")
    assert response.status_code == 404
