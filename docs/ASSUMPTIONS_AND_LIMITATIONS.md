# Assumptions and Limitations

Written to be read by a reviewer who needs to know exactly what the system does
and does not prove. Every limitation below is implemented behaviour, not a
planned feature.

## 1. Simulated versus real observations

- `vision_mode=demo` uses `SimulatedObservationProvider`: a deterministic pattern
  (people in streaks of three frames, a car every fourth frame, a truck every
  seventh, a bicycle every sixth). It exists so the pipeline, rules, agent and UI
  can be demonstrated without a model download.
- Simulated output is labelled everywhere: `provider="simulated"`, description
  prefix `[simulated]`, `attributes.simulated=true`, UI "SIMULATED" badges and a
  footer reminder, and explicit sentences in agent answers and video summaries.
- `vision_mode=florence2` uses the real model. In `auto` mode the pipeline uses
  Florence-2 only when `torch` and `transformers` are importable, and falls back
  to simulated with a recorded `fallback_reason`.
- **A simulated detection is never presented as Florence-2 output.** The
  reverse is also true: the one real Florence-2 run in this submission detected
  only a "picture frame" in a synthetic clip, which is reported as such.

## 2. No georeferencing

- Frames are not georeferenced. There is no camera model, no pose estimation and
  no mapping from image coordinates to world coordinates.
- "Location" is an **operator-supplied scene label** (`location_label`), used only
  to match configured restricted zones. It is metadata, not inferred position.
- Telemetry coordinates are plotted as a schematic route with no basemap. Event
  and telemetry correlation is by nearest timestamp (and drone id when known),
  never by spatial proximity.
- Consequently, "person in restricted zone" means "a person was detected in a
  clip labelled 'main gate'", not "a person was inside a polygon on a map".

## 3. Confidence-score limitations

- Florence-2 `<OD>` exposes **no per-object confidence**, so `confidence` is
  stored as `NULL`. Nothing invents a score.
- Rules therefore do not threshold on confidence. A detection either exists in a
  frame or it does not.
- Frame-level captions are stored in the manifest, not scored.
- Because there is no score, the UI cannot rank or filter detections by
  certainty. Operators must rely on the frame image and the model's labels.

## 4. No identity recognition

- The system recognises object **categories** (person, car, truck, bus, van,
  motorcycle, bicycle), never individuals.
- There is no face recognition, gait analysis, re-identification embedding, or
  biometric template storage.
- `LOITERING_PERSON` means "a person category persisted across N consecutive
  sampled frames"; it is not a judgement about intent or identity, and the alert
  text says so.
- No personal data beyond video pixels and operator-supplied labels is stored.

## 5. Synchronous processing

- Upload, frame extraction, inference, event generation and alerting all run
  inside the HTTP request. A long video blocks that request until finished.
- There is no queue, worker, retry policy or progress channel; the UI shows an
  upload progress bar for the transfer only, then waits for the response.
- Consequence: a multi-minute clip on CPU (≈8 s/frame with Florence-2) will hit
  client or proxy timeouts. Keep demo clips short (≤ 10 s) or use demo mode.
- The `worker` extra (Celery/Redis) is declared but **not wired up**.

## 6. Authentication and authorisation limitations

- **There is no authentication.** There are no login endpoints, no sessions, no
  tokens, no RBAC enforcement, and the API trusts every caller.
- The UI header states "Unrestricted session" for exactly this reason.
- Conversation isolation uses a **caller-supplied** `user_id`; it prevents
  accidental cross-reading when two callers pass different ids, but a malicious
  caller can pass any existing id. It is not an access control.
- `security_alerts.acknowledged_by` is optional and validated only for existence.
- CORS is an allowlist of loopback dev origins, which limits browser-based
  cross-origin access — it is **not** a security boundary.
- **Do not expose this system beyond localhost.** Production use requires
  authentication, authorisation, TLS, audit logging and rate limiting.

## 7. Vector embedding limitations

- `pgvector` is installed and `frames.embedding` is a `vector(384)` column with a
  cosine-distance search endpoint.
- **No embedding model is run**, so the column is empty. `POST /api/v1/frames/search`
  returns zero matches and the API description says so.
- `sentence-transformers` is an optional extra, not installed by default.
- Therefore "semantic search over frames" is scaffolding, not a working feature.
  Retrieval that *does* work is keyword/time filtering over events and alerts.

## 8. MQTT status

- Live ingestion is implemented (`backend/app/services/mqtt_ingest.py`) and is
  disabled by default (`MQTT_ENABLED=false`).
- It requires the `mqtt` extra (`paho-mqtt`) and a broker; the compose file
  provides Mosquitto behind the `mqtt` profile.
- **It was not exercised against a live broker for this submission.** The startup
  path is defensive: a missing package or unreachable broker logs a warning and
  the API still starts.
- The documented ingestion paths that *were* verified are CSV and JSON upload.

## 9. Local storage limitations

- Videos, frames and raw telemetry files live on the local filesystem
  (`data/videos`, `data/frames`, `data/telemetry/private`) and are gitignored.
- There is no object store, replication, retention policy or cleanup job. Deleting
  a database row does not delete the file, and deleting a file leaves the row
  pointing at a missing path (the media endpoints then return `404`).
- Upload size is capped (`MAX_UPLOAD_SIZE_BYTES`, default 512 MB) and telemetry at
  10 MB; there is no quota or disk-usage guard.
- Frame images are generated at `jpeg_quality=88` and never regenerated.

## 10. Other known limitations

- **Time zones**: event timestamps are derived from *processing* time plus the
  video offset, not the drone's capture clock. Correlation with telemetry is only
  meaningful when those clocks are aligned.
- **Deduplication**: the event builder de-duplicates by object category,
  location label and coarse movement. It is not multi-object tracking, so two
  people in one frame collapse into one event.
- **Alembic requires `DATABASE_URL` in the environment**: `backend/alembic/env.py`
  reads `os.getenv("DATABASE_URL")` and does not load `.env`. Set the variable in
  the shell before running Alembic (documented in the README).
- **Model/version sensitivity**: Florence-2 works with `transformers` 4.45–4.49,
  not 5.x. The `vision` extra pins `<4.50`.
- **LLM path unverified live**: Ollama was not running during QA, so every answer
  came from the deterministic template with a disclosed fallback reason. The LLM
  path is covered only by tests that monkeypatch it.
- **Frontend tests**: there is no frontend test runner or linter configured;
  verification is `tsc --noEmit`, a production build, and manual browser checks.
- **Bundle size**: one ~746 kB JS chunk (Recharts-heavy). Vite warns at 500 kB.
- **Upload via browser**: file input interaction could not be automated in the QA
  session; uploads were verified through the API, and the UI upload panel was
  verified visually and through its progress/result code path.
