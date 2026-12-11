"""Browser controls, actual canvas snapshots, and a configurable dense grid."""
from dataclasses import replace
from http.client import HTTPConnection
from io import BytesIO
import json
import os
from pathlib import Path
import tempfile
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame
from PIL import Image

from growing_mosaic.config import Config
from growing_mosaic.gpt2_generator import Word
from growing_mosaic.main import App
from growing_mosaic.mosaic import Mosaic
from growing_mosaic.tests.test_artwork import FakePipeline
from growing_mosaic.wikimedia_client import Prepared


class BrowserPreview(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.pipeline = FakePipeline()
        config = replace(Config(), size=(640, 480), rows=5, columns=5,
                         credits_dir=Path(self.folder.name))
        self.app = App(config, pipeline=self.pipeline, preview_port=0)
        self.client = HTTPConnection("127.0.0.1", self.app.preview.port, timeout=3)

    def tearDown(self):
        self.client.close()
        self.app.close()
        self.folder.cleanup()

    def request(self, method, path, data=None):
        body = None if data is None else json.dumps(data).encode()
        self.client.request(method, path, body=body, headers={"Content-Type": "application/json"})
        response = self.client.getresponse()
        return response.status, response.read()

    def test_browser_serves_canvas_grid_and_fresh_frames(self):
        self.assertEqual(self.app.preview.server.server_address[0], "127.0.0.1")
        self.app.draw(0)
        self.app.refresh_preview(0)
        status, page = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b"/frame.jpg", page)
        status, body = self.request("GET", "/state")
        state = json.loads(body)
        self.assertEqual((state["rows"], state["columns"], state["size"]), (5, 5, [640, 480]))
        status, frame = self.request("GET", "/frame.jpg")
        self.assertEqual(status, 200)
        self.assertEqual(Image.open(BytesIO(frame)).size, (640, 480))
        self.app.refresh_preview(.1)
        self.assertEqual(self.app.preview.state["version"], state["version"])
        self.app.refresh_preview(.5)
        self.assertGreater(self.app.preview.state["version"], state["version"])

    def test_prompt_submission_and_stop_are_applied_on_the_main_thread(self):
        status, _ = self.request("POST", "/command", {"action": "submit", "text": "water dream"})
        self.assertEqual(status, 202)
        self.assertEqual(self.pipeline.starts, [])
        self.app.update(0)
        self.assertEqual(self.pipeline.starts, ["water dream"])
        self.assertEqual(self.app.state, "THINKING")
        self.request("POST", "/command", {"action": "submit", "text": "accidental second submit"})
        self.app.update(.1)
        self.assertEqual(self.pipeline.starts, ["water dream"])
        self.request("POST", "/command", {"action": "stop"})
        self.app.update(.2)
        self.assertEqual(self.app.state, "INPUT")
        self.assertEqual(self.app.input.text, "")

    def test_invalid_commands_and_a_full_queue_do_not_change_the_artwork(self):
        for command in ({"action": "quit"}, {"action": "submit", "text": ""},
                        {"action": "submit", "text": "x" * 4097},
                        {"action": "submit", "text": "bad\x00text"}):
            self.assertEqual(self.request("POST", "/command", command)[0], 400)
        for _ in range(32):
            self.assertEqual(self.request("POST", "/command", {"action": "stop"})[0], 202)
        self.assertEqual(self.request("POST", "/command", {"action": "stop"})[0], 503)
        self.app.update(0)
        self.assertTrue(self.app.running)
        self.assertEqual(self.pipeline.starts, [])

    def test_five_by_five_wraps_with_centered_uniform_captions_and_gray_backing(self):
        # Match 5×5 per 1920×1080 monitor on the full four-screen wall.
        mosaic = Mosaic((1920, 1080), rows=5, columns=5, caption_size=72)
        self.assertEqual(len(mosaic.tiles), 25)
        word = "water"
        for index in range(26):
            mosaic.add(Prepared(Word(word, word), bytes((40, 80, 100)) * (384 * 216)))
        self.assertEqual(mosaic.count, 26)
        self.assertTrue(all(tile is not None for tile in mosaic.tiles))
        pixels = pygame.mask.from_threshold(mosaic.tiles[0], (255, 255, 255), (1, 1, 1, 255))
        bounds = pixels.get_bounding_rects()
        extent = bounds[0].unionall(bounds[1:])
        self.assertAlmostEqual(extent.centerx, 192, delta=3)
        self.assertAlmostEqual(extent.centery, 108, delta=12)
        self.assertFalse(mosaic.caption_font.get_bold())
        font = mosaic.caption_font
        original_size = font.get_height()
        for word in ("a", "beautiful", "extraordinarilylongword"):
            mosaic.add(Prepared(Word(word, word), bytes((40, 80, 100)) * (384 * 216)))
            self.assertIs(mosaic.caption_font, font)
            self.assertEqual(mosaic.caption_font.get_height(), original_size)
        # Padding beside the centered label is a translucent gray blend of the photo.
        color = mosaic.tiles[0].get_at((extent.left - 3, 108))[:3]
        self.assertTrue(all(35 < channel < source for channel, source in zip(color, (40, 80, 100))))

    def test_wall_preview_captures_all_quadrants_and_restores_the_local_clip(self):
        self.client.close()
        self.app.close()
        config = replace(Config(), size=(640, 480), rows=2, columns=2, physical_screens=4,
                         credits_dir=Path(self.folder.name))
        self.app = App(config, pipeline=FakePipeline(), logical_size=(1280, 960), preview_port=0)
        self.client = HTTPConnection("127.0.0.1", self.app.preview.port, timeout=3)
        colors = [(50, 90, 120), (90, 130, 70), (150, 80, 50), (60, 100, 180)]
        for color in colors:
            self.app.mosaic.add(Prepared(Word("water", "water"), bytes(color) * (640 * 480)))
        self.app.state = "COMPLETE"
        clip = pygame.Rect(0, 0, 640, 480)
        self.app.screen.set_clip(clip)
        self.app.draw(0)
        self.app.refresh_preview(0)
        self.assertEqual(self.app.screen.get_clip(), clip)
        self.assertEqual(self.app.preview.state["physical_screens"], 4)
        status, frame = self.request("GET", "/frame.jpg")
        image = Image.open(BytesIO(frame))
        for index, color in enumerate(colors):
            actual = image.getpixel((index % 2 * 640 + 50, index // 2 * 480 + 50))
            self.assertTrue(all(abs(a - b) <= 4 for a, b in zip(actual, color)))


if __name__ == "__main__":
    unittest.main()
