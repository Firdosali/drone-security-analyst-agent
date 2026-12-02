"""Generate a tiny synthetic MP4 for local demos and manual API testing.

Usage:
    python scripts/make_test_video.py data/videos/sample.mp4
"""

import argparse
from pathlib import Path

import av
import numpy as np


def make_video(
    path: Path, *, seconds: float = 8.0, fps: int = 10, width: int = 320, height: int = 240
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    container = av.open(str(path), mode="w", format="mp4")
    try:
        stream = container.add_stream("mpeg4", rate=fps)
        stream.width = width
        stream.height = height
        stream.pix_fmt = "yuv420p"
        total_frames = max(1, int(seconds * fps))
        for index in range(total_frames):
            image = np.full((height, width, 3), (35, 45, 55), dtype=np.uint8)
            image[height // 2 : height // 2 + 30, :] = (70, 80, 90)
            x = int((index / max(total_frames - 1, 1)) * (width - 60))
            image[height // 2 - 45 : height // 2 - 5, x : x + 60] = (210, 190, 150)
            frame = av.VideoFrame.from_ndarray(image, format="rgb24")
            for packet in stream.encode(frame):
                container.mux(packet)
        for packet in stream.encode(None):
            container.mux(packet)
    finally:
        container.close()
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="Destination .mp4 path")
    parser.add_argument("--seconds", type=float, default=8.0)
    parser.add_argument("--fps", type=int, default=10)
    args = parser.parse_args()
    path = make_video(args.output, seconds=args.seconds, fps=args.fps)
    print(f"Wrote {path} ({path.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
