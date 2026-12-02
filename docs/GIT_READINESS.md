# Git / GitHub Readiness

## 1. Current state (inspected, not assumed)

```
$ git status
fatal: not a git repository (or any of the parent directories): .git
```

**The project directory is not a Git repository yet.** There is no `.git`
directory, no branch, no remote and no commit history. Anything in earlier
documentation that implied a repository state should be treated as unverified.

This means:

- There is no existing history to preserve, rewrite or push.
- Nothing can be "already committed" — the first commit will be the initial one.
- The intended private repository and the Flytbase contributor invitation are
  **manual steps for the submitter**.

## 2. What is excluded (`.gitignore`)

Verified patterns:

| Pattern | Purpose |
| --- | --- |
| `.venv/` | Python virtual environment (hundreds of MB) |
| `__pycache__/`, `*.py[cod]`, `.pytest_cache/`, `.ruff_cache/` | Python caches |
| `.env` | **secrets/local configuration** |
| `data/videos/*`, `data/frames/*`, `data/telemetry/private/*` (with `.gitkeep` exceptions) | uploaded media, extracted frames, raw telemetry |
| `models/`, `checkpoints/` | model weights |
| `*.log`, `.DS_Store` | logs and OS metadata |

Added in Phase 4 (these were missing):

| Pattern | Purpose |
| --- | --- |
| `frontend/node_modules/` | dependency tree |
| `frontend/dist/` | build output |
| `*.egg-info/`, `build/`, `dist/` (root-level Python packaging) | packaging metadata |
| `.mypy_cache/`, `.ipynb_checkpoints/` | tool caches |
| `docs/*.local.md` | scratch notes |

`.env.example` **is** tracked (it contains placeholders only). `.env` must never
be added, even with `git add -f`.

## 3. Files that would be committed

Tracked candidates (source, tests, docs, samples):

- `backend/` — application, Alembic migration, tests
- `frontend/` — `src/`, `package.json`, `bun.lock`, configs (no `node_modules`, no `dist`)
- `scripts/` — sample generators, `qa_e2e_full_system.py`, `validate_florence2_real.py`
- `samples/telemetry_simulated.csv` — **clearly labelled simulated** (`simulated=true` in every row)
- `docs/` — all design/QA/submission documents and `docs/screenshots/*.png`
- `docker/`, `docker-compose.yml`, `alembic.ini`, `pyproject.toml`, `.gitignore`, `.env.example`, `README.md`
- `docs/florence2_real_inference.json`, `docs/florence2_real_output.txt` — genuine model output, small

## 4. Large files and generated artefacts

Check before the first commit:

```bash
find . -path ./.venv -prune -o -path ./frontend/node_modules -prune -o \
       -type f -size +5M -print
```

Known large items and their handling:

| Item | Size (approx.) | Handling |
| --- | --- | --- |
| `.venv/` | > 1 GB | ignored |
| `frontend/node_modules/` | hundreds of MB | ignored |
| Florence-2 weights (`~/.cache/huggingface`) | 443 MB | outside the repo, never committed |
| `data/videos/*.mp4`, `data/frames/**` | varies | ignored |
| `frontend/dist/` | ~800 kB | ignored (rebuildable) |
| Screenshots | ~100–400 kB each | committed intentionally (submission evidence) |

## 5. Suggested first-commit sequence

Run these **only after** the submitter confirms. The assistant did not initialize
the repository, stage files or commit anything.

```bash
cd "D:/Drone Security Analyst Agent/drone-security-analyst-phase1/drone-security-analyst-phase1"

git init -b main

# Confirm nothing sensitive or generated is staged
git add -A
git status --short

# Fail the check deliberately: these must NOT appear
git status --short | grep -E "(\.env$|node_modules|\.venv|/dist/)" && echo "STOP: excluded file staged"

git commit -m "Drone Security Analyst: video intelligence, rule alerts, telemetry and grounded analyst"
```

Suggested commit split if a single commit is undesirable:

1. `backend: API, pipeline, rules, telemetry, agent` (no data files)
2. `frontend: operations dashboard and analyst console`
3. `docs: architecture, QA report, model experiments, demo package`
4. `scripts: sample generators, E2E harness, Florence validation`

## 6. Repository settings (manual)

Checklist for the submitter:

- [ ] Create the GitHub repository as **private** (intended visibility)
- [ ] `git remote add origin <url>` and `git push -u origin main` — only with your approval
- [ ] Confirm GitHub shows **no** `.env`, `node_modules`, `.venv` or media files
- [ ] Add repository description and topics (drone, security, fastapi, pgvector, florence-2)
- [ ] Invite **`assignments@flytbase.com`** as a collaborator (Settings → Collaborators)
      — the assignment requires this; **no invitation has been sent**
- [ ] Send the repository URL to the assignment contact

## 7. Secrets hygiene before pushing

```bash
git grep -nIE "(password|secret|token|api[_-]?key)\s*[:=]" -- . ':!*.md' ':!.env.example'
```

Expected hits: only placeholders in `.env.example` and configuration field names.
The local `.env` contains a development database password; it is ignored and must
stay that way. Rotate it if it was ever exposed outside this machine.
