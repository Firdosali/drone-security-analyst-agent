"""End-to-end QA harness for the Drone Security Analyst system.

Runs the complete demo workflow against a live API and records the real result of
every step. Nothing here fabricates success: each check reports what the server
actually returned, and the process exits non-zero if any check fails.

Usage
-----
    python scripts/qa_e2e_full_system.py
    python scripts/qa_e2e_full_system.py --base-url http://127.0.0.1:8000 --json-out qa.json

Use ``--vision-mode demo`` (default) for the clearly-labelled simulated workflow,
or ``--vision-mode florence2`` to run the same workflow with genuine Florence-2
observations (requires the optional torch/transformers/vision extras).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import sqlalchemy as sa

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SAMPLE_VIDEO = PROJECT_ROOT / "data" / "videos" / "sample.mp4"
SAMPLE_TELEMETRY = PROJECT_ROOT / "samples" / "telemetry_simulated.csv"


@dataclass
class Check:
    name: str
    passed: bool
    detail: str


@dataclass
class Report:
    checks: list[Check] = field(default_factory=list)

    def record(self, name: str, passed: bool, detail: str) -> None:
        self.checks.append(Check(name=name, passed=passed, detail=detail))
        print(f"[{'PASS' if passed else 'FAIL'}] {name}: {detail}")

    def summary(self) -> dict[str, object]:
        passed = sum(1 for check in self.checks if check.passed)
        return {
            "total": len(self.checks),
            "passed": passed,
            "failed": len(self.checks) - passed,
            "checks": [
                {"name": c.name, "status": "pass" if c.passed else "fail", "detail": c.detail}
                for c in self.checks
            ],
        }


def iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def create_disposable_users() -> tuple[str, str] | None:
    """Create two users so conversation isolation can be tested over HTTP.

    This phase has no user-management API, so the harness creates its own users
    in PostgreSQL (and removes them again afterwards).
    """
    backend_dir = str(PROJECT_ROOT / "backend")
    if backend_dir not in sys.path:
        sys.path.insert(0, backend_dir)
    try:
        from app.db.models import User
        from app.db.session import SessionLocal
    except Exception:  # noqa: BLE001 - HTTP checks still run without DB access
        return None
    created: list[str] = []
    try:
        with SessionLocal() as db:
            for role in ("owner", "other"):
                user = User(
                    username=f"qa-{role}-{uuid.uuid4().hex[:10]}",
                    password_hash="qa-disposable-no-login",
                )
                db.add(user)
                db.flush()
                created.append(str(user.id))
            db.commit()
    except Exception:  # noqa: BLE001
        return None
    return created[0], created[1]


def delete_disposable_users(users: tuple[str, str] | None) -> bool:
    if not users:
        return False
    try:
        from app.db.models import AgentConversation, AgentMessage, User
        from app.db.session import SessionLocal
    except Exception:  # noqa: BLE001
        return False
    try:
        with SessionLocal() as db:
            for user_id in users:
                ids = list(
                    db.execute(
                        sa.select(AgentConversation.id).where(
                            AgentConversation.user_id == uuid.UUID(user_id)
                        )
                    ).scalars()
                )
                if ids:
                    db.execute(
                        sa.delete(AgentMessage).where(AgentMessage.conversation_id.in_(ids))
                    )
                    db.execute(
                        sa.delete(AgentConversation).where(AgentConversation.id.in_(ids))
                    )
                db.execute(sa.delete(User).where(User.id == uuid.UUID(user_id)))
            db.commit()
    except Exception:  # noqa: BLE001
        return False
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--vision-mode", default="demo", choices=["demo", "florence2", "auto"])
    parser.add_argument("--video", default=str(SAMPLE_VIDEO))
    parser.add_argument("--telemetry-csv", default=str(SAMPLE_TELEMETRY))
    parser.add_argument("--json-out", default=None)
    args = parser.parse_args()

    video_path = Path(args.video)
    telemetry_path = Path(args.telemetry_csv)
    report = Report()
    client = httpx.Client(base_url=args.base_url, timeout=httpx.Timeout(600.0, connect=10.0))

    drone_id = f"QA-DRONE-{uuid.uuid4().hex[:8]}"
    users = create_disposable_users()
    user_id = users[0] if users else None
    other_user_id = users[1] if users else None
    report.record(
        "create disposable QA users",
        users is not None,
        f"user_id={user_id} other_user_id={other_user_id}",
    )

    # 1. Health -------------------------------------------------------------
    try:
        health = client.get("/health")
        report.record(
            "health endpoint",
            health.status_code == 200 and health.json().get("status") == "healthy",
            f"HTTP {health.status_code} body={health.text[:120]}",
        )
    except httpx.HTTPError as exc:
        report.record("health endpoint", False, f"backend unreachable: {exc}")
        print(json.dumps(report.summary(), indent=2))
        return 1

    # 2. Upload + process a video --------------------------------------------
    if not video_path.is_file():
        report.record("upload demo video", False, f"sample video not found: {video_path}")
        print(json.dumps(report.summary(), indent=2))
        return 1

    started = time.perf_counter()
    with video_path.open("rb") as handle:
        response = client.post(
            "/api/v1/videos",
            files={"file": (video_path.name, handle, "video/mp4")},
            params={
                "vision_mode": args.vision_mode,
                "interval_seconds": 1.0,
                "max_frames": 8,
                "location_label": "main gate",
                "drone_id": drone_id,
            },
        )
    elapsed = round(time.perf_counter() - started, 2)
    if response.status_code != 201:
        report.record(
            "upload demo video",
            False,
            f"HTTP {response.status_code} body={response.text[:400]}",
        )
        print(json.dumps(report.summary(), indent=2))
        return 1

    upload = response.json()
    video = upload["video"]
    processing = upload["processing"]
    video_id = video["id"]
    report.record(
        "upload demo video",
        True,
        (
            f"video {video_id} status={video['status']} frames={processing['frame_count']} "
            f"events={processing['event_count']} alerts={processing['alert_count']} "
            f"mode={processing['observation_mode']} in {elapsed}s"
        ),
    )
    report.record(
        "pipeline produced frames/events",
        processing["frame_count"] > 0 and processing["event_count"] > 0,
        f"frames={processing['frame_count']} events={processing['event_count']}",
    )
    if args.vision_mode == "demo":
        report.record(
            "demo mode is labelled simulated",
            processing["observation_mode"] == "simulated",
            f"observation_mode={processing['observation_mode']}",
        )
    else:
        report.record(
            "florence2 output is labelled as model output",
            processing["observation_mode"] in {"florence2", "simulated"},
            (
                f"observation_mode={processing['observation_mode']} "
                f"fallback={processing['fallback_reason']}"
            ),
        )

    # 3. Frame metadata and images -------------------------------------------
    frames_page = client.get(f"/api/v1/videos/{video_id}/frames", params={"page_size": 50})
    frames = frames_page.json().get("items", []) if frames_page.status_code == 200 else []
    report.record(
        "list extracted frames",
        frames_page.status_code == 200 and len(frames) > 0,
        f"HTTP {frames_page.status_code} frames={len(frames)}",
    )
    if frames:
        image = client.get(f"/api/v1/frames/{frames[0]['id']}/image")
        is_jpeg = image.status_code == 200 and image.content[:2] == b"\xff\xd8"
        report.record(
            "serve frame image",
            is_jpeg,
            f"HTTP {image.status_code} bytes={len(image.content)} jpeg={is_jpeg}",
        )
    media = client.get(f"/api/v1/videos/{video_id}/media", headers={"Range": "bytes=0-1023"})
    report.record(
        "stream stored video media",
        media.status_code in {200, 206} and len(media.content) > 0,
        f"HTTP {media.status_code} bytes={len(media.content)}",
    )

    # 4. Events --------------------------------------------------------------
    events_page = client.get("/api/v1/events", params={"video_id": video_id, "page_size": 50})
    events = events_page.json().get("items", []) if events_page.status_code == 200 else []
    report.record(
        "query events for the video",
        events_page.status_code == 200 and len(events) > 0,
        f"HTTP {events_page.status_code} events={len(events)}",
    )
    by_source = client.get(
        "/api/v1/events",
        params={"video_id": video_id, "source": processing["observation_mode"], "page_size": 5},
    )
    report.record(
        "filter events by observation source",
        by_source.status_code == 200 and by_source.json().get("total", 0) > 0,
        f"total={by_source.json().get('total')} source={processing['observation_mode']}",
    )
    by_object = client.get(
        "/api/v1/events",
        params={"video_id": video_id, "object_type": events[0]["object_type"]},
    )
    report.record(
        "filter events by object type",
        by_object.status_code == 200 and by_object.json().get("total", 0) > 0,
        f"object_type={events[0]['object_type']} total={by_object.json().get('total')}",
    )
    by_bad_range = client.get(
        "/api/v1/events",
        params={"start_time": iso(datetime.now(UTC)), "end_time": "2020-01-01T00:00:00Z"},
    )
    report.record(
        "reject inverted event time range",
        by_bad_range.status_code == 422,
        f"HTTP {by_bad_range.status_code}",
    )

    # 5. Alerts and acknowledgement ----------------------------------------
    alerts_page = client.get(
        "/api/v1/alerts", params={"video_id": video_id, "status": "open", "page_size": 50}
    )
    alerts = alerts_page.json().get("items", []) if alerts_page.status_code == 200 else []
    # Demo observations always include people/vehicles, so alerts are expected.
    # A real model may detect only categories that no rule covers (for example
    # "picture frame" in a synthetic clip); zero alerts is then the correct result.
    alerts_expected = args.vision_mode == "demo"
    report.record(
        "list open alerts for the video",
        alerts_page.status_code == 200 and (bool(alerts) or not alerts_expected),
        f"HTTP {alerts_page.status_code} open_alerts={len(alerts)}"
        + ("" if alerts_expected else " (no rule matched the model's categories)"),
    )

    alert_id = alerts[0]["id"] if alerts else None
    if alert_id:
        acknowledged = client.post(f"/api/v1/alerts/{alert_id}/acknowledge", json={})
        status_value = (
            acknowledged.json().get("status") if acknowledged.status_code == 200 else None
        )
        report.record(
            "acknowledge an open alert",
            acknowledged.status_code == 200 and status_value == "acknowledged",
            f"HTTP {acknowledged.status_code} status={status_value}",
        )
        repeat = client.post(f"/api/v1/alerts/{alert_id}/acknowledge", json={})
        report.record(
            "re-acknowledging an alert is rejected",
            repeat.status_code == 409,
            f"HTTP {repeat.status_code} body={repeat.text[:120]}",
        )

    # 6. Telemetry CSV + JSON ingestion ------------------------------------
    if telemetry_path.is_file():
        with telemetry_path.open("rb") as handle:
            csv_upload = client.post(
                "/api/v1/telemetry/upload",
                files={"file": (telemetry_path.name, handle, "text/csv")},
            )
        payload = csv_upload.json() if csv_upload.status_code == 201 else {}
        stored_or_skipped = payload.get("accepted", 0) > 0 or (
            payload.get("duplicates") == payload.get("received")
        )
        report.record(
            "ingest telemetry CSV",
            csv_upload.status_code == 201 and stored_or_skipped,
            (
                f"HTTP {csv_upload.status_code} received={payload.get('received')} "
                f"accepted={payload.get('accepted')} duplicates={payload.get('duplicates')} "
                f"rejected={payload.get('rejected')} "
                f"all_simulated={payload.get('all_simulated')}"
            ),
        )
    else:
        report.record("ingest telemetry CSV", False, f"missing {telemetry_path}")

    now = datetime.now(UTC)
    json_records = [
        {
            "drone_id": drone_id,
            "latitude": 51.5 + index * 0.0001,
            "longitude": -0.12 + index * 0.0001,
            "altitude_m": 120.0 + index,
            "speed_mps": 7.5,
            "heading_deg": 90.0,
            "battery_percent": 96 - index,
            "flight_status": "in_flight",
            "camera_status": "ok",
            "gps_status": "ok",
            "simulated": True,
        }
        for index in range(3)
    ]
    # Two seconds apart, ending at the current time so these samples sit inside
    # the processed video window and can be correlated with the alerts above.
    for index, record in enumerate(json_records):
        record["timestamp"] = iso(now - timedelta(seconds=index * 2))
    json_upload = client.post(
        "/api/v1/telemetry/upload",
        files={
            "file": (
                "qa-telemetry.json",
                json.dumps({"records": json_records}).encode("utf-8"),
                "application/json",
            )
        },
    )
    json_payload = json_upload.json() if json_upload.status_code == 201 else {}
    report.record(
        "ingest telemetry JSON",
        json_upload.status_code == 201 and json_payload.get("accepted", 0) == 3,
        (
            f"HTTP {json_upload.status_code} accepted={json_payload.get('accepted')} "
            f"rejected={json_payload.get('rejected')} duplicates={json_payload.get('duplicates')}"
        ),
    )

    stored = client.get(
        "/api/v1/telemetry", params={"drone_id": drone_id, "page_size": 20}
    )
    stored_items = stored.json().get("items", []) if stored.status_code == 200 else []
    report.record(
        "query stored telemetry",
        stored.status_code == 200 and stored.json().get("total") == 3,
        f"HTTP {stored.status_code} total={stored.json().get('total')} items={len(stored_items)}",
    )
    replay = client.post(
        "/api/v1/telemetry/replay", json={"drone_id": drone_id, "limit": 100}
    )
    replay_body = replay.json() if replay.status_code == 200 else {}
    report.record(
        "replay telemetry chronologically",
        replay.status_code == 200
        and replay_body.get("count") == 3
        and replay_body.get("all_simulated") is True,
        f"HTTP {replay.status_code} count={replay_body.get('count')}",
    )

    # 7. Video summary -------------------------------------------------------
    summary = client.get(f"/api/v1/videos/{video_id}/summary")
    summary_body = summary.json() if summary.status_code == 200 else {}
    report.record(
        "video patrol summary",
        summary.status_code == 200
        and summary_body.get("event_count") == processing["event_count"],
        (
            f"HTTP {summary.status_code} events={summary_body.get('event_count')} "
            f"alerts={summary_body.get('alert_count')} "
            f"telemetry={summary_body.get('telemetry_count')} "
            f"simulated={summary_body.get('simulated')}"
        ),
    )

    # 8. Agent: explain an alert, then a follow-up in the same conversation ---
    conversation_id = None
    if alert_id and user_id:
        answer = client.post(
            "/api/v1/agent/query",
            json={
                "question": f"Why was alert {alert_id} generated?",
                "user_id": user_id,
                "video_id": video_id,
            },
        )
        body = answer.json() if answer.status_code == 200 else {}
        conversation_id = body.get("conversation_id")
        report.record(
            "agent explains an alert",
            answer.status_code == 200
            and bool(body.get("evidence"))
            and alert_id in json.dumps(body.get("evidence", []))
            and body.get("generation_mode") in {"template", "llm"},
            (
                f"HTTP {answer.status_code} intent={body.get('intent')} "
                f"evidence={len(body.get('evidence', []))} "
                f"mode={body.get('generation_mode')} "
                f"llm_reason={(body.get('llm_fallback_reason') or 'none')[:80]}"
            ),
        )
        if conversation_id:
            follow_up = client.post(
                "/api/v1/agent/query",
                json={
                    "question": "Summarize today's patrol.",
                    "conversation_id": conversation_id,
                    "user_id": user_id,
                    "video_id": video_id,
                },
            )
            follow_body = follow_up.json() if follow_up.status_code == 200 else {}
            report.record(
                "agent follow-up keeps conversation context",
                follow_up.status_code == 200
                and follow_body.get("conversation_id") == conversation_id
                and bool(follow_body.get("answer")),
                (
                    f"HTTP {follow_up.status_code} intent={follow_body.get('intent')} "
                    f"evidence={len(follow_body.get('evidence', []))} "
                    f"context_keys={sorted((follow_body.get('context') or {}).keys())}"
                ),
            )
            detail = client.get(
                f"/api/v1/agent/conversations/{conversation_id}",
                params={"user_id": user_id, "message_limit": 100},
            )
            detail_body = detail.json() if detail.status_code == 200 else {}
            roles = [message["role"] for message in detail_body.get("messages", [])]
            report.record(
                "conversation history is persisted",
                detail.status_code == 200
                and roles.count("user") == 2
                and roles.count("assistant") == 2,
                f"HTTP {detail.status_code} messages={len(roles)} roles={roles}",
            )
            foreign = client.get(
                f"/api/v1/agent/conversations/{conversation_id}",
                params={"user_id": other_user_id},
            )
            report.record(
                "conversation is isolated per caller",
                foreign.status_code == 404,
                f"HTTP {foreign.status_code} for a different user_id",
            )
            listed = client.get(
                "/api/v1/agent/conversations", params={"user_id": user_id, "page_size": 20}
            )
            report.record(
                "list conversations for the caller",
                listed.status_code == 200
                and listed.json().get("total", 0) >= 1
                and all(
                    item.get("user_id") == user_id for item in listed.json().get("items", [])
                ),
                f"HTTP {listed.status_code} total={listed.json().get('total')}",
            )

    # 9. Negative input checks ----------------------------------------------
    unsupported = client.post(
        "/api/v1/videos",
        files={"file": ("payload.exe", b"MZ\x90\x00not-a-video", "application/octet-stream")},
        params={"vision_mode": "demo"},
    )
    report.record(
        "reject unsupported upload extension",
        unsupported.status_code == 415,
        f"HTTP {unsupported.status_code} body={unsupported.text[:120]}",
    )
    corrupt = client.post(
        "/api/v1/videos",
        files={"file": ("broken.mp4", b"not really an mp4", "video/mp4")},
        params={"vision_mode": "demo"},
    )
    report.record(
        "reject unreadable video",
        corrupt.status_code == 422,
        f"HTTP {corrupt.status_code} body={corrupt.text[:120]}",
    )
    empty_telemetry = client.post(
        "/api/v1/telemetry/upload",
        files={"file": ("empty.csv", b"   \n", "text/csv")},
    )
    report.record(
        "reject empty telemetry upload",
        empty_telemetry.status_code == 400,
        f"HTTP {empty_telemetry.status_code}",
    )
    malformed = client.post(
        "/api/v1/telemetry/upload",
        files={
            "file": (
                "bad.csv",
                b"drone_id,timestamp\nQA-BAD,not-a-timestamp\n",
                "text/csv",
            )
        },
    )
    malformed_body = malformed.json() if malformed.status_code == 201 else {}
    report.record(
        "reject malformed telemetry row but keep the upload",
        malformed.status_code == 201
        and malformed_body.get("rejected") == 1
        and malformed_body.get("accepted") == 0,
        (
            f"HTTP {malformed.status_code} rejected={malformed_body.get('rejected')} "
            f"reason={((malformed_body.get('rejections') or [{}])[0]).get('reason')}"
        ),
    )
    wrong_type = client.post(
        "/api/v1/telemetry/upload",
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )
    report.record(
        "reject unsupported telemetry type",
        wrong_type.status_code == 415,
        f"HTTP {wrong_type.status_code}",
    )

    # 10. CORS allowlist -----------------------------------------------------
    cors = client.options(
        "/api/v1/videos",
        headers={
            "Origin": "http://evil.example.com",
            "Access-Control-Request-Method": "POST",
        },
    )
    allowed = cors.headers.get("access-control-allow-origin")
    report.record(
        "CORS rejects unknown origins",
        not allowed or "evil.example.com" not in allowed,
        f"HTTP {cors.status_code} allow-origin={allowed!r}",
    )
    cors_ok = client.options(
        "/health",
        headers={
            "Origin": "http://127.0.0.1:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    allowed_origin = cors_ok.headers.get("access-control-allow-origin")
    report.record(
        "CORS allows the dashboard origin",
        allowed_origin == "http://127.0.0.1:5173",
        f"HTTP {cors_ok.status_code} allow-origin={allowed_origin!r}",
    )

    report.record(
        "clean up disposable QA users",
        delete_disposable_users(users),
        "removed the QA users and their conversations",
    )

    client.close()
    summary_payload = report.summary()
    summary_payload["context"] = {
        "base_url": args.base_url,
        "vision_mode": args.vision_mode,
        "video_id": video_id,
        "drone_id": drone_id,
        "conversation_id": conversation_id,
        "ran_at": iso(datetime.now(UTC)),
        "sample_video": str(video_path),
    }
    print(json.dumps({k: summary_payload[k] for k in ("total", "passed", "failed")}, indent=2))
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(summary_payload, indent=2), encoding="utf-8")
        print(f"report written to {args.json_out}")
    return 0 if summary_payload["failed"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
