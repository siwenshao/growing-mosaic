"""Application lifecycle and the INPUT → THINKING → PLAYBACK → COMPLETE states."""
import argparse
from dataclasses import asdict
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import time
import traceback
import uuid

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
# This is a plain 2D window on the server's attached display.
os.environ.setdefault("SDL_FRAMEBUFFER_ACCELERATION", "0")
os.environ.setdefault("SDL_RENDER_DRIVER", "software")
import pygame

from .config import Config
from .control import ControlServer
from .mosaic import Mosaic
from .pipeline import Pipeline
from .ui import Input, blurred_background, thinking, make_font
from .sonification import sound_parameters


class Credits:
    """Append-only credits for displayed items; no pixels or candidate lists."""
    def __init__(self, directory, generation, config):
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        self.path = directory / f"{stamp}-{uuid.uuid4().hex[:8]}.jsonl"
        self.file = self.path.open("x", encoding="utf-8", buffering=1)
        self.count = 0
        fields = ("prompt", "generated_text", "full_text", "model", "model_revision", "seed",
                  "stop_reason", "generated_tokens", "max_new_tokens", "temperature", "top_k",
                  "generation_seconds", "tokens_per_second")
        self.write({"type": "session", "utc": datetime.now(timezone.utc).isoformat(),
                    "generation": {k: generation.get(k) for k in fields},
                    "word_sequence": [word.text for word in generation["words"]],
                    "config": asdict(config)})

    def write(self, record):
        self.file.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")

    def displayed(self, item, tile, elapsed, decay=None, sound=None):
        self.count += 1
        self.write({"type": "displayed", "index": self.count, "tile": tile,
                    "word": item.word.text, "query": item.word.query,
                    "playback_seconds": round(elapsed, 3), "placeholder": item.rgb is None,
                    "failure": item.failure, "reused_recent": item.reused_recent,
                    "image": item.metadata, "decay": decay, "sound": sound,
                    "token_statistics": getattr(item.word, "tokens", ())})

    def finish(self, status):
        if not self.file.closed:
            self.write({"type": "end", "status": status, "displayed": self.count})
            self.file.close()


class App:
    def __init__(self, config, *, pipeline=None, control_port=None, logical_size=None,
                 display_sink=None, preview_port=None):
        config.validate()
        self.config = config
        pygame.display.init()
        pygame.font.init()
        size = pygame.display.get_desktop_sizes()[0] if config.fullscreen else config.size
        # Uniform fixed tiles cover the complete window, without 1px remainder gutters.
        size = size[0] // config.columns * config.columns, size[1] // config.rows * config.rows
        self.window = pygame.display.set_mode(size, pygame.FULLSCREEN if config.fullscreen else 0)
        self.screen = pygame.Surface(logical_size).convert() if logical_size else self.window
        size = self.screen.get_size()
        self.display_sink = display_sink
        pygame.display.set_caption("Growing Mosaic")
        self.mosaic = Mosaic(size, config.rows, config.columns, config.caption_font_size,
                             config.playback_interval)
        self.input = Input(size, config.input_font_size)
        self.thinking_font = make_font(102)
        self.pipeline = pipeline or Pipeline(config, self.mosaic.tile_size)
        self.state = "INPUT"
        self.background = None
        self.credits = None
        self.running = True
        self.next_at = 0.0
        self.playback_started = 0.0
        self.control = None
        self.preview = None
        self.next_preview = 0.0
        self.pending_sounds = []
        try:
            if control_port is not None:
                self.control = ControlServer(control_port)
            if preview_port is not None:
                from .preview import PreviewServer
                self.preview = PreviewServer(preview_port)
        except OSError:
            self.close()
            raise
        self.publish_control()
        pygame.key.set_repeat(400, 35)
        self.focus_input()

    def focus_input(self):
        pygame.key.start_text_input()
        pygame.key.set_text_input_rect(self.input.area)

    def edit_again(self):
        self.stop_sound()
        self.background = blurred_background(self.mosaic.snapshot(), self.config)
        self.input.reset()
        self.state = "INPUT"
        self.focus_input()
        self.emit({"op": "edit"})

    def emit(self, event):
        if self.display_sink is not None:
            self.display_sink(event)

    def interrupt(self):
        self.stop_sound()
        self.pipeline.cancel()
        if self.credits is not None:
            self.credits.finish("interrupted")
            self.credits = None
        if self.mosaic.count:
            self.edit_again()
        else:
            self.background = None
            self.input.reset()
            self.state = "INPUT"
            self.focus_input()
        print("Session interrupted. Enter a new prompt.", flush=True)

    def poll_control(self):
        if self.control is None:
            return
        for message in self.control.poll():
            if message["type"] == "edit" and self.state == "INPUT":
                self.input.text = message["text"].replace("\n", " ").replace("\r", " ")
                self.input.cursor = message["cursor"]
                self.input.select_all = False
                self.input.error = ""
            elif message["type"] == "stop":
                if self.state in ("THINKING", "PLAYBACK"):
                    self.interrupt()
                elif self.state == "COMPLETE":
                    self.edit_again()
                else:
                    self.input.reset()
                    self.stop_sound()
            elif message["type"] == "submit" and self.state in ("INPUT", "COMPLETE"):
                if self.state == "COMPLETE":
                    self.edit_again()
                self.input.reset()
                self.input.insert(message["text"])
                self.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, mod=0))
            elif message["type"] == "key":
                if message["key"] == "enter":
                    self.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, mod=0))
                elif message["key"] == "cancel" and self.state == "INPUT" and self.mosaic.count:
                    self.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0))

    def status(self):
        return {"state": self.state, "text": self.input.text,
                "cursor": self.input.cursor, "error": self.input.error,
                "has_mosaic": bool(self.mosaic.count), "displayed": self.mosaic.count,
                "total": len(getattr(self.pipeline, "sequence", [])),
                "rows": self.config.rows, "columns": self.config.columns,
                "physical_screens": self.config.physical_screens,
                "cluster_id": self.config.cluster_id, "wall_layout": self.config.wall_layout,
                "sound_enabled": self.config.sound_events,
                "size": self.screen.get_size()}

    def stop_sound(self):
        self.pending_sounds.clear()
        if self.control is not None and self.config.sound_events:
            self.control.sound({"kind": "stop"})

    def presented(self, now):
        # Called only after the display flip (and all MPI screens have flipped).
        if self.control is not None:
            for event in self.pending_sounds:
                self.control.sound({**event, "displayed_at": now})
        self.pending_sounds.clear()

    def publish_control(self):
        if self.control is not None:
            self.control.publish(self.status())

    def poll_preview(self):
        if self.preview is None:
            return
        for command in self.preview.poll():
            if command["action"] == "stop" and self.state in ("THINKING", "PLAYBACK"):
                self.interrupt()
            elif command["action"] == "submit" and self.state in ("INPUT", "COMPLETE"):
                if self.state == "COMPLETE":
                    self.edit_again()
                self.input.reset()
                self.input.insert(command["text"])
                self.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, mod=0))

    def refresh_preview(self, now):
        if self.preview is None or now < self.next_preview:
            return
        clip = self.screen.get_clip()
        try:
            # Rank zero normally draws only its quarter. Capture the whole wall.
            if clip != self.screen.get_rect():
                self.screen.set_clip(None)
                self.draw(now)
            self.preview.publish(self.screen, self.status())
        finally:
            self.screen.set_clip(clip)
        self.next_preview = now + .5

    def handle(self, event):
        if event.type == pygame.QUIT:
            self.running = False
        elif self.state == "INPUT":
            if event.type == pygame.KEYDOWN and event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                if self.input.text.strip():
                    self.stop_sound()
                    self.pipeline.start(self.input.text.strip())
                    self.state = "THINKING"
                    pygame.key.stop_text_input()
            elif event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                if self.mosaic.count:
                    self.state, self.background = "COMPLETE", None
                    pygame.key.stop_text_input()
                else:
                    self.running = False
            else:
                self.input.handle(event)
        elif event.type == pygame.KEYDOWN:
            if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                if self.state in ("THINKING", "PLAYBACK"):
                    self.interrupt()
                elif self.state == "COMPLETE":
                    self.edit_again()
            elif event.key == pygame.K_ESCAPE:
                self.running = False

    def update(self, now):
        self.poll_control()
        self.poll_preview()
        if self.state == "THINKING":
            try:
                generation = self.pipeline.poll_generation()
            except Exception as exc:
                traceback.print_exc()
                self.input.error = str(exc) if isinstance(exc, ValueError) else "Couldn't generate text. Please try again."
                self.state = "INPUT"
                self.focus_input()
                self.publish_control()
                return
            if generation is not None:
                if not generation["words"]:
                    self.input.error = "Please try a prompt containing a word."
                    self.state = "INPUT"
                    self.focus_input()
                    self.publish_control()
                    return
                self.credits = Credits(self.config.credits_dir, generation, self.config)
                print(f'Generated {len(generation["words"])} display items; '
                      f'stop={generation["stop_reason"]}. Credits: {self.credits.path}', flush=True)
            if self.pipeline.prefilled and self.credits is not None:
                self.mosaic.clear()
                self.emit({"op": "clear"})
                self.background = None
                self.state = "PLAYBACK"
                self.next_at = self.playback_started = now
        if self.state == "PLAYBACK" and now >= self.next_at:
            item = self.pipeline.take()
            if item is not None:
                decay = self.mosaic.add(item, now=now)
                sound = sound_parameters(item.word) if self.config.sound_events else None
                if sound is not None:
                    self.pending_sounds.append({"kind": "word", "index": self.mosaic.count,
                                                "word": item.word.text, "parameters": sound})
                self.emit({"op": "tile", "word": item.word.text, "rgb": item.rgb, "decay": decay})
                self.pipeline.displayed(item)
                self.credits.displayed(item, (self.mosaic.count - 1) % len(self.mosaic.tiles) + 1,
                                       now - self.playback_started, decay, sound)
                item.rgb = None  # Pygame now owns the displayed tile; release worker bytes.
                self.next_at = now + self.config.playback_interval
                if self.pipeline.finished:
                    self.state = "COMPLETE"
                    self.credits.finish("completed")
                    print("Mosaic complete. Press Enter for a new input.", flush=True)
        self.publish_control()

    def draw(self, now):
        if self.state in ("PLAYBACK", "COMPLETE"):
            self.mosaic.draw(self.screen, now)
        else:
            self.mosaic.pause(now)
            if self.background is None:
                self.screen.fill((5, 5, 6))
            else:
                self.screen.blit(self.background, (0, 0))
            if self.state == "INPUT":
                self.input.draw(self.screen, now)
            else:
                thinking(self.screen, self.thinking_font, now)

    def run(self, frames=None, screenshot=None, quit_when_done=False):
        clock, frame = pygame.time.Clock(), 0
        try:
            while self.running:
                for event in pygame.event.get():
                    self.handle(event)
                if not self.running:
                    break
                now = time.monotonic()
                self.update(now)
                self.draw(now)
                self.refresh_preview(now)
                pygame.display.flip()
                self.presented(time.monotonic())
                frame += 1
                if (frames and frame >= frames) or (quit_when_done and self.state == "COMPLETE"):
                    break
                clock.tick(30)
            if screenshot:
                path = Path(screenshot)
                path.parent.mkdir(parents=True, exist_ok=True)
                pygame.image.save(self.screen, str(path))
        finally:
            self.close()

    def close(self):
        try:
            if self.control is not None:
                self.control.close()
            if self.preview is not None:
                self.preview.close()
            if self.credits is not None:
                self.credits.finish("interrupted")
            self.pipeline.close()
        finally:
            pygame.quit()


def main():
    defaults = Config()
    parser = argparse.ArgumentParser(description="Growing Mosaic — local GPT-2 and literal Commons imagery")
    parser.add_argument("--size", type=int, nargs=2, default=defaults.size, metavar=("WIDTH", "HEIGHT"))
    parser.add_argument("--fullscreen", action="store_true")
    parser.add_argument("--rows", type=int, default=defaults.rows, help="Number of mosaic rows")
    parser.add_argument("--columns", "--cols", type=int, default=defaults.columns, help="Number of mosaic columns")
    parser.add_argument("--caption-size", type=int, default=defaults.caption_font_size, help="Caption size in pixels; only oversized words shrink (default: 96)")
    parser.add_argument("--headless", action="store_true", help="Render without a physical display; use --size and --preview-port")
    parser.add_argument("--preview-port", type=int, help="Loopback browser preview and prompt controls (e.g. 8767)")
    parser.add_argument("--four-screens", action="store_true", help="One mosaic over four MPI ranks using --wall-layout")
    parser.add_argument("--wall-layout", type=int, nargs=2, default=defaults.wall_layout, metavar=("COLUMNS", "ROWS"), help="Screen arrangement: paprika 2 2, horizontal ginger 4 1")
    parser.add_argument("--cluster-id", choices=("A", "B"), default=defaults.cluster_id)
    parser.add_argument("--sound-events", action="store_true", help="Send token-driven sound events to the central Mac controller; no audio is synthesized here")
    parser.add_argument("--windowed", action="store_true", help="Windowed MPI check instead of fullscreen")
    parser.add_argument("--rank-map", default="0,1,2,3", help="Screen indices for ranks 0..3, numbered row-major in --wall-layout")
    parser.add_argument("--display", help="X display; four-screen mode defaults to :0.0")
    parser.add_argument("--contact", default=defaults.contact)
    parser.add_argument("--temperature", type=float, default=defaults.temperature)
    parser.add_argument("--max-new-tokens", type=int, default=defaults.max_new_tokens)
    parser.add_argument("--workers", type=int, choices=(2, 3), default=defaults.image_workers)
    parser.add_argument("--local-only", action="store_true")
    parser.add_argument("--credits-dir", type=Path, default=defaults.credits_dir)
    parser.add_argument("--control-port", type=int, help="Listen on loopback for the Mac text controller (e.g. 8766)")
    parser.add_argument("--prompt", help="Optionally submit a starting prompt immediately")
    parser.add_argument("--frames", type=int, help="Exit after N frames for a window smoke check")
    parser.add_argument("--screenshot", type=Path, help="Save the final window only when explicitly requested")
    parser.add_argument("--quit-when-done", action="store_true", help="Exit after one completed session")
    args = parser.parse_args()
    if args.frames is not None and args.frames < 1:
        parser.error("--frames must be positive")
    if args.control_port is not None and not 1 <= args.control_port <= 65535:
        parser.error("--control-port must be in 1..65535")
    if args.preview_port is not None and not 1 <= args.preview_port <= 65535:
        parser.error("--preview-port must be in 1..65535")
    if args.preview_port is not None and args.preview_port == args.control_port:
        parser.error("--preview-port and --control-port must use different ports")
    try:
        args.rank_map = tuple(int(n) for n in args.rank_map.split(","))
        if sorted(args.rank_map) != [0, 1, 2, 3]:
            raise ValueError()
    except ValueError:
        parser.error("--rank-map must be a permutation of 0,1,2,3")
    if args.display or args.four_screens:
        os.environ["DISPLAY"] = args.display or ":0.0"
    if args.headless:
        os.environ["SDL_VIDEODRIVER"] = "dummy"
    config = Config(size=tuple(args.size),
                    fullscreen=(args.fullscreen or (args.four_screens and not args.windowed)) and not args.headless,
                    rows=args.rows, columns=args.columns, caption_font_size=args.caption_size,
                    physical_screens=4 if args.four_screens else 1, contact=args.contact,
                    wall_layout=tuple(args.wall_layout), cluster_id=args.cluster_id, sound_events=args.sound_events,
                    temperature=args.temperature, max_new_tokens=args.max_new_tokens,
                    image_workers=args.workers, local_only=args.local_only, credits_dir=args.credits_dir)
    try:
        config.validate()
    except ValueError as exc:
        parser.error(str(exc))
    if args.four_screens:
        from .wall import run
        return run(config, args)
    try:
        config.validate()
        app = App(config, control_port=args.control_port, preview_port=args.preview_port)
    except (ValueError, OSError, pygame.error) as exc:
        parser.error(str(exc))
    if args.prompt and args.prompt.strip():
        app.input.text = args.prompt
        app.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, mod=0))
    try:
        app.run(args.frames, args.screenshot, args.quit_when_done)
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
