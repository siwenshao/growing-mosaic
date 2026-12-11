"""Four-node decay replay check; synthetic images, dummy displays, no model."""
import hashlib
import os
from dataclasses import replace
from pathlib import Path

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
from mpi4py import MPI
import pygame

from growing_mosaic.config import Config
from growing_mosaic.main import App
from growing_mosaic.tests.test_artwork import FakePipeline
from growing_mosaic.tests.test_decay import item, plan
from growing_mosaic.wall import Mirror, quadrant_rect


def digest(surface):
    return hashlib.sha256(pygame.image.tobytes(surface, "RGB")).hexdigest()


def main():
    comm, rank = MPI.COMM_WORLD, MPI.COMM_WORLD.rank
    if comm.size != 4:
        raise RuntimeError("Run this fixture with four MPI ranks")
    pygame.display.init()
    pygame.font.init()
    config = replace(Config(), size=(640, 360), rows=2, columns=2, physical_screens=4,
                     credits_dir=Path("/tmp/growing-mosaic-decay-fixture-credits"))
    size = (1280, 720)
    if rank == 0:
        view = App(config, pipeline=FakePipeline(), logical_size=size)
    else:
        view = Mirror(config, pygame.display.set_mode(config.size), size)
    viewport = quadrant_rect(config.size, rank)
    view.screen.set_clip(viewport)
    baseline = None
    changed = None

    def exchange(now, events=None, state="COMPLETE"):
        packet = {"now": now, "state": state, "events": events or [],
                  "input": {"text": "", "cursor": 0, "select_all": False, "error": ""}} if rank == 0 else None
        packet = comm.bcast(packet, root=0)
        if rank:
            view.apply(packet)
        else:
            view.state = state
        view.draw(now)
        hashes = comm.gather(digest(view.screen.subsurface(viewport)), root=0)
        if rank == 0:
            view.screen.set_clip(None)
            view.draw(now)
            expected = [digest(view.screen.subsurface(quadrant_rect(config.size, q))) for q in range(4)]
            assert hashes == expected, (now, hashes, expected)
            view.screen.set_clip(viewport)
        return hashes

    try:
        events = []
        if rank == 0:
            for index in range(4):
                prepared = item(view.mosaic.tile_size, ("water", "dream", "love", "memory")[index])
                spec = plan(severity=.25 if index == 0 else .95) if index in (0, 3) else None
                view.mosaic.add(prepared, now=0, decay=spec)
                events.append({"op": "tile", "word": prepared.word.text, "rgb": prepared.rgb, "decay": spec})
        baseline = exchange(0, events)
        exchange(.5)
        changed = exchange(1.4)
        if rank == 0:
            assert [a != b for a, b in zip(baseline, changed)] == [True, False, False, True]
        exchange(2.5)
        if rank == 0:
            view.screen.set_clip(None)
            view.draw(2.5)
            pygame.image.save(view.screen, "/tmp/growing-mosaic-decay-wall.png")
            view.screen.set_clip(viewport)
        if rank == 0:
            view.edit_again()
        exchange(3, [{"op": "edit"}], state="INPUT")
        exchange(12, state="INPUT")
        exchange(12.1)
        events = []
        if rank == 0:
            prepared = item(view.mosaic.tile_size, "new")
            view.mosaic.add(prepared, now=14, decay=None)
            events = [{"op": "tile", "word": "new", "rgb": prepared.rgb, "decay": None}]
        replaced = exchange(14, events)
        later = exchange(18)
        assert view.mosaic.decays[0] is None
        if rank == 0:
            assert replaced == later
            print("PASS: four matching viewports through decay, blurred interruption and resume; only selected images change; replacement stops decay.", flush=True)
    except BaseException:
        import traceback
        traceback.print_exc()
        comm.Abort(1)
    finally:
        if rank == 0:
            view.close()
        else:
            pygame.quit()


if __name__ == "__main__":
    main()
