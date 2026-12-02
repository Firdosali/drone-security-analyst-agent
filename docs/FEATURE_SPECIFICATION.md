# Feature Specification

Scope: the Drone Security Analyst prototype as delivered after Phase 4 (final QA).
Each requirement below states the behaviour, the acceptance criteria and the
verification evidence. Acceptance criteria are written so they can be checked
against the running system rather than by inspecting source code.

---

## FR-1 — Ingest a patrol video and produce structured observations

**Requirement.** An operator can upload a drone video and receive sampled frames,
object observations, structured security events and deterministic rule alerts
within a single request. The response must state which observation provider ran,
so simulated output can never be mistaken for model output.

**Acceptance criteria**

| # | Criterion | Evidence |
| --- | --- | --- |
| 1.1 | `POST /api/v1/videos` accepts MP4/MOV/MKV/AVI/WEBM and rejects other extensions with `415` | `qa_e2e_full_system.py`: `.exe` upload → `415` |
| 1.2 | Unreadable video content is rejected with `422` and no video record is left in `processing` state | `.mp4` containing text → `422` |
| 1.3 | A valid upload returns `201` with `frame_count > 0` and `event_count > 0` | demo run: 8 frames, 8 events |
| 1.4 | `processing.observation_mode` is `florence2` or `simulated`; demo mode always reports `simulated` | demo run: `mode=simulated` |
| 1.5 | Every simulated observation is labelled `[simulated]` in its description and carries `attributes.simulated = true` | event drawer + `GET /api/v1/events` |
| 1.6 | Frames are retrievable as metadata and as JPEG images | `GET /api/v1/videos/{id}/frames`, `GET /api/v1/frames/{id}/image` → `200`, JPEG magic bytes |
| 1.7 | Sampling interval and frame cap are operator-controlled and validated | `interval_seconds` (`0 < x ≤ 600`), `max_frames` (`1–5000`) |

---

## FR-2 — Explainable, rule-based security alerts with operator triage

**Requirement.** Deterministic, explainable rules convert observations into
alerts. Operators can inspect the evidence and acknowledge alerts. An
acknowledgement records triage only; it must never delete or rewrite evidence.

**Acceptance criteria**

| # | Criterion | Evidence |
| --- | --- | --- |
| 2.1 | A person detected in a configured restricted zone raises a `RESTRICTED_ZONE_PERSON` alert at the configured severity | demo run: 8 alerts, high severity present |
| 2.2 | A vehicle detected in a configured restricted zone raises `RESTRICTED_ZONE_VEHICLE` | alert console rows |
| 2.3 | A person visible across `loitering_min_consecutive_frames` consecutive sampled frames raises `LOITERING_PERSON` | alert console rows |
| 2.4 | Each alert message names the rule id, zone/label, video time and frame number | `GET /api/v1/alerts` |
| 2.5 | `POST /api/v1/alerts/{id}/acknowledge` returns `200` and `status = acknowledged`; a second call returns `409` | E2E checks "acknowledge" + "re-acknowledging" |
| 2.6 | Acknowledging does not change the linked event or delete the alert | event/alert rows unchanged apart from status/timestamps |
| 2.7 | The alert drawer exposes the source frame and links back to the event | Alert Console drawer |

---

## FR-3 — Grounded natural-language analysis with persistent conversations

**Requirement.** An operator can ask security questions in natural language and
receive answers built only from stored records, with citations. Follow-up
questions stay in the same conversation and keep the patrol/video context. When
the local language model is unavailable, the deterministic answer is returned and
the fallback is disclosed.

**Acceptance criteria**

| # | Criterion | Evidence |
| --- | --- | --- |
| 3.1 | Answers list supporting evidence records (ids, timestamps, descriptions) | E2E: `evidence=3` (alert case), `evidence=17` (summary) |
| 3.2 | A follow-up with `conversation_id` reuses the video scope and persists both turns | UI: 4 messages, `event_search` scoped to video `e176dec1…` |
| 3.3 | Conversations are isolated by caller-supplied `user_id`; another user gets `404` | E2E: "conversation is isolated per caller" |
| 3.4 | An unknown `user_id` is rejected with `404`, not a `500` | `test_unknown_caller_user_is_rejected_not_failed` |
| 3.5 | When Ollama is unreachable the response is `generation_mode=template`, `llm_used=false` with a reason | E2E: reason `Ollama is not reachable … ConnectTimeout` |
| 3.6 | The agent never claims an object/activity that is not in stored records | empty-window answers state "no records" |
| 3.7 | The agent cannot execute arbitrary SQL, shell or Python | tool layer is a fixed read-only allowlist (`agent_tools.py`) |

---

## FR-4 — Operational dashboard over live API data

**Requirement.** A single-operator dashboard exposes patrols, events, alerts,
telemetry and the analyst, with every number derived from the API.

**Acceptance criteria**

| # | Criterion | Evidence |
| --- | --- | --- |
| 4.1 | No hardcoded metrics, events or answers in the frontend | dashboard footer "metrics derived from live API totals"; counts match API |
| 4.2 | Dashboard, Video Intelligence, Video Investigation, Events, Alerts, Telemetry and Analyst routes load without runtime errors | browser session: only React Router future-flag warnings |
| 4.3 | Frame gallery renders stored JPEGs | 8 images, `naturalWidth=320`, `complete=true` |
| 4.4 | Event filters are server-side and reflected in totals | `source`, `object_type`, time range filters |
| 4.5 | Alert acknowledgement updates the open/acknowledged counters in place | UI: open 31→30, acknowledged 5→6 |
| 4.6 | Telemetry charts and GPS plot render stored samples only, labelled simulated | 19 replay samples, "Simulated telemetry" notice |
| 4.7 | Production build type-checks and succeeds | `bun run build` → 2196 modules, built in 5.95 s |

---

## Out of scope (explicit)

Authentication/authorisation, multi-tenant users, asynchronous job queues,
multi-object tracking, identity recognition, georeferenced map overlays and
production hardening are **not** implemented. See
[ASSUMPTIONS_AND_LIMITATIONS.md](ASSUMPTIONS_AND_LIMITATIONS.md).
