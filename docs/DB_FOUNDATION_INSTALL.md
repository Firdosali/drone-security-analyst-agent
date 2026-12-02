# Database foundation bundle

Merge this ZIP into the repository root. It adds SQLAlchemy base/session code, nine core data models, and model tests. It deliberately does not overwrite your existing `main.py`, `config.py`, `.env`, `docker-compose.yml`, or Alembic configuration.

Add a local `DATABASE_URL` to `.env` (use your actual password; do not commit it):

`DATABASE_URL=postgresql+psycopg://drone_app:YOUR_LOCAL_PASSWORD@127.0.0.1:5432/drone_security`

For local-only laptop use, change the Compose port mapping to `127.0.0.1:5432:5432` and use a non-placeholder password before exposing the database beyond localhost.

Run model checks from the activated venv:

`python -m pytest backend/tests/test_db_models.py -q`

These tests validate model registration and schema declarations; they do not claim a live migration has been applied. Review the existing Alembic setup before generating and applying the initial migration. Never run `docker compose down -v`; it deletes the persistent database volume.
