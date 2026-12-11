"""Cancellation isolation and the four-screen canvas, without live requests."""
from dataclasses import replace
from pathlib import Path
import tempfile
import threading
import time
import unittest

import pygame

from growing_mosaic.config import Config
from growing_mosaic.gpt2_generator import Word
from growing_mosaic.main import App
from growing_mosaic.pipeline import Pipeline
from growing_mosaic.tests.test_artwork import FakeClient, FakeLanguage, FakePipeline, generation, wait_until
from growing_mosaic.wall import Mirror, quadrant_rect
from growing_mosaic.wikimedia_client import WikimediaClient


class InterruptedSessions(unittest.TestCase):
    def test_old_generation_cannot_enter_the_next_session(self):
        entered, cancelled = threading.Event(), threading.Event()
        class Language(FakeLanguage):
            def generate(self, prompt, stop):
                if prompt == "old":
                    entered.set()
                    stop.wait(2)
                    cancelled.set()
                return generation(prompt, [Word(prompt, prompt)])
        pipeline = Pipeline(Config(), (160, 120), client=FakeClient(), language_factory=Language)
        self.addCleanup(pipeline.close)
        pipeline.start("old")
        self.assertTrue(entered.wait(1))
        old_stop = pipeline.session_stop
        start = time.monotonic()
        pipeline.cancel()
        self.assertLess(time.monotonic() - start, .1)
        pipeline.start("new")
        self.assertIsNot(pipeline.session_stop, old_stop)
        self.assertTrue(old_stop.is_set())
        self.assertFalse(pipeline.session_stop.is_set())
        wait_until(lambda: pipeline.generation_future.done())
        result = pipeline.poll_generation()
        self.assertTrue(cancelled.is_set())
        self.assertEqual(result["prompt"], "new")
        self.assertEqual([w.text for w in pipeline.sequence], ["new"])

    def test_old_images_are_detached_and_history_stays_display_based(self):
        entered, release = threading.Event(), threading.Event()
        class Client(FakeClient):
            def prepare_item(self, word, recent, failed_ids=frozenset()):
                if word.text == "old":
                    entered.set()
                    release.wait(2)
                return super().prepare_item(word, recent, failed_ids)
        pipeline = Pipeline(Config(), (160, 120), client=Client(), language_factory=FakeLanguage)
        self.addCleanup(pipeline.close)
        self.addCleanup(release.set)
        pipeline.start("old")
        wait_until(lambda: pipeline.generation_future.done())
        pipeline.poll_generation()
        self.assertTrue(entered.wait(1))
        pipeline.cancel()
        pipeline.start("new")
        wait_until(lambda: pipeline.generation_future.done())
        pipeline.poll_generation()
        release.set()
        wait_until(lambda: pipeline.prefilled)
        item = pipeline.take()
        self.assertEqual(item.word.text, "new")
        self.assertEqual(list(pipeline.recent), [])
        pipeline.displayed(item)
        self.assertEqual(list(pipeline.recent), ["1"])

    def test_session_cancel_wakes_an_image_retry_cooldown(self):
        client = WikimediaClient(Config(), (160, 120), threading.Event())
        self.addCleanup(client.close)
        session, entered, finished = threading.Event(), threading.Event(), threading.Event()
        client._defer(600)
        def worker():
            client.thread_local.cancel_event = session
            entered.set()
            try:
                client._gate()
            except Exception:
                finished.set()
        thread = threading.Thread(target=worker)
        thread.start()
        self.assertTrue(entered.wait(1))
        session.set()
        thread.join(timeout=.5)
        self.assertTrue(finished.is_set())
        self.assertFalse(thread.is_alive())
        self.assertFalse(client.stop_event.is_set())

    def test_enter_stops_thinking_and_partial_playback_preserving_tiles(self):
        with tempfile.TemporaryDirectory() as folder:
            pipeline = FakePipeline()
            app = App(replace(Config(), size=(640, 480), credits_dir=Path(folder)), pipeline=pipeline)
            try:
                enter = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, mod=0)
                app.input.text = "old"
                app.handle(enter)
                self.assertEqual(app.state, "THINKING")
                app.handle(enter)
                self.assertEqual(app.state, "INPUT")
                self.assertEqual(app.input.text, "")
                app.input.text = "new"
                app.handle(enter)
                pipeline.ready(["new", "more", "words"])
                app.update(0)
                tile = app.mosaic.tiles[0]
                path = app.credits.path
                app.handle(enter)
                self.assertEqual(app.state, "INPUT")
                self.assertIs(app.mosaic.tiles[0], tile)
                app.update(100)
                self.assertEqual(app.mosaic.count, 1)
                self.assertIn('"status": "interrupted"', path.read_text())
            finally:
                app.close()


class WallGeometry(unittest.TestCase):
    def setUp(self):
        pygame.display.init()
        pygame.font.init()
        self.window = pygame.display.set_mode((640, 360))
    def tearDown(self):
        pygame.quit()

    def test_four_quadrants_tile_the_whole_canvas_without_overlap(self):
        rectangles = [quadrant_rect((640, 360), n) for n in range(4)]
        self.assertEqual([tuple(r) for r in rectangles],
                         [(0, 0, 640, 360), (640, 0, 640, 360), (0, 360, 640, 360), (640, 360, 640, 360)])
        self.assertEqual(sum(r.width * r.height for r in rectangles), 1280 * 720)
        self.assertFalse(any(a.colliderect(b) for i, a in enumerate(rectangles) for b in rectangles[i + 1:]))

    def test_mirror_updates_one_global_grid_and_circular_slot_order(self):
        view = Mirror(replace(Config(), physical_screens=4), self.window, (1280, 720))
        self.assertEqual(view.mosaic.tile_size, (320, 180))
        state = {"state": "PLAYBACK", "input": {"text": "", "cursor": 0, "select_all": False, "error": ""},
                 "events": [{"op": "clear"}] + [{"op": "tile", "word": str(n), "rgb": None} for n in range(20)]}
        view.apply(state)
        self.assertEqual(view.mosaic.count, 20)
        self.assertEqual(view.mosaic.words, ["16", "17", "18", "19"] + [str(n) for n in range(4, 16)])
        self.assertEqual(len(view.mosaic.tiles), 16)
        view.apply({**state, "state": "INPUT", "events": [{"op": "edit"}]})
        self.assertIsNotNone(view.background)
        self.assertEqual(view.mosaic.count, 20)


if __name__ == "__main__":
    unittest.main(verbosity=2)
