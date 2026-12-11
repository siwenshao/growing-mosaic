"""Headless 4×1 wall with display-committed sound events; no model or speakers."""
import hashlib
import os
from collections import deque
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
from mpi4py import MPI
import pygame

from growing_mosaic import main as application, wall
from growing_mosaic.config import Config
from growing_mosaic.controller import Connection
from growing_mosaic.tests.test_artwork import FakePipeline, generation
from growing_mosaic.tests.test_audio import record
from growing_mosaic.gpt2_generator import Word
from growing_mosaic.wikimedia_client import Prepared
from growing_mosaic.control import ControlServer


def digest(surface):
    return hashlib.sha256(pygame.image.tobytes(surface, "RGB")).hexdigest()


def main():
    comm, rank = MPI.COMM_WORLD, MPI.COMM_WORLD.rank
    if comm.size != 4:
        raise RuntimeError("Use exactly four MPI ranks")
    connections, pipelines, presentations = [], [], []
    if rank == 0:
        def server(port):
            service = ControlServer(0)
            connections.append(Connection(service.port))
            return service
        application.ControlServer = server
        def factory(config, tile_size):
            pipeline = FakePipeline()
            pipelines.append(pipeline)
            def start(prompt):
                pipeline.starts.append(prompt)
                pipeline.sequence = [Word(f"word{i}", f"word{i}", (record(100 + i),)) for i in range(20)]
                pipeline.generation = generation(prompt, pipeline.sequence)
                pipeline.queue = deque(Prepared(word, bytes((60 + i * 3, 90, 110)) * (tile_size[0] * tile_size[1]))
                                       for i, word in enumerate(pipeline.sequence))
                pipeline.prefilled = False
            pipeline.start = start
            return pipeline
        application.Pipeline = factory
        original_presented = application.App.presented
        def presented(self, now):
            presentations.append((self.mosaic.count, now))
            original_presented(self, now)
        application.App.presented = presented
        original_present = wall.present
        def present(canvas, window, viewport):
            original_present(canvas, window, viewport)
            if connections and connections[0].snapshot()[0]:
                pipelines[0].prefilled = True
        wall.present = present
    config = replace(Config(), size=(640, 360), physical_screens=4, wall_layout=(4, 1),
                     rows=2, columns=8, sound_events=True, cluster_id="B", playback_interval=.05,
                     credits_dir=Path("/tmp/growing-mosaic-linear-sound-credits"))
    args = SimpleNamespace(rank_map=(0, 1, 2, 3), control_port=0, prompt="fixture", preview_port=None,
                           frames=100, quit_when_done=False,
                           screenshot=Path("/tmp/growing-mosaic-linear-sound.png"))
    try:
        with patch("growing_mosaic.mosaic.select_decay", return_value=None):
            status = wall.run(config, args)
        assert status == 0
        image = pygame.image.load(f"/tmp/growing-mosaic-linear-sound.rank{rank}.png")
        hashes = comm.gather(digest(image), root=0)
        if rank == 0:
            whole = pygame.image.load("/tmp/growing-mosaic-linear-sound.png")
            assert whole.get_size() == (2560, 360)
            expected = [digest(whole.subsurface(wall.quadrant_rect((640, 360), i, 4))) for i in range(4)]
            assert hashes == expected
            notes = [event for event in connections[0].drain_audio() if event["kind"] == "word"]
            assert [event["index"] for event in notes] == list(range(1, 21))
            assert [(event["index"], event["displayed_at"]) for event in notes] == presentations
            assert all("parameters" in note for note in notes)
            print("PASS: 4×1 viewports match; all 20 sound events occur after cluster-wide presentation; no server synthesis.", flush=True)
    except BaseException:
        import traceback
        traceback.print_exc()
        comm.Abort(1)
    finally:
        for connection in connections:
            connection.close()


if __name__ == "__main__":
    main()
