# Drone Security Analyst Agent

A local drone security operations console. Upload patrol footage, sample frames
with PyAV, analyze them with **Florence-2** (or a clearly-labelled deterministic
demo provider), persist observations, rule alerts and telemetry in PostgreSQL,
then investigate everything through a React dashboard and a grounded
natural-language analyst.

**Ground rule of the whole project:** simulated observations are never presented
as model output, and the agent never states a fact that is not backed by a stored
record.

| Phase | Delivered |
| --- | --- |
| 1 | Foundation: FastAPI, SQLAlchemy/Alembic schema, PostgreSQL 16 + pgvector, Docker |
| 2 | Video pipeline, Florence-2 integration, event builder, rule engine, telemetry, LangGraph analyst |
| 3 | React operations dashboard: videos, investigation, events, alerts, telemetry, chat |
| 4 | Model validation, end-to-end QA, security review, submission documentation |

## Contents

- [Features](#features)
- [Architecture](#architecture)
- [Technologies](#technologies)
- [Prerequisites](#prerequisites)
- [Setup](#setup)
- [Run the backend](#run-the-backend)
- [Run the frontend](#run-the-frontend)
- [Demo walkthrough](#demo-walkthrough)
- [API](#api)
- [Configuration](#configuration)
- [Verification](#verification)
- [Documentation](#documentation)
- [Known limitations](#known-limitations)
- [Submission checklist](#submission-checklist)

## Features

**Video intelligence**
- Upload MP4/MOV/MKV/AVI/WEBM with size, extension and decodability checks.
- Interval sampling with PyAV; JPEG frames stored per video with a manifest.
- Florence-2 Base provider: lazy loading, `auto`/`cpu`/`cuda` device, FP16 on
  CUDA, CPU fallback, out-of-memory handling, explicit unload.
- Deterministic simulated provider for demos — labelled at the data layer, API,
  UI and in prose.
- Event de-duplication (`object_detected` / `object_repeated`) by category,
  location label and coarse movement.

**Explainable alerts**
- `RESTRICTED_ZONE_PERSON`, `RESTRICTED_ZONE_VEHICLE`, `LOITERING_PERSON`.
- Messages name the rule, zone, video time and frame.
- Acknowledge to record triage; evidence is never deleted or rewritten.

**Telemetry**
- CSV/JSON upload with per-row validation and UTC normalisation, idempotent
  dedupe, replay in chronological order, event correlation by drone + time.
- Optional MQTT ingestion (implemented, disabled by default, not broker-tested).

**Grounded analyst**
- LangGraph `understand → plan → execute → respond` over a read-only tool
  allowlist; no arbitrary SQL/shell/Python.
- Evidence cards with record ids and timestamps; conversation persistence,
  follow-ups and per-caller isolation.
- Optional Ollama rephrasing; any invented identifier is rejected and the
  deterministic answer is returned with the reason disclosed.

**Dashboard**
- Operations overview, Video Intelligence, Video Investigation (timeline,
  frames, alerts, analyst), Security Events (filters, CSV export), Alert Console,
  Drone Telemetry, AI Analyst.

## Architecture

```mermaid
flowchart LR
    UI["React dashboard<br/>Vite :5173"] -->|/api, /health| API["FastAPI :8000"]
    API --> DB[("PostgreSQL 16<br/>+ pgvector")]
    API --> FS[("data/videos<br/>data/frames<br/>data/telemetry")]
    API --> V["Florence-2<br/>(optional torch)"]
    API --> R["Event builder<br/>+ rules"]
    API --> L["Ollama<br/>(optional)"]
```

Full component responsibilities, pipeline sequence diagram, agent workflow,
schema design and safety considerations:
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Technologies

| Layer | Technology |
| --- | --- |
| API | FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, Uvicorn |
| Data | PostgreSQL 16, pgvector, psycopg 3 |
| Video | PyAV, OpenCV (headless), Pillow, NumPy |
| Vision | Florence-2 Base via transformers (optional extra) |
| Agent | LangGraph, LangChain tools, optional Ollama (Qwen2.5-1.5B-Instruct) |
| UI | React 18, Vite 5, TypeScript 5, Tailwind CSS 4, Recharts, Lucide |
| Tooling | pytest, Ruff, Docker Compose, Bun (or Node 20+) |

## Prerequisites

- Windows 11 (commands use PowerShell; Git Bash works too) or Linux/macOS
- Python **3.11**
- Docker Desktop with WSL2 backend (PostgreSQL)
- Bun 1.1+ or Node.js 20+ (verified with Bun 1.4.2)
- Optional: NVIDIA GPU + CUDA-enabled PyTorch for Florence-2 on GPU
- Optional: Ollama for LLM-rephrased answers

## Setup

```powershell
cd drone-security-analyst-phase1\drone-security-analyst-phase1
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[dev]"
Copy-Item .env.example .env
```

Start PostgreSQL and apply the migration:

```powershell
docker compose up -d postgres
docker compose ps
.\.venv\Scripts\python.exe -m alembic upgrade head
```

Alembic reads `DATABASE_URL` from the **environment**, not from `.env`:

```powershell
$env:DATABASE_URL = "postgresql+psycopg://drone_app:CHANGE_ME_LOCAL_ONLY@localhost:5432/drone_security"
.\.venv\Scripts\python.exe -m alembic current   # -> 42377773d567 (head)
```

> Replace the placeholder password in `.env` and in the command above with the
> one you chose. `.env` is gitignored.

### Optional: real Florence-2 inference

```powershell
# CPU build (works, ~9 s per frame on this laptop)
pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
pip install -e ".[vision]"

# Verify the GPU/CPU decision before relying on it
python -c "import torch; print(torch.__version__, torch.cuda.is_available())"

# Genuine single-image validation (writes docs/florence2_real_*.json/txt)
.\.venv\Scripts\python.exe scripts\validate_florence2_real.py --device auto
```

`transformers` must stay **< 4.50** (pinned in the `vision` extra); Florence-2's
remote code fails to load on 5.x and on 4.57.

### Optional: local Ollama

```powershell
ollama pull qwen2.5:1.5b-instruct
```

With `AGENT_LLM_MODE=auto` the agent uses it when reachable and otherwise returns
the deterministic template answer with `llm_used=false` and a reason.

## Run the backend

```powershell
cd backend
..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

- Swagger UI: <http://127.0.0.1:8000/docs>
- Health: <http://127.0.0.1:8000/health>

Run it from `backend/` (or with `--app-dir backend` from the root) so the default
storage paths resolve as documented.

## Run the frontend

```powershell
cd frontend
bun install
bun run dev
```

Open <http://127.0.0.1:5173>. Vite proxies `/api` and `/health` to
`http://127.0.0.1:8000`, so no CORS configuration is needed for the default setup.

| Command | Purpose |
| --- | --- |
| `bun run dev` | Dev server on 127.0.0.1:5173 with API proxy |
| `bun run typecheck` | `tsc --noEmit` strict check |
| `bun run build` | Type check + production build to `frontend/dist` |
| `bun run preview` | Serve the build on 127.0.0.1:4173 (also proxied) |

To call a backend on another origin, set `VITE_API_BASE_URL` and add the frontend
origin to `CORS_ORIGINS`.

## Demo walkthrough

A full 5–7 minute narration is in [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md), with a
pre-flight list in [docs/DEMO_CHECKLIST.md](docs/DEMO_CHECKLIST.md).

1. Start PostgreSQL, the API and Vite; confirm **LINK STABLE** in the sidebar.
2. **Video Intelligence** → provider **Demo (simulated)**, scene `main gate`,
   drone `SIM-DRONE-01`, interval `1`, max frames `8`; upload a short clip.
3. **Open investigation** → Frames tab (real JPEGs), Event timeline, Alerts tab.
4. **Alert Console** → open a HIGH alert, acknowledge it, watch the counters.
5. **Drone Telemetry** → charts and stored GPS route. Import samples if empty:
   ```powershell
   curl.exe -X POST "http://127.0.0.1:8000/api/v1/telemetry/upload" -F "file=@samples\telemetry_simulated.csv;type=text/csv"
   ```
6. **AI Analyst** → "Summarize today's patrol." then "Which vehicles were detected?"

To use the real model for the upload, pick **Florence-2 (requires torch)** and
keep max frames at 2 — CPU inference takes ~9 s per frame.

## API

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health` | Liveness |
| POST | `/api/v1/videos` | Upload + process (multipart; `vision_mode`, `interval_seconds`, `max_frames`, `location_label`, `drone_id`) |
| GET | `/api/v1/videos` | Paginated patrols (`status`, `page`, `page_size`) |
| GET | `/api/v1/videos/{id}` | Detail with frame/event/alert counts and latest job |
| GET | `/api/v1/videos/{id}/frames` | Extracted frame metadata |
| GET | `/api/v1/videos/{id}/summary` | Deterministic patrol summary |
| GET | `/api/v1/videos/{id}/media` | Stored video (supports range requests) |
| GET | `/api/v1/frames/{id}/image` | Extracted JPEG |
| POST | `/api/v1/frames/search` | Cosine search over embeddings (empty until embeddings are generated) |
| GET | `/api/v1/events` | Search events (`start_time`, `end_time`, `object_type`, `event_type`, `video_id`, `source`, `location_label`) |
| GET | `/api/v1/events/{id}` | One event |
| GET | `/api/v1/alerts` | Alerts (`status`, `severity`, `rule_id`, `video_id`) |
| GET | `/api/v1/alerts/{id}` | One alert |
| POST | `/api/v1/alerts/{id}/acknowledge` | Triage an open alert (`409` if not open) |
| GET | `/api/v1/telemetry` | Query stored samples (`drone_id`, time range) |
| POST | `/api/v1/telemetry/upload` | CSV or JSON ingestion |
| POST | `/api/v1/telemetry/replay` | Chronological replay of stored samples |
| POST | `/api/v1/agent/query` | Ask a question (`question`, `conversation_id?`, `video_id?`, `user_id?`, `llm_mode?`) |
| POST | `/api/v1/agent/conversations` | Create a conversation shell |
| GET | `/api/v1/agent/conversations` | List conversations (`user_id`) |
| GET | `/api/v1/agent/conversations/{id}` | Conversation with messages |
| GET | `/api/v1/agent/conversations/{id}/messages` | Message history |

List endpoints share `Page<T>`: `{items, total, page, page_size, pages}`,
`page_size` ≤ 200.

Example:

```bash
curl -X POST "http://127.0.0.1:8000/api/v1/agent/query" \
  -H "Content-Type: application/json" \
  -d '{"question":"Why was this alert generated?","video_id":"<video-id>"}'
```

## Configuration

All settings live in `.env` (see `.env.example`). Secrets stay out of Git.

| Variable | Default | Notes |
| --- | --- | --- |
| `DATABASE_URL` | `postgresql+psycopg://…@localhost:5432/drone_security` | Also required in the shell for Alembic |
| `VIDEO_STORAGE_DIR` | `./data/videos` | Uploaded clips |
| `FRAME_STORAGE_DIR` | `./data/frames` | Extracted frames + manifests |
| `TELEMETRY_STORAGE_DIR` | `./data/telemetry` | Raw telemetry archive |
| `MAX_UPLOAD_SIZE_BYTES` | `536870912` (512 MB) | Video cap |
| `FRAME_SAMPLE_INTERVAL_SECONDS` | `2.0` | Default sampling interval |
| `MAX_FRAMES_PER_VIDEO` | `500` | Default frame cap |
| `VISION_MODE` | `auto` | `auto` / `florence2` / `demo` |
| `VISION_MODEL_ID` | `microsoft/Florence-2-base` | Model or local path |
| `VISION_DEVICE` | `auto` | `auto` / `cpu` / `cuda` |
| `VISION_ALLOW_FP16` | `true` | FP16 only applied on CUDA |
| `VISION_FALLBACK_TO_DEMO` | `true` | Fall back instead of failing the upload |
| `RESTRICTED_ZONES` | `main gate,warehouse` | Zone labels matched against the scene label |
| `LOITERING_MIN_CONSECUTIVE_FRAMES` | `3` | Loitering threshold |
| `TELEMETRY_MAX_UPLOAD_BYTES` | `10485760` | Telemetry cap |
| `MQTT_ENABLED` | `false` | Optional live ingestion |
| `AGENT_LLM_MODE` | `auto` | `auto` / `ollama` / `template` |
| `OLLAMA_BASE_URL` / `OLLAMA_MODEL` | `http://127.0.0.1:11434` / `qwen2.5:1.5b-instruct` | Local model |
| `CORS_ORIGINS` | loopback dev origins | Only needed for direct cross-origin calls |

## Verification

```powershell
# Backend
.\.venv\Scripts\python.exe -m compileall -q backend/app
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m pytest

# End-to-end workflow (API must be running)
.\.venv\Scripts\python.exe scripts\qa_e2e_full_system.py
.\.venv\Scripts\python.exe scripts\qa_e2e_full_system.py --vision-mode florence2

# Real model, one image
.\.venv\Scripts\python.exe scripts\validate_florence2_real.py

# Frontend
cd frontend
bun run typecheck
bun run build
```

Results for this submission (2026-12-02): **70 backend tests passed** (1 expected
skip), **Ruff clean**, **TypeScript pass**, **production build pass**,
**33/33 demo E2E checks**, **26/26 Florence-2 E2E checks**, and a real Florence-2
inference run on CPU. Details, including what could not be verified:
[docs/QA_TEST_REPORT.md](docs/QA_TEST_REPORT.md).

## Documentation

| Document | Contents |
| --- | --- |
| [FEATURE_SPECIFICATION.md](docs/FEATURE_SPECIFICATION.md) | Requirements with acceptance criteria |
| [ARCHITECTURE.md](docs/ARCHITECTURE.md) | Diagrams, components, pipeline, agent workflow, schema, safety |
| [QA_TEST_REPORT.md](docs/QA_TEST_REPORT.md) | Test cases, expected vs actual, defects, limitations |
| [MODEL_EXPERIMENTS.md](docs/MODEL_EXPERIMENTS.md) | Florence-2 measurements, BLIP/CLIP comparison, failure modes |
| [ASSUMPTIONS_AND_LIMITATIONS.md](docs/ASSUMPTIONS_AND_LIMITATIONS.md) | Simulated vs real, georeferencing, confidence, identity, auth, MQTT |
| [AI_TOOL_USAGE.md](docs/AI_TOOL_USAGE.md) | How AI tooling was used and verified |
| [DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) / [DEMO_CHECKLIST.md](docs/DEMO_CHECKLIST.md) | 5–7 minute demo and pre-flight |
| [GIT_READINESS.md](docs/GIT_READINESS.md) | Repository state, ignore rules, commit plan |
| [VIDEO_PIPELINE.md](docs/VIDEO_PIPELINE.md) / [AGENT.md](docs/AGENT.md) | Phase 2 design details |
| `docs/screenshots/` | Genuine screenshots of the running app |

## Known limitations

- **No authentication, authorization or RBAC.** Single-operator loopback
  deployment only; `user_id` isolation is caller-supplied, not access control.
- **Synchronous processing.** Long clips block the upload request; no queue/worker.
- **No georeferencing.** Scene labels are operator metadata; the GPS view is a
  schematic plot without a basemap.
- **No identity recognition.** Object categories only; loitering means repeated
  visible presence, not intent.
- **No confidence scores from Florence-2 `<OD>`**, so none are stored.
- **Semantic frame search is scaffolding**: pgvector and the endpoint exist, but no
  embedding model runs, so it returns no matches.
- **MQTT is implemented but not broker-tested.**
- **CUDA/FP16 not benchmarked here**: the installed PyTorch build is CPU-only.
- **One ~746 kB JS chunk** (Recharts-heavy); Vite warns at 500 kB.
- No frontend test runner or linter is configured.

## Submission checklist

1. Confirm the three services start from a clean shell (PostgreSQL, API, Vite).
2. Run the verification commands above and keep the output.
3. Capture the demo following `docs/DEMO_SCRIPT.md`.
4. Create a **private** GitHub repository — the project directory is **not** a Git
   repository yet; see [GIT_READINESS.md](docs/GIT_READINESS.md) for the exact plan.
5. Invite **`assignments@flytbase.com`** as a collaborator (manual step; no
   invitation has been sent).
6. Never commit `.env`, `data/` media, `.venv/`, `node_modules/` or `dist/`.
