"""Real Florence-2 inference validation (no simulation).

Loads ``microsoft/Florence-2-base`` once with the project's own provider, runs
``<OD>`` object detection and ``<MORE_DETAILED_CAPTION>`` on one real frame, and
records exactly what the model returned: model id, requested/actual device, CUDA
availability, dtype, load time, per-task inference time, memory use and any error.

Nothing is reported as a detection unless the model produced it. If torch or
transformers are missing, or the weights cannot be downloaded/loaded, the script
records that reason and exits non-zero instead of inventing output.

Usage
-----
    python scripts/validate_florence2_real.py
    python scripts/validate_florence2_real.py --device cpu
    python scripts/validate_florence2_real.py --image data/frames/<id>/frames/frame_000000.jpg
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import time
import traceback
from datetime import UTC, datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

OUTPUT_JSON = PROJECT_ROOT / "docs" / "florence2_real_inference.json"
OUTPUT_TEXT = PROJECT_ROOT / "docs" / "florence2_real_output.txt"


def find_frame_image() -> Path | None:
    """Return a real frame extracted by the pipeline, if one exists."""
    frames_root = PROJECT_ROOT / "data" / "frames"
    candidates = sorted(frames_root.glob("*/frames/frame_*.jpg"))
    return candidates[0] if candidates else None


def memory_snapshot(torch_module: object | None) -> dict[str, object]:
    info: dict[str, object] = {}
    try:
        import psutil

        info["process_rss_mb"] = round(psutil.Process().memory_info().rss / 1024 / 1024, 1)
    except Exception:  # noqa: BLE001 - memory reporting is best effort
        info["process_rss_mb"] = None
    if torch_module is not None:
        try:
            if torch_module.cuda.is_available():
                info["cuda_allocated_mb"] = round(
                    torch_module.cuda.memory_allocated() / 1024 / 1024, 1
                )
                info["cuda_reserved_mb"] = round(
                    torch_module.cuda.memory_reserved() / 1024 / 1024, 1
                )
                info["cuda_peak_allocated_mb"] = round(
                    torch_module.cuda.max_memory_allocated() / 1024 / 1024, 1
                )
        except Exception:  # noqa: BLE001 - never fail a run on telemetry
            info["cuda_allocated_mb"] = None
    return info


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", default=None, help="Frame image to analyse")
    parser.add_argument("--device", default="auto", help="auto, cpu or cuda")
    parser.add_argument("--model-id", default="microsoft/Florence-2-base")
    parser.add_argument("--allow-fp16", action="store_true", default=True)
    args = parser.parse_args()

    record: dict[str, object] = {
        "generated_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "model_id": args.model_id,
        "requested_device": args.device,
        "status": "failed",
        "torch_installed": importlib.util.find_spec("torch") is not None,
        "transformers_installed": importlib.util.find_spec("transformers") is not None,
        "device": None,
        "dtype": None,
        "cuda_available": None,
        "cuda_device_name": None,
        "load_seconds": None,
        "inference": {},
        "memory": {},
        "error": None,
        "traceback": None,
    }

    image_path = Path(args.image) if args.image else find_frame_image()
    if image_path is None or not image_path.is_file():
        record["error"] = (
            "No extracted frame image was found under data/frames. Run a demo upload "
            "first (POST /api/v1/videos) or pass --image."
        )
        _write(record)
        return 1
    record["image"] = str(image_path.relative_to(PROJECT_ROOT))

    torch_module = None
    if record["torch_installed"]:
        import torch

        torch_module = torch
        record["torch_version"] = torch.__version__
        record["cuda_available"] = bool(torch.cuda.is_available())
        if torch.cuda.is_available():
            record["cuda_device_name"] = torch.cuda.get_device_name(0)

    if not record["torch_installed"] or not record["transformers_installed"]:
        record["error"] = (
            "The optional vision dependencies are not installed in this virtualenv "
            "(torch and/or transformers missing), so real Florence-2 inference cannot "
            "run. Install them with: pip install torch transformers accelerate"
        )
        _write(record)
        return 2

    from app.services.florence2 import (
        CAPTION_TASK,
        OBJECT_DETECTION_TASK,
        Florence2Provider,
        VisionModelError,
    )

    provider = Florence2Provider(
        model_id=args.model_id,
        device=args.device,
        allow_fp16=args.allow_fp16,
    )

    started = time.perf_counter()
    try:
        provider.load()
    except VisionModelError as exc:
        record["error"] = str(exc)
        record["load_seconds"] = round(time.perf_counter() - started, 2)
        record["memory"]["after_failed_load"] = memory_snapshot(torch_module)
        _write(record)
        return 3
    except Exception as exc:  # noqa: BLE001 - record everything honestly
        record["error"] = f"Unexpected load failure: {exc}"
        record["traceback"] = traceback.format_exc()[-4000:]
        record["load_seconds"] = round(time.perf_counter() - started, 2)
        _write(record)
        return 3

    record["load_seconds"] = round(time.perf_counter() - started, 2)
    record["device"] = provider._device  # noqa: SLF001 - validation script reports real state
    record["dtype"] = provider._dtype_name  # noqa: SLF001
    record["memory"]["after_load"] = memory_snapshot(torch_module)

    from PIL import Image

    with Image.open(image_path) as raw:
        image = raw.convert("RGB")
    record["image_size"] = list(image.size)

    for task_name, task in (
        ("object_detection", OBJECT_DETECTION_TASK),
        ("detailed_caption", CAPTION_TASK),
    ):
        started = time.perf_counter()
        try:
            output = provider._generate(image, task)  # noqa: SLF001 - measure the raw task
            elapsed = round(time.perf_counter() - started, 2)
            record["inference"][task_name] = {
                "task_token": task,
                "seconds": elapsed,
                "output": output,
                "error": None,
            }
        except VisionModelError as exc:
            record["inference"][task_name] = {
                "task_token": task,
                "seconds": round(time.perf_counter() - started, 2),
                "output": None,
                "error": str(exc),
            }
        except Exception as exc:  # noqa: BLE001
            record["inference"][task_name] = {
                "task_token": task,
                "seconds": round(time.perf_counter() - started, 2),
                "output": None,
                "error": f"Unexpected failure: {exc}",
                "traceback": traceback.format_exc()[-2000:],
            }

    detection = record["inference"].get("object_detection", {}) or {}
    output = detection.get("output") or {}
    labels = output.get("labels", []) if isinstance(output, dict) else []
    record["detections"] = [
        {"label": str(label), "bbox": output.get("bboxes", [])[index]}
        for index, label in enumerate(labels)
    ]
    record["detection_count"] = len(labels)
    record["memory"]["after_inference"] = memory_snapshot(torch_module)

    failures = [
        name
        for name, data in record["inference"].items()
        if data.get("error") or data.get("output") in (None, "", {})
    ]
    record["status"] = "ok" if not failures else "partial"
    if failures:
        record["error"] = "Failed tasks: " + ", ".join(failures)

    provider.unload()
    record["memory"]["after_unload"] = memory_snapshot(torch_module)
    _write(record)
    return 0 if not failures else 4


def _write(record: dict[str, object]) -> None:
    print(json.dumps(record, indent=2, default=str))
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(record, indent=2, default=str), encoding="utf-8")
    caption = (
        (record.get("inference", {}).get("detailed_caption", {}) or {}).get("output")
        or "(no caption produced)"
    )
    detections = record.get("detections") or []
    lines = [
        f"Generated: {record.get('generated_at')}",
        f"Model: {record.get('model_id')}  status: {record.get('status')}",
        f"Requested device: {record.get('requested_device')}  actual: {record.get('device')}",
        f"CUDA available: {record.get('cuda_available')}  "
        f"device name: {record.get('cuda_device_name')}",
        f"Load seconds: {record.get('load_seconds')}",
        f"Image: {record.get('image')}",
        "",
        f"Detailed caption: {caption}",
        "",
        f"Object detections: {len(detections)}",
    ]
    for item in detections:
        lines.append(f"  - {item['label']} bbox={item['bbox']}")
    if record.get("error"):
        lines.extend(["", f"Error: {record['error']}"])
    OUTPUT_TEXT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nSaved {OUTPUT_JSON} and {OUTPUT_TEXT}")


if __name__ == "__main__":
    sys.exit(main())
