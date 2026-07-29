import base64
import json
import unittest
from pathlib import Path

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
        self.assertEqual(written_path.read_bytes(), _RED_PIXEL_PNG_BYTES)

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
