# Video Intelligence Pipeline

Upload → sample frames with PyAV → analyze each frame (Florence-2 or the
deterministic demo provider) → persist observations/events → evaluate rules →
query events, alerts and frames through the API.

The pipeline reuses the existing schema (`videos`, `frames`, `security_events`,
`security_alerts`, `processing_jobs`). **No new migration is required** and the
applied revision `42377773d567` is unchanged:

- Sampled frame files and timestamps → existing `frames` table.
- One row per object observation (`event_type = object_detected`) and per
  repeated-presence streak (`object_repeated`) → existing `security_events`
  table. Raw labels, bounding boxes, frame number, video timestamp and the
  observation source live in the existing `attributes` JSON column.
- Rule results → existing `security_alerts` table (`rule_id`, `message` explain
  exactly which rule fired and why).
- Execution state, progress, fallback and errors → existing `processing_jobs`
  table and `videos.status` / `videos.metadata_json`.
- Per-video manifest → `data/frames/<video_id>/manifest.json` (path recorded in
  `videos.metadata_json.manifest_path`), including every frame's caption,
  provider and observation count.

## Components

| Module | Responsibility |
| --- | --- |
| `app/api/routes/videos.py` | Upload/process, list/detail videos, list frames |
| `app/api/routes/events.py` | Search events by time range, object/event type, video, source |
| `app/api/routes/alerts.py` | List/get/acknowledge alerts |
| `app/api/routes/frames.py` | Semantic search over precomputed frame embeddings |
| `app/services/frame_extraction.py` | PyAV probe + streaming periodic sampling to JPEG |
| `app/services/observations.py` | Observation types, label normalization, demo provider |
| `app/services/florence2.py` | Lazy Florence-2 loader (CUDA/CPU, FP16, batch 1) |
| `app/services/event_builder.py` | Deterministic events with dedupe/repetition/movement |
| `app/services/rules.py` | Restricted-zone and loitering rules |
| `app/services/pipeline.py` | Orchestration, manifest, persistence, failure recording |
| `app/services/search.py` | pgvector cosine search over `frames.embedding` |

## Endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health` | Unchanged liveness check |
| POST | `/api/v1/videos` | Upload (MP4/MOV/MKV/AVI/WEBM) and run the pipeline |
| GET | `/api/v1/videos` | Paginated video list (`status` filter) |
| GET | `/api/v1/videos/{video_id}` | Video details + counts + latest job |
| GET | `/api/v1/videos/{video_id}/frames` | Paginated sampled frames |
| GET | `/api/v1/events` | Search events (`start_time`, `end_time`, `object_type`, `event_type`, `video_id`, `source`) |
| GET | `/api/v1/events/{event_id}` | Single event |
| GET | `/api/v1/alerts` | Alerts (`status`, `severity`, `rule_id`, `video_id`) |
| GET | `/api/v1/alerts/{alert_id}` | Single alert |
| POST | `/api/v1/alerts/{alert_id}/acknowledge` | Mark an open alert acknowledged |
| POST | `/api/v1/frames/search` | Cosine-distance ranking for a 384-dim embedding |

Upload query parameters: `interval_seconds`, `max_frames`, `vision_mode`
(`auto` / `florence2` / `demo`), `location_label` (operator-supplied scene
annotation used by zone rules — not inferred geolocation).

## Configuration

All settings are environment variables (`.env` is loaded by `pydantic-settings`):

```
FRAME_SAMPLE_INTERVAL_SECONDS=2      # default 2 s sampling
MAX_FRAMES_PER_VIDEO=500             # bounded frame budget per video
MAX_UPLOAD_SIZE_BYTES=536870912      # 512 MB
VISION_MODE=auto                     # auto | florence2 | demo
VISION_MODEL_ID=microsoft/Florence-2-base
VISION_MODEL_PATH=                   # optional local checkpoint directory
VISION_DEVICE=auto                   # auto | cuda | cpu
VISION_ALLOW_FP16=true
VISION_FALLBACK_TO_DEMO=true
SCENE_LOCATION_LABEL=                # optional default scene label
RESTRICTED_ZONES=main gate,warehouse
PERSON_ZONE_SEVERITY=high
VEHICLE_ZONE_SEVERITY=medium
LOITERING_MIN_CONSECUTIVE_FRAMES=3
EVENT_REPEAT_MIN_FRAMES=3
```

### Observation modes

- `demo` – deterministic simulated provider. Every observation, event and alert
  is marked `simulated` (response field `source_type`/`observation_mode`, event
  attribute `simulated: true`, `[simulated]` description prefix, alert message
  wording). No confidence or bounding boxes are invented.
- `florence2` – requires `torch` + `transformers`; loads
  `microsoft/Florence-2-base` lazily on the first video and runs `<OD>` and
  `<MORE_DETAILED_CAPTION>`.
- `auto` (default) – uses Florence-2 only when torch/transformers are
  importable; otherwise reports why it fell back in `processing.fallback_reason`
  and marks the video `completed_with_fallback`. A failed inference mid-video is
  also reported, never silently swapped.

## Run

```powershell
cd "D:\Drone Security Analyst Agent\drone-security-analyst-phase1\drone-security-analyst-phase1"
docker compose up -d postgres
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --app-dir backend --reload
```

Swagger UI: http://127.0.0.1:8000/docs

### Upload a test video

Generate a synthetic clip (no external dataset needed):

```powershell
python scripts/make_test_video.py data/videos/sample.mp4
```

```powershell
curl.exe -X POST "http://127.0.0.1:8000/api/v1/videos?vision_mode=demo&interval_seconds=2&location_label=main%20gate" `
  -F "file=@data\videos\sample.mp4;type=video/mp4"
```

Then query:

```powershell
curl.exe "http://127.0.0.1:8000/api/v1/events?object_type=person&source=simulated"
curl.exe "http://127.0.0.1:8000/api/v1/alerts?status=open"
curl.exe -X POST "http://127.0.0.1:8000/api/v1/alerts/<alert_id>/acknowledge" -H "Content-Type: application/json" -d "{}"
```

## Rules

| Rule ID | Trigger | Default severity |
| --- | --- | --- |
| `RESTRICTED_ZONE_PERSON` | person event whose scene label matches a configured restricted zone | `high` |
| `RESTRICTED_ZONE_VEHICLE` | vehicle event (car/truck/bus/van/motorcycle/bicycle) in a restricted zone | `medium` |
| `LOITERING_PERSON` | person visible in `LOITERING_MIN_CONSECUTIVE_FRAMES` consecutive sampled frames | `medium` |

The system detects object categories and repeated visible presence. It does
**not** identify individuals.

## Florence-2 on this laptop (RTX 3050, 4 GB VRAM)

1. Install a CUDA PyTorch build matching the installed NVIDIA driver, from the
   official PyTorch selector (example for CUDA 12.1):
   ```powershell
   pip install torch --index-url https://download.pytorch.org/whl/cu121
   pip install "transformers>=4.45,<5" "accelerate>=1,<2"
   ```
   (`pip install -e ".[vision]"` installs transformers/accelerate only; PyTorch is
   installed separately as described in the README.)
2. Verify CUDA and FP16 support:
   ```powershell
   python -c "import torch; print(torch.__version__); print(torch.cuda.is_available()); print(torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'CPU')"
   ```
3. Keep `VISION_MODE=florence2` (or `auto`), `VISION_DEVICE=cuda`,
   `VISION_ALLOW_FP16=true`. The first run downloads ~0.5 GB of weights to the
   Hugging Face cache; to stay offline, download once and point
   `VISION_MODEL_PATH` at the local snapshot.
4. Run one video at a time. The provider loads only Florence-2, keeps batch size
   at 1 and uses `torch.inference_mode()`. Do not load another large model in the
   same process. If allocation fails it retries on CPU and otherwise reports the
   error/fallback rather than silently substituting output.
5. Expect roughly 1–3 s per sampled frame on the GPU; `max_frames` bounds total
   work.

## Tests

```powershell
python -m pytest
ruff check .
```

Tests generate a synthetic MP4 with PyAV, so neither FFmpeg assets nor the
Florence-2 weights are required. Database-backed API tests are skipped when
PostgreSQL is unreachable.

## Known limitations

- Processing is synchronous inside the upload request; long videos block the
  request. A queued worker (Celery/Redis, already optional in `pyproject.toml`)
  is the natural next step.
- Restricted-zone rules rely on the operator-supplied `location_label`/config
  scene label. Frames are not georeferenced against telemetry yet.
- Florence-2 `<OD>` returns no per-object confidence, so `confidence` is `null`
  for real detections; the demo provider also never invents one.
- Event dedupe is per object category, location and movement, not full
  multi-object tracking.
- `frames.embedding` stays empty until an embedding model is added, so semantic
  search returns no matches until embeddings are populated.
- Frames/manifests are stored under `data/` on local disk; there is no object
  storage backend.
