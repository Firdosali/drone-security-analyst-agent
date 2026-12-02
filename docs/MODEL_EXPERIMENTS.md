# Model Experiments

This document separates **what was measured on this machine** from **what is
known from model documentation**. No benchmark numbers are claimed without a
matching measurement.

## 1. Hardware used

| Item | Value (measured) |
| --- | --- |
| CPU | AMD Ryzen 5 5600H (6C/12T, mobile) |
| RAM | 16 GB |
| GPU | NVIDIA GeForce RTX 3050 Laptop GPU, **4096 MiB** VRAM |
| Driver | 572.70 |
| OS | Windows 11 |
| Python | 3.11.6 |
| PyTorch | **2.15.0+cpu** (CPU-only build) |
| Transformers | 4.46.3 (pinned) |
| Model | `microsoft/Florence-2-base` (~0.23 B parameters, ~443 MB of weights on disk) |

> **CUDA status: not exercised.** The GPU is present and visible to the driver,
> but the PyTorch wheel installed from PyPI for this interpreter is a CPU-only
> build, so `torch.cuda.is_available()` is `False`. An attempt to install the
> CUDA 12.1 wheel (`--index-url https://download.pytorch.org/whl/cu121`) was
> started and produced **no download progress for 11 minutes**, so it was
> stopped rather than left running. All numbers below are therefore **CPU**
> numbers. The FP16/CUDA code path exists (`vision_allow_fp16`, `vision_device`)
> but has not been executed on this GPU.

## 2. Measured experiment — Florence-2 Base, real inference

Command:

```powershell
.\.venv\Scripts\python.exe scripts\validate_florence2_real.py --device auto
```

Input: one real frame extracted by the pipeline
(`data/frames/64a6e4db-…/frames/frame_000000.jpg`, 320×240, from the synthetic
test clip). Model loaded once; `<OD>` and `<MORE_DETAILED_CAPTION>` run
sequentially. Full record: [`florence2_real_inference.json`](florence2_real_inference.json),
raw text: [`florence2_real_output.txt`](florence2_real_output.txt).

| Measurement | Result |
| --- | --- |
| Status | `ok` |
| Requested device → actual | `auto` → `cpu` |
| CUDA available | `False` |
| Dtype | `float32` (FP16 only on CUDA) |
| Model load | **9.50 s** |
| `<OD>` inference | **3.10 s** |
| `<MORE_DETAILED_CAPTION>` inference | **4.90 s** |
| Process RSS after load | 1249.9 MB |
| Process RSS after both tasks | 1380.5 MB |
| Process RSS after unload | 1358.4 MB |
| Detections returned | 1 — `picture frame`, bbox `[0.16, 74.28, 60.96, 116.04]` |

Actual model output (verbatim):

```
<OD>: {'bboxes': [[0.16, 74.28, 60.96, 116.04]], 'labels': ['picture frame']}

<MORE_DETAILED_CAPTION>: "The image is a simple graphic design with a dark blue
background and a light beige rectangle in the center. The rectangle is
rectangular in shape and appears to be made of a smooth, glossy material. The
edges of the rectangle are slightly curved, creating a sense of depth and
dimension. The overall design is simple and minimalistic."
```

Interpretation: the input is a synthetic clip (a moving beige rectangle on a dark
background), and the model described exactly that. `<OD>` produced a single,
low-value detection — expected, because the frame contains no real objects.
**This is honest evidence that the integration works; it is not evidence of
aerial-surveillance accuracy.**

### Failure modes observed while getting here

| # | Configuration | Error | Resolution |
| --- | --- | --- | --- |
| 1 | No torch installed | `ModuleNotFoundError: No module named 'torch'` | `pip install torch transformers accelerate` |
| 2 | transformers **5.25.0** | `'Florence2LanguageConfig' object has no attribute 'forced_bos_token_id'` | Florence-2's remote code targets transformers 4.x |
| 3 | transformers **4.57.6** | `'Florence2ForConditionalGeneration' object has no attribute '_supports_sdpa'` | remote code predates newer internals |
| 4 | transformers **4.46.3** | loads and runs | pinned; documented in `pyproject.toml` (`vision` extra) |
| 5 | CUDA wheel | provider does not exist / download stalled | CPU used; documented above |

Lesson for reproducibility: pin `transformers>=4.45,<4.50`. The project's
`vision` extra now does.

### Memory-release behaviour

`Florence2Provider.unload()` drops the module references, empties the CUDA cache
when CUDA is present, and unregisters the provider from `model_runtime`. RSS did
not return to the pre-load baseline (1250 → 1358 MB) because Python does not
return freed arenas to the OS immediately; the practical guarantee is that the
model is dereferenced and VRAM is released before any LLM call.

## 3. Second workflow — pipeline with genuine Florence-2 observations

The same E2E harness runs with `--vision-mode florence2`, which forces the real
provider for every sampled frame of an 8-second clip. Results and timings are
recorded in [QA_TEST_REPORT.md](QA_TEST_REPORT.md) (workflow B). Anything the
model did not detect is absent from the events; nothing is back-filled.

## 4. Comparison: Florence-2 Base vs BLIP vs CLIP

**Status: theoretical.** BLIP and CLIP were **not** installed or benchmarked on
this machine. Parameter counts are approximate and taken from the published
model cards.

| Aspect | Florence-2 Base | BLIP (base) | CLIP ViT-B/32 |
| --- | --- | --- | --- |
| Architecture | DaViT vision encoder + transformer encoder–decoder (seq2seq); one model, many task prompts | ViT encoder + text encoder/decoder with image-grounded pretraining (ITC/ITM/LM) | Two independent encoders (ViT + text transformer), contrastive alignment |
| Params (approx.) | ~0.23 B | ~0.22 B | ~0.15 B |
| Native object detection | **Yes** (`<OD>`, `<DENSE_REGION_CAPTION>`, `<REGION_PROPOSAL>`, phrase grounding) | No (region features via a detector are an add-on) | No |
| Captioning | Yes, short and detailed (`<CAPTION>`, `<MORE_DETAILED_CAPTION>`) | Yes (its strongest task) | No (retrieval/zero-shot only) |
| Zero-shot classification | Indirect — caption/OD labels matched to a vocabulary | Indirect — via ITM scoring / prompt ensembling | **Yes** — native contrastive zero-shot |
| OCR / structured reading | Yes (`<OCR>`, `<OCR_WITH_REGION>`) | No | No |
| CPU inference (measured here) | 3.1 s OD, 4.9 s caption at 320×240 | not measured | not measured |
| Typical VRAM (fp16) | ~1 GB | ~1 GB | ~0.4 GB |
| Suitability for aerial surveillance | **Best fit**: one model returns boxes *and* descriptions, region prompts can be aimed at a zone | Good captions, but needs a separate detector for boxes | Useful for frame retrieval/triage, cannot localise or describe |
| Licensing | MIT | BSD-3 (Salesforce) | MIT |

### Why Florence-2 was selected

1. **One model, two required outputs.** The pipeline needs both localisation
   (for zone rules and movement checks) and a description (for the operator and
   the analyst). Florence-2 provides both; CLIP provides neither, and BLIP would
   need a second detector.
2. **Prompt-based task switching.** `<OD>` and `<MORE_DETAILED_CAPTION>` are just
   text prefixes, so one loaded model serves the whole pipeline — important on a
   4 GB GPU where keeping two models resident is not possible.
3. **Region-aware capability.** `<REGION_PROPOSAL>` and phrase grounding give a
   natural path to "what is inside this configured zone?" without a new model.
4. **Weight size.** ~0.44 GB fits the stated constraint; larger VLMs (Qwen-VL,
   Florence-2-large) would compete with the analyst model for VRAM.

### Honest limitations of this choice

- Florence-2 `<OD>` returns **no per-object confidence scores**, so every
  observation stores `confidence = null` rather than an invented number. Rules
  therefore cannot threshold on confidence.
- Detection quality on small aerial objects (people/vehicles at altitude) is
  **not established** here; the only measured frame was synthetic.
- CPU latency (~8 s per frame for both tasks) makes long clips impractical; a
  queue and GPU build are required for realistic footage.
- BLIP/CLIP may still be the better choice for narrow tasks (pure captioning,
  or frame retrieval) — that comparison is reasoned, not measured.
