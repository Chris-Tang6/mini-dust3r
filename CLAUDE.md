# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project overview

Mini-DUSt3R is a miniature, inference-only port of [DUSt3R](https://github.com/naver/dust3r) (geometric 3D vision from uncalibrated/unposed images). It strips out the training/data/eval code from upstream DUSt3R and exposes a small, pip-installable API for running inference and visualizing results with [Rerun](http://rerun.io/). Most of `mini_dust3r/croco/`, `mini_dust3r/cloud_opt/`, `mini_dust3r/heads/`, `model.py`, `patch_embed.py`, and `post_process.py` are adapted near-verbatim from Naver's DUSt3R/CroCo repos (see copyright headers) — treat changes there as porting work, not fresh design, and check upstream behavior before "fixing" things that look odd.

## Environment and commands

This project uses [Pixi](https://pixi.sh) for environment/dependency management (conda-forge + PyPI deps pinned in `pyproject.toml` under `[tool.pixi.*]`), not a plain venv/poetry workflow.

```bash
# Run the Gradio web demo (production mode)
pixi run app

# Run the Gradio web demo with hot-reload (dev mode)
pixi run dev-app

# Run the Rerun-based CLI demo (equivalent to the README "Minimal Example")
pixi run rerun-demo -- --image-dir path/to/images

# Build the Python wheel
pixi run build-wheel

# Upload the built wheel to Hugging Face (tools/upload_to_hf.py)
pixi run upload-hf
```

There is no test suite and no lint/format pixi task configured — `ruff` settings exist in `pyproject.toml` (`[tool.ruff]`, line-length 150) but must be invoked manually (`ruff check .`) if needed.

Runtime type checking is enabled repo-wide via `beartype` + `jaxtyping`: `mini_dust3r/__init__.py` calls `beartype_this_package()`, so every function's type/shape annotations (e.g. `Float32[np.ndarray, "h w 3"]`) are enforced at call time across the whole `mini_dust3r` package. Keep annotations accurate — a wrong shape/dtype annotation will raise at runtime, not just fail a type checker.

Device selection follows the same pattern everywhere inference is triggered: prefer `mps` (Apple Silicon), then `cuda`, then fall back to `cpu` (see `tools/rerun_demo.py`, `mini_dust3r/api/inference.py:run_inference`, `mini_dust3r/gradio_ui/dust3r_ui.py`).

## Architecture

**Pipeline stages** (see `mini_dust3r/api/inference.py:inferece_dust3r_from_rgb`, the main entry point):

1. **Preprocess** (`mini_dust3r/utils/image.py`) — load RGB images (numpy, HWC, uint8; HEIC supported via `pillow-heif`), resize/center-crop to 224 or 512 on the long edge (`resize_and_crop_cv2`), normalize into `ImageDict` tensors.
2. **Pairing** (`mini_dust3r/image_pairs.py`) — build the set of image pairs to feed the stereo network (`make_pairs`, scene graph modes: `complete`, `swin-N`, `oneref-N`). A single input image is duplicated into a 2-image pair since the network is inherently pairwise/stereo.
3. **Model inference** (`mini_dust3r/model.py`, `mini_dust3r/inference.py`) — `AsymmetricCroCo3DStereo` (two siamese ViT encoders + two decoders, built on `mini_dust3r/croco/`) predicts per-pair 3D points, confidence, and (for DPT heads) depth. Loaded via `.from_pretrained(...)` from a Hugging Face Hub repo (e.g. `pablovela5620/dust3r`) using `huggingface_hub.PyTorchModelHubMixin`. Prediction heads (`mini_dust3r/heads/`) are pluggable: `linear` vs `dpt` (see `head_factory`).
4. **Global alignment** (`mini_dust3r/cloud_opt/`) — reconciles all pairwise predictions into one consistent scene. `global_aligner()` (`cloud_opt/__init__.py`) dispatches by `GlobalAlignerMode`: `PairViewer` for exactly 2 images (closed-form, no optimization), `PointCloudOptimizer`/`ModularPointCloudOptimizer` for 3+ images (iterative gradient-based optimization via `scene.compute_global_alignment(...)`).
5. **Postprocess / packaging** (`mini_dust3r/api/inference.py:scene_to_results`) — pulls intrinsics/extrinsics, depth maps, confidence maps, and 3D points off the optimized scene; builds a confidence-mask-filtered `trimesh.PointCloud` and `trimesh.Trimesh` (via `mini_dust3r/viz.py`); returns everything bundled in the `OptimizedResult` dataclass, which is the stable public output type of the library.

**Visualization**: `mini_dust3r/rerun_log_utils.py` builds the Rerun blueprint layout; `log_optimized_result()` (`api/inference.py`) logs cameras (`simplecv`'s `PinholeParameters`/`log_pinhole`), RGB, depth, confidence, and the point cloud/mesh to a Rerun recording. `mini_dust3r/gradio_ui/dust3r_ui.py` wraps this into a single-flow Gradio UI (one `gr.Gallery` for image upload/preview plus a hidden textbox that accepts base64-encoded images injected by a WebView JS bridge, feeding the same gallery) that writes results to a temp `.rrd` file for the `gradio_rerun` `Rerun` component; `tools/gradio_app.py` is the launch script (also used as-is when deployed to HF Spaces, see `[tool.pixi.feature.spaces]` in `pyproject.toml`).

**Key external dependency**: `simplecv` (installed from `git+https://github.com/pablovela5620/simplecv.git`) supplies the camera parameter types (`PinholeParameters`, `Intrinsics`, `Extrinsics`) and Rerun camera-logging helpers used throughout the API layer — it is not vendored in this repo, so if camera-related behavior looks wrong, check whether it originates upstream in `simplecv`.

**Public API surface**: `mini_dust3r/api/__init__.py` re-exports exactly `inferece_dust3r_from_rgb`, `OptimizedResult`, `log_optimized_result` — this is what external users (README examples, HF Spaces demo) are expected to import. Keep this export list intentional when refactoring `api/inference.py`.
