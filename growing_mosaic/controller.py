#!/usr/bin/env python3
"""Mac input for one/two cluster servers and their one central stereo mixer."""
import argparse
from collections import deque
import json
import os
from pathlib import Path
import select
import socket
import threading
import time

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame

if __package__:
    from .ui import Input, thinking, make_font
else:
    from ui import Input, thinking, make_font


class Connection:
    def __init__(self, port):
        self.port = port
        self.lock = threading.Lock()
        self.pending = deque()
        self.audio_events = deque(maxlen=64)
        self.connected = False
        self.state = {}
        self.epoch = 0
        self.stopped = threading.Event()
        self.thread = threading.Thread(target=self._run, name="mosaic-controller", daemon=True)
        self.thread.start()

    def snapshot(self):
        with self.lock:
            return self.connected, self.epoch, self.state.copy()

    def drain_audio(self):
        with self.lock:
            events = list(self.audio_events)
            self.audio_events.clear()
            return events

    def send(self, message):
        with self.lock:
            if not self.connected:
                return False
            if message["type"] == "edit" and self.pending and self.pending[-1]["type"] == "edit":
                self.pending[-1] = message
            elif len(self.pending) < 32:
                self.pending.append(message)
            else:
                return False
        return True

    def _run(self):
        while not self.stopped.is_set():
            try:
                with socket.create_connection(("127.0.0.1", self.port), timeout=.5) as sock:
                    sock.settimeout(.2)
                    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                    with self.lock:
                        self.pending.clear()  # Never replay submissions after reconnecting.
                        self.audio_events.clear()
                    buffer = bytearray()
                    first, heartbeat = True, 0.0
                    last_received = time.monotonic()
                    while not self.stopped.is_set():
                        with self.lock:
                            messages = list(self.pending)
                            self.pending.clear()
                        now = time.monotonic()
                        if now - heartbeat >= .5:
                            messages.append({"type": "ping"})
                            heartbeat = now
                        if messages:
                            sock.sendall("".join(json.dumps(m, ensure_ascii=False) + "\n" for m in messages).encode("utf-8"))
                        if select.select([sock], [], [], 0)[0]:
                            chunk = sock.recv(32768)
                            if not chunk:
                                raise ConnectionError("Server disconnected")
                            buffer.extend(chunk)
                            if len(buffer) > 65536:
                                raise ConnectionError("Invalid controller response")
                            while b"\n" in buffer:
                                raw, _, remaining = buffer.partition(b"\n")
                                buffer = bytearray(remaining)
                                state = json.loads(raw)
                                if not isinstance(state, dict) or state.get("state") not in ("INPUT", "THINKING", "PLAYBACK", "COMPLETE"):
                                    raise ConnectionError("Invalid controller state")
                                with self.lock:
                                    for event in state.pop("sound_events", []):
                                        if isinstance(event, dict) and event.get("kind") in ("word", "stop"):
                                            age = state.get("sent_at", 0) - event.get("displayed_at", state.get("sent_at", 0))
                                            if age <= 1.0:
                                                self.audio_events.append(event)
                                    self.state = state
                                    self.connected = True
                                    if first:
                                        self.epoch += 1
                                first = False
                                last_received = time.monotonic()
                        if time.monotonic() - last_received > 3:
                            raise ConnectionError("Server heartbeat timed out")
                        self.stopped.wait(1 / 30)
            except (OSError, ValueError, UnicodeError):
                with self.lock:
                    self.connected = False
                    self.pending.clear()
                self.stopped.wait(.5)
        with self.lock:
            self.connected = False

    def close(self):
        self.stopped.set()
        self.thread.join(timeout=1)



def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8766, help="Local SSH-forwarded paprika/A port")
    parser.add_argument("--cluster-b-port", type=int, help="Local SSH-forwarded ginger/B port, e.g. 8776")
    parser.add_argument("--audio", action="store_true", help="Run the single central stereo mixer on this Mac")
    parser.add_argument("--volume", type=float, default=.25)
    parser.add_argument("--audio-device", help="Optional SDL audio output device name")
    parser.add_argument("--size", type=int, nargs=2, default=(960, 640), metavar=("WIDTH", "HEIGHT"))
    parser.add_argument("--frames", type=int)
    parser.add_argument("--screenshot", type=Path)
    args = parser.parse_args()
    ports = [args.port] + ([args.cluster_b_port] if args.cluster_b_port is not None else [])
    if any(not 1 <= port <= 65535 for port in ports) or len(set(ports)) != len(ports):
        parser.error("Use distinct ports in 1..65535")
    if min(args.size) < 320 or not 0 <= args.volume <= 1 or (args.frames is not None and args.frames < 1):
        parser.error("Use dimensions >=320, volume in 0..1, and a positive frame count")
    pygame.display.init()
    pygame.font.init()
    screen = pygame.display.set_mode(args.size)
    pygame.display.set_caption("Growing Mosaic · Two Clusters / Central Sound")
    field = Input(args.size, 56)
    font, small = make_font(34), make_font(18)
    engine = None
    if args.audio:
        try:
            if __package__:
                from .audio import AudioEngine
            else:
                from audio import AudioEngine
            engine = AudioEngine(args.volume, device=args.audio_device)
        except (ImportError, pygame.error) as exc:
            pygame.quit()
            parser.error(f"Cannot open audio: {exc}. Install the controller requirements and check the Mac output device.")
    connections = [Connection(port) for port in ports]
    pygame.key.set_repeat(400, 35)
    pygame.key.start_text_input()
    pygame.key.set_text_input_rect(field.area)
    clock = pygame.time.Clock()
    running, frame, initialized, submission_pending = True, 0, False, False
    was_connected = [False] * len(connections)
    volume_rect = pygame.Rect(args.size[0] - 190, args.size[1] - 33, 160, 8)
    dragging = False

    def stop_both():
        for index, connection in enumerate(connections):
            connection.send({"type": "stop"})
            if engine is not None:
                engine.send(index, {"kind": "stop"})

    try:
        while running:
            snapshots = [connection.snapshot() for connection in connections]
            modes = [state.get("state", "INPUT") for connected, epoch, state in snapshots if connected]
            mode = next((name for name in ("PLAYBACK", "THINKING", "COMPLETE") if name in modes), "INPUT")
            all_connected = all(snapshot[0] for snapshot in snapshots)
            if not initialized and snapshots[0][0]:
                state = snapshots[0][2]
                field.text = state.get("text", "")
                field.cursor = min(len(field.text), state.get("cursor", len(field.text)))
                initialized = True
            if mode != "INPUT" or any(state.get("error") for connected, epoch, state in snapshots):
                submission_pending = False
            for index, (connected, epoch, state) in enumerate(snapshots):
                if engine is not None:
                    if was_connected[index] and not connected:
                        engine.send(index, {"kind": "stop"})
                    for event in connections[index].drain_audio():
                        engine.send(index, event)
                else:
                    connections[index].drain_audio()
                was_connected[index] = connected
                if state.get("error"):
                    field.error = f'{chr(65 + index)}: {state["error"]}'
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.MOUSEBUTTONDOWN and engine is not None and volume_rect.inflate(10, 30).collidepoint(event.pos):
                    dragging = True
                elif event.type == pygame.MOUSEBUTTONUP:
                    dragging = False
                elif event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                    if mode == "INPUT" and any(s[2].get("has_mosaic") for s in snapshots):
                        for connection in connections:
                            connection.send({"type": "key", "key": "cancel"})
                    else:
                        running = False
                elif event.type == pygame.KEYDOWN and event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                    if mode in ("THINKING", "PLAYBACK", "COMPLETE") or submission_pending:
                        stop_both()
                        field.reset()
                        submission_pending = False
                    elif field.text.strip():
                        if not all_connected:
                            field.error = "Waiting for both clusters; check the SSH tunnels and servers."
                        else:
                            sent = [connection.send({"type": "submit", "text": field.text}) for connection in connections]
                            submission_pending = all(sent)
                            if not submission_pending:
                                stop_both()
                                field.error = "Connection changed; wait and submit again."
                elif mode == "INPUT":
                    before = field.text, field.cursor
                    field.handle(event)
                    if (field.text, field.cursor) != before:
                        for connection in connections:
                            connection.send({"type": "edit", "text": field.text, "cursor": field.cursor})
            if dragging and engine is not None:
                engine.set_volume((pygame.mouse.get_pos()[0] - volume_rect.left) / volume_rect.width)
            screen.fill((5, 5, 6))
            if mode == "INPUT":
                field.draw(screen, time.monotonic())
            elif mode == "THINKING":
                thinking(screen, font, time.monotonic())
            else:
                message = "Mosaics are playing · Enter to stop" if mode == "PLAYBACK" else "Press Enter for a new prompt"
                label = font.render(message, True, (190, 190, 195))
                screen.blit(label, label.get_rect(center=screen.get_rect().center))
            for index, (connected, epoch, state) in enumerate(snapshots):
                label = f'{chr(65 + index)}: ' + (f'{state["state"]} · {state.get("displayed", 0)} / {state.get("total", 0)}' if connected else "Connecting — check SSH tunnel/server")
                if engine is not None and connected and not state.get("sound_enabled"):
                    label += " · sound events off"
                screen.blit(small.render(label, True, (125, 130, 138)), (18, args.size[1] - 64 + index * 24))
            if engine is not None:
                volume = engine.synth.target_volume
                screen.blit(small.render(f'Master {volume:.0%}', True, (160, 160, 165)), (volume_rect.x, volume_rect.y - 25))
                pygame.draw.rect(screen, (60, 60, 65), volume_rect)
                pygame.draw.rect(screen, (175, 175, 180), (volume_rect.x, volume_rect.y, int(volume_rect.width * volume), volume_rect.height))
            pygame.display.flip()
            frame += 1
            if args.frames and frame >= args.frames:
                break
            clock.tick(30)
        if args.screenshot:
            args.screenshot.parent.mkdir(parents=True, exist_ok=True)
            pygame.image.save(screen, str(args.screenshot))
    except KeyboardInterrupt:
        pass
    finally:
        if engine is not None:
            engine.close()
        for connection in connections:
            connection.close()
        pygame.quit()


if __name__ == "__main__":
    main()
