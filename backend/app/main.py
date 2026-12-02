from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import agent, alerts, events, frames, telemetry, videos
from app.core.config import settings
from app.core.logging import configure_logging
from app.services.mqtt_ingest import start_mqtt_ingest, stop_mqtt_ingest

configure_logging(settings.log_level)


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    """Start optional MQTT ingestion when configured; always stop it on exit."""
    start_mqtt_ingest(settings)
    try:
        yield
    finally:
        stop_mqtt_ingest()


app = FastAPI(
    lifespan=lifespan,
    title="Drone Security Analyst Agent",
    version="0.3.0",
    description=(
        "Drone video intelligence pipeline: upload a video, sample frames, analyze them "
        "with Florence-2 (or a clearly-labelled deterministic demo provider), persist "
        "observations, generate security events and evaluate alert rules.\n\n"
        "**Observation sources** are always reported as `florence2` or `simulated`. "
        "Simulated observations are demo data and are never presented as model output. "
        "The system detects object categories and visible activity; it does not identify "
        "people."
    ),
    openapi_tags=[
        {"name": "health", "description": "Liveness check."},
        {
            "name": "videos",
            "description": "Upload videos, run the pipeline, list videos and frames.",
        },
        {"name": "events", "description": "Search structured security events."},
        {"name": "alerts", "description": "Inspect and acknowledge rule-based alerts."},
        {"name": "frames", "description": "Semantic retrieval over frame embeddings."},
        {
            "name": "telemetry",
            "description": (
                "Upload, replay and query drone telemetry. Timestamps are normalised "
                "to UTC; malformed rows are rejected instead of failing the upload."
            ),
        },
        {
            "name": "agent",
            "description": (
                "Natural-language security analyst agent. Answers are grounded in stored "
                "records and cite them; simulated observations and model fallbacks are "
                "always disclosed."
            ),
        },
    ],
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type"],
)

app.include_router(videos.router)
app.include_router(telemetry.router)
app.include_router(agent.router)
app.include_router(events.router)
app.include_router(alerts.router)
app.include_router(frames.router)


@app.get("/health", tags=["health"], summary="Service health check")
def health() -> dict[str, str]:
    return {"status": "healthy", "service": "drone-security-analyst"}
