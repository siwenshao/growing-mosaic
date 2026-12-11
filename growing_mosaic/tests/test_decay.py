"""Deterministic decay timing, caption isolation, replacement, and pacing."""
from dataclasses import replace
from collections import deque
import os
from pathlib import Path
import random
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame

from growing_mosaic.config import Config
from growing_mosaic.decay import select_decay
from growing_mosaic.gpt2_generator import Word
from growing_mosaic.main import App
from growing_mosaic.mosaic import Mosaic
from growing_mosaic.tests.test_artwork import FakePipeline
from growing_mosaic.wikimedia_client import Prepared


def plan(now=0, severity=.9):
    return {"seed": 731, "delay": .2, "begins": now + .2,
            "duration": 2, "severity": severity, "step": .125}


def pattern(size):
    image = pygame.Surface(size)
    for y in range(0, size[1], 12):
        for x in range(0, size[0], 12):
            pygame.draw.rect(image, ((x * 3) % 220, (y * 5) % 220, 110), (x, y, 12, 12))
    return image


def item(size, word="water"):
    return Prepared(Word(word, word), pygame.image.tobytes(pattern(size), "RGB"))


def pixels(surface):
    return pygame.image.tobytes(surface, "RGB")


class MemoryDecay(unittest.TestCase):
    def setUp(self):
        pygame.display.init()
        pygame.font.init()
        pygame.display.set_mode((640, 480))

    def tearDown(self):
        pygame.quit()

    def test_selection_rate_varies_parameters_and_starts_before_replacement(self):
        rng = random.Random(42)
        selected = [p for _ in range(10000) if (p := select_decay(100, 100, rng)) is not None]
        self.assertTrue(3300 <= len(selected) <= 3700)
        self.assertLess(min(p["severity"] for p in selected), .25)
        self.assertGreater(max(p["severity"] for p in selected), .95)
        self.assertGreater(max(p["duration"] for p in selected), min(p["duration"] for p in selected) * 4)
        for lifetime in (1, 16, 100):
            for _ in range(1000):
                p = select_decay(20, lifetime, rng)
                if p is not None:
                    self.assertGreater(p["begins"], 20)
                    self.assertLess(p["begins"] + p["step"], 20 + lifetime)

    def test_decay_progresses_without_new_images_while_neighbor_stays_intact(self):
        mosaic = Mosaic((640, 360), rows=1, columns=2)
        mosaic.add(item(mosaic.tile_size), now=0, decay=plan())
        mosaic.add(item(mosaic.tile_size, "dream"), now=0, decay=None)
        original, neighbor = map(pixels, mosaic.tiles)
        mosaic.animate(.1)
        self.assertEqual(pixels(mosaic.tiles[0]), original)
        mosaic.animate(.8)
        intermediate = pixels(mosaic.tiles[0])
        self.assertNotEqual(intermediate, original)
        mosaic.animate(1.4)
        self.assertNotEqual(pixels(mosaic.tiles[0]), intermediate)
        self.assertEqual(pixels(mosaic.tiles[1]), neighbor)
        self.assertEqual(mosaic.count, 2)
        self.assertEqual(mosaic.words, ["water", "dream"])
        mosaic.animate(3)
        finished = pixels(mosaic.tiles[0])
        mosaic.animate(100)
        self.assertEqual(pixels(mosaic.tiles[0]), finished)

    def test_caption_and_image_decay_together_from_one_clean_composite(self):
        mosaic = Mosaic((640, 360), rows=1, columns=2)
        mosaic.add(item(mosaic.tile_size), now=0, decay=plan())
        def caption_mask():
            mask = pygame.mask.from_threshold(mosaic.tiles[0], (255, 255, 255), (1, 1, 1, 255))
            return pixels(mask.to_surface())
        original = caption_mask()
        clean = pixels(mosaic.decays[0].original)
        changed = False
        for now in (.5, 1.2, 2.5):
            mosaic.animate(now)
            changed |= caption_mask() != original
            self.assertEqual(pixels(mosaic.decays[0].original), clean)
        self.assertTrue(changed)

    def test_corruption_uses_only_the_source_images_colors(self):
        mosaic = Mosaic((320, 360), rows=1, columns=1)
        mosaic.add(item(mosaic.tile_size), now=0, decay=plan(severity=1))
        animation = mosaic.decays[0]
        raw = pixels(animation.source)
        palette = {raw[i:i + 3] for i in range(0, len(raw), 3)}
        self.assertTrue(all(bytes(block[4]) in palette for block in animation.blocks))
        mosaic.animate(3)
        # At maximum damage the complete image/caption composite is corrupted.
        for y in range(0, mosaic.tile_size[1], 7):
            for x in range(0, mosaic.tile_size[0], 7):
                self.assertIn(bytes(mosaic.tiles[0].get_at((x, y))[:3]), palette)

    def test_replacement_discards_decay_and_never_modifies_the_new_image(self):
        mosaic = Mosaic((320, 360), rows=1, columns=1)
        mosaic.add(item(mosaic.tile_size), now=0, decay=plan())
        mosaic.animate(.7)
        mosaic.add(item(mosaic.tile_size, "new"), now=1, decay=None)
        replacement = pixels(mosaic.tiles[0])
        self.assertEqual(mosaic.decays, [None])
        mosaic.animate(100)
        self.assertEqual(pixels(mosaic.tiles[0]), replacement)
        self.assertEqual(mosaic.words, ["new"])

    def test_shared_clock_reconstructs_the_same_decay_after_skipped_frames(self):
        first = Mosaic((320, 360), rows=1, columns=1)
        second = Mosaic((320, 360), rows=1, columns=1)
        for mosaic in (first, second):
            mosaic.add(item(mosaic.tile_size), now=0, decay=plan())
        first.animate(.5)
        first.animate(.9)
        first.animate(1.4)
        second.animate(1.4)
        self.assertEqual(pixels(first.tiles[0]), pixels(second.tiles[0]))

    def test_interrupt_freezes_decay_and_resume_has_no_age_jump(self):
        mosaic = Mosaic((320, 360), rows=1, columns=1)
        mosaic.add(item(mosaic.tile_size), now=0, decay=plan())
        mosaic.animate(.6)
        frozen = pixels(mosaic.tiles[0])
        mosaic.pause(.6)
        mosaic.pause(20)
        mosaic.draw(pygame.Surface(mosaic.size))
        self.assertEqual(pixels(mosaic.tiles[0]), frozen)
        mosaic.animate(20.6)
        self.assertEqual(pixels(mosaic.tiles[0]), frozen)
        mosaic.animate(21.1)
        self.assertNotEqual(pixels(mosaic.tiles[0]), frozen)

    def test_only_oversized_captions_shrink(self):
        mosaic = Mosaic((1920, 1080), rows=5, columns=5, caption_size=96)
        self.assertIs(mosaic.font_for_word("a"), mosaic.caption_font)
        self.assertIs(mosaic.font_for_word("water"), mosaic.caption_font)
        font = mosaic.font_for_word("extraordinarilylongword")
        self.assertLess(font.get_height(), mosaic.caption_font.get_height())
        self.assertLessEqual(font.size("extraordinarilylongword")[0], mosaic.tile_size[0] - 24)
        self.assertIs(mosaic.font_for_word("a"), mosaic.caption_font)

    def test_blur_snapshots_match_even_when_ranks_skipped_different_offscreen_tiles(self):
        first = Mosaic((640, 360), rows=1, columns=2)
        second = Mosaic((640, 360), rows=1, columns=2)
        for mosaic in (first, second):
            for _ in range(2):
                mosaic.add(item(mosaic.tile_size), now=0, decay=plan())
        first.animate(1.4, pygame.Rect(0, 0, 320, 360))
        second.animate(1.4, pygame.Rect(320, 0, 320, 360))
        self.assertEqual(pixels(first.snapshot()), pixels(second.snapshot()))

    def test_app_preserves_one_second_word_order_and_emits_replayable_plans(self):
        with tempfile.TemporaryDirectory() as directory:
            events, pipeline = [], FakePipeline()
            app = App(replace(Config(), size=(640, 480), credits_dir=Path(directory)),
                      pipeline=pipeline, display_sink=events.append)
            try:
                app.input.insert("water dream love")
                app.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, mod=0))
                pipeline.ready(["water", "dream", "love"])
                pipeline.queue = deque(item(app.mosaic.tile_size, word) for word in ("water", "dream", "love"))
                with patch("growing_mosaic.mosaic.select_decay", side_effect=lambda now, lifetime: plan(now)):
                    for now, expected in ((0, 1), (.5, 1), (1, 2), (1.5, 2), (2, 3)):
                        app.update(now)
                        app.draw(now)
                        self.assertEqual(app.mosaic.count, expected)
                self.assertEqual(app.mosaic.words[:3], ["water", "dream", "love"])
                tiles = [e for e in events if e["op"] == "tile"]
                self.assertEqual([e["decay"]["begins"] for e in tiles], [.2, 1.2, 2.2])
                before = pixels(app.mosaic.tiles[0])
                app.draw(3)
                self.assertEqual(app.state, "COMPLETE")
                self.assertTrue(pixels(app.mosaic.tiles[0]) != before)
            finally:
                app.close()


if __name__ == "__main__":
    unittest.main()
