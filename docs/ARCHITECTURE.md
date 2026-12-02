# Architecture

## 1. System context

The system is a single-operator, local deployment: a FastAPI service, PostgreSQL
with pgvector, an optional local Ollama model, and a React dashboard served by
Vite. No cloud service, paid API key or external network dependency is required
at runtime.

```mermaid
flowchart LR
    Operator["Security operator<br/>(browser)"] -->|HTTPS? no: HTTP on loopback| UI["React dashboard<br/>Vite 5173"]
    UI -->|"/api, /health (proxy)"| API["FastAPI<br/>uvicorn 127.0.0.1:8000"]
    API --> DB[("PostgreSQL 16<br/>+ pgvector")]
    API --> FS[("Local storage<br/>data/videos, data/frames,<br/>data/telemetry/private")]
    API --> VISION["Florence-2 provider<br/>(optional torch)"]
    API --> RULES["Event builder +<br/>rule engine"]
    API --> LLM["Ollama<br/>qwen2.5:1.5b-instruct<br/>(optional)"]
    MQTT["MQTT broker<br/>(optional profile)"] --> API
```

## 2. Components and responsibilities

| Component | Location | Responsibility |
| --- | --- | --- |
| API application | `backend/app/main.py` | Routers, CORS allowlist, lifespan (MQTT start/stop), health |
| Video routes | `backend/app/api/routes/videos.py` | Upload validation, streaming to disk, synchronous pipeline, media/summary/frames |
| Frame extraction | `backend/app/services/frame_extraction.py` | PyAV probing, interval sampling, JPEG writing |
| Vision providers | `backend/app/services/florence2.py`, `observations.py` | Florence-2 inference; deterministic simulated provider |
| Model coordinator | `backend/app/services/model_runtime.py` | Registers/unloads vision models so Florence-2 and Qwen never share VRAM |
| Event builder | `backend/app/services/event_builder.py` | Observation → event drafts, de-duplication by category/location/movement |
| Rules | `backend/app/services/rules.py` | Three explainable rules and their rule catalogue |
| Pipeline | `backend/app/services/pipeline.py` | Orchestrates sampling → inference → persistence → alerts, records failures |
| Telemetry | `backend/app/services/telemetry.py` | CSV/JSON/MQTT validation, dedupe, query, replay, event correlation |
| Agent tools | `backend/app/services/agent_tools.py` | Read-only allowlisted queries returning data plus evidence |
| Agent workflow | `backend/app/services/agent_runtime.py` | LangGraph `understand → plan → execute → respond` |
| Conversations | `backend/app/services/agent.py` | Persistence, history, isolation, per-turn metadata |
| Dashboard | `frontend/src` | Pages, typed API client, charts, chat, upload with progress |

## 3. Video data pipeline

```mermaid
sequenceDiagram
    participant O as Operator (UI)
    participant A as FastAPI
    participant P as Pipeline
    participant F as PyAV
    participant V as Vision provider
    participant R as Event builder + rules
    participant D as PostgreSQL

    O->>A: POST /api/v1/videos (file + provider + scene label)
    A->>A: validate extension, stream to data/videos/<uuid>.mp4 (size capped)
    A->>F: probe_video() (codec, duration, dimensions)
    A->>D: INSERT videos (status=uploaded)
    A->>P: run_video_pipeline()
    P->>V: load provider (Florence-2 or simulated), one at a time
    loop each sampled frame
        P->>F: decode frame at timestamp
        F-->>P: JPEG in data/frames/<video_id>/frames/
        P->>D: INSERT frames
        P->>V: analyze(image)
        V-->>P: observations (labels, boxes, caption) or simulated set
        P->>R: consume(observations)
        R-->>P: event drafts (object_detected / object_repeated)
        P->>D: INSERT security_events
        P->>R: evaluate(draft)
        R-->>P: alerts (RESTRICTED_ZONE_PERSON, RESTRICTED_ZONE_VEHICLE, LOITERING_PERSON)
        P->>D: INSERT security_alerts (status=open)
    end
    P->>D: UPDATE video status, manifest.json, processing_jobs
    A-->>O: 201 {video, processing: mode, frames, events, alerts, timings}
```

Failure handling: every exception is recorded on the video (`status=failed`) and
in `processing_jobs.error_message`; a Florence-2 inference failure mid-video
switches the remaining frames to the simulated provider and records the
fallback reason on the job and video metadata.

## 4. Agent workflow

```mermaid
flowchart TD
    Q["POST /api/v1/agent/query<br/>question, conversation_id?, video_id?, user_id?"] --> C["Load/create conversation<br/>enforce user ownership"]
    C --> H["Load last 12 messages + context json"]
    H --> U["understand<br/>deterministic NLU: time range,<br/>object types, ids, intent"]
    U --> P["plan<br/>fixed tool allowlist per intent"]
    P --> E["execute<br/>SQLAlchemy read-only queries"]
    E --> V{"Evidence found?"}
    V -->|no| T["Answer: 'no stored records'<br/>+ missing_information"]
    V -->|yes| G{"Ollama reachable?"}
    G -->|no| T2["Deterministic template answer<br/>llm_used=false + reason"]
    G -->|yes| L["LLM rephrases verified report<br/>reject invented UUIDs"]
    L -->|rejected / error| T2
    T --> S["Persist messages + context<br/>return evidence, assumptions"]
    T2 --> S
    S --> R["Response: answer, evidence[],<br/>tools_used, generation_mode"]
```

The LLM never selects SQL or tools. It receives a report that was already built
from stored rows, and any identifier it returns that is not in the evidence set
causes the deterministic answer to be used instead
(`backend/app/services/agent_runtime.py::respond_node`).

## 5. Database and vector search

```mermaid
erDiagram
    VIDEOS ||--o{ FRAMES : contains
    VIDEOS ||--o{ SECURITY_EVENTS : produces
    VIDEOS ||--o{ PROCESSING_JOBS : tracks
    FRAMES ||--o{ SECURITY_EVENTS : evidence_for
    SECURITY_EVENTS ||--o{ SECURITY_ALERTS : raises
    USERS ||--o{ SECURITY_ALERTS : acknowledges
    USERS ||--o{ AGENT_CONVERSATIONS : owns
    AGENT_CONVERSATIONS ||--o{ AGENT_MESSAGES : contains
    TELEMETRY_RECORDS }o--|| VIDEOS : "correlated by drone_id + time"
```

- **pgvector** is enabled by the initial migration; `frames.embedding` is a
  `vector(384)` column served by `POST /api/v1/frames/search` (cosine distance).
- **No embedding model runs today**, so the column is empty and semantic search
  honestly returns zero matches. Keyword/time search over events is the working
  retrieval path.
- `telemetry_records` stores core columns plus a `payload` JSON column for
  heading and status flags, so Phase 2 needed no migration. Alembic head remains
  `42377773d567`.
- Indexes cover the common filters (video/time, severity/status, drone/time).

## 6. Human approval and safety

| Concern | Design |
| --- | --- |
| Alerts are advisory | Acknowledgement records triage only; it never deletes or edits the underlying event/frame |
| Simulated data is never disguised | Provider name (`florence2` / `simulated`), `[simulated]` description prefix, `attributes.simulated`, UI badges, agent prose |
| No identity recognition | Rules use object *categories*; no face recognition, no re-identification, no biometric storage |
| No safety-critical instructions | The agent's system prompt forbids operational instructions and identity claims |
| No arbitrary execution | Tools are a fixed allowlist of read-only SQLAlchemy queries; no `text()` SQL, no shell, no `eval` |
| Upload safety | Extension allowlist, UUID filenames, streamed size cap, PyAV probe before processing, caller paths never used |
| Zone logic is operator metadata | The scene label is supplied at upload; the system does not georeference frames |
| Resource safety | One vision model at a time; Florence-2 unloads before any LLM query |

## 7. Deployment topology (local)

| Process | Address | Purpose |
| --- | --- | --- |
| PostgreSQL 16 + pgvector | `127.0.0.1:5432` (Docker) | Persistence |
| FastAPI | `127.0.0.1:8000` | API + synchronous pipeline |
| Vite dev server | `127.0.0.1:5173` | Dashboard, proxies `/api` and `/health` |
| Ollama (optional) | `127.0.0.1:11434` | Local LLM rephrasing |
| Mosquitto (optional profile) | `127.0.0.1:1883` | MQTT telemetry ingestion |

All services bind loopback only. There is no authentication, so the system must
not be exposed beyond the local machine.
