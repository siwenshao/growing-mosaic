"""Focused offline checks; no model downloads or Wikimedia requests."""
import collections
from dataclasses import replace
from io import BytesIO
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame
from PIL import Image

from growing_mosaic.config import Config
from growing_mosaic.gpt2_generator import Word, display_sequence
from growing_mosaic.image_loader import cover_center_crop, prepare_tile
from growing_mosaic.main import App
from growing_mosaic.mosaic import Mosaic, fitted_text
from growing_mosaic.pipeline import Pipeline
from growing_mosaic.ui import Input, blurred_background
from growing_mosaic.wikimedia_client import Prepared, WikimediaClient, file_id
from growing_mosaic_feasibility.commons import RetrievalError


def wait_until(predicate):
    deadline = time.monotonic() + 3
    while not predicate():
        if time.monotonic() > deadline:
            raise AssertionError("Worker did not finish")
        time.sleep(.002)


def generation(prompt, sequence):
    return {"prompt": prompt, "full_text": prompt, "generated_text": "",
            "stop_reason": "safety_limit", "words": sequence}


def prepared(word, size=(160, 120)):
    return Prepared(word, rgb=bytes((60, 100, 140)) * (size[0] * size[1]),
                    metadata={"pageid": 1, "identity": "1", "title": "File:Example.png", "author": "Artist"})


class WordsAndImages(unittest.TestCase):
    def test_phrase_and_repetitions(self):
        prompt = "The cat is dreaming..."
        full = prompt + "about water, birds, and the moon."
        self.assertEqual([w.text for w in display_sequence(prompt, full, False)],
                         ["The", "cat", "is", "dreaming", "about", "water", "birds", "and", "the", "moon"])
        sequence = display_sequence("love love", "love love, love again.", False)
        self.assertEqual([w.text for w in sequence], ["love", "love", "love", "again"])

    def test_subword_boundary_and_safety_fragment(self):
        self.assertEqual([w.text for w in display_sequence("water", "waterfall and flowing", True)],
                         ["water", "and"])
        self.assertEqual([w.text for w in display_sequence("water", "waterfall and flowing", False)],
                         ["water", "and", "flowing"])
        self.assertEqual([w.text for w in display_sequence("partial", "partial", True)], ["partial"])

    def test_apostrophes_hyphens_numbers_symbols_and_punctuation(self):
        prompt = "Can't blue-green café 2026 😊 ...?!"
        words = display_sequence(prompt, prompt, False)
        self.assertEqual([w.text for w in words], ["Can't", "blue-green", "café", "2026", "😊"])
        self.assertIsNone(words[-1].query)
        self.assertEqual(display_sequence("...?!", "...?!", False), [])

    def test_cover_crops_portrait_landscape_square_panorama_and_tiny(self):
        for size in [(40, 180), (240, 60), (100, 100), (6000, 12), (2, 2)]:
            with self.subTest(size=size):
                source = Image.new("RGB", size, (190, 30, 60))
                tile = cover_center_crop(source, (96, 64))
                self.assertEqual(tile.size, (96, 64))
                self.assertEqual(tile.getextrema(), ((190, 190), (30, 30), (60, 60)))

    def test_center_crop_preserves_geometry(self):
        from PIL import ImageDraw
        source = Image.new("RGB", (300, 100), "black")
        ImageDraw.Draw(source).ellipse((130, 30, 170, 70), fill="white")
        tile = cover_center_crop(source, (100, 100))
        bbox = tile.getbbox()
        self.assertEqual(bbox[2] - bbox[0], bbox[3] - bbox[1])
        self.assertAlmostEqual((bbox[0] + bbox[2]) / 2, 50, delta=1)

    def test_tiny_nearest_enlargement(self):
        source = Image.new("RGB", (2, 2))
        colors = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0)]
        source.putdata(colors)
        enlarged = cover_center_crop(source, (80, 80))
        self.assertEqual({color for _, color in enlarged.getcolors()}, set(colors))

    def test_decode_limits_formats_and_tile_sized_bytes(self):
        buffer = BytesIO()
        Image.new("RGB", (100, 100), "red").save(buffer, "PNG")
        raw = buffer.getvalue()
        self.assertEqual(len(prepare_tile(raw, (64, 40))), 64 * 40 * 3)
        with self.assertRaisesRegex(RetrievalError, "download_size_limit"):
            prepare_tile(raw, (64, 40), max_bytes=1)
        with self.assertRaisesRegex(RetrievalError, "decoded_pixel_limit"):
            prepare_tile(raw, (64, 40), max_pixels=9999)
        buffer = BytesIO()
        Image.new("RGB", (1, 1)).save(buffer, "GIF")
        with self.assertRaisesRegex(RetrievalError, "invalid_image_format"):
            prepare_tile(buffer.getvalue(), (64, 40))


class FakeLanguage:
    loads = 0
    threads = []
    def __init__(self, config):
        type(self).loads += 1
    def generate(self, prompt, stop):
        type(self).threads.append(threading.current_thread().name)
        return generation(prompt, [Word(w, w) for w in prompt.split()])


class FakeClient:
    def __init__(self):
        self.calls = []
        self.closed = False
        self.thread_local = threading.local()
        self.options = [{"pageid": i, "identity": str(i), "title": str(i)} for i in (1, 2)]
    def prepare_item(self, word, recent, failed_ids=frozenset()):
        self.calls.append(word.text)
        if word.text == "slow":
            time.sleep(.025)
        candidate = next((c for c in self.options if file_id(c) not in recent), self.options[0])
        return Prepared(word, b"pixels", candidate, self.options, set(failed_ids))
    def close(self):
        self.closed = True


class WorkerOrdering(unittest.TestCase):
    def make_pipeline(self, **options):
        client = FakeClient()
        pipeline = Pipeline(replace(Config(), **options), (160, 120), client=client,
                            language_factory=FakeLanguage)
        self.addCleanup(pipeline.close)
        return pipeline, client

    def start_and_prefill(self, pipeline, prompt):
        pipeline.start(prompt)
        wait_until(lambda: pipeline.generation_future.done())
        pipeline.poll_generation()
        wait_until(lambda: pipeline.prefilled)

    def consume(self, pipeline):
        items = []
        deadline = time.monotonic() + 3
        while not pipeline.finished:
            item = pipeline.take()
            if item is not None:
                items.append(item)
                pipeline.displayed(item)
            else:
                time.sleep(.002)
            self.assertLess(time.monotonic(), deadline)
        return items

    def test_out_of_order_workers_preserve_display_order(self):
        pipeline, _ = self.make_pipeline()
        self.start_and_prefill(pipeline, "slow fast last")
        self.assertEqual(list(pipeline.recent), [])
        self.assertEqual([i.word.text for i in self.consume(pipeline)], ["slow", "fast", "last"])

    def test_display_history_reselection_and_duplicate_exhaustion_reuse(self):
        pipeline, _ = self.make_pipeline()
        self.start_and_prefill(pipeline, "the the the")
        items = self.consume(pipeline)
        self.assertEqual([file_id(i.metadata) for i in items], ["1", "2", "1"])
        self.assertEqual([i.word.text for i in items], ["the"] * 3)
        self.assertTrue(items[-1].reused_recent)

    def test_window_bounded_and_one_model_reused_across_sessions(self):
        initial_loads = FakeLanguage.loads
        pipeline, client = self.make_pipeline(prefetch=10, recent_history=3)
        self.start_and_prefill(pipeline, " ".join(["word"] * 25))
        self.assertEqual(len(pipeline.pending), 10)
        self.assertEqual(pipeline.submitted, 10)
        self.assertEqual(len(client.calls), 10)
        self.consume(pipeline)
        self.assertEqual(len(pipeline.recent), 3)
        self.start_and_prefill(pipeline, "new prompt")
        self.consume(pipeline)
        self.assertEqual(FakeLanguage.loads - initial_loads, 1)
        self.assertTrue(all(name.startswith("gpt2") for name in FakeLanguage.threads))

    def test_metadata_lru_bounded_and_no_image_cache(self):
        config = replace(Config(), metadata_cache=2)
        client = WikimediaClient(config, (100, 100), threading.Event())
        self.addCleanup(client.close)
        calls = []
        client.search = lambda query: (calls.append(query) or [], [], 0)
        for word in ["a", "b", "a", "c"]:
            client.candidates(word)
        self.assertEqual(calls, ["a", "b", "c"])
        self.assertEqual(list(client.cache), ["a", "c"])

    def test_shutdown_interrupts_long_retry_after_wait(self):
        stop = threading.Event()
        client = WikimediaClient(Config(), (100, 100), stop)
        client._defer(600)
        thread = threading.Thread(target=lambda: self.cancelled_gate(client))
        thread.start()
        stop.set()
        thread.join(timeout=.5)
        self.assertFalse(thread.is_alive())
        client.close()

    def cancelled_gate(self, client):
        with self.assertRaisesRegex(RetrievalError, "cancelled"):
            client._gate()


class FakePipeline:
    def __init__(self):
        self.result = None
        self.prefilled = False
        self.allow_take = True
        self.queue = collections.deque()
        self.starts = []
        self.generation = None
        self.closed = False
    def start(self, prompt):
        self.starts.append(prompt)
        self.result = None
        self.prefilled = False
    def poll_generation(self):
        result, self.generation = self.generation, None
        if result is not None:
            self.result = result
        return result
    def ready(self, words, prefill=True):
        sequence = [Word(word, word) for word in words]
        self.generation = generation(" ".join(words), sequence)
        self.queue = collections.deque(prepared(w) for w in sequence)
        self.prefilled = prefill
    def take(self):
        return self.queue.popleft() if self.allow_take and self.queue else None
    def displayed(self, item):
        pass
    @property
    def finished(self):
        return self.result is not None and not self.queue
    def close(self):
        self.closed = True
    def cancel(self):
        self.queue.clear()
        self.result = None
        self.generation = None
        self.prefilled = False


class Interaction(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.pipeline = FakePipeline()
        self.app = App(replace(Config(), size=(640, 480), credits_dir=Path(self.temp.name)), pipeline=self.pipeline)
    def tearDown(self):
        self.app.close()
        self.temp.cleanup()
    def key(self, value):
        self.app.handle(pygame.event.Event(pygame.KEYDOWN, key=value, mod=0))
    def submit(self, text):
        self.app.handle(pygame.event.Event(pygame.TEXTINPUT, text=text))
        self.key(pygame.K_RETURN)
    def complete(self):
        self.submit("water")
        self.pipeline.ready(["water"])
        self.app.update(0)
        self.assertEqual(self.app.state, "COMPLETE")

    def test_input_editing_empty_submit_and_thinking_stays_responsive(self):
        self.submit("   ")
        self.assertEqual(self.app.state, "INPUT")
        self.assertEqual(self.pipeline.starts, [])
        self.app.input.reset()
        self.app.handle(pygame.event.Event(pygame.TEXTINPUT, text="The cats"))
        self.key(pygame.K_BACKSPACE)
        self.assertEqual(self.app.input.text, "The cat")
        self.key(pygame.K_RETURN)
        self.assertEqual(self.app.state, "THINKING")
        self.app.draw(0)
        self.app.handle(pygame.event.Event(pygame.QUIT))
        self.assertFalse(self.app.running)

    def test_first_image_immediate_one_second_pacing_and_no_catchup(self):
        self.submit("water")
        self.pipeline.ready(["water", "the", "the"])
        self.app.update(0)
        self.assertEqual(self.app.mosaic.words[0], "water")
        self.app.update(.999)
        self.assertEqual(self.app.mosaic.count, 1)
        self.pipeline.allow_take = False
        self.app.update(1)
        self.app.update(8)
        self.assertEqual(self.app.mosaic.count, 1)
        self.pipeline.allow_take = True
        self.app.update(8.1)
        self.app.update(8.2)
        self.assertEqual(self.app.mosaic.count, 2)
        self.app.update(9.1)
        self.assertEqual(self.app.state, "COMPLETE")
        self.assertEqual(self.app.mosaic.words[:3], ["water", "the", "the"])

    def test_new_input_blurs_once_escape_restores_and_submission_keeps_old_tiles(self):
        self.complete()
        old = self.app.mosaic.tiles[0]
        self.key(pygame.K_RETURN)
        self.assertEqual(self.app.state, "INPUT")
        blur = self.app.background
        self.assertIsNotNone(blur)
        self.app.draw(1)
        self.app.draw(2)
        self.assertIs(self.app.background, blur)
        self.key(pygame.K_ESCAPE)
        self.assertEqual(self.app.state, "COMPLETE")
        self.assertIs(self.app.mosaic.tiles[0], old)
        self.key(pygame.K_RETURN)
        self.submit("new words")
        self.app.update(3)
        self.assertIs(self.app.mosaic.tiles[0], old)
        self.pipeline.ready(["new", "words"], prefill=False)
        self.app.update(4)
        self.assertEqual(self.app.state, "THINKING")
        self.assertIs(self.app.mosaic.tiles[0], old)
        self.pipeline.prefilled = True
        self.app.update(5)
        self.assertEqual(self.app.mosaic.words[0], "new")
        self.assertEqual(self.app.mosaic.count, 1)

    def test_credits_only_record_displayed_items(self):
        self.submit("water")
        self.pipeline.ready(["water", "next"])
        self.app.update(0)
        path = self.app.credits.path
        self.app.credits.finish("interrupted")
        records = [json.loads(line) for line in path.read_text().splitlines()]
        displayed = [row for row in records if row["type"] == "displayed"]
        self.assertEqual(len(displayed), 1)
        self.assertEqual(displayed[0]["word"], "water")
        self.assertEqual(displayed[0]["image"]["author"], "Artist")
        self.assertNotIn("rgb", displayed[0])
        self.assertEqual(records[-1]["status"], "interrupted")

    def test_mosaic_wrap_long_caption_and_static_slots(self):
        mosaic = self.app.mosaic
        for index in range(19):
            mosaic.add(prepared(Word(str(index), str(index))))
        self.assertEqual(mosaic.words[:4], ["16", "17", "18", "3"])
        old = mosaic.tiles[0]
        mosaic.add(Prepared(Word("verylong" * 100, "verylong")))
        self.assertIs(mosaic.tiles[0], old)
        font = mosaic.caption_font
        text = fitted_text(font, "verylong" * 100, 100)
        self.assertLessEqual(font.size(text)[0], 100)

    def test_actual_blur_and_dimming(self):
        image = pygame.Surface((640, 480))
        image.fill("black")
        pygame.draw.rect(image, "white", (320, 0, 320, 480))
        blurred = blurred_background(image, self.app.config)
        self.assertTrue(0 < blurred.get_at((319, 240)).r < 155)
        self.assertLess(blurred.get_at((600, 240)).r, 255)


if __name__ == "__main__":
    unittest.main(verbosity=2)
