try:
    import spaces  # type: ignore # noqa: F401

    IN_SPACES = True
except ImportError:
    print("Not running on Zero")
    IN_SPACES = False

import base64
import binascii
import json
import os
import tempfile
from pathlib import Path, PurePosixPath

import gradio as gr
import numpy as np
import PIL.Image
import rerun as rr
import rerun.blueprint as rrb
import torch
from gradio_rerun import Rerun
from jaxtyping import UInt8
from pillow_heif import register_heif_opener  # noqa

from mini_dust3r.api import (
    OptimizedResult,
    inferece_dust3r_from_rgb,
    log_optimized_result,
)
from mini_dust3r.model import AsymmetricCroCo3DStereo
from mini_dust3r.rerun_log_utils import create_blueprint
from mini_dust3r.utils.image import load_images_from_dir_or_list

register_heif_opener()  # noqa


def decode_base64_to_gallery(json_str: str) -> list[str]:
    """Decode a JSON array of raw base64 image strings into temp file paths.

    Called when the hidden injection textbox changes (e.g. written by a
    HarmonyOS/Android WebView JS bridge). Each string must be plain base64
    image bytes with no ``data:image/...;base64,`` prefix.
    """
    try:
        b64_list: list = json.loads(json_str)
    except json.JSONDecodeError as e:
        raise gr.Error(f"Invalid image payload: not valid JSON ({e})") from e

    if not isinstance(b64_list, list) or not b64_list:
        raise gr.Error("Invalid image payload: expected a non-empty JSON array")

    image_path_list: list[str] = []
    for b64_str in b64_list:
        if not isinstance(b64_str, str):
            raise gr.Error(f"Invalid image payload: expected a string, got {type(b64_str).__name__}")

        try:
            image_bytes = base64.b64decode("".join(b64_str.split()), validate=True)
        except (binascii.Error, ValueError) as e:
            raise gr.Error(f"Invalid image payload: bad base64 data ({e})") from e

        # NOTE: these injected temp files are never cleaned up (no owner in predict()
        # can tell an injected path from a real Gradio upload); an unbounded WebView
        # injection session will accumulate temp files in the OS temp directory.
        temp = tempfile.NamedTemporaryFile(prefix="injected_", suffix=".bin", delete=False)
        temp.write(image_bytes)
        temp.close()

        try:
            with PIL.Image.open(temp.name) as img:
                # Re-encode as PNG regardless of the original format so the
                # downstream loader (which only recognizes jpg/jpeg/png/heic)
                # always picks this file up, even for webp/bmp/gif/etc. input.
                final_path = f"{temp.name}.png"
                img.convert("RGB").save(final_path, format="PNG")
        except PIL.UnidentifiedImageError as e:
            os.unlink(temp.name)
            raise gr.Error(f"Invalid image payload: not a decodable image ({e})") from e

        os.unlink(temp.name)
        image_path_list.append(final_path)

    return image_path_list


def extract_gallery_paths(
    gallery_value: list[tuple[str, str | None]] | None,
) -> list[str]:
    """Extract file paths from a gr.Gallery value (list of (path, caption) tuples)."""
    if not gallery_value:
        return []
    return [path for path, _caption in gallery_value]


if gr.NO_RELOAD:
    DEVICE = "cuda" if torch.cuda.is_available() else "cpu"
    model = AsymmetricCroCo3DStereo.from_pretrained("pablovela5620/dust3r").to(DEVICE)


def predict(
    gallery_value: list[tuple[str, str | None]] | None,
    pending_cleanup: list[str] = [],
    progress=gr.Progress(track_tqdm=True),
) -> str:
    image_name_list: list[str] = extract_gallery_paths(gallery_value)
    if not image_name_list:
        raise gr.Error("No images provided, cannot run inference")

    temp = tempfile.NamedTemporaryFile(prefix="dust3r_", suffix=".rrd", delete=False)
    pending_cleanup.append(temp.name)

    parent_log_path = PurePosixPath("world")

    image_path_list: list[Path] = [Path(image) for image in image_name_list]
    rgb_list: list[UInt8[np.ndarray, "H W 3"]] = load_images_from_dir_or_list(
        image_path_list
    )

    optimized_results: OptimizedResult = inferece_dust3r_from_rgb(
        rgb_list=rgb_list,
        model=model,
        device=DEVICE,
        batch_size=1,
    )

    blueprint: rrb.Blueprint = create_blueprint(image_path_list, parent_log_path)

    # Use global RecordingStream instead of thread_local to avoid data loss on Windows
    rr.init("dust3r_rrd", default_enabled=True)
    rr.send_blueprint(blueprint)
    rr.set_time("sequence", sequence=0)
    log_optimized_result(optimized_results, parent_log_path, jpeg_quality=80)
    rr.save(temp.name, default_blueprint=blueprint)
    return temp.name


if IN_SPACES:
    predict = spaces.GPU(predict)


def cleaup_rrds(pending_cleanup: list) -> None:
    for f in pending_cleanup:
        os.unlink(f)


with gr.Blocks() as mini_dust3r_ui:
    pending_cleanup = gr.State([], time_to_live=10, delete_callback=cleaup_rrds)

    hidden_inject = gr.Textbox(visible="hidden", elem_id="hidden_image_inject")
    gallery = gr.Gallery(
        show_label=False,
        file_types=["image"],
        interactive=True,
        height=300,
        columns=4,
    )
    rerun_viewer = Rerun(height=550)

    hidden_inject.change(
        fn=decode_base64_to_gallery,
        inputs=[hidden_inject],
        outputs=[gallery],
    )
    gallery.change(
        fn=predict,
        inputs=[gallery, pending_cleanup],
        outputs=[rerun_viewer],
    )
