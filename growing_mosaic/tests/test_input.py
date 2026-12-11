"""Multiline input checks without a display, model, or network."""
import os
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame

from growing_mosaic.ui import Input, wrapped_lines


class MultilineInput(unittest.TestCase):
    def setUp(self):
        pygame.display.init()
        pygame.font.init()
        pygame.display.set_mode((1, 1))

    def tearDown(self):
        pygame.quit()

    def test_sentences_wrap_without_changing_the_prompt(self):
        field = Input((960, 640))
        text = "Water  carries dreams through the city, past cafés and quiet gardens. " * 4
        lines = wrapped_lines(text, field.font, field.width - 16)
        self.assertGreater(len(lines), 1)
        self.assertEqual("".join(text[a:b] for a, b in lines), text)
        for a, b in lines:
            self.assertLessEqual(field.font.size(text[a:b])[0], field.width - 16)
            if b < len(text):
                self.assertTrue(text[b - 1].isspace() or text[b].isspace())

    def test_oversized_word_wraps_without_horizontal_overflow(self):
        field = Input((960, 640))
        text = "waterfall" * 100
        lines = wrapped_lines(text, field.font, field.width - 16)
        self.assertEqual("".join(text[a:b] for a, b in lines), text)
        self.assertTrue(all(field.font.size(text[a:b])[0] <= field.width - 16
                            for a, b in lines))

    def test_scrolling_keeps_the_caret_visible_when_editing(self):
        field = Input((960, 640))
        field.insert("water and dreams " * 100)
        screen = pygame.Surface(field.size)
        for cursor in (len(field.text), 0, len(field.text) // 2):
            field.cursor = cursor
            screen.fill((5, 5, 6))
            field.draw(screen, 0)
            # Text is off-white; the blinking caret alone is pure white.
            caret = pygame.mask.from_threshold(screen, (255, 255, 255), (1, 1, 1, 255))
            bounds = caret.get_bounding_rects()
            self.assertTrue(bounds)
            self.assertTrue(all(field.area.contains(rect) for rect in bounds))
        self.assertEqual(field.text, "water and dreams " * 100)

    def test_four_clipped_views_match_one_continuous_input(self):
        size = (1280, 720)
        field = Input(size, 168)
        field.insert("Water flows through a city of dreams and beautiful gardens. " * 4)
        whole = pygame.Surface(size)
        whole.fill((5, 5, 6))
        field.draw(whole, 0)
        for x, y in ((0, 0), (640, 0), (0, 360), (640, 360)):
            clipped = pygame.Surface(size)
            clipped.fill((5, 5, 6))
            viewport = pygame.Rect(x, y, 640, 360)
            clipped.set_clip(viewport)
            field.draw(clipped, 0)
            self.assertEqual(pygame.image.tobytes(clipped.subsurface(viewport), "RGB"),
                             pygame.image.tobytes(whole.subsurface(viewport), "RGB"))
            clipped.set_clip(None)
            other = pygame.Rect((x + 640) % 1280, y, 640, 360)
            self.assertEqual(pygame.image.tobytes(clipped.subsurface(other), "RGB"),
                             bytes((5, 5, 6)) * (640 * 360))


if __name__ == "__main__":
    unittest.main()
