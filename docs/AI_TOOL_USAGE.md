# AI Tool Usage

This submission was built with an AI coding assistant (Buffy, running in the
Freebuff desktop client) working inside the repository under human direction.
This document records what that means in practice, so a reviewer can judge the
work rather than guess at its provenance.

## 1. What the AI assistant produced

| Area | AI-generated content | Human decisions |
| --- | --- | --- |
| Backend services | Module structure, SQLAlchemy models/queries, Pydantic schemas, PyAV sampling code, rule engine, pipeline orchestration, agent graph and tool layer | Product requirements, rule semantics, severity policy, "no invented confidence" rule |
| Model integration | `Florence2Provider` (device selection, fp16 gate, CPU fallback, unload), simulated provider, model coordinator | Hardware constraints (4 GB VRAM), "one model at a time" policy, honesty requirements |
| API | Routes, validation, OpenAPI descriptions, error mapping | Endpoint surface, status codes for triage conflicts |
| Frontend | All React/TypeScript pages, typed API client, charts, chat UI, layout system, theme tokens | Visual direction (dark SOC console), page list, which numbers matter |
| Tests | Pytest suites, E2E harness, Florence validation script | What "verified" must mean (real output, no fabricated passes) |
| Documentation | Architecture, feature spec, QA report, model experiments, demo script, this file | Which claims are acceptable to make |

The assistant also wrote the **failure** documentation, including the
`transformers` incompatibilities, the CUDA status and the one frontend upload
path that was not automated.

## 2. How the code was verified (not taken on trust)

Every AI-authored change was checked by running something that can fail:

| Check | Command | Result |
| --- | --- | --- |
| Python compiles | `python -m compileall backend/app` | exit 0 |
| Lint | `python -m ruff check .` | clean |
| Backend tests | `python -m pytest` | 70 passed, 1 skipped |
| Frontend types | `bun run typecheck` (`tsc --noEmit`) | pass |
| Frontend build | `bun run build` | 2196 modules, built in 5.95 s |
| Database schema | `python -m alembic current` (with `DATABASE_URL`) | `42377773d567 (head)` |
| API workflow | `python scripts/qa_e2e_full_system.py` | 33/33 (demo), 26/26 (Florence) |
| Real model | `python scripts/validate_florence2_real.py` | `status: ok` on CPU |
| Browser | Manual navigation of every page in the running UI | see QA report |

The verification scripts are part of the repository, so the same checks can be
re-run by a reviewer rather than believed.

## 3. What the AI got wrong, and how it was caught

These are real defects found during Phase 4 rather than a claim of a perfect
process:

1. **Agent 500 on an unknown `user_id`.** The E2E harness passed a random UUID as
   `user_id`; PostgreSQL rejected the insert against the `agent_conversations`
   foreign key and the API returned 500. The harness caught it, the service now
   validates the caller against `users` and returns 404, and
   `test_unknown_caller_user_is_rejected_not_failed` pins the behaviour.
2. **A wrong test expectation.** The harness expected a CSV re-upload to be
   accepted; the API correctly reported 10 duplicates. The harness was wrong, not
   the API — the assertion now accepts either acceptance or full deduplication.
3. **A wrong "malformed telemetry" case.** A header-only CSV legitimately yields
   `201` with zero records. The check now sends a genuinely invalid row and
   asserts `rejected == 1`.
4. **Florence-2 would not load** with modern `transformers`. Two distinct
   incompatibilities were found by actually running the model, and the fix
   (pin `<4.50`) was verified with a real inference.
5. **Its own Python bug** (`datetime - int`) inside the QA script — caught on the
   first run and fixed before any result was reported.

## 4. Guardrails used with LLMs in the product

The product contains two very different uses of models, both constrained:

- **Vision (Florence-2).** Real output only. `<OD>` has no confidence scores, so
  none are invented. Demo observations are labelled at the data layer, the API,
  the UI and in prose.
- **Language (Qwen via Ollama).** The model never chooses SQL or tools. It
  rephrases a report already built from database rows, and any UUID it emits that
  is not in the retrieved evidence causes the deterministic answer to be used
  instead. When Ollama is not running, the template answer is returned with
  `llm_used=false` and a reason — which is what happened throughout this QA
  session.

## 5. What still required human review

An AI assistant cannot certify these, and they were treated as human
responsibilities:

- **Suitability of the rules** for a real site (zones, severities, loitering
  threshold) — these are policy, not code.
- **Placement of the privacy line**: category-only detection, no identity
  recognition, no biometric storage.
- **Acceptability of the honesty wording** in the UI, summaries and agent
  answers, and the decision to show simulated badges everywhere.
- **Risk acceptance** for the absence of authentication and for running on
  loopback only.
- **Final submission actions**: adding `assignments@flytbase.com` as a
  contributor, choosing repository visibility, and pushing — none of which were
  performed by the assistant.

## 6. Reproducing this document's claims

```powershell
# from the project root, with PostgreSQL running
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe scripts\qa_e2e_full_system.py
.\.venv\Scripts\python.exe scripts\validate_florence2_real.py

cd frontend
bun run typecheck
bun run build
```

If any of these produce a different result than stated here, the stated result
is the one that should be treated as stale.
