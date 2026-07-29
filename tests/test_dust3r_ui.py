import base64
import io
import json
import unittest
from pathlib import Path

import PIL.Image

from mini_dust3r.gradio_ui.dust3r_ui import decode_base64_to_gallery
from mini_dust3r.gradio_ui.dust3r_ui import extract_gallery_paths

import gradio as gr

# 1x1 red pixel PNG, valid minimal image bytes for round-trip testing
_RED_PIXEL_PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScy8ZoAAAAASUVORK5CYII="
)


class DecodeBase64ToGalleryTests(unittest.TestCase):
    def test_decodes_single_image_to_one_path(self):
        b64_str = base64.b64encode(_RED_PIXEL_PNG_BYTES).decode("ascii")
        json_str = json.dumps([b64_str])

        paths = decode_base64_to_gallery(json_str)

        self.assertEqual(len(paths), 1)
        written_path = Path(paths[0])
        self.assertTrue(written_path.exists())
        with PIL.Image.open(written_path) as img:
            self.assertEqual(
                img.convert("RGB").tobytes(),
                PIL.Image.open(io.BytesIO(_RED_PIXEL_PNG_BYTES)).convert("RGB").tobytes(),
            )

    def test_decodes_multiple_images_to_multiple_paths(self):
        b64_str = base64.b64encode(_RED_PIXEL_PNG_BYTES).decode("ascii")
        json_str = json.dumps([b64_str, b64_str, b64_str])

        paths = decode_base64_to_gallery(json_str)

        self.assertEqual(len(paths), 3)
        for path in paths:
            self.assertTrue(Path(path).exists())

    def test_raises_gradio_error_on_invalid_json(self):
        with self.assertRaises(gr.Error):
            decode_base64_to_gallery("not valid json")

    def test_raises_gradio_error_on_invalid_base64(self):
        json_str = json.dumps(["not-valid-base64!!!"])
        with self.assertRaises(gr.Error):
            decode_base64_to_gallery(json_str)

    def test_raises_gradio_error_on_empty_array(self):
        with self.assertRaises(gr.Error):
            decode_base64_to_gallery(json.dumps([]))

    def test_raises_gradio_error_on_empty_string(self):
        with self.assertRaises(gr.Error):
            decode_base64_to_gallery("")

    def test_decodes_line_wrapped_base64(self):
        b64_str = base64.b64encode(_RED_PIXEL_PNG_BYTES).decode("ascii")
        midpoint = len(b64_str) // 2
        wrapped_b64_str = b64_str[:midpoint] + "\n" + b64_str[midpoint:]
        json_str = json.dumps([wrapped_b64_str])

        paths = decode_base64_to_gallery(json_str)

        self.assertEqual(len(paths), 1)
        written_path = Path(paths[0])
        self.assertTrue(written_path.exists())
        with PIL.Image.open(written_path) as img:
            self.assertEqual(img.convert("RGB").tobytes(), PIL.Image.open(io.BytesIO(_RED_PIXEL_PNG_BYTES)).convert("RGB").tobytes())

    def test_raises_gradio_error_on_non_string_element(self):
        with self.assertRaises(gr.Error):
            decode_base64_to_gallery(json.dumps([None]))

    def test_reencodes_webp_as_png(self):
        source_image = PIL.Image.new("RGB", (4, 4), color=(255, 0, 0))
        buffer = io.BytesIO()
        try:
            source_image.save(buffer, format="WEBP")
        except Exception as e:
            self.skipTest(f"Pillow build lacks WEBP support: {e}")
        webp_bytes = buffer.getvalue()
        b64_str = base64.b64encode(webp_bytes).decode("ascii")
        json_str = json.dumps([b64_str])

        paths = decode_base64_to_gallery(json_str)

        self.assertEqual(len(paths), 1)
        written_path = Path(paths[0])
        self.assertTrue(str(written_path).endswith(".png"))
        with PIL.Image.open(written_path) as img:
            self.assertEqual(img.size, source_image.size)


class ExtractGalleryPathsTests(unittest.TestCase):
    def test_extracts_paths_from_tuples(self):
        gallery_value = [("/tmp/a.png", None), ("/tmp/b.jpg", "caption")]

        result = extract_gallery_paths(gallery_value)

        self.assertEqual(result, ["/tmp/a.png", "/tmp/b.jpg"])

    def test_returns_empty_list_for_none(self):
        self.assertEqual(extract_gallery_paths(None), [])

    def test_returns_empty_list_for_empty_list(self):
        self.assertEqual(extract_gallery_paths([]), [])


if __name__ == "__main__":
    unittest.main()
