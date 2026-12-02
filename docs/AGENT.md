# Security Analyst Agent (Phase 2)

The agent answers natural-language questions about recorded drone surveillance
using only stored videos, frames, security events, alerts and telemetry. It keeps
conversations in PostgreSQL, runs a controlled read-only tool layer, and never
executes arbitrary SQL, Python or shell commands.

**Grounding rules**

- Every factual answer cites the records that support it ([event …], [alert …],
  [telemetry …] plus a "Supporting records" footer).
- Florence-2 observations, simulated demo observations, inferred conclusions and
  missing data are always distinguished.
- When nothing matches, the agent says so instead of inventing activity.
- When the local LLM is unavailable, the deterministic template answer is returned
  with `llm_used: false` and a `llm_fallback_reason`; template text is never
  presented as model output.

## Architecture

```
POST /api/v1/agent/query
        │
        ▼
Conversation service ─── Postgres: agent_conversations, agent_messages
        │  context: last_video_id, last_alert_id, last_event_ids,
        │           last_object_types, last_time_range, last_intent
        ▼
AgentRuntime (LangGraph StateGraph)
  understand → plan → execute tools → respond
        │              │
        │              ├── search_events          (security_events)
        │              ├── search_alerts          (security_alerts ⋈ security_events)
        │              ├── get_video / list_videos (videos)
        │              ├── get_video_frames       (frames)
        │              ├── query_telemetry        (telemetry_records)
        │              ├── correlate_event_telemetry
        │              ├── summarize_activity
        │              └── explain_alert          (rule catalog)
        ▼
Answer (template or LLM rephrasing) + evidence + assumptions + missing data
```

### LangGraph workflow

```
      ┌────────────┐     ┌────────┐     ┌───────────────┐     ┌─────────┐
START │ understand │ ──▶ │  plan  │ ──▶ │ execute tools │ ──▶ │ respond │ END
      └────────────┘     └────────┘     └───────────────┘     └─────────┘
```

- `understand` resolves time ranges, object categories, locations, identifiers and
  the intended operation with the deterministic parser in
  `backend/app/services/agent_nlu.py`.
- `plan` maps the intent to a fixed list of allowed tools (no free-form tooling).
- `execute` runs those tools through SQLAlchemy and collects evidence.
- `respond` returns the deterministic report, optionally rephrased by the local LLM.

If LangGraph is not installed the same nodes run sequentially, so functionality
does not depend on the optional package (`langgraph` is in the `agent` extra and
the live smoke test reported `langgraph: true`).

### Intent routing

| Question | Intent | Tools |
| --- | --- | --- |
| "What suspicious activity occurred today?" | activity_summary | summarize_activity |
| "Which people were detected near the main gate?" | event_search | search_events |
| "Was the same object observed in multiple frames?" | event_search (object_repeated) | search_events |
| "Show all high-priority security alerts." | alert_list | search_alerts |
| "Why was alert <id> generated?" | explain_alert | explain_alert |
| "Why did the loitering rule fire?" | explain_rule | rule catalog |
| "Summarize this patrol video." | video_summary | get_video, build_video_summary |
| "Show the drone telemetry in the last 24 hours." | telemetry | query_telemetry |
| "Which frame contains the person detection?" | frame_lookup | search_events, get_video_frames |
| "Why was this alert generated?" (no ID/context) | clarify | — |

Time parsing supports `today`, `yesterday`, `the last N hours`, `this morning`,
`this afternoon`, `tonight`, ISO dates, and "between 10 AM and 12 PM" (today's UTC
date, noted as an assumption). With no time range the agent searches the last 24
hours and says so, unless the question is scoped to a video, in which case the
video's processed window is used.

## Telemetry ingestion

`telemetry_records` (existing table) stores the core columns; heading, flight,
camera and GPS status and the `simulated` flag live in the existing `payload` JSON
column. **No migration was required** (Alembic stays at `42377773d567`).

CSV header:

```csv
drone_id,timestamp,latitude,longitude,altitude_m,speed_mps,heading_deg,battery_percent,flight_status,camera_status,gps_status,simulated
SIM-DRONE-01,2026-12-02T10:00:00Z,51.50000,-0.12000,120.0,7.5,90,96,in_flight,ok,ok,true
```

JSON accepts an array, a single object, or `{"records": [...], "simulated": true}`:

```json
{"records": [
  {"droneId": "SIM-DRONE-01", "timestamp": "2026-12-02T10:00:00Z",
   "lat": 51.5, "lon": -0.12, "altitude": 120, "speed": 7.5,
   "heading": 90, "battery": 96, "status": "in_flight", "simulated": true}
]}
```

Behaviour:

- Pydantic validates every record; aliases (`droneId`, `lat`, `lon`, `battery`,
  `status`) are accepted.
- Naive timestamps are interpreted as UTC; aware timestamps are converted to UTC.
- Malformed rows are rejected with a reason and their row number; valid rows in the
  same file are still stored (`accepted` / `rejected` / `rejections`).
- Latitude and longitude must be supplied together.
- A record duplicating a stored sample from the same drone within
  `TELEMETRY_DUPLICATE_WINDOW_SECONDS` (default 0.5 s) is skipped, so re-uploading
  a file is idempotent. Uploaded files are retained under
  `TELEMETRY_STORAGE_DIR` for auditability.
- Replay returns stored records in chronological order; it never interpolates.
- Correlation picks the nearest telemetry sample within
  `TELEMETRY_CORRELATION_TOLERANCE_SECONDS` (default 300 s). When the event's
  video records a `drone_id` (upload query parameter `drone_id`), only that drone's
  telemetry is considered. With no sample in range, the answer says so.

Optional MQTT live ingestion (`docker compose --profile mqtt up -d mosquitto`):

```text
MQTT_ENABLED=true
MQTT_HOST=localhost
MQTT_PORT=1883
MQTT_TOPIC=drone/telemetry/+
```

Payloads use the same JSON schema; `paho-mqtt` is the `mqtt` extra. If the broker
or package is missing, the API still starts and only logs a warning.

The sample dataset in [`samples/telemetry_simulated.csv`](../samples/telemetry_simulated.csv)
is deterministic and every row is marked `simulated=true`. `scripts/make_sample_telemetry.py`
regenerates it.

## API

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/api/v1/telemetry/upload` | Upload CSV/JSON telemetry |
| POST | `/api/v1/telemetry/replay` | Replay stored telemetry chronologically |
| GET | `/api/v1/telemetry` | Paginated telemetry query |
| POST | `/api/v1/agent/query` | Ask a question |
| POST | `/api/v1/agent/conversations` | Create a conversation |
| GET | `/api/v1/agent/conversations` | List conversations (`user_id` isolates) |
| GET | `/api/v1/agent/conversations/{id}` | Conversation + messages |
| GET | `/api/v1/agent/conversations/{id}/messages` | Message history |
| GET | `/api/v1/videos/{video_id}/summary` | Deterministic video summary |
| POST | `/api/v1/videos` | Now also accepts a `drone_id` query parameter |

```powershell
curl.exe -X POST "http://127.0.0.1:8000/api/v1/telemetry/upload" -F "file=@samples\telemetry_simulated.csv;type=text/csv"
curl.exe "http://127.0.0.1:8000/api/v1/telemetry?drone_id=SIM-DRONE-01&page_size=20"
curl.exe -X POST "http://127.0.0.1:8000/api/v1/telemetry/replay" -H "Content-Type: application/json" -d "{\"drone_id\":\"SIM-DRONE-01\",\"limit\":50}"
curl.exe -X POST "http://127.0.0.1:8000/api/v1/agent/query" -H "Content-Type: application/json" -d "{\"question\":\"Which people were detected near the main gate?\"}"
curl.exe "http://127.0.0.1:8000/api/v1/videos/<video_id>/summary"
```

## Example conversations

Recorded from a real demo run (`vision_mode=demo`, 4 frames, 3 events, 3 alerts,
all observations marked simulated). IDs change on every new run.

**User:** Summarize this patrol video.

> Patrol summary: patrol.mp4 (video 64a6e4db-…). 4 frames were sampled and 3
> security events were stored. Objects observed: 1 car, 2 person. The earliest
> supporting event is 2026-12-02T07:12:51.116894Z in frame 0: [simulated] person
> detected at main gate [event 13d3d152-…]. 3 rule-based alert(s): high
> RESTRICTED_ZONE_PERSON [alert 0819a6bb-…]; medium LOITERING_PERSON [alert
> 1e254def-…]; medium RESTRICTED_ZONE_VEHICLE [alert d391b5a9-…]. All
> observations for this video are simulated demo observations, not Florence-2 model
> output. 3 telemetry sample(s) from drone SIM-DRONE-01 fall inside the video
> window.

**User:** When was the person first detected? (same conversation)

> The earliest matching event occurred at 2026-12-02T07:12:51.116894Z in frame 0
> at main gate: [simulated] person detected at main gate (simulated observation)
> [event 13d3d152-…]. 2 matching event(s) are stored in the video window.

**User:** Which vehicles were detected near the warehouse?

> No stored security events match location 'warehouse', video 64a6e4db-… in the
> video window … I found no records to support an answer; no activity is inferred.

**User:** Was the same object observed in multiple frames?

> 1 stored event(s) match event type object_repeated … — … person object_repeated
> at main gate, frame 2, 3 consecutive frames [event d9d5bae0-…]. All listed
> observations are simulated demo observations, not Florence-2 model output.

**User:** Summarize activity between 10 AM and 12 PM.

> Between 2026-12-02T10:00:00Z and 2026-12-02T12:00:00Z UTC, the stored records
> contain 0 security event(s). No event records support a conclusion for this
> window; nothing is inferred beyond the stored data. Telemetry is unavailable for
> this window, so no flight data is reported.

**User:** Why was alert 0819a6bb-… generated?

> Alert 0819a6bb-… is a high alert from rule RESTRICTED_ZONE_PERSON (Person in
> restricted zone). Why it fired: the video pipeline labelled the scene with an
> operator-supplied location label … It does not identify the person … Supporting
> event 13d3d152-… (object_detected, person) occurred at … in frame 0.

**User:** Why was this alert generated? (new conversation, no context)

> Which alert should I explain? Give an alert ID, or ask about a specific rule (for
> example: 'why did the loitering rule fire?').

**User:** Show the drone telemetry in the last 24 hours.

> 3 telemetry record(s) in the last 24 hours for drone SIM-DRONE-01. First sample:
> … | last sample: …. Altitude: 120.0–122.0 m. Ground speed: 7.5 m/s. Battery:
> 80–82% (latest 82%). Latest position: 51.52000, -0.12200 (heading 90.0, status
> returning). All of these telemetry samples are clearly labelled simulated demo
> data.

## Model configuration

- Primary reasoning model: **Qwen2.5-1.5B-Instruct** via **Ollama**
  (`ollama pull qwen2.5:1.5b-instruct`; `OLLAMA_BASE_URL`, `OLLAMA_MODEL`).
  No paid API key is used and the browser never sees a key.
- `AGENT_LLM_MODE=auto` (default): use Ollama when reachable and the model is
  present, otherwise template. `ollama` forces the model or template with a reported
  reason. `template` never calls the model.
- The model is **lazy**: nothing is loaded at startup; each query probes
  `/api/tags` with a short timeout (cached ~15 s).
- **One heavy model at a time**: before any Ollama call the agent releases loaded
  Florence-2 instances through `backend/app/services/model_runtime.py`, so Florence-2
  and Qwen never share the 4 GB GPU. Florence-2 registers itself when loaded and
  unloads on demand.
- The LLM only rephrases the verified report plus retrieved records; identifiers
  in its output must exist in the evidence, otherwise the template answer is used
  (`llm_fallback_reason` explains why).
- CPU fallback is inherent: without Ollama the deterministic template works
  everywhere.

## Memory and context

- `agent_conversations` / `agent_messages` persist each turn (question, answer,
  intent, tools used, generation mode, evidence IDs) with no extra infrastructure.
- The last `AGENT_CONTEXT_MESSAGE_LIMIT` (12) messages are given to the LLM.
- The conversation `context` JSON keeps `last_video_id`, `last_event_ids`,
  `last_alert_id`, `last_object_types`, `last_time_range` and `last_intent`, so
  follow-ups ("When was the person first detected?") stay on the same patrol.
- Conversations are isolated by caller-supplied `user_id`: a mismatch is a 404.
- LangGraph checkpointing is not used; PostgreSQL already stores the conversation
  and adding a checkpointer would duplicate state.

## Testing

```powershell
python -m pytest
ruff check .
```

The suite (70 tests) covers CSV/JSON ingestion, malformed records, UTC
normalisation, persistence and dedupe, replay ordering, event–telemetry
correlation, tool execution, intent parsing, template and LLM-fallback answers,
evidence references, conversation persistence/isolation, follow-ups, summaries and
the missing-video path. No test needs a model download or paid API.

## Limitations and next steps

- Frames are timestamped when processed, not by the drone's capture clock, so
  telemetry correlation is only meaningful when both clocks are aligned (the demo
  dataset is built around the processed window).
- Telemetry core columns cannot hold all requested fields; heading and the status
  flags are read from the `payload` JSON column, which the agent understands.
- Detections are per frame; dedupe is per category/location/movement, not full
  multi-object tracking. No identity recognition.
- `frames.embedding` stays empty until an embedding model exists, so semantic frame
  search honestly returns nothing.
- Zone rules rely on the operator-supplied scene label, not georeferenced flight
  paths.
- MQTT ingestion is implemented but was not exercised against a live broker here.
- Ollama was not running on this machine during verification; the LLM path is
  therefore verified only through its deterministic fallback and monkeypatched tests.
- Processing still runs inside the upload request; a queue worker is the natural
  next step.
