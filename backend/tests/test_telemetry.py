import json
import uuid
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from app.main import app
from tests.conftest import requires_db

client = TestClient(app)

HEADER = (
    "drone_id,timestamp,latitude,longitude,altitude_m,speed_mps,heading_deg,"
    "battery_percent,flight_status,camera_status,gps_status\n"
)


def csv_bytes(rows: str) -> bytes:
    return (HEADER + rows).encode("utf-8")


def upload(data: bytes, filename: str = "telemetry.csv") -> object:
    return client.post(
        "/api/v1/telemetry/upload",
        files={"file": (filename, data, "text/csv")},
    )


def test_csv_rejects_unsupported_file_type() -> None:
    response = upload(b"drone_id\n", filename="telemetry.txt")
    assert response.status_code == 415


def test_empty_telemetry_file_is_rejected() -> None:
    response = upload(b"   ", filename="telemetry.csv")
    assert response.status_code == 400


def test_unparseable_json_is_rejected() -> None:
    response = upload(b"{not json", filename="telemetry.json")
    assert response.status_code == 422


@requires_db
def test_csv_upload_persists_normalises_and_deduplicates(telemetry_drone_id: str) -> None:
    timestamp = datetime(2026, 12, 2, 10, 0, tzinfo=UTC)
    rows = (
        f"{telemetry_drone_id},2026-12-02T10:00:00,51.50000,-0.12000,120.5,8.2,90,88,"
        "in_flight,ok,ok\n"
        f"{telemetry_drone_id},2026-12-02T10:00:02,51.50010,-0.12010,121.0,8.5,91,87,"
        "in_flight,ok,ok\n"
    )
    response = upload(csv_bytes(rows))
    assert response.status_code == 201, response.text
    payload = response.json()
    assert payload["source_format"] == "csv"
    assert payload["accepted"] == 2
    assert payload["duplicates"] == 0
    assert payload["rejected"] == 0
    assert payload["all_simulated"] is False
    first = payload["records"][0]
    assert datetime.fromisoformat(first["recorded_at"]) == timestamp
    assert first["heading_deg"] == 90.0
    assert first["flight_status"] == "in_flight"
    assert first["simulated"] is False

    duplicate = upload(csv_bytes(rows))
    assert duplicate.status_code == 201
    assert duplicate.json()["accepted"] == 0
    assert duplicate.json()["duplicates"] == 2

    listed = client.get(
        "/api/v1/telemetry",
        params={"drone_id": telemetry_drone_id, "page_size": 10},
    )
    assert listed.status_code == 200
    items = listed.json()["items"]
    assert listed.json()["total"] == 2
    assert [item["recorded_at"] for item in items] == sorted(
        (item["recorded_at"] for item in items), reverse=True
    )
    assert all(
        datetime.fromisoformat(item["recorded_at"]).utcoffset() == timedelta(0)
        for item in items
    )


@requires_db
def test_json_upload_rejects_only_malformed_records(telemetry_drone_id: str) -> None:
    payload = {
        "records": [
            {
                "droneId": telemetry_drone_id,
                "timestamp": "2026-12-02T10:00:00Z",
                "lat": 51.5,
                "lon": -0.12,
                "battery": 88,
                "simulated": True,
            },
            {
                "drone_id": telemetry_drone_id,
                "timestamp": "2026-12-02T10:00:01Z",
                "battery_percent": 150,
            },
            {"drone_id": telemetry_drone_id, "timestamp": "not-a-timestamp"},
            {
                "drone_id": telemetry_drone_id,
                "timestamp": "2026-12-02T10:00:02Z",
                "latitude": 51.5,
            },
            {"drone_id": "", "timestamp": "2026-12-02T10:00:03Z"},
        ]
    }
    response = upload(json.dumps(payload).encode("utf-8"), filename="telemetry.json")
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["source_format"] == "json"
    assert body["accepted"] == 1
    assert body["rejected"] == 4
    assert body["all_simulated"] is True
    reasons = " ".join(rejection["reason"] for rejection in body["rejections"])
    assert "battery_percent" in reasons
    assert "timestamp" in reasons
    assert "latitude and longitude" in reasons
    assert body["records"][0]["simulated"] is True


@requires_db
def test_replay_returns_stored_records_chronologically(
    telemetry_drone_id: str,
) -> None:
    rows = (
        f"{telemetry_drone_id},2026-12-02T10:00:04,51.5,-0.12,120,8,90,80,idle,ok,ok\n"
        f"{telemetry_drone_id},2026-12-02T10:00:02,51.5,-0.12,121,8,91,81,idle,ok,ok\n"
        f"{telemetry_drone_id},2026-12-02T10:00:03,51.5,-0.12,122,8,92,82,idle,ok,ok\n"
    )
    assert upload(csv_bytes(rows)).status_code == 201

    replay = client.post(
        "/api/v1/telemetry/replay",
        json={"drone_id": telemetry_drone_id, "limit": 10},
    )
    assert replay.status_code == 200, replay.text
    body = replay.json()
    assert body["count"] == 3
    assert body["drone_id"] == telemetry_drone_id
    times = [record["recorded_at"] for record in body["records"]]
    assert times == sorted(times)
    assert body["first_recorded_at"] < body["last_recorded_at"]
    assert body["all_simulated"] is False


@requires_db
def test_invalid_time_range_is_rejected() -> None:
    response = client.get(
        "/api/v1/telemetry",
        params={
            "start_time": "2026-12-02T11:00:00Z",
            "end_time": "2026-12-02T10:00:00Z",
        },
    )
    assert response.status_code == 422


@requires_db
def test_event_telemetry_correlation_uses_video_drone(demo_video) -> None:
    from app.db.models import SecurityEvent, TelemetryRecord
    from app.db.session import SessionLocal
    from app.services.telemetry import correlate_event

    video = demo_video["video"]
    drone_id = demo_video["test_drone_id"]
    started_at = datetime.fromisoformat(video["started_at"])

    rows = (
        f"{drone_id},{(started_at + timedelta(seconds=2)).isoformat()},51.5,-0.12,"
        "120,8,90,80,in_flight,ok,ok\n"
    )
    assert upload(csv_bytes(rows)).status_code == 201

    events = client.get(
        "/api/v1/events", params={"video_id": video["id"], "object_type": "person"}
    )
    assert events.status_code == 200
    event_payload = events.json()["items"][0]

    with SessionLocal() as db:
        event = db.get(SecurityEvent, uuid.UUID(event_payload["id"]))
        assert event is not None
        correlation = correlate_event(db, event, tolerance_seconds=30)
        assert correlation.matched is True
        assert correlation.telemetry is not None
        assert correlation.telemetry.drone_id == drone_id
        assert "drone_id" in correlation.match_basis

        strict = correlate_event(db, event, tolerance_seconds=0.5)
        if strict.matched:
            assert strict.telemetry is not None
        record = db.get(TelemetryRecord, correlation.telemetry.id)
        assert record is not None
        assert record.payload["heading_deg"] == 90.0


@requires_db
def test_naive_timestamps_are_normalised_to_utc(telemetry_drone_id: str) -> None:
    rows = (
        f"{telemetry_drone_id},2026-12-02 10:00:00,51.5,-0.12,120,8,90,80,idle,ok,ok\n"
    )
    response = upload(csv_bytes(rows))
    assert response.status_code == 201, response.text
    record = response.json()["records"][0]
    recorded_at = datetime.fromisoformat(record["recorded_at"])
    assert recorded_at == datetime(2026, 12, 2, 10, 0, tzinfo=UTC)
    assert recorded_at.tzinfo is not None


def test_sample_telemetry_fixture_is_labelled_simulated() -> None:
    from pathlib import Path

    sample = Path(__file__).resolve().parents[2] / "samples" / "telemetry_simulated.csv"
    assert sample.is_file(), "the deterministic sample telemetry file is missing"
    text = sample.read_text(encoding="utf-8")
    assert "simulated" in text.splitlines()[0]
    assert "SIM-DRONE-01" in text
