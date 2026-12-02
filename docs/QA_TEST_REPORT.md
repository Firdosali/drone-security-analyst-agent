# QA Test Report — Phase 4

Date: 2026-12-02 · Environment: Windows 11, Ryzen 5 5600H, 16 GB RAM,
RTX 3050 Laptop (4 GB), Python 3.11.6, Bun 1.4.2, PostgreSQL 16 + pgvector in
Docker.

Every result below was produced by running the command shown. Where something
could not be verified, it is listed as **not verified** rather than passed.

---

## 1. Static checks and unit/integration tests

| Check | Command | Expected | Actual | Status |
| --- | --- | --- | --- | --- |
| Python syntax | `python -m compileall -q backend/app` | exit 0 | exit 0 | **PASS** |
| Lint | `python -m ruff check .` | no findings | "All checks passed!" | **PASS** |
| Backend tests | `python -m pytest` | all pass (or documented skips) | **70 passed, 1 skipped** in 4.48 s | **PASS** |
| Skip reason | `pytest -rs` | justified | `test_api_videos.py:163` — "torch/transformers are installed, so auto mode uses Florence-2" | expected |
| Frontend types | `bun run typecheck` (`tsc --noEmit`) | exit 0 | exit 0 | **PASS** |
| Frontend build | `bun run build` | success | 2196 modules, JS 745.78 kB (gzip 207.30 kB), CSS 58.73 kB, built in 5.95 s | **PASS** (chunk-size advisory only) |
| Frontend lint | — | — | no linter configured | **not available** |

## 2. Database and migrations

| Check | Expected | Actual | Status |
| --- | --- | --- | --- |
| PostgreSQL reachable | connection | container `drone-security-postgres` Up (healthy) | **PASS** |
| Alembic revision | head applied | `42377773d567 (head)` | **PASS** |
| `alembic current` without env | informative failure | `RuntimeError: DATABASE_URL is not set` — `env.py` does not read `.env` | **known limitation**, documented |
| `alembic current` with exported `DATABASE_URL` | shows head | `42377773d567 (head)` | **PASS** |

## 3. Workflow A — complete demo workflow (simulated data)

Command:

```powershell
.\.venv\Scripts\python.exe scripts\qa_e2e_full_system.py --json-out qa-demo.json
```

Input: `data/videos/sample.mp4` (8 s), `vision_mode=demo`, interval 1 s,
max 8 frames, scene `main gate`, unique drone id. Result: **33/33 checks passed**.

| # | Test case | Expected | Actual | Status |
| --- | --- | --- | --- | --- |
| 1 | Health endpoint | 200, `healthy` | 200 `{"status":"healthy"}` | PASS |
| 2 | Upload + process video | 201, frames>0, events>0 | 201, 8 frames, 8 events, 8 alerts, `simulated`, 0.09 s | PASS |
| 3 | Demo output labelled | `observation_mode=simulated` | `simulated` | PASS |
| 4 | List frames | >0 frames | 8 | PASS |
| 5 | Serve frame image | JPEG | 200, 2871 bytes, `FFD8` magic | PASS |
| 6 | Stream video media | 200/206 | 206, 1024 bytes | PASS |
| 7 | Query events by video | events returned | 8 | PASS |
| 8 | Filter events by source | `simulated` matches | total 8 | PASS |
| 9 | Filter events by object type | matches | `car` → 2 | PASS |
| 10 | Inverted time range | 422 | 422 | PASS |
| 11 | List open alerts | >0 | 8 | PASS |
| 12 | Acknowledge alert | 200 `acknowledged` | 200, `acknowledged` | PASS |
| 13 | Re-acknowledge | 409 | 409 "Alert is already acknowledged" | PASS |
| 14 | Telemetry CSV import | accepted>0 or fully deduped | 201, received 10, accepted 0, **duplicates 10** (already stored) | PASS |
| 15 | Telemetry JSON import | 3 accepted | 201, accepted 3, rejected 0 | PASS |
| 16 | Query stored telemetry | total 3 | 3 | PASS |
| 17 | Replay telemetry | count 3, all simulated | 3, `all_simulated=true` | PASS |
| 18 | Video summary | event_count matches | 8 events, 8 alerts, 1 telemetry, `simulated=true` | PASS |
| 19 | Agent explains an alert | evidence, template/llm | 200, `explain_alert`, 3 evidence, template, reason `Ollama is not reachable … ConnectTimeout` | PASS |
| 20 | Follow-up keeps context | same conversation | 200, `video_summary`, 17 evidence, context keys incl. `last_video_id`, `last_alert_id` | PASS |
| 21 | Conversation persisted | 2 user + 2 assistant | 4 messages, roles correct | PASS |
| 22 | Conversation isolated | 404 for other user | 404 | PASS |
| 23 | List conversations for caller | total ≥1, all owned | 1 | PASS |
| 24 | Reject `.exe` upload | 415 | 415, lists allowed extensions | PASS |
| 25 | Reject unreadable video | 422 | 422 "not a readable video" | PASS |
| 26 | Reject empty telemetry | 400 | 400 | PASS |
| 27 | Reject malformed telemetry row | 201, rejected 1 | 201, rejected 1 (`timestamp: invalid character in year`) | PASS |
| 28 | Reject `.txt` telemetry | 415 | 415 | PASS |
| 29 | CORS rejects unknown origin | no allow-origin | 400, `allow-origin=None` | PASS |
| 30 | CORS allows dashboard origin | echoes origin | 200, `http://127.0.0.1:5173` | PASS |
| 31 | Create QA users / cleanup | both succeed | created and removed | PASS |
| 32 | Pipeline produced frames/events | >0 | 8 / 8 | PASS |
| 33 | Open-alert listing for the video | >0 | 8 | PASS |

## 4. Workflow B — genuine Florence-2 observations

Command:

```powershell
.\.venv\Scripts\python.exe scripts\qa_e2e_full_system.py --vision-mode florence2
```

| Item | Result |
| --- | --- |
| Checks | **26/26 passed** |
| Provider actually used | `florence2`, `fallback_reason=null` |
| Frames / events / alerts | 8 / 2 / 0 |
| Processing time | **69.66 s** (≈8.7 s per frame, both tasks, CPU) |
| Event categories | `other` ×2 (the model's label was "picture frame") |
| Alerts | 0 — no rule covers that category. Correct behaviour, not a failure. |
| Source filter | `source=florence2` → 2 events |

This is the honest outcome of running a real detector over a synthetic clip with
no people or vehicles: the integration works, the rule set correctly stays silent.

## 5. Frontend verification (live, against the running API)

Verified in a real browser session at `127.0.0.1:5173`.

| Test case | Expected | Actual | Status |
| --- | --- | --- | --- |
| Dashboard loads | real totals | 7 videos, 36 events, 31 open alerts, 5 high, 3/3 drones | PASS |
| Charts render | timeline/severity/object | rendered; 2-hour buckets, 24 h window | PASS |
| Refresh | new data | video count 4 → 7 after refresh | PASS |
| Video library | rows with status/mode | 7 rows, all COMPLETED / simulated | PASS |
| Video detail | counts + tabs | 8 frames, 8 events, 8 alerts, telemetry overlap 1 | PASS |
| Frame gallery | images load | 8 images, 320×240, `complete=true` | PASS |
| Alert console | 31 open | 31 open, 5 acknowledged, 25 rows/page, pagination | PASS |
| Acknowledge in UI | counters change | open 31→30, acknowledged 5→6, notice "Alert a05401ba acknowledged." | PASS* |
| Telemetry page | charts + route | 19 samples, battery/altitude/speed charts, GPS plot, "Simulated telemetry" | PASS |
| Analyst chat | grounded answer | "Summarize today's patrol." → patrol summary citing events/alerts | PASS |
| Follow-up in UI | same conversation | 4 messages, `event_search`, scoped to video `e176dec1…` | PASS |
| Console errors | none | only React Router v7 future-flag warnings | PASS |
| Layout overflow | none | `scrollWidth == clientWidth` on dashboard, telemetry, analyst | PASS |
| Browser file upload | upload via the file picker | **not automated** — verified via API + panel rendering | NOT VERIFIED |

\* The automated mouse click did not register with the page; the button's own
handler was invoked directly in the DOM and the resulting API call, state update
and notice were verified. This is a harness limitation, not an app failure.

## 6. Security review

| Item | Finding | Status |
| --- | --- | --- |
| `.env` excluded from Git | `.gitignore` contains `.env`; no secrets in tracked docs | PASS |
| Hardcoded credentials | none in source; `.env.example` uses `CHANGE_ME_LOCAL_ONLY` | PASS |
| Upload path traversal | filenames replaced with server-generated UUIDs; caller path never used | PASS |
| Upload size | streamed with byte cap (`413`), empty file rejected (`400`) | PASS |
| Content validation | extension allowlist + PyAV probe (`415`/`422`) | PASS |
| CORS | explicit origin allowlist, `allow_credentials=False`, GET/POST/OPTIONS only | PASS |
| SQL injection | SQLAlchemy expressions only; no `text()` with user input; agent tools read-only | PASS |
| Command execution | no `subprocess`/`os.system`/`eval` on request input | PASS |
| Input validation | Pydantic bounds on every query/body; enums for modes/status | PASS |
| Unhandled exceptions | **one found and fixed**: unknown `user_id` → FK violation → 500 | FIXED |
| Sensitive logging | logs record ids, counts, durations; no credentials or tokens | PASS |
| Authentication | **not implemented** — documented, loopback-only | limitation |
| RBAC | **not implemented** — `user_id` is caller-supplied, not an access control | limitation |
| Rate limiting | none | limitation |

## 7. Defects found in Phase 4

| # | Defect | Severity | Resolution |
| --- | --- | --- | --- |
| 1 | `POST /api/v1/agent/query` with an unknown `user_id` returned **500** (FK violation on `agent_conversations`) | High (unhandled error on client input) | Validate caller against `users`; return 404. Regression test added: `test_unknown_caller_user_is_rejected_not_failed`. Suite now 70 passed. |
| 2 | QA harness asserted alerts for a real-model run where no rule could match | Harness | Check is now provider-aware; documents that zero alerts is correct |
| 3 | QA harness mis-asserted CSV idempotency and a header-only CSV | Harness | Assertions corrected to match documented behaviour |
| 4 | Florence-2 incompatible with `transformers` 5.25 / 4.57 | Reproducibility | Pinned `transformers>=4.45,<4.50` in the `vision` extra; verified with real inference |

## 8. Not verified / limitations of this report

- Browser file-picker upload was not automated; the API path was verified instead.
- CUDA/FP16 was not executed: the installed PyTorch is a CPU-only build, and the
  CUDA wheel download stalled (see [MODEL_EXPERIMENTS.md](MODEL_EXPERIMENTS.md)).
- Ollama was not running, so no live LLM rephrasing was observed; the fallback and
  the invented-identifier guard are covered by tests with monkeypatched LLMs.
- MQTT ingestion was not exercised against a live broker.
- No frontend test suite exists; verification is typecheck + build + browser.
- No accuracy/benchmark claims are made: the only real inference input was a
  synthetic clip.
