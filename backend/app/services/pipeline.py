"""End-to-end video intelligence pipeline.

Upload -> sample frames -> analyze -> persist observations -> build events ->
evaluate alerts. Only one vision model is loaded at a time and frames are
processed one by one.
"""

import importlib.util
import json
import logging
import time
import uuid
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.config import settings as default_settings
from app.db.models import (
    AlertStatus,
    Frame,
    JobStatus,
    ProcessingJob,
    SecurityAlert,
    SecurityEvent,
    Video,
)
from app.services.event_builder import EventBuilder, EventDraft
from app.services.florence2 import Florence2Provider, VisionModelError
from app.services.frame_extraction import iter_sampled_frames, probe_video
from app.services.observations import (
    ObservationProvider,
    SimulatedObservationProvider,
)
from app.services.rules import SecurityRulesEngine

logger = logging.getLogger(__name__)

JOB_TYPE = "video_analysis"
MANIFEST_FILENAME = "manifest.json"


class VideoPipelineError(RuntimeError):
    """Raised when a video cannot be fully processed."""


@dataclass(slots=True)
class PipelineSummary:
    video_id: uuid.UUID
    job_id: uuid.UUID
    job_status: str
    requested_mode: str
    observation_mode: str
    fallback_reason: str | None
    duration_seconds: float | None
    frame_count: int
    event_count: int
    alert_count: int
    manifest_path: str | None
    model_info: dict[str, Any]
    processing_seconds: float


def _vision_dependencies_available() -> bool:
    return (
        importlib.util.find_spec("torch") is not None
        and importlib.util.find_spec("transformers") is not None
    )


def _build_provider(
    cfg: Settings, requested_mode: str
) -> tuple[ObservationProvider, str, str | None]:
    """Return (provider, observation_mode, fallback_reason)."""
    if requested_mode == "demo":
        return (
            SimulatedObservationProvider(restricted_zones=cfg.restricted_zone_labels),
            "simulated",
            None,
        )

    use_florence = requested_mode == "florence2" or (
        requested_mode == "auto" and _vision_dependencies_available()
    )
    if use_florence:
        provider = Florence2Provider(
            model_id=cfg.vision_model_id,
            model_path=cfg.vision_model_path,
            device=cfg.vision_device,
            allow_fp16=cfg.vision_allow_fp16,
        )
        try:
            provider.load()
            return provider, "florence2", None
        except VisionModelError as exc:
            if cfg.vision_fallback_to_demo:
                reason = f"Florence-2 unavailable: {exc}. Using simulated observations."
                logger.warning(reason)
                return (
                    SimulatedObservationProvider(
                        restricted_zones=cfg.restricted_zone_labels
                    ),
                    "simulated",
                    reason,
                )
            raise VideoPipelineError(
                f"Florence-2 is required but unavailable: {exc}"
            ) from exc

    reason = (
        "Florence-2 dependencies (torch, transformers) are not installed; "
        "using simulated observations."
    )
    logger.info(reason)
    return (
        SimulatedObservationProvider(restricted_zones=cfg.restricted_zone_labels),
        "simulated",
        reason,
    )


def run_video_pipeline(
    db: Session,
    video: Video,
    *,
    cfg: Settings | None = None,
    interval_seconds: float | None = None,
    max_frames: int | None = None,
    vision_mode: str | None = None,
    location_label: str | None = None,
) -> PipelineSummary:
    """Process a stored video; record failure state before raising."""
    video_id = video.id
    try:
        return _run_pipeline(
            db,
            video,
            cfg=cfg,
            interval_seconds=interval_seconds,
            max_frames=max_frames,
            vision_mode=vision_mode,
            location_label=location_label,
        )
    except Exception as exc:  # noqa: BLE001 - every failure must be recorded
        logger.exception("Video pipeline failed for video %s", video_id)
        db.rollback()
        _record_failure(db, video_id, exc)
        if isinstance(exc, VideoPipelineError):
            raise
        raise VideoPipelineError(f"Video analysis failed: {exc}") from exc


def _run_pipeline(
    db: Session,
    video: Video,
    *,
    cfg: Settings | None,
    interval_seconds: float | None,
    max_frames: int | None,
    vision_mode: str | None,
    location_label: str | None,
) -> PipelineSummary:
    started_clock = time.perf_counter()
    cfg = cfg or default_settings
    requested_mode = (vision_mode or cfg.vision_mode).strip().lower()
    sample_interval = float(
        interval_seconds if interval_seconds is not None else cfg.frame_sample_interval_seconds
    )
    frame_limit = int(max_frames if max_frames is not None else cfg.max_frames_per_video)
    scene_label = (
        location_label
        or (video.metadata_json or {}).get("location_label")
        or cfg.scene_location_label
    )

    if sample_interval <= 0:
        raise VideoPipelineError("interval_seconds must be greater than zero")
    if frame_limit < 1:
        raise VideoPipelineError("max_frames must be at least one")

    video_path = Path(video.storage_path)
    probe = probe_video(video_path)

    provider, observation_mode, fallback_reason = _build_provider(cfg, requested_mode)
    model_info: dict[str, Any] = dict(getattr(provider, "model_info", {}) or {})
    if not model_info:
        model_info = {"provider": observation_mode, "simulated": observation_mode == "simulated"}

    started_at = datetime.now(UTC)
    job = ProcessingJob(
        video_id=video.id,
        job_type=JOB_TYPE,
        status=JobStatus.running,
        progress_percent=0,
        started_at=started_at,
    )
    db.add(job)
    video.status = "processing"
    video.started_at = started_at
    video.duration_seconds = probe.duration_seconds
    if probe.duration_seconds is not None:
        video.ended_at = started_at + timedelta(seconds=probe.duration_seconds)
    db.flush()

    frames_root = Path(cfg.frame_storage_dir).resolve() / str(video.id)
    frame_manifest: list[dict[str, Any]] = []
    builder = EventBuilder(
        repeat_min_frames=cfg.event_repeat_min_frames,
        movement_ratio=cfg.meaningful_movement_ratio,
    )
    rules = SecurityRulesEngine(
        restricted_zones=cfg.restricted_zone_labels,
        person_zone_severity=cfg.person_zone_severity,
        vehicle_zone_severity=cfg.vehicle_zone_severity,
        loitering_min_consecutive_frames=cfg.loitering_min_consecutive_frames,
    )

    event_count = 0
    alert_count = 0
    frames_processed = 0

    for extracted in iter_sampled_frames(
        video_path,
        frames_root / "frames",
        interval_seconds=sample_interval,
        max_frames=frame_limit,
        jpeg_quality=cfg.jpeg_quality,
    ):
        occurred_at = started_at + timedelta(seconds=extracted.timestamp_seconds)
        frame = Frame(
            video_id=video.id,
            frame_number=extracted.frame_number,
            timestamp_utc=occurred_at,
            video_timestamp_seconds=extracted.timestamp_seconds,
            image_path=str(extracted.image_path),
            width=extracted.width,
            height=extracted.height,
        )
        db.add(frame)
        db.flush()

        try:
            analysis = provider.analyze(
                extracted.image_path,
                frame_number=extracted.frame_number,
                timestamp_seconds=extracted.timestamp_seconds,
                location_label=scene_label,
            )
        except VisionModelError as exc:
            if isinstance(provider, Florence2Provider) and cfg.vision_fallback_to_demo:
                fallback_reason = (
                    f"Florence-2 inference failed ({exc}); remaining frames use simulated "
                    "observations."
                )
                logger.warning(fallback_reason)
                provider = SimulatedObservationProvider(
                    restricted_zones=cfg.restricted_zone_labels
                )
                observation_mode = "simulated"
                model_info = {"provider": "simulated", "simulated": True}
                job.error_message = fallback_reason
                analysis = provider.analyze(
                    extracted.image_path,
                    frame_number=extracted.frame_number,
                    timestamp_seconds=extracted.timestamp_seconds,
                    location_label=scene_label,
                )
            else:
                raise VideoPipelineError(f"Vision inference failed: {exc}") from exc

        drafts: list[EventDraft] = builder.consume(
            observations=analysis.observations,
            frame_number=extracted.frame_number,
            timestamp_seconds=extracted.timestamp_seconds,
            occurred_at=occurred_at,
            source_type=analysis.provider,
            image_size=(extracted.width, extracted.height),
        )

        for draft in drafts:
            event = SecurityEvent(
                video_id=video.id,
                frame_id=frame.id,
                event_type=draft.event_type,
                object_type=draft.object_type,
                description=draft.description,
                confidence=draft.confidence,
                occurred_at=draft.occurred_at,
                location_label=draft.location_label,
                attributes=draft.attributes,
            )
            db.add(event)
            db.flush()
            event_count += 1

            for alert_draft in rules.evaluate(draft):
                db.add(
                    SecurityAlert(
                        event_id=event.id,
                        severity=alert_draft.severity,
                        rule_id=alert_draft.rule_id,
                        title=alert_draft.title,
                        message=alert_draft.message,
                        status=AlertStatus.open,
                    )
                )
                alert_count += 1

        frames_processed += 1
        frame_manifest.append(
            {
                "frame_number": extracted.frame_number,
                "timestamp_seconds": extracted.timestamp_seconds,
                "image_path": str(extracted.image_path),
                "width": extracted.width,
                "height": extracted.height,
                "provider": analysis.provider,
                "caption": analysis.caption,
                "observation_count": len(analysis.observations),
                "event_count": len(drafts),
            }
        )

        if probe.duration_seconds and probe.duration_seconds > 0:
            progress = int(min(95, (extracted.timestamp_seconds / probe.duration_seconds) * 95))
            job.progress_percent = max(job.progress_percent, progress)
        if frames_processed % 10 == 0:
            db.flush()

    if frames_processed == 0:
        raise VideoPipelineError("No frames could be extracted from the video")

    frames_root.mkdir(parents=True, exist_ok=True)
    manifest_path = frames_root / MANIFEST_FILENAME
    manifest = {
        "video_id": str(video.id),
        "source_filename": video.filename,
        "storage_path": str(video_path),
        "duration_seconds": probe.duration_seconds,
        "sampling_interval_seconds": sample_interval,
        "max_frames": frame_limit,
        "requested_mode": requested_mode,
        "observation_mode": observation_mode,
        "fallback_reason": fallback_reason,
        "model_info": model_info,
        "frame_count": frames_processed,
        "event_count": event_count,
        "alert_count": alert_count,
        "frames": frame_manifest,
    }
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    finished_at = datetime.now(UTC)
    job.status = JobStatus.completed
    job.progress_percent = 100
    job.finished_at = finished_at
    if fallback_reason:
        job.error_message = fallback_reason

    video.status = "completed_with_fallback" if fallback_reason else "completed"
    video.metadata_json = {
        **(video.metadata_json or {}),
        "manifest_path": str(manifest_path),
        "requested_mode": requested_mode,
        "observation_mode": observation_mode,
        "fallback_reason": fallback_reason,
        "frame_count": frames_processed,
        "event_count": event_count,
        "alert_count": alert_count,
        "model_info": model_info,
        "sampling_interval_seconds": sample_interval,
    }
    db.commit()

    return PipelineSummary(
        video_id=video.id,
        job_id=job.id,
        job_status=job.status.value,
        requested_mode=requested_mode,
        observation_mode=observation_mode,
        fallback_reason=fallback_reason,
        duration_seconds=probe.duration_seconds,
        frame_count=frames_processed,
        event_count=event_count,
        alert_count=alert_count,
        manifest_path=str(manifest_path),
        model_info=model_info,
        processing_seconds=round(time.perf_counter() - started_clock, 3),
    )


def _record_failure(db: Session, video_id: uuid.UUID, exc: Exception) -> None:
    try:
        video = db.get(Video, video_id)
        if video is None:
            return
        video.status = "failed"
        video.metadata_json = {
            **(video.metadata_json or {}),
            "processing_error": str(exc)[:2000],
        }
        now = datetime.now(UTC)
        db.add(
            ProcessingJob(
                video_id=video_id,
                job_type=JOB_TYPE,
                status=JobStatus.failed,
                progress_percent=0,
                error_message=str(exc)[:2000],
                started_at=now,
                finished_at=now,
            )
        )
        db.commit()
    except Exception:  # noqa: BLE001
        logger.exception("Could not record failure state for video %s", video_id)
        db.rollback()


def summary_to_dict(summary: PipelineSummary) -> dict[str, Any]:
    return asdict(summary)
