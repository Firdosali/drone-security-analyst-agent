import uuid
from datetime import datetime

from app.db.session import SessionLocal
from app.services import agent_tools
from tests.conftest import requires_db


def _window(payload: dict) -> tuple[datetime, datetime]:
    video = payload["video"]
    start = datetime.fromisoformat(video["started_at"])
    end = datetime.fromisoformat(video["ended_at"])
    return start, end


@requires_db
def test_event_alert_and_frame_tools_return_evidence(demo_video) -> None:
    video_id = uuid.UUID(demo_video["video"]["id"])
    start, end = _window(demo_video)

    with SessionLocal() as db:
        video = agent_tools.get_video(db, video_id)
        assert video.data["found"] is True
        assert video.evidence[0].kind == "video"

        events = agent_tools.search_events(
            db, video_id=video_id, object_types=["person"], location_label="main gate"
        )
        assert events.data["total"] > 0
        assert all(item.kind == "event" for item in events.evidence)
        assert all(item.simulated is True for item in events.evidence)

        alerts = agent_tools.search_alerts(db, video_id=video_id)
        assert alerts.data["alerts"]
        assert all(item.kind == "alert" for item in alerts.evidence)

        frames = agent_tools.get_video_frames(db, video_id=video_id, limit=5)
        assert frames.data["frames"]
        assert all(item.kind == "frame" for item in frames.evidence)

        summary = agent_tools.summarize_window(db, start_time=start, end_time=end)
        summary_data = summary.data["summary"]
        assert summary_data["event_count"] > 0
        assert summary_data["alert_count"] > 0
        assert "simulated" in summary_data["text"].lower()
        assert summary.evidence

        alert_id = uuid.UUID(alerts.data["alerts"][0]["id"])
        explanation = agent_tools.explain_alert(db, alert_id=alert_id)
        assert explanation.data["found"] is True
        assert explanation.data["rule"]["explanation"]
        assert explanation.data["event"]["id"]


@requires_db
def test_event_filters_exclude_non_matching_records(demo_video) -> None:
    video_id = uuid.UUID(demo_video["video"]["id"])
    with SessionLocal() as db:
        vehicles = agent_tools.search_events(db, video_id=video_id, object_types=["car"])
        assert vehicles.data["total"] == 0
        assert vehicles.evidence == []

        wrong_location = agent_tools.search_events(
            db, video_id=video_id, location_label="warehouse"
        )
        assert wrong_location.data["total"] == 0


@requires_db
def test_summary_states_when_no_records_match(demo_video) -> None:
    start, end = _window(demo_video)
    with SessionLocal() as db:
        empty = agent_tools.summarize_window(
            db,
            start_time=start.replace(year=2020),
            end_time=end.replace(year=2020),
        )
        assert empty.data["summary"]["event_count"] == 0
        assert "No event records support a conclusion" in empty.data["summary"]["text"]


def test_rule_catalog_is_explainable() -> None:
    from app.services.agent_tools import build_alert_rule_table

    rules = {rule["rule_id"]: rule for rule in build_alert_rule_table()}
    assert "RESTRICTED_ZONE_PERSON" in rules
    assert "LOITERING_PERSON" in rules
    assert "does not identify" in rules["LOITERING_PERSON"]["explanation"].lower()
