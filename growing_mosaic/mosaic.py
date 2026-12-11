"""Configurable fixed grid, centered words, and circular replacement."""
import pygame
import time

from .decay import DecayingImage, select_decay
from .ui import make_font


def fitted_text(font, word, max_width):
    if font.size(word)[0] <= max_width:
        return word
    # Binary search avoids repeatedly measuring a very long word character by character.
    left, right = 0, len(word)
    while left < right:
        middle = (left + right + 1) // 2
        if font.size(word[:middle] + "…")[0] <= max_width:
            left = middle
        else:
            right = middle - 1
    return word[:left] + "…"


class Mosaic:
    def __init__(self, size, rows=4, columns=4, caption_size=96, playback_interval=1):
        self.size, self.rows, self.columns = size, rows, columns
        self.tile_size = size[0] // columns, size[1] // rows
        self.caption_font = make_font(caption_size)
        # Very small tiles use one uniformly reduced size, shared by every word.
        if self.caption_font.get_height() > max(1, self.tile_size[1] - 12):
            caption_size = max(1, caption_size * max(1, self.tile_size[1] - 12) // self.caption_font.get_height())
            self.caption_font = make_font(caption_size)
        self.question_font = make_font(max(8, min(self.tile_size) // 5))
        self.caption_fonts = {caption_size: self.caption_font}
        self.caption_size = caption_size
        self.lifetime = rows * columns * playback_interval
        self.clear()

    def font_for_word(self, word):
        width = max(1, self.tile_size[0] - 24)
        if self.caption_font.size(word)[0] <= width:
            return self.caption_font
        low, high, best = 1, self.caption_size, 1
        while low <= high:
            size = (low + high) // 2
            if size not in self.caption_fonts:
                self.caption_fonts[size] = make_font(size)
            if self.caption_fonts[size].size(word)[0] <= width:
                best, low = size, size + 1
            else:
                high = size - 1
        if best not in self.caption_fonts:
            self.caption_fonts[best] = make_font(best)
        return self.caption_fonts[best]

    def clear(self):
        self.tiles = [None] * (self.rows * self.columns)
        self.words = [None] * len(self.tiles)
        self.decays = [None] * len(self.tiles)
        self.paused_at = None
        self.last_time = None
        self.count = 0

    def add(self, item, *, now=None, decay=...):
        now = time.monotonic() if now is None else now
        if decay is ...:
            decay = select_decay(now, self.lifetime) if item.rgb is not None else None
        if item.rgb is None:
            tile = pygame.Surface(self.tile_size)
            tile.fill((20, 21, 25))
            question = self.question_font.render("?", True, "white")
            tile.blit(question, question.get_rect(center=(self.tile_size[0] // 2, self.tile_size[1] // 5)))
        else:
            tile = pygame.image.frombytes(item.rgb, self.tile_size, "RGB").convert()
        font = self.font_for_word(item.word.text)
        word = fitted_text(font, item.word.text, max(1, self.tile_size[0] - 24))
        caption = font.render(word, True, "white")
        backing = pygame.Surface((caption.get_width() + 14, caption.get_height() + 8), pygame.SRCALPHA)
        backing.fill((35, 35, 35, 135))
        backing.blit(caption, (7, 4))
        caption_rect = backing.get_rect(center=(self.tile_size[0] // 2, self.tile_size[1] // 2))
        tile.blit(backing, caption_rect)
        animation = DecayingImage(tile, decay) if decay is not None else None
        index = self.count % len(self.tiles)
        self.tiles[index] = tile
        self.words[index] = item.word.text
        self.decays[index] = animation
        self.count += 1
        return decay

    def pause(self, now):
        if self.paused_at is None:
            self.paused_at = now

    def animate(self, now, clip=None):
        if self.paused_at is not None:
            for animation in self.decays:
                if animation is not None:
                    animation.plan["begins"] += max(0, now - self.paused_at)
            self.paused_at = None
        self.last_time = now
        for index, animation in enumerate(self.decays):
            if animation is None:
                continue
            rect = pygame.Rect(index % self.columns * self.tile_size[0],
                               index // self.columns * self.tile_size[1], *self.tile_size)
            if clip is None or clip.colliderect(rect):
                animation.update(self.tiles[index], now)

    def draw(self, screen, now=None):
        if now is not None:
            self.animate(now, screen.get_clip())
        screen.fill((5, 5, 6))
        for index, tile in enumerate(self.tiles):
            if tile is not None:
                screen.blit(tile, (index % self.columns * self.tile_size[0],
                                   index // self.columns * self.tile_size[1]))

    def snapshot(self):
        # Offscreen tiles may be older than the visible quarter. Bring them to
        # the last shared frame before blurring, so wall seams also match.
        if self.last_time is not None and self.paused_at is None:
            self.animate(self.last_time)
        snapshot = pygame.Surface(self.size)
        self.draw(snapshot)
        return snapshot
