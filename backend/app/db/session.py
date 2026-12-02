from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings

# DATABASE_URL comes from the process environment, falling back to backend/.env via Settings.
# A short connect timeout keeps health checks and tests from hanging when the
# PostgreSQL container is not running.
_connect_args = (
    {"connect_timeout": 3} if settings.database_url.startswith("postgresql") else {}
)
engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
    pool_size=3,
    max_overflow=2,
    pool_timeout=15,
    pool_recycle=1800,
    connect_args=_connect_args,
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
