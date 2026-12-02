"""LangGraph workflow for the security analyst agent.

Graph: understand -> plan -> execute tools -> respond. Every node is also
callable sequentially, so the agent keeps working if LangGraph is not installed.
The LLM (when available) only rephrases a report that was already built from
stored records; it never chooses SQL, so it cannot invent retrieved facts.
"""

import json
import logging
import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, TypedDict

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import SecurityAlert, SecurityEvent, Video
from app.schemas.agent import EvidenceItem
from app.services import agent_tools
from app.services.agent_nlu import QuestionUnderstanding, understand_question
from app.services.llm import LLMUnavailable, resolve_generation
from app.services.llm import generate as generate_llm
from app.services.rules import RULE_CATALOG
from app.services.telemetry import video_drone_id

logger = logging.getLogger(__name__)

UUID_RE = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
)


class AgentState(TypedDict, total=False):
    question: str
    now: str
    history: list[dict[str, str]]
    context: dict[str, Any]
    intent: dict[str, Any]
    plan: list[str]
    tool_results: dict[str, Any]
    evidence: list[dict[str, Any]]
    draft: str
    answer: str
    generation_mode: str
    model: str | None
    llm_fallback_reason: str | None
    assumptions: list[str]
    missing_information: list[str]
    needs_clarification: bool
    tools_used: list[str]
    context_update: dict[str, Any]


class AgentRuntime:
    def __init__(
        self,
        db: Session,
        cfg: Settings,
        *,
        now: datetime,
        question: str,
        context: dict[str, Any],
        history: list[dict[str, str]],
        llm_mode: str | None = None,
    ) -> None:
        self.db = db
        self.cfg = cfg
        self.now = now.astimezone(UTC)
        self.question = question
        self.context = context or {}
        self.history = history or []
        self.llm_mode = llm_mode
        self.understanding = QuestionUnderstanding(intent="activity_summary")
        self.video: Video | None = None
        self.evidence: list[EvidenceItem] = []
        self.used_tools: list[str] = []
        self.missing: list[str] = []
        self.assumptions: list[str] = []
        self.context_update: dict[str, Any] = {}

    # -- nodes -------------------------------------------------------------
    def understand_node(self, state: AgentState) -> dict[str, Any]:
        self.understanding = understand_question(
            state.get("question", self.question),
            db=self.db,
            cfg=self.cfg,
            now=self.now,
            context=state.get("context", self.context),
        )
        self.assumptions = list(dict.fromkeys(self.understanding.assumptions))
        if self.understanding.video_id:
            self.video = self.db.get(Video, self.understanding.video_id)
            if self.video is None:
                self.missing.append(
                    f"Video {self.understanding.video_id} was not found in storage."
                )
                self.understanding.video_id = None
                self.understanding.needs_clarification = True
                self.understanding.clarification = (
                    "That video is not in storage. List the videos with GET /api/v1/videos "
                    "and ask again with an existing video ID."
                )
        return {
            "intent": self.understanding.as_dict(),
            "assumptions": self.assumptions,
            "needs_clarification": self.understanding.needs_clarification,
        }

    def plan_node(self, state: AgentState) -> dict[str, Any]:
        intent = self.understanding.intent
        plan_map = {
            "explain_alert": ["explain_alert"],
            "explain_rule": ["explain_rule"],
            "video_summary": ["get_video", "summarize_video"],
            "activity_summary": ["summarize_activity"],
            "event_search": ["search_events"],
            "alert_list": ["search_alerts"],
            "telemetry": ["query_telemetry"],
            "correlation": ["correlate_event_telemetry"],
            "frame_lookup": ["search_events", "get_video_frames"],
            "clarify": [],
        }
        plan = list(plan_map.get(intent, ["search_events"]))
        if self.understanding.video_id and intent in {"event_search", "alert_list"}:
            plan.insert(0, "get_video")
        return {"plan": plan}

    def execute_node(self, state: AgentState) -> dict[str, Any]:
        handler = {
            "explain_alert": self._execute_explain_alert,
            "explain_rule": self._execute_explain_rule,
            "video_summary": self._execute_video_summary,
            "activity_summary": self._execute_activity_summary,
            "event_search": self._execute_event_search,
            "alert_list": self._execute_alert_list,
            "telemetry": self._execute_telemetry,
            "correlation": self._execute_correlation,
            "frame_lookup": self._execute_frames,
            "clarify": self._execute_clarify,
        }.get(self.understanding.intent, self._execute_event_search)
        draft = handler()
        evidence = self.evidence[: max(1, self.cfg.agent_max_evidence)]
        return {
            "draft": draft,
            "evidence": [item.model_dump(mode="json") for item in evidence],
            "tools_used": list(dict.fromkeys(self.used_tools)),
            "missing_information": list(dict.fromkeys(self.missing)),
            "assumptions": list(dict.fromkeys(self.assumptions)),
            "needs_clarification": self.understanding.needs_clarification,
            "context_update": self.context_update,
        }

    def respond_node(self, state: AgentState) -> dict[str, Any]:
        draft = state.get("draft") or "No answer could be produced from the stored records."
        evidence = [EvidenceItem.model_validate(item) for item in state.get("evidence", [])]
        needs_clarification = bool(state.get("needs_clarification"))
        answer = draft
        generation_mode = "template"
        model: str | None = None
        fallback_reason: str | None = None

        if not needs_clarification and evidence:
            mode, status = resolve_generation(self.cfg, self.llm_mode)
            if mode == "llm":
                try:
                    candidate = generate_llm(
                        [
                            {"role": "system", "content": self._system_prompt()},
                            {
                                "role": "user",
                                "content": self._compose_prompt(
                                    draft, evidence, state.get("tool_results", {})
                                ),
                            },
                        ],
                        cfg=self.cfg,
                    )
                    allowed = {item.id for item in evidence} | set(UUID_RE.findall(draft))
                    cited = set(UUID_RE.findall(candidate))
                    if cited - allowed:
                        raise LLMUnavailable(
                            "The model cited identifiers that were not retrieved; "
                            "using the verified template answer instead."
                        )
                    answer = candidate
                    generation_mode = "llm"
                    model = status.model
                except LLMUnavailable as exc:
                    fallback_reason = str(exc)
                    logger.info("Agent LLM fallback: %s", exc)
            else:
                if self.cfg.agent_llm_mode != "template":
                    fallback_reason = status.reason

        if evidence and not needs_clarification:
            answer = f"{answer}\n\n{self._evidence_footer(evidence)}"

        return {
            "answer": answer,
            "generation_mode": generation_mode,
            "model": model,
            "llm_fallback_reason": fallback_reason,
        }

    # -- execution helpers -------------------------------------------------
    def _window(self) -> tuple[datetime, datetime, str]:
        u = self.understanding
        if u.time_from_video and self.video is not None:
            start = self.video.started_at or self.video.created_at
            end = self.video.ended_at or start + timedelta(
                seconds=float(self.video.duration_seconds or 0)
            )
            if end <= start:
                end = start
            return (
                start,
                end,
                f"the video window {agent_tools.iso(start)} to {agent_tools.iso(end)}",
            )
        start = u.time_start or (self.now - timedelta(hours=24))
        end = u.time_end or self.now
        label = u.time_label or "the last 24 hours"
        return start, end, label

    def _time_phrase(self) -> str:
        _, _, label = self._window()
        return label

    def _add_evidence(self, items: list[EvidenceItem]) -> None:
        known = {item.id for item in self.evidence}
        for item in items:
            if item.id not in known:
                self.evidence.append(item)
                known.add(item.id)

    def _execute_explain_alert(self) -> str:
        alert_id = self.understanding.alert_id
        if alert_id is None:
            self.understanding.needs_clarification = True
            return self._execute_clarify()
        self.used_tools.append("explain_alert")
        outcome = agent_tools.explain_alert(self.db, alert_id=alert_id)
        if not outcome.data.get("found"):
            self.missing.append(f"Alert {alert_id} was not found.")
            return f"I could not find alert {alert_id} in the stored records."
        self._add_evidence(outcome.evidence)
        data = outcome.data
        alert = data["alert"]
        rule = data["rule"]
        event = data.get("event")
        correlation = data.get("telemetry_correlation")

        self.context_update["last_alert_id"] = alert["id"]
        lines = [
            f"Alert {alert['id']} is a {alert['severity']} alert from rule "
            f"{alert['rule_id']} ({rule.get('name', 'unknown rule')}).",
            f"Why it fired: {rule.get('explanation') or rule.get('trigger')}",
            f"The stored alert message is: \"{alert['message']}\"",
        ]
        if event:
            self.context_update["last_event_ids"] = [event["id"]]
            if event.get("video_id"):
                self.context_update["last_video_id"] = event["video_id"]
            frame_number = event.get("frame_number")
            frame_text = f" in frame {frame_number}" if frame_number is not None else ""
            lines.append(
                f"Supporting event {event['id']} ({event['event_type']}, "
                f"{event['object_type']}) occurred at {event['occurred_at']}{frame_text}: "
                f"{event['description']}."
            )
            if event.get("location_label"):
                lines.append(f"Scene label: '{event['location_label']}'.")
            if event.get("source_type") == "simulated":
                lines.append(
                    "This event comes from the simulated demo provider, not from "
                    "Florence-2 model output."
                )
        if correlation and correlation.get("matched"):
            telemetry = correlation.get("telemetry") or {}
            lines.append(
                "Nearest telemetry sample: "
                f"{telemetry.get('recorded_at')} from drone {telemetry.get('drone_id')} "
                f"({correlation.get('delta_seconds')} s from the event)."
            )
        elif correlation:
            self.missing.append(
                "No telemetry sample falls within the correlation tolerance for this alert."
            )
        return "\n".join(lines)

    def _execute_explain_rule(self) -> str:
        rule_id = self.understanding.rule_id or "RESTRICTED_ZONE_PERSON"
        rule = RULE_CATALOG.get(rule_id)
        self.used_tools.append("explain_rule")
        if rule is None:
            self.missing.append(f"Rule {rule_id} is not a known rule.")
            return f"Rule {rule_id} is not part of the stored rule catalog."
        details = [
            f"Rule {rule_id} — {rule['name']}.",
            f"Trigger: {rule['trigger']}",
            f"Explanation: {rule['explanation']}",
        ]
        if rule_id == "LOITERING_PERSON":
            details.append(
                "Configured threshold: "
                f"{self.cfg.loitering_min_consecutive_frames} consecutive sampled frames."
            )
        else:
            details.append(
                "Configured restricted zones: " + ", ".join(self.cfg.restricted_zone_labels)
            )
        details.append(
            "No specific alert was named, so this explains the rule itself. Provide an "
            "alert ID to inspect the records behind a particular alert."
        )
        return "\n".join(details)

    def _execute_video_summary(self) -> str:
        if self.video is None:
            self.understanding.needs_clarification = True
            return self._execute_clarify()
        self.used_tools.append("build_video_summary")
        start, end, _ = self._window()
        summary = agent_tools.build_video_summary(
            self.db, self.video, start_time=start, end_time=end
        )
        self._add_evidence(summary.evidence)
        self.context_update["last_video_id"] = str(self.video.id)
        self.context_update["video_id"] = str(self.video.id)
        if summary.first_event_at:
            self.context_update["last_time_range"] = {
                "start": agent_tools.iso(start),
                "end": agent_tools.iso(end),
            }
        self.assumptions.append(
            "The summary covers the stored records for this video only; no other video "
            "or unrecorded activity is described."
        )
        self.missing.extend(summary.missing_information)
        return summary.summary

    def _execute_activity_summary(self) -> str:
        start, end, label = self._window()
        self.used_tools.append("summarize_activity")
        outcome = agent_tools.summarize_window(
            self.db,
            start_time=start,
            end_time=end,
            video_id=self.understanding.video_id,
            object_types=self.understanding.object_types or None,
        )
        self._add_evidence(outcome.evidence)
        summary = outcome.data["summary"]
        self.context_update["last_time_range"] = {
            "start": agent_tools.iso(start),
            "end": agent_tools.iso(end),
        }
        if self.understanding.video_id:
            self.context_update["last_video_id"] = str(self.understanding.video_id)
        self.missing.extend(summary.get("missing_information", []))
        text = summary["text"]
        if self.understanding.object_types:
            text += (
                "\nOnly these object categories were included: "
                + ", ".join(self.understanding.object_types)
                + "."
            )
        self.assumptions.append(f"Analysed window: {label}.")
        return text

    def _execute_event_search(self) -> str:
        start, end, label = self._window()
        ascending = self.understanding.focus == "earliest"
        self.used_tools.append("search_events")
        outcome = agent_tools.search_events(
            self.db,
            start_time=start,
            end_time=end,
            object_types=self.understanding.object_types or None,
            event_type=self.understanding.event_type,
            video_id=self.understanding.video_id,
            source=self.understanding.source,
            location_label=self.understanding.location_label,
            limit=20,
            ascending=ascending,
        )
        events = outcome.data.get("events", [])
        self._add_evidence(outcome.evidence)
        self.context_update["last_time_range"] = {
            "start": agent_tools.iso(start),
            "end": agent_tools.iso(end),
        }
        if self.understanding.object_types:
            self.context_update["last_object_types"] = self.understanding.object_types
        if events:
            self.context_update["last_event_ids"] = [event["id"] for event in events[:10]]
            if events[0].get("video_id"):
                self.context_update["last_video_id"] = events[0]["video_id"]

        descriptor = self._filter_descriptor()
        if not events:
            self.missing.append(
                f"No stored events match {descriptor} in {label}."
            )
            return (
                f"No stored security events match {descriptor} in {label}. "
                "I found no records to support an answer; no activity is inferred."
            )

        if self.understanding.focus == "earliest":
            first = events[0]
            frame_number = first.get("frame_number")
            frame_text = f" in frame {frame_number}" if frame_number is not None else ""
            place = f" at {first['location_label']}" if first.get("location_label") else ""
            source_note = (
                " (simulated observation)"
                if first.get("source_type") == "simulated"
                else ""
            )
            return (
                f"The earliest matching event occurred at {first['occurred_at']}{frame_text}"
                f"{place}: {first['description']}{source_note} [event {first['id']}].\n"
                f"{outcome.data.get('total', len(events))} matching event(s) are stored in "
                f"{label}."
            )

        total = outcome.data.get("total", len(events))
        counts: dict[str, int] = {}
        for event in events:
            key = event.get("object_type") or event.get("event_type") or "other"
            counts[key] = counts.get(key, 0) + 1
        count_text = ", ".join(f"{count} {key}" for key, count in sorted(counts.items()))
        lines = [
            f"{total} stored event(s) match {descriptor} in {label}: {count_text}."
        ]
        for event in events[:10]:
            number = event.get("frame_number")
            frame_text = f", frame {number}" if number is not None else ""
            place = f" at {event['location_label']}" if event.get("location_label") else ""
            repeated = (
                f", {event['consecutive_frames']} consecutive frames"
                if event.get("consecutive_frames")
                else ""
            )
            lines.append(
                f"- {event['occurred_at']} — {event['object_type']} "
                f"{event['event_type']}{place}{frame_text}{repeated}"
                f" [event {event['id']}]"
            )
        if len(events) < total:
            lines.append(f"- ... {total - len(events)} further matching event(s) are stored.")
        if all(event.get("source_type") == "simulated" for event in events):
            lines.append(
                "All listed observations are simulated demo observations, not Florence-2 "
                "model output."
            )
        return "\n".join(lines)

    def _execute_alert_list(self) -> str:
        start, end, label = self._window()
        time_filtered = self.understanding.time_label is not None
        self.used_tools.append("search_alerts")
        outcome = agent_tools.search_alerts(
            self.db,
            start_time=start if time_filtered else None,
            end_time=end if time_filtered else None,
            severity=self.understanding.severity,
            video_id=self.understanding.video_id,
            limit=50,
        )
        alerts = outcome.data.get("alerts", [])
        self._add_evidence(outcome.evidence)
        if alerts:
            self.context_update["last_alert_id"] = alerts[0]["id"]
            self.context_update["last_event_ids"] = [
                alert["event_id"] for alert in alerts if alert.get("event_id")
            ][:10]
        scope = self._filter_descriptor()
        window_text = f" in {label}" if time_filtered else " in all stored records"
        if not alerts:
            self.missing.append(f"No alerts match {scope}{window_text}.")
            return f"No security alerts match {scope}{window_text}."

        counts: dict[str, int] = {}
        for alert in alerts:
            counts[alert["severity"]] = counts.get(alert["severity"], 0) + 1
        severity_text = ", ".join(
            f"{count} {severity}" for severity, count in sorted(counts.items())
        )
        lines = [
            f"{outcome.data.get('total', len(alerts))} alert(s) match {scope}{window_text} "
            f"({severity_text})."
        ]
        for alert in alerts[:15]:
            occurred = alert.get("occurred_at") or "unknown time"
            lines.append(
                f"- {occurred} — {alert['severity'].upper()} {alert['rule_id']} "
                f"({alert['status']}): {alert['title']} [alert {alert['id']}]"
            )
        return "\n".join(lines)

    def _execute_telemetry(self) -> str:
        start, end, label = self._window()
        drone_id = video_drone_id(self.video) if self.video is not None else None
        self.used_tools.append("query_telemetry")
        outcome = agent_tools.query_telemetry(
            self.db, drone_id=drone_id, start_time=start, end_time=end, limit=100
        )
        records = outcome.data.get("records", [])
        self._add_evidence(outcome.evidence)
        if not records:
            self.missing.append(f"No telemetry records exist in {label}.")
            scope = f" for drone {drone_id}" if drone_id else ""
            return (
                f"No telemetry records{scope} are stored in {label}. "
                "I will not estimate position, altitude or battery without data."
            )
        first, last = records[0], records[-1]
        lines = [
            f"{outcome.data.get('total', len(records))} telemetry record(s) in {label}"
            + (f" for drone {first['drone_id']}" if first.get("drone_id") else "")
            + ".",
            f"First sample: {first['recorded_at']} | last sample: {last['recorded_at']}.",
        ]
        altitudes = [r["altitude_m"] for r in records if r.get("altitude_m") is not None]
        batteries = [r["battery_percent"] for r in records if r.get("battery_percent") is not None]
        speeds = [r["speed_mps"] for r in records if r.get("speed_mps") is not None]
        if altitudes:
            lines.append(f"Altitude: {min(altitudes):.1f}-{max(altitudes):.1f} m.")
        if speeds:
            lines.append(f"Ground speed: {min(speeds):.1f}-{max(speeds):.1f} m/s.")
        if batteries:
            lines.append(
                f"Battery: {min(batteries):.0f}-{max(batteries):.0f}% "
                f"(latest {last['battery_percent']:.0f}%)."
            )
        if last.get("latitude") is not None and last.get("longitude") is not None:
            lines.append(
                f"Latest position: {last['latitude']:.5f}, {last['longitude']:.5f} "
                f"(heading {last.get('heading_deg')}, status {last.get('flight_status')})."
            )
        if all(record.get("simulated") for record in records):
            lines.append(
                "All of these telemetry samples are clearly labelled simulated demo data."
            )
        self.context_update["last_time_range"] = {
            "start": agent_tools.iso(start),
            "end": agent_tools.iso(end),
        }
        return "\n".join(lines)

    def _execute_correlation(self) -> str:
        event: SecurityEvent | None = None
        if self.understanding.event_id:
            event = self.db.get(SecurityEvent, self.understanding.event_id)
        if event is None:
            self.used_tools.append("search_events")
            outcome = agent_tools.search_events(
                self.db,
                video_id=self.understanding.video_id,
                object_types=self.understanding.object_types or None,
                limit=1,
            )
            self._add_evidence(outcome.evidence)
            rows = outcome.data.get("events", [])
            if rows:
                event = self.db.get(SecurityEvent, uuid.UUID(rows[0]["id"]))
        if event is None:
            self.missing.append("No event was available to correlate with telemetry.")
            return "No matching event was found, so there is nothing to correlate with telemetry."

        self.used_tools.append("correlate_event_telemetry")
        outcome = agent_tools.correlate_event_telemetry(self.db, event_id=event.id)
        self._add_evidence(outcome.evidence)
        self.context_update["last_event_ids"] = [str(event.id)]
        if event.video_id:
            self.context_update["last_video_id"] = str(event.video_id)
        data = outcome.data.get("correlation", {})
        if not data.get("matched"):
            self.missing.append(data.get("match_basis", "No telemetry near the event."))
            return (
                f"Event {event.id} occurred at {agent_tools.iso(event.occurred_at)}: "
                f"{event.description}. No telemetry sample falls within "
                f"{data.get('tolerance_seconds')} s, so no flight data can be attached."
            )
        telemetry = data.get("telemetry") or {}
        return (
            f"Event {event.id} at {agent_tools.iso(event.occurred_at)} "
            f"({event.description}) was matched to telemetry record {telemetry.get('id')} "
            f"from drone {telemetry.get('drone_id')} at {telemetry.get('recorded_at')}, "
            f"{data.get('delta_seconds')} s away (basis: {data.get('match_basis')}).\n"
            f"At that sample: altitude {telemetry.get('altitude_m')} m, speed "
            f"{telemetry.get('speed_mps')} m/s, battery {telemetry.get('battery_percent')}%, "
            f"position {telemetry.get('latitude')}, {telemetry.get('longitude')}."
        )

    def _execute_frames(self) -> str:
        self.used_tools.append("search_events")
        outcome = agent_tools.search_events(
            self.db,
            video_id=self.understanding.video_id,
            object_types=self.understanding.object_types or None,
            limit=10,
            ascending=True,
        )
        events = outcome.data.get("events", [])
        self._add_evidence(outcome.evidence)
        if self.understanding.video_id is None:
            self.missing.append("A video ID is needed to look up frame metadata.")
            return "Tell me which video to inspect, or summarise a patrol first."
        self.used_tools.append("get_video_frames")
        frame_numbers = [
            event["frame_number"] for event in events if event.get("frame_number") is not None
        ]
        frames_outcome = agent_tools.get_video_frames(
            self.db,
            video_id=self.understanding.video_id,
            frame_numbers=frame_numbers or None,
            limit=20,
        )
        self._add_evidence(frames_outcome.evidence)
        frames = frames_outcome.data.get("frames", [])
        if not frames:
            self.missing.append("No frames were stored for this video.")
            return f"No frame metadata is stored for video {self.understanding.video_id}."
        lines = [
            f"{frames_outcome.data.get('total', len(frames))} frame(s) are stored for video "
            f"{self.understanding.video_id}; showing {min(len(frames), 10)}:"
        ]
        for frame in frames[:10]:
            lines.append(
                f"- Frame {frame['frame_number']} at {frame['timestamp_utc']} "
                f"(video time {frame['video_timestamp_seconds']} s) [frame {frame['id']}]"
            )
        return "\n".join(lines)

    def _execute_clarify(self) -> str:
        self.understanding.needs_clarification = True
        return self.understanding.clarification or (
            "Could you clarify what you want to inspect: a time range, a video, an alert, "
            "or a specific object category?"
        )

    # -- prompts -----------------------------------------------------------
    def _filter_descriptor(self) -> str:
        parts: list[str] = []
        if self.understanding.object_types:
            parts.append("object categories " + ", ".join(self.understanding.object_types))
        if self.understanding.event_type:
            parts.append(f"event type {self.understanding.event_type}")
        if self.understanding.severity:
            parts.append(f"severity {self.understanding.severity}")
        if self.understanding.location_label:
            parts.append(f"location '{self.understanding.location_label}'")
        if self.understanding.source:
            parts.append(f"source {self.understanding.source}")
        if self.understanding.video_id:
            parts.append(f"video {self.understanding.video_id}")
        return ", ".join(parts) if parts else "the requested filters"

    def _system_prompt(self) -> str:
        history = "\n".join(
            f"{message['role']}: {message['content'][:400]}"
            for message in self.history[-6:]
        )
        return (
            "You are a drone security analyst. Rewrite the verified report in clear, concise "
            "English for a security operator.\n"
            "Hard rules:\n"
            "- Use only facts in the verified report and retrieved records below.\n"
            "- Never invent events, counts, times, identifiers, coordinates or model output.\n"
            "- Keep every UUID exactly as written; do not add identifiers that are not present.\n"
            "- State clearly when observations are simulated or when data is missing.\n"
            "- Do not give safety-critical instructions or claim identity recognition.\n"
            "- Answer in at most 180 words, in the same language as the question.\n"
            f"Conversation so far:\n{history or '(new conversation)'}\n"
            f"Current UTC time: {self.now.isoformat()}"
        )

    def _compose_prompt(
        self, draft: str, evidence: list[EvidenceItem], tool_results: dict[str, Any]
    ) -> str:
        evidence_lines = [
            f"{item.kind} {item.id} | {item.occurred_at} | {item.description}"
            for item in evidence
        ]
        compact_results = json.dumps(tool_results, default=str)[:6000]
        return (
            f"Question: {self.question}\n\n"
            f"Verified report (built from stored records):\n{draft}\n\n"
            "Retrieved records:\n"
            + "\n".join(evidence_lines[:20])
            + f"\n\nStructured tool output (may be truncated):\n{compact_results}"
        )

    @staticmethod
    def _evidence_footer(evidence: list[EvidenceItem]) -> str:
        lines = ["Supporting records:"]
        for item in evidence[:8]:
            stamp = item.occurred_at.isoformat() if item.occurred_at else "no timestamp"
            lines.append(f"- {item.kind} {item.id} ({stamp}): {item.description}")
        if len(evidence) > 8:
            lines.append(f"- {len(evidence) - 8} further supporting record(s).")
        return "\n".join(lines)


def _build_langgraph(runtime: AgentRuntime):
    try:
        from langgraph.graph import END, START, StateGraph
    except ImportError:  # pragma: no cover - exercised when the optional extra is absent
        return None

    graph = StateGraph(AgentState)
    graph.add_node("understand", runtime.understand_node)
    graph.add_node("plan", runtime.plan_node)
    graph.add_node("execute", runtime.execute_node)
    graph.add_node("respond", runtime.respond_node)
    graph.add_edge(START, "understand")
    graph.add_edge("understand", "plan")
    graph.add_edge("plan", "execute")
    graph.add_edge("execute", "respond")
    graph.add_edge("respond", END)
    return graph.compile()


def run_agent_graph(runtime: AgentRuntime) -> tuple[AgentState, bool]:
    """Run the graph and return (final state, langgraph_used)."""
    initial: AgentState = {
        "question": runtime.question,
        "now": runtime.now.isoformat(),
        "history": runtime.history,
        "context": runtime.context,
        "intent": {},
        "plan": [],
        "tool_results": {},
        "evidence": [],
        "draft": "",
        "answer": "",
        "generation_mode": "template",
        "model": None,
        "llm_fallback_reason": None,
        "assumptions": [],
        "missing_information": [],
        "needs_clarification": False,
        "tools_used": [],
        "context_update": {},
    }

    graph = _build_langgraph(runtime)
    if graph is not None:
        try:
            final = graph.invoke(initial)
            return final, True
        except Exception:  # noqa: BLE001 - fall back rather than failing a query
            logger.exception("LangGraph execution failed; using the sequential workflow")

    state = dict(initial)
    for node in (
        runtime.understand_node,
        runtime.plan_node,
        runtime.execute_node,
        runtime.respond_node,
    ):
        state.update(node(state))
    return state, False


def build_active_alert_rule(alert: SecurityAlert) -> dict[str, Any]:
    return {"rule_id": alert.rule_id, **RULE_CATALOG.get(alert.rule_id, {})}
