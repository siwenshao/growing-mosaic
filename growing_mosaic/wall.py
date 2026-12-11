"""One logical canvas, four MPI viewports; only rank zero owns the pipeline."""
from dataclasses import replace
from pathlib import Path
import os
import socket
import time
from types import SimpleNamespace

import pygame

from .main import App
from .mosaic import Mosaic
from .ui import Input, blurred_background, make_font


def quadrant_rect(size, quadrant, columns=2):
    width, height = size
    return pygame.Rect(quadrant % columns * width, quadrant // columns * height, width, height)


def present(canvas, window, viewport):
    window.blit(canvas, (0, 0), viewport)
    pygame.display.flip()


class Mirror:
    """Renderer only: no model, image client, controller socket or credits writer."""
    draw = App.draw

    def __init__(self, config, window, logical_size):
        self.config = config
        self.window = window
        self.screen = pygame.Surface(logical_size).convert()
        self.mosaic = Mosaic(logical_size, config.rows, config.columns, config.caption_font_size,
                             config.playback_interval)
        self.input = Input(logical_size, config.input_font_size)
        self.thinking_font = make_font(102)
        self.background = None
        self.state = "INPUT"

    def apply(self, packet):
        for event in packet["events"]:
            if event["op"] == "clear":
                self.mosaic.clear()
                self.background = None
            elif event["op"] == "tile":
                self.mosaic.add(SimpleNamespace(word=SimpleNamespace(text=event["word"]), rgb=event["rgb"]),
                                decay=event.get("decay"))
            elif event["op"] == "edit":
                self.background = blurred_background(self.mosaic.snapshot(), self.config)
        self.state = packet["state"]
        for name, value in packet["input"].items():
            setattr(self.input, name, value)
        if self.state in ("PLAYBACK", "COMPLETE"):
            self.background = None


def local_events():
    events = []
    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            events.append(("quit",))
        elif event.type == pygame.KEYDOWN:
            events.append(("key", event.key, getattr(event, "mod", 0)))
        elif event.type == pygame.TEXTINPUT:
            events.append(("text", event.text))
    return events


def run(config, args):
    from mpi4py import MPI
    comm, rank = MPI.COMM_WORLD, MPI.COMM_WORLD.rank
    if comm.size != 4:
        if rank == 0:
            print("Four-screen mode needs exactly four MPI ranks.", flush=True)
        return 2
    app = None
    try:
        config.validate()
        pygame.display.init()
        pygame.font.init()
        local_size = pygame.display.get_desktop_sizes()[0] if config.fullscreen else config.size
        local_size = (local_size[0] // config.columns * config.columns,
                      local_size[1] // config.rows * config.rows)
        sizes = comm.allgather(local_size)
        if len(set(sizes)) != 1:
            raise ValueError(f"A continuous wall needs matching screen sizes; got {sizes}")
        logical_size = local_size[0] * config.wall_layout[0], local_size[1] * config.wall_layout[1]
        viewport = quadrant_rect(local_size, args.rank_map[rank], config.wall_layout[0])
        changes = []
        if rank == 0:
            app = App(replace(config, size=local_size), control_port=args.control_port,
                      logical_size=logical_size, display_sink=changes.append,
                      preview_port=getattr(args, "preview_port", None))
            view = app
            if args.prompt and args.prompt.strip():
                app.input.text = args.prompt
                app.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, mod=0))
        else:
            window = pygame.display.set_mode(local_size, pygame.FULLSCREEN if config.fullscreen else 0)
            view = Mirror(config, window, logical_size)
        pygame.display.set_caption(f"Growing Mosaic · screen {args.rank_map[rank]}")
        pygame.key.start_text_input()
        pygame.key.set_repeat(400, 35)
        # Clip drawing to this screen's region, while coordinates and text layout
        # refer to the same full canvas on every rank.
        view.screen.set_clip(viewport)
        displays = comm.gather({"rank": rank, "host": socket.gethostname(), "size": local_size,
                                "screen": args.rank_map[rank], "driver": pygame.display.get_driver(),
                                "display": os.getenv("DISPLAY"), "active": pygame.display.get_active()}, root=0)
        if rank == 0:
            print(f"One {config.rows}×{config.columns} mosaic over {logical_size[0]}×{logical_size[1]} pixels:", displays, flush=True)
        clock, frame = pygame.time.Clock(), 0
        while True:
            collected = comm.gather(local_events(), root=0)
            packet = None
            if rank == 0:
                for events in collected:
                    for event in events:
                        if event[0] == "quit":
                            app.running = False
                        elif event[0] == "key":
                            app.handle(pygame.event.Event(pygame.KEYDOWN, key=event[1], mod=event[2]))
                        elif event[0] == "text":
                            app.handle(pygame.event.Event(pygame.TEXTINPUT, text=event[1]))
                now = time.monotonic()
                if app.running:
                    app.update(now)
                packet = {"stop": not app.running, "now": now, "state": app.state,
                          "input": {k: getattr(app.input, k) for k in ("text", "cursor", "select_all", "error")},
                          "events": changes[:],
                          "done": (bool(args.frames) and frame + 1 >= args.frames)
                                  or (args.quit_when_done and app.state == "COMPLETE")}
                changes.clear()
            # Only new tiles (at most one per second) carry pixel data. Ordinary
            # frames broadcast small UI/state packets, never full-screen video.
            packet = comm.bcast(packet, root=0)
            if packet["stop"]:
                break
            if rank:
                view.apply(packet)
            view.draw(packet["now"])
            if rank == 0:
                app.refresh_preview(packet["now"])
            present(view.screen, view.window, viewport)
            if any(event["op"] == "tile" for event in packet["events"]):
                comm.Barrier()
                if rank == 0:
                    app.presented(time.monotonic())
            frame += 1
            if packet["done"]:
                break
            clock.tick(30)
        if args.screenshot:
            path = Path(args.screenshot)
            path.parent.mkdir(parents=True, exist_ok=True)
            pygame.image.save(view.window, str(path.with_name(f"{path.stem}.rank{rank}{path.suffix or '.png'}")))
            if rank == 0:
                view.screen.set_clip(None)
                view.draw(packet["now"])
                pygame.image.save(view.screen, str(path))
        return 0
    except BaseException:
        import traceback
        traceback.print_exc()
        comm.Abort(1)
        return 1
    finally:
        if app is not None:
            app.close()
        else:
            pygame.quit()
