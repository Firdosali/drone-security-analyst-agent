"""Frame extraction from uploaded videos using PyAV.

Frames are decoded one at a time and written straight to disk so that memory use
stays bounded regardless of video length.
"""

import logging
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import av

logger = logging.getLogger(__name__)


class VideoExtractionError(ValueError):
    """Raised when a video cannot be sampled."""


class InvalidVideoError(VideoExtractionError):
    """Raised when the uploaded file is not a readable video."""


@dataclass(slots=True)
class VideoProbe:
    duration_seconds: float | None
    width: int | None
    height: int | None
    codec: str | None
    container_format: str | None


@dataclass(slots=True)
class ExtractedFrame:
    frame_number: int
    timestamp_seconds: float
    image_path: Path
    width: int
    height: int


def _open_video(video_path: str | Path):
    path = Path(video_path)
    if not path.is_file():
        raise FileNotFoundError(f"Video not found: {path}")
    try:
        return av.open(str(path))
    except (av.FFmpegError, OSError) as exc:
        raise InvalidVideoError(f"Could not open video file: {exc}") from exc


def probe_video(video_path: str | Path) -> VideoProbe:
    """Read basic stream metadata without decoding frames."""
    try:
        with _open_video(video_path) as container:
            if not container.streams.video:
                raise InvalidVideoError("File contains no video stream")
            stream = container.streams.video[0]
            duration: float | None = None
            if container.duration is not None:
                duration = float(container.duration / av.time_base)
            elif stream.duration is not None and stream.time_base is not None:
                duration = float(stream.duration * stream.time_base)
            return VideoProbe(
                duration_seconds=duration,
                width=stream.codec_context.width,
                height=stream.codec_context.height,
                codec=stream.codec_context.name,
                container_format=container.format.name if container.format else None,
            )
    except FileNotFoundError:
        raise
    except (av.FFmpegError, OSError) as exc:
        raise InvalidVideoError(f"Could not read video stream: {exc}") from exc


def _frame_timestamp(frame: av.VideoFrame, stream: av.VideoStream) -> float:
    if frame.pts is not None and frame.time_base is not None:
        return max(float(frame.pts * frame.time_base), 0.0)
    rate = float(stream.average_rate) if stream.average_rate else 0.0
    if rate > 0 and frame.index is not None:
        return float(frame.index) / rate
    return 0.0


def iter_sampled_frames(
    video_path: str | Path,
    frames_dir: str | Path,
    *,
    interval_seconds: float = 2.0,
    max_frames: int = 500,
    jpeg_quality: int = 88,
) -> Iterator[ExtractedFrame]:
    """Yield one JPEG frame per sampling interval.

    The video is decoded incrementally and each sampled frame is written to
    ``frames_dir`` immediately, so memory does not grow with video length.
    """
    if interval_seconds <= 0:
        raise VideoExtractionError("interval_seconds must be greater than zero")
    if max_frames < 1:
        raise VideoExtractionError("max_frames must be at least one")

    target_dir = Path(frames_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    next_sample_seconds = 0.0
    emitted = 0

    try:
        with _open_video(video_path) as container:
            if not container.streams.video:
                raise InvalidVideoError("File contains no video stream")
            stream = container.streams.video[0]
            for frame in container.decode(stream):
                timestamp = _frame_timestamp(frame, stream)
                if timestamp + 1e-9 < next_sample_seconds:
                    continue

                image_path = target_dir / f"frame_{emitted:06d}.jpg"
                frame.to_image().save(image_path, format="JPEG", quality=jpeg_quality)
                yield ExtractedFrame(
                    frame_number=emitted,
                    timestamp_seconds=round(timestamp, 3),
                    image_path=image_path,
                    width=frame.width,
                    height=frame.height,
                )
                emitted += 1
                # Keep sampling on the interval grid while guarding against drift.
                next_sample_seconds = max(
                    next_sample_seconds + interval_seconds, timestamp + 1e-6
                )
                if emitted >= max_frames:
                    logger.info("Reached max_frames=%s for %s", max_frames, video_path)
                    break
    except FileNotFoundError:
        raise
    except (av.FFmpegError, OSError) as exc:
        raise InvalidVideoError(f"Frame extraction failed: {exc}") from exc
