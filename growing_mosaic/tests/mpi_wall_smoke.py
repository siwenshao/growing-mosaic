"""Opt-in four-node color/slot check: no model, network searches or real display.

SDL_VIDEODRIVER=dummy mpirun -n 4 -pernode -machinefile HOSTFILE \
    python3 -m growing_mosaic.tests.mpi_wall_smoke
"""
import os
import hashlib
import socket
import sys
from collections import deque
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ["SDL_VIDEODRIVER"] = "dummy"
from mpi4py import MPI
import pygame

from growing_mosaic import main as application
from growing_mosaic import wall
from growing_mosaic.config import Config


def color(index):
    return (30 + index * 9, 50 + index * 7, 70 + index * 5)


def main():
    comm, rank = MPI.COMM_WORLD, MPI.COMM_WORLD.rank
    rank_map = (2, 0, 3, 1)
    created = [0]
    if rank == 0:
        from growing_mosaic.gpt2_generator import Word
        from growing_mosaic.tests.test_artwork import FakePipeline, generation
        from growing_mosaic.wikimedia_client import Prepared
        def factory(config, tile_size):
            created[0] += 1
            pipeline = FakePipeline()
            def start(prompt):
                pipeline.starts.append(prompt)
                pipeline.sequence = [Word(f"word{n}", f"word{n}") for n in range(20)]
                pipeline.generation = generation(prompt, pipeline.sequence)
                pipeline.queue = deque(Prepared(word, bytes(color(n)) * (tile_size[0] * tile_size[1]),
                                               {"pageid": n + 1}) for n, word in enumerate(pipeline.sequence))
                pipeline.prefilled = True
            pipeline.start = start
            return pipeline
        application.Pipeline = factory
    samples = [None]
    original = wall.present
    def checked_present(canvas, window, viewport):
        original(canvas, window, viewport)
        width, height = window.get_size()
        # Sample image corners, away from the new large centered words.
        samples[0] = [tuple(window.get_at((x, y)))[:3] for y in (height // 16, height * 9 // 16)
                      for x in (width // 16, width * 9 // 16)]
    wall.present = checked_present
    config = replace(Config(), physical_screens=4, size=(640, 360), playback_interval=.01,
                     credits_dir=Path("/tmp/growing-mosaic-wall-fixture-credits"))
    args = SimpleNamespace(rank_map=rank_map, control_port=None, prompt="fixture", frames=90,
                           quit_when_done=True, screenshot=Path("/tmp/growing-mosaic-wall-fixture.png"))
    # This fixture checks chronological placement; decay has its own MPI check.
    with patch("growing_mosaic.mosaic.select_decay", return_value=None):
        status = wall.run(config, args)
    saved = pygame.image.load(f"/tmp/growing-mosaic-wall-fixture.rank{rank}.png")
    digest = hashlib.sha256(pygame.image.tobytes(saved, "RGB")).hexdigest()
    results = comm.gather({"rank": rank, "host": socket.gethostname(), "status": status,
                           "quadrant": rank_map[rank], "pixels": samples[0],
                           "viewport_sha256": digest, "pygame": pygame.version.ver,
                           "pipelines": created[0], "torch_loaded": "torch" in sys.modules}, root=0)
    if rank == 0:
        expected_slots = {0: [16, 17, 4, 5], 1: [18, 19, 6, 7],
                          2: [8, 9, 12, 13], 3: [10, 11, 14, 15]}
        print("Four-node wall results:", results, flush=True)
        passed = all(r["status"] == 0 and r["pixels"] == [color(n) for n in expected_slots[r["quadrant"]]] for r in results)
        passed &= [r["pipelines"] for r in results] == [1, 0, 0, 0]
        passed &= not any(r["torch_loaded"] for r in results)
        whole = pygame.image.load("/tmp/growing-mosaic-wall-fixture.png")
        matches = []
        for row in results:
            quadrant = row["quadrant"]
            crop = whole.subsurface(pygame.Rect(quadrant % 2 * 640, quadrant // 2 * 360, 640, 360))
            matches.append(row["viewport_sha256"] == hashlib.sha256(pygame.image.tobytes(crop, "RGB")).hexdigest())
        print("Viewport pixel matches:", matches, flush=True)
        passed &= all(matches)
        if not passed:
            comm.Abort(1)
        print("PASS: one 4×4 canvas, 20 ordered updates, circular replacement, permuted rank map, one pipeline.", flush=True)


if __name__ == "__main__":
    main()
