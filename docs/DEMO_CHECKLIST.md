# Demo Checklist

Two minutes before recording, and during. Tick each item; if one fails, use the
fallback rather than improvising a claim.

## A. Environment (before recording)

- [ ] Docker Desktop running; `docker compose ps` shows postgres **healthy**
- [ ] `GET http://127.0.0.1:8000/health` → `{"status":"healthy",...}`
- [ ] `http://127.0.0.1:5173` loads and the sidebar reads **LINK STABLE**
- [ ] Alembic at head (`42377773d567`) if you will mention the schema
- [ ] Demo clip present (≤10 s); `data/videos/sample.mp4` exists
- [ ] Sample telemetry available: `samples/telemetry_simulated.csv`
- [ ] Browser zoom at 100%, window ≥1440 px wide, notifications muted
- [ ] Terminal font size increased for the recording
- [ ] Know your disclaimer line: *"local prototype, no authentication, loopback only"*

## B. Data readiness

- [ ] At least one patrol with frames, events and alerts exists
- [ ] Dashboard shows non-zero **events** and **open alerts**
- [ ] Telemetry has samples (import if empty):
      `curl.exe -X POST "http://127.0.0.1:8000/api/v1/telemetry/upload" -F "file=@samples\telemetry_simulated.csv;type=text/csv"`
- [ ] At least one conversation exists (or create one live — it's fast)
- [ ] Ollama state known: if not running, say so, don't hide it

## C. Demo-mode run (recommended for the recording)

- [ ] Provider = **Demo (simulated)**, scene `main gate`, drone `SIM-DRONE-01`
- [ ] Interval 1 s, max frames 8 → upload completes in ~0.1 s
- [ ] Result card shows SIMULATED and counts (frames / events / alerts)
- [ ] Frames tab shows 8 images with timestamps
- [ ] Event drawer shows frame + linked alert
- [ ] Alert Console: acknowledge one alert → open count decreases
- [ ] Telemetry: charts and GPS plot render, "Simulated telemetry" visible
- [ ] Analyst: "Summarize today's patrol." → answer + evidence cards
- [ ] Follow-up "Which vehicles were detected?" → same conversation, 4 messages

## D. Real Florence-2 run (optional, separate take)

- [ ] `python scripts\validate_florence2_real.py` succeeds first (loads model)
- [ ] Provider = **Florence-2 (requires torch)**, max frames **2**
- [ ] Expect ~9 s per frame on CPU; show the mode badge says `florence2`
- [ ] Be ready to say: "the model only detected a picture frame in this synthetic
      clip, so no rule fired" — that is the honest outcome

## E. Claims you may make

- [ ] "Every figure comes from the API"
- [ ] "Alerts are deterministic rules, and the message states the rule and frame"
- [ ] "Simulated observations are labelled at the data layer, API, UI and in prose"
- [ ] "The agent cites record ids and timestamps"
- [ ] "Florence-2 `<OD>` returns no confidence, so none is stored"

## F. Claims you must **not** make

- [ ] ✗ "The system identifies people"
- [ ] ✗ "Detections are accurate on real aerial footage" (not measured)
- [ ] ✗ "GPU/FP16 was benchmarked" (CPU-only wheel here)
- [ ] ✗ "Semantic frame search works" (no embeddings yet)
- [ ] ✗ "MQTT live ingestion was tested" (not against a broker)
- [ ] ✗ "It is production-ready / secure" (no auth)

## G. Recording hygiene

- [ ] Close unrelated tabs and terminals
- [ ] Hide the API/DB credentials if a terminal is visible
- [ ] Keep the demo under 7 minutes; do not debug live
- [ ] If a step fails twice, cut it and continue — the checklist fallbacks exist
- [ ] End on limitations, not on a feature

## H. After recording

- [ ] Screenshots in `docs/screenshots/` match the flow shown
- [ ] `docs/QA_TEST_REPORT.md` numbers match what was demonstrated
- [ ] No `.env`, token or personal path appears in the video frame
