import uuid
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from app.main import app
from app.services import agent_runtime
from app.services.llm import LLMStatus
from tests.conftest import requires_db

client = TestClient(app)


def ask(question: str, **kwargs) -> object:
    return client.post(
        "/api/v1/agent/query",
        json={"question": question, "llm_mode": "template", **kwargs},
    )


def test_between_clock_times_are_parsed() -> None:
    from app.services.agent_nlu import parse_time_range

    now = datetime(2026, 12, 2, 15, 30, tzinfo=UTC)
    parsed = parse_time_range("summarise activity between 10 AM and 12 PM", now)
    assert parsed is not None
    start, end, label, assumptions = parsed
    assert start.hour == 10
    assert end.hour == 12
    assert start.date() == now.date()
    assert "10:00-12:00" in label
    assert assumptions


def test_yesterday_and_relative_windows() -> None:
    from app.services.agent_nlu import parse_time_range

    now = datetime(2026, 12, 2, 15, 30, tzinfo=UTC)
    yesterday = parse_time_range("what happened yesterday", now)
    assert yesterday is not None
    assert yesterday[0].date() == (now - timedelta(days=1)).date()

    recent = parse_time_range("suspicious activity in the last 6 hours", now)
    assert recent is not None
    assert recent[0] == now - timedelta(hours=6)


def test_unscoped_alert_question_asks_for_clarification() -> None:
    response = ask("Why was this alert generated?")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["needs_clarification"] is True
    assert "alert" in body["answer"].lower()
    assert body["generation_mode"] == "template"


@requires_db
def test_agent_searches_stored_events_and_cites_evidence(
    demo_video, created_conversations
) -> None:
    video_id = demo_video["video"]["id"]
    response = ask(
        "Which people were detected near the main gate?",
        video_id=video_id,
        llm_mode="template",
    )
    assert response.status_code == 200, response.text
    body = response.json()
    created_conversations.append(body["conversation_id"])

    assert body["intent"] == "event_search"
    assert body["generation_mode"] == "template"
    assert body["llm_used"] is False
    assert body["tools_used"]
    assert body["evidence"], "answers must cite supporting records"
    assert all(item["id"] in body["answer"] for item in body["evidence"][:3])
    assert "main gate" in body["answer"]
    assert body["context"]["last_video_id"] == video_id

    conversation = client.get(f"/api/v1/agent/conversations/{body['conversation_id']}")
    assert conversation.status_code == 200
    detail = conversation.json()
    assert detail["message_count"] == 2
    assert [message["role"] for message in detail["messages"]] == ["user", "assistant"]


@requires_db
def test_follow_up_question_uses_conversation_video(demo_video, created_conversations) -> None:
    video_id = demo_video["video"]["id"]
    first = ask("Summarize this patrol video", video_id=video_id)
    assert first.status_code == 200, first.text
    conversation_id = first.json()["conversation_id"]
    created_conversations.append(conversation_id)
    assert first.json()["intent"] == "video_summary"
    assert "simulated" in first.json()["answer"].lower()

    events = client.get(
        "/api/v1/events",
        params={"video_id": video_id, "object_type": "person", "page_size": 200},
    ).json()["items"]
    earliest = min(events, key=lambda event: event["occurred_at"])

    follow_up = ask(
        "When was the person first detected?",
        conversation_id=conversation_id,
        llm_mode="template",
    )
    assert follow_up.status_code == 200, follow_up.text
    body = follow_up.json()
    assert body["intent"] == "event_search"
    assert "earliest matching event" in body["answer"].lower()
    assert earliest["id"] in body["answer"]
    assert body["context"]["last_video_id"] == video_id

    messages = client.get(
        f"/api/v1/agent/conversations/{conversation_id}/messages"
    ).json()
    assert len(messages) == 4
    assert messages[-1]["metadata_json"]["intent"] == "event_search"


@requires_db
def test_repeated_presence_question_matches_stored_events(demo_video) -> None:
    response = ask(
        "Was the same object observed in multiple frames?",
        video_id=demo_video["video"]["id"],
        llm_mode="template",
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["intent"] == "event_search"
    assert "consecutive frames" in body["answer"].lower()
    assert any(item["kind"] == "event" for item in body["evidence"])


@requires_db
def test_alert_listing_and_explanation(demo_video) -> None:
    video_id = demo_video["video"]["id"]
    alerts = client.get("/api/v1/alerts", params={"video_id": video_id}).json()["items"]
    assert alerts

    listed = ask("Show all high-priority security alerts", video_id=video_id)
    assert listed.status_code == 200, listed.text
    assert listed.json()["intent"] == "alert_list"
    assert "alert" in listed.json()["answer"].lower()

    alert = alerts[0]
    explained = ask(f"Why was alert {alert['id']} generated?")
    assert explained.status_code == 200, explained.text
    body = explained.json()
    assert body["intent"] == "explain_alert"
    assert alert["rule_id"] in body["answer"]
    assert alert["id"] in body["answer"]
    assert alert["id"] in {item["id"] for item in body["evidence"]}
    assert body["context"]["last_alert_id"] == alert["id"]


@requires_db
def test_rule_explanation_without_alert_id() -> None:
    response = ask("Why did the loitering rule fire?")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["intent"] == "explain_rule"
    assert "LOITERING_PERSON" in body["answer"]
    assert body["llm_used"] is False


@requires_db
def test_video_summary_endpoint_and_follow_up_conversation(demo_video) -> None:
    video_id = demo_video["video"]["id"]
    summary = client.get(f"/api/v1/videos/{video_id}/summary")
    assert summary.status_code == 200, summary.text
    body = summary.json()
    assert body["event_count"] > 0
    assert body["simulated"] is True
    assert "simulated" in body["summary"].lower()
    assert body["first_event_at"]
    assert body["evidence"]
    assert body["frame_count"] > 0
    assert body["generated_by"] == "deterministic-summary"

    follow_up = ask(
        "When was the person first detected?",
        conversation_id=client.post(
            "/api/v1/agent/conversations", json={"video_id": video_id, "title": "Patrol"}
        ).json()["id"],
    )
    assert follow_up.status_code == 200, follow_up.text


@requires_db
def test_telemetry_answer_cites_stored_samples(demo_video) -> None:
    video_id = demo_video["video"]["id"]
    drone_id = demo_video["test_drone_id"]
    started_at = datetime.fromisoformat(demo_video["video"]["started_at"])
    rows = (
        "drone_id,timestamp,latitude,longitude,altitude_m,speed_mps,heading_deg,"
        "battery_percent,flight_status,camera_status,gps_status,simulated\n"
        f"{drone_id},{(started_at - timedelta(seconds=1)).isoformat()},51.5,-0.12,"
        "120,8,90,80,in_flight,ok,ok,true\n"
    )
    uploaded = client.post(
        "/api/v1/telemetry/upload",
        files={"file": ("telemetry.csv", rows.encode(), "text/csv")},
    )
    assert uploaded.status_code == 201, uploaded.text

    response = ask(
        "Show the drone telemetry in the last 24 hours", video_id=video_id
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["intent"] == "telemetry"
    assert "telemetry" in body["answer"].lower()
    assert any(item["kind"] == "telemetry" for item in body["evidence"])
    assert "simulated" in body["answer"].lower()


@requires_db
def test_activity_summary_reports_missing_records_honestly(demo_video) -> None:
    response = ask("Summarise activity between 10 AM and 12 PM")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["intent"] == "activity_summary"
    assert "UTC" in body["answer"]
    # The answer is derived only from stored records; either it lists them or it
    # states that none exist for the window.
    assert "event" in body["answer"].lower()


@requires_db
def test_conversation_isolation_between_users(agent_user, created_conversations) -> None:
    other_user = uuid.uuid4()
    created = client.post(
        "/api/v1/agent/conversations",
        json={"title": "Owner A", "user_id": str(agent_user)},
    )
    assert created.status_code == 201, created.text
    conversation_id = created.json()["id"]
    created_conversations.append(conversation_id)

    visible = client.get(
        f"/api/v1/agent/conversations/{conversation_id}",
        params={"user_id": str(agent_user)},
    )
    assert visible.status_code == 200

    hidden = client.get(
        f"/api/v1/agent/conversations/{conversation_id}",
        params={"user_id": str(other_user)},
    )
    assert hidden.status_code == 404

    denied = ask(
        "What suspicious activity occurred today?",
        conversation_id=conversation_id,
        user_id=str(other_user),
    )
    assert denied.status_code == 404

    listing = client.get(
        "/api/v1/agent/conversations", params={"user_id": str(agent_user)}
    )
    assert listing.status_code == 200
    assert listing.json()["total"] == 1


@requires_db
def test_unknown_caller_user_is_rejected_not_failed() -> None:
    """A caller-supplied user_id that is not a stored user must be a 404, not a 500."""
    unknown_user = uuid.uuid4()
    response = ask("What suspicious activity occurred today?", user_id=str(unknown_user))
    assert response.status_code == 404, response.text
    assert "not a stored user" in response.json()["detail"]

    created = client.post(
        "/api/v1/agent/conversations",
        json={"title": "Unknown caller", "user_id": str(unknown_user)},
    )
    assert created.status_code == 404, created.text
    assert "not a stored user" in created.json()["detail"]


@requires_db
def test_llm_unavailable_falls_back_and_is_disclosed(demo_video, monkeypatch) -> None:
    reason = "Ollama is not reachable at http://127.0.0.1:11434: ConnectError"
    monkeypatch.setattr(
        agent_runtime,
        "resolve_generation",
        lambda cfg, override: (
            "template",
            LLMStatus(False, "qwen2.5:1.5b-instruct", "http://127.0.0.1:11434", reason),
        ),
    )
    response = ask(
        "Which people were detected near the main gate?",
        video_id=demo_video["video"]["id"],
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["generation_mode"] == "template"
    assert body["llm_used"] is False
    assert body["llm_fallback_reason"] == reason
    assert body["evidence"]


@requires_db
def test_llm_answer_with_invented_identifiers_is_rejected(
    demo_video, monkeypatch
) -> None:
    monkeypatch.setattr(
        agent_runtime,
        "resolve_generation",
        lambda cfg, override: (
            "llm",
            LLMStatus(True, "qwen2.5:1.5b-instruct", "http://127.0.0.1:11434"),
        ),
    )
    monkeypatch.setattr(
        agent_runtime,
        "generate_llm",
        lambda messages, cfg=None: (
            "A person was seen near alert 00000000-0000-0000-0000-000000000000."
        ),
    )
    response = ask(
        "Which people were detected near the main gate?",
        video_id=demo_video["video"]["id"],
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["generation_mode"] == "template"
    assert body["llm_used"] is False
    assert "cited identifiers" in (body["llm_fallback_reason"] or "")
    assert "00000000-0000-0000-0000-000000000000" not in body["answer"]


@requires_db
def test_missing_video_is_reported_not_invented(demo_video) -> None:
    missing = uuid.uuid4()
    unknown = ask("Summarize this patrol video", video_id=str(missing))
    assert unknown.status_code == 200, unknown.text
    body = unknown.json()
    assert body["needs_clarification"] is True
    assert any(str(missing) in item for item in body["missing_information"])
    assert "not in storage" in body["answer"]
