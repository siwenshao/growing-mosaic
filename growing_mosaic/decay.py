"""Small deterministic image/caption corruption; no workers, models, or NumPy."""
import math
import random

import pygame


DECAY_PROBABILITY = .35


def select_decay(now, lifetime, rng=None):
    """Onset is safely before the slot's earliest chronological replacement."""
    rng = rng or random
    if rng.random() >= DECAY_PROBABILITY:
        return None
    delay = rng.uniform(.04, .55) * min(lifetime, 16)
    return {"seed": rng.randrange(2**31), "delay": delay, "begins": now + delay,
            "duration": rng.uniform(.15, .8) * min(lifetime, 40),
            "severity": rng.uniform(.18, 1), "step": min(.125, lifetime * .12)}


class DecayingImage:
    def __init__(self, original, plan):
        self.original = original.copy()
        self.plan = dict(plan)
        width, height = original.get_size()
        scale = min(1, 192 / max(width, height))
        self.source = pygame.transform.scale(original, (max(1, int(width * scale)),
                                                        max(1, int(height * scale))))
        self.last_tick = 0
        self.steps = max(1, math.ceil(plan["duration"] / plan["step"]))
        width, height = self.source.get_size()
        rng = random.Random(plan["seed"])
        self.pixelation = rng.uniform(12, 32)
        self.blocks = []
        for index in range(40):
            rect = pygame.Rect(rng.randrange(width), rng.randrange(height),
                               rng.randint(2, max(2, width // 3)),
                               rng.randint(2, max(2, height // 3))).clip(self.source.get_rect())
            threshold = rng.random()
            dx, dy = rng.uniform(-.5, .5) * width, rng.uniform(-.5, .5) * height
            color = tuple(self.source.get_at(rect.center)[:3])
            self.blocks.append((rect, threshold, dx, dy, color, index % 3 != 0))

    def update(self, target, now):
        elapsed = now - self.plan["begins"]
        if elapsed <= 0:
            return
        tick = min(self.steps, int(elapsed / self.plan["step"]))
        if tick <= self.last_tick:
            return
        # Absolute shared-clock steps make every MPI renderer independent of
        # skipped/offscreen frames and give the same image for the same tick.
        self.last_tick = tick
        amount = tick / self.steps * self.plan["severity"]
        width, height = self.source.get_size()
        cell = max(1, int(1 + amount ** 1.3 * self.pixelation))
        small = pygame.transform.scale(self.source, (max(1, width // cell), max(1, height // cell)))
        pixelated = pygame.transform.scale(small, (width, height))
        damaged = pixelated.copy()
        # Each block has a fixed random location and activation threshold.
        # More blocks emerge and fragments drift farther as memory deteriorates.
        for rect, threshold, dx, dy, color, fragment in self.blocks:
            if threshold > amount:
                continue
            damaged.fill(color, rect)
            if fragment:
                damaged.blit(pixelated, (rect.x + int(dx * amount), rect.y + int(dy * amount)), rect)
        effect = pygame.transform.scale(damaged, target.get_size())
        effect.set_alpha(min(255, int(amount * 400)))
        target.blit(self.original, (0, 0))
        target.blit(effect, (0, 0))
