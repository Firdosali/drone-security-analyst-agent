"""Florence-2 vision provider with lazy loading and CPU fallback.

Only one model is ever held in memory. Florence-2 object detection does not
return per-object confidence scores, so observations from this provider always
carry ``confidence=None`` instead of an invented number.
"""

import logging
from pathlib import Path
from typing import Any

from app.services.model_runtime import register_vision_model, unregister_vision_model
from app.services.observations import (
    FrameAnalysis,
    Observation,
    categorize_object,
)

logger = logging.getLogger(__name__)

OBJECT_DETECTION_TASK = "<OD>"
CAPTION_TASK = "<MORE_DETAILED_CAPTION>"


class VisionModelError(RuntimeError):
    """Raised when the Florence-2 model cannot be loaded or run."""


class Florence2Provider:
    name = "florence2"

    def __init__(
        self,
        *,
        model_id: str = "microsoft/Florence-2-base",
        model_path: str | None = None,
        device: str = "auto",
        allow_fp16: bool = True,
    ) -> None:
        self._model_id = model_id
        self._model_path = model_path
        self._requested_device = device.strip().lower() or "auto"
        self._allow_fp16 = allow_fp16
        self._torch: Any = None
        self._processor: Any = None
        self._model: Any = None
        self._device = "cpu"
        self._dtype_name = "float32"

    @property
    def is_loaded(self) -> bool:
        return self._model is not None and self._processor is not None

    def unload(self) -> None:
        """Release the model and its VRAM so the analyst LLM can use the GPU."""
        self._model = None
        self._processor = None
        if self._torch is not None and self._torch.cuda.is_available():
            self._torch.cuda.empty_cache()
        self._device = "cpu"
        self._dtype_name = "float32"
        unregister_vision_model(self)
        logger.info("Florence-2 unloaded")

    @property
    def model_info(self) -> dict[str, Any]:
        return {
            "model_id": self._model_id,
            "model_source": self._model_path or self._model_id,
            "device": self._device,
            "dtype": self._dtype_name,
            "tasks": [OBJECT_DETECTION_TASK, CAPTION_TASK],
        }

    def _resolve_device(self) -> str:
        requested = self._requested_device
        if requested == "auto":
            return "cuda" if self._torch.cuda.is_available() else "cpu"
        if requested.startswith("cuda") and not self._torch.cuda.is_available():
            raise VisionModelError(
                "vision_device requests CUDA but torch.cuda.is_available() is False"
            )
        return requested

    def load(self) -> None:
        """Load the model and processor on first use."""
        if self.is_loaded:
            return
        try:
            import torch
            from transformers import AutoModelForCausalLM, AutoProcessor
        except ImportError as exc:
            raise VisionModelError(
                "Florence-2 requires the optional 'torch' and 'transformers' packages. "
                "Install them with: pip install torch transformers accelerate"
            ) from exc

        self._torch = torch
        source = self._model_path or self._model_id
        device = self._resolve_device()

        try:
            model, dtype_name = self._load_model(
                AutoModelForCausalLM, source, device, allow_cuda=True
            )
        except Exception as exc:  # noqa: BLE001 - surface every loader failure clearly
            if device.startswith("cuda"):
                logger.warning(
                    "Florence-2 failed to load on %s (%s); retrying on CPU", device, exc
                )
                try:
                    model, dtype_name = self._load_model(
                        AutoModelForCausalLM, source, "cpu", allow_cuda=False
                    )
                    device = "cpu"
                except Exception as cpu_exc:  # noqa: BLE001
                    raise VisionModelError(
                        f"Failed to load Florence-2 model '{source}': {cpu_exc}"
                    ) from cpu_exc
            else:
                raise VisionModelError(
                    f"Failed to load Florence-2 model '{source}': {exc}"
                ) from exc

        try:
            processor = AutoProcessor.from_pretrained(source, trust_remote_code=True)
        except Exception as exc:  # noqa: BLE001
            raise VisionModelError(f"Failed to load Florence-2 processor: {exc}") from exc

        self._model = model
        self._processor = processor
        self._device = device
        self._dtype_name = dtype_name
        register_vision_model(self)
        logger.info(
            "Florence-2 loaded (model=%s device=%s dtype=%s)",
            source,
            self._device,
            self._dtype_name,
        )

    def _load_model(
        self, model_class: Any, source: str, device: str, *, allow_cuda: bool
    ) -> tuple[Any, str]:
        torch = self._torch
        if allow_cuda and device.startswith("cuda") and self._allow_fp16:
            dtype = torch.float16
            dtype_name = "float16"
        else:
            dtype = torch.float32
            dtype_name = "float32"

        try:
            model = model_class.from_pretrained(
                source,
                trust_remote_code=True,
                torch_dtype=dtype,
            )
            model.to(device)
            model.eval()
        except torch.cuda.OutOfMemoryError as exc:
            raise VisionModelError(
                "Florence-2 ran out of GPU memory while loading; use vision_device=cpu "
                "or close other GPU applications"
            ) from exc
        return model, dtype_name

    def _generate(self, image: Any, task: str) -> Any:
        torch = self._torch
        inputs = self._processor(text=task, images=image, return_tensors="pt")
        model_dtype = next(self._model.parameters()).dtype
        prepared = {
            key: (
                value.to(self._device, model_dtype)
                if torch.is_floating_point(value)
                else value.to(self._device)
            )
            for key, value in inputs.items()
        }
        try:
            with torch.inference_mode():
                generated_ids = self._model.generate(
                    input_ids=prepared["input_ids"],
                    pixel_values=prepared["pixel_values"],
                    max_new_tokens=1024,
                    num_beams=3,
                    do_sample=False,
                )
        except torch.cuda.OutOfMemoryError as exc:
            torch.cuda.empty_cache()
            raise VisionModelError(
                "Florence-2 ran out of GPU memory during inference; try vision_device=cpu"
            ) from exc
        except Exception as exc:  # noqa: BLE001
            raise VisionModelError(f"Florence-2 inference failed for {task}: {exc}") from exc

        generated_text = self._processor.batch_decode(generated_ids, skip_special_tokens=False)[0]
        parsed = self._processor.post_process_generation(
            generated_text, task=task, image_size=(image.width, image.height)
        )
        return parsed.get(task)

    def analyze(
        self,
        image_path: str | Path,
        *,
        frame_number: int,
        timestamp_seconds: float,
        location_label: str | None = None,
    ) -> FrameAnalysis:
        self.load()

        from PIL import Image

        try:
            with Image.open(image_path) as raw_image:
                image = raw_image.convert("RGB")
        except OSError as exc:
            raise VisionModelError(f"Could not read frame image {image_path}: {exc}") from exc

        caption = self._generate(image, CAPTION_TASK)
        detection = self._generate(image, OBJECT_DETECTION_TASK) or {}
        labels = detection.get("labels", []) if isinstance(detection, dict) else []
        bboxes = detection.get("bboxes", []) if isinstance(detection, dict) else []

        observations: list[Observation] = []
        for raw_label, bbox in zip(labels, bboxes, strict=False):
            label = str(raw_label)
            bbox_values = [float(value) for value in bbox] if bbox is not None else None
            observations.append(
                Observation(
                    object_type=categorize_object(label),
                    raw_label=label,
                    description=f"{label} detected" + (
                        f" near {location_label}" if location_label else ""
                    ),
                    provider=self.name,
                    frame_number=frame_number,
                    timestamp_seconds=timestamp_seconds,
                    confidence=None,  # Florence-2 <OD> exposes no per-object scores
                    bbox=bbox_values,
                    location_label=location_label,
                    attributes={
                        "simulated": False,
                        "task": OBJECT_DETECTION_TASK,
                        "model_id": self._model_id,
                    },
                )
            )

        return FrameAnalysis(
            provider=self.name,
            observations=observations,
            caption=str(caption) if caption is not None else None,
            model_info=self.model_info,
        )
