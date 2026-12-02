from pathlib import Path

import pytest
from PIL import Image

from app.services.frame_extraction import (
    InvalidVideoError,
    iter_sampled_frames,
    probe_video,
)


def test_probe_reports_stream_metadata(sample_video: Path) -> None:
    probe = probe_video(sample_video)
    assert probe.width == 160
    assert probe.height == 120
    assert probe.duration_seconds == pytest.approx(6.0, abs=0.3)
    assert probe.codec
    assert probe.container_format


def test_extracts_frames_on_sampling_interval(sample_video: Path, tmp_path: Path) -> None:
    frames = list(
        iter_sampled_frames(sample_video, tmp_path / "frames", interval_seconds=2.0)
    )

    assert len(frames) == 3
    timestamps = [frame.timestamp_seconds for frame in frames]
    assert timestamps == pytest.approx([0.0, 2.0, 4.0], abs=0.15)
    assert all(
        later - earlier >= 1.9 for earlier, later in zip(timestamps, timestamps[1:], strict=False)
    )


def test_extracted_frames_are_saved_jpegs_with_metadata(
    sample_video: Path, tmp_path: Path
) -> None:
    frames_dir = tmp_path / "frames"
    frames = list(iter_sampled_frames(sample_video, frames_dir, interval_seconds=2.0))

    assert [frame.frame_number for frame in frames] == [0, 1, 2]
    for frame in frames:
        assert frame.image_path.is_file()
        assert frame.width == 160
        assert frame.height == 120
        with Image.open(frame.image_path) as image:
            assert image.format == "JPEG"
            assert image.size == (160, 120)


def test_max_frames_limit_is_respected(sample_video: Path, tmp_path: Path) -> None:
    frames = list(
        iter_sampled_frames(
            sample_video, tmp_path / "frames", interval_seconds=1.0, max_frames=2
        )
    )
    assert len(frames) == 2
    assert frames[-1].image_path.is_file()


def test_invalid_sampling_interval_is_rejected(sample_video: Path, tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        list(iter_sampled_frames(sample_video, tmp_path / "frames", interval_seconds=0))


def test_corrupt_video_is_reported(tmp_path: Path) -> None:
    corrupt = tmp_path / "corrupt.mp4"
    corrupt.write_bytes(b"this is certainly not a video file")
    with pytest.raises(InvalidVideoError):
        probe_video(corrupt)
    with pytest.raises(InvalidVideoError):
        list(iter_sampled_frames(corrupt, tmp_path / "frames"))


def test_missing_video_is_reported(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        probe_video(tmp_path / "missing.mp4")
    with pytest.raises(FileNotFoundError):
        list(iter_sampled_frames(tmp_path / "missing.mp4", tmp_path / "frames"))


def test_file_without_video_stream_is_rejected(tmp_path: Path) -> None:
    silent = tmp_path / "audio_only.wav"
    silent.write_bytes(b"RIFF\x24\x00\x00\x00WAVEfmt ")
    with pytest.raises(InvalidVideoError):
        probe_video(silent)
