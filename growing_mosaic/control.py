"""Small nonblocking loopback controller socket, following Tide's pattern."""
import json
import socket
import time
from collections import deque


class ControlServer:
    MAX_BUFFER = 65536
    MAX_MESSAGE = 24000

    def __init__(self, port):
        self.listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            self.listener.bind(("127.0.0.1", port))
            self.listener.listen(1)
            self.listener.setblocking(False)
        except OSError:
            self.listener.close()
            raise
        self.port = self.listener.getsockname()[1]
        self.client = None
        self.buffer = bytearray()
        self.output = bytearray()
        self.next_state = None
        self.state = {}
        self.last_seen = 0.0
        self.sound_events = deque(maxlen=32)
        print(f"Text controller: 127.0.0.1:{self.port} (SSH tunnel)", flush=True)

    def disconnect(self):
        if self.client is not None:
            self.client.close()
        self.client = None
        self.buffer.clear()
        self.output.clear()
        self.next_state = None
        self.sound_events.clear()

    def sound(self, event):
        if self.client is not None:
            self.sound_events.append(event)

    def publish(self, state):
        if state != self.state:
            self.state = state.copy()
            if self.client is not None:
                self.next_state = state.copy()

    def poll(self):
        for _ in range(2):
            try:
                client, _ = self.listener.accept()
            except (BlockingIOError, OSError):
                break
            if self.client is not None:
                client.close()
                continue
            self.client = client
            client.setblocking(False)
            client.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self.last_seen = time.monotonic()
            self.next_state = self.state.copy()
        if self.client is None:
            return []
        try:
            chunk = self.client.recv(8192)
            if not chunk:
                self.disconnect()
                return []
            self.buffer.extend(chunk)
        except BlockingIOError:
            pass
        except OSError:
            self.disconnect()
            return []
        if len(self.buffer) > self.MAX_BUFFER:
            self.disconnect()
            return []
        messages = []
        for _ in range(32):
            end = self.buffer.find(b"\n")
            if end < 0:
                break
            raw = bytes(self.buffer[:end])
            del self.buffer[:end + 1]
            if len(raw) > self.MAX_MESSAGE:
                self.disconnect()
                return []
            try:
                message = json.loads(raw)
                if not isinstance(message, dict):
                    continue
                kind = message.get("type")
                if kind == "edit":
                    text, cursor = message.get("text"), message.get("cursor")
                    if not isinstance(text, str) or len(text) > 4096 or "\x00" in text:
                        continue
                    if type(cursor) is not int or not 0 <= cursor <= len(text):
                        continue
                elif kind == "submit":
                    text = message.get("text")
                    if not isinstance(text, str) or not text.strip() or len(text) > 4096 or "\x00" in text:
                        continue
                elif kind == "stop":
                    pass
                elif kind == "key":
                    if message.get("key") not in ("enter", "cancel"):
                        continue
                elif kind != "ping":
                    continue
                self.last_seen = time.monotonic()
                if kind != "ping":
                    messages.append(message)
                else:
                    self.next_state = self.state.copy()
            except (ValueError, UnicodeError, RecursionError):
                continue
        if time.monotonic() - self.last_seen > 5:
            self.disconnect()
            return messages
        try:
            if not self.output and (self.next_state is not None or self.sound_events):
                payload = dict(self.next_state if self.next_state is not None else self.state)
                payload["sound_events"] = list(self.sound_events)
                payload["sent_at"] = time.monotonic()
                self.sound_events.clear()
                self.output.extend((json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8"))
                self.next_state = None
            if self.output:
                sent = self.client.send(self.output)
                del self.output[:sent]
        except BlockingIOError:
            pass
        except OSError:
            self.disconnect()
        return messages

    def close(self):
        self.disconnect()
        self.listener.close()
