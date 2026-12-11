"""Loopback browser preview and prompt controls, forwarded over SSH."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import json
from queue import Empty, Full, Queue
import threading

import pygame


PAGE = """<!doctype html>
<html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Growing Mosaic</title>
<style>
* { box-sizing: border-box; }
body { margin: 0; padding: 24px; background: #080809; color: #eee;
       font: 16px system-ui, sans-serif; }
main { max-width: 1280px; margin: auto; }
img { display: block; width: 100%; background: #050506; }
form { display: flex; gap: 12px; margin-top: 20px; }
input { flex: 1; min-width: 0; color: #eee; background: transparent;
        border: 0; border-bottom: 1px solid #777; padding: 12px; font: inherit; }
button { border: 1px solid #777; border-radius: 6px; padding: 10px 22px;
         background: #222; color: #eee; font: inherit; cursor: pointer; }
button:disabled { opacity: .4; cursor: default; }
p { color: #999; font-size: 14px; }
</style>
<main>
<img id="view" alt="Live Growing Mosaic canvas">
<form id="prompt"><input id="text" placeholder="Enter anything" maxlength="4096"
 autocomplete="off" aria-label="Prompt"><button id="submit" disabled>Start</button></form>
<p id="status" role="status">Connecting…</p>
<p>Enter starts a prompt or stops the current session. Preview refreshes twice per second.</p>
</main>
<script>
const image = document.querySelector('#view'), field = document.querySelector('#text');
const button = document.querySelector('#submit'), status = document.querySelector('#status');
let busy = false, version = -1, pending = false, error = '';
async function refresh() {
  try {
    const response = await fetch('/state', {cache: 'no-store'});
    if (!response.ok) throw Error('Preview disconnected');
    const state = await response.json();
    busy = state.state === 'THINKING' || state.state === 'PLAYBACK';
    button.textContent = busy ? 'Stop' : 'Start';
    button.disabled = pending || !state.state;
    field.disabled = busy;
    const progress = state.total ? ` · ${state.displayed} / ${state.total} images` : '';
    status.textContent = error || state.error ||
      `Cluster ${state.cluster_id || 'A'} · ${state.physical_screens} screen${state.physical_screens === 1 ? '' : 's'} · ${state.rows} × ${state.columns} · ${state.size.join(' × ')} pixels · ${state.state}${progress}`;
    if (state.version !== version && state.version > 0) {
      const frame = await fetch('/frame.jpg', {cache: 'no-store'});
      if (!frame.ok) throw Error('Waiting for canvas');
      const url = URL.createObjectURL(await frame.blob());
      await new Promise(resolve => {
        image.onload = image.onerror = () => { URL.revokeObjectURL(url); resolve(); };
        image.src = url;
      });
      version = state.version;
    }
  } catch (e) { status.textContent = 'Disconnected — check the server and SSH tunnel'; button.disabled = true; }
  setTimeout(refresh, 500);
}
document.querySelector('#prompt').onsubmit = async event => {
  event.preventDefault();
  if (pending || button.disabled || (!busy && !field.value.trim())) return;
  pending = true; button.disabled = true; error = '';
  try {
    const response = await fetch('/command', {method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(busy ? {action: 'stop'} : {action: 'submit', text: field.value})});
    if (!response.ok) throw Error('Could not send prompt; please try again.');
    if (busy) field.value = '';
  } catch (e) { error = e.message; }
  finally { pending = false; }
};
// The disabled text field gives keyboard focus to the page during playback.
document.addEventListener('keydown', event => {
  if (event.key === 'Enter' && busy && event.target !== button) {
    event.preventDefault(); document.querySelector('#prompt').requestSubmit();
  }
});
refresh();
</script></html>"""


class PreviewServer:
    def __init__(self, port):
        self.commands = Queue(maxsize=32)
        self.lock = threading.Lock()
        self.frame = b""
        self.state = {"version": 0}
        owner = self

        class Handler(BaseHTTPRequestHandler):
            timeout = 5

            def log_message(self, *args):
                pass

            def reply(self, status, content, kind="application/json"):
                self.send_response(status)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(content)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                try:
                    self.wfile.write(content)
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def do_GET(self):
                path = self.path.split("?", 1)[0]
                if path == "/":
                    self.reply(200, PAGE.encode(), "text/html; charset=utf-8")
                elif path == "/state":
                    with owner.lock:
                        state = owner.state.copy()
                    self.reply(200, json.dumps(state).encode())
                elif path == "/frame.jpg":
                    with owner.lock:
                        frame = owner.frame
                    self.reply(200 if frame else 503, frame, "image/jpeg")
                else:
                    self.reply(404, b"{}")

            def do_POST(self):
                if self.path != "/command":
                    self.reply(404, b"{}")
                    return
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    if not 0 < length <= 24000:
                        raise ValueError()
                    command = json.loads(self.rfile.read(length))
                    if not isinstance(command, dict) or command.get("action") not in ("submit", "stop"):
                        raise ValueError()
                    if command["action"] == "submit":
                        text = command.get("text")
                        if not isinstance(text, str) or not text.strip() or len(text) > 4096 or "\x00" in text:
                            raise ValueError()
                    owner.commands.put_nowait(command)
                except (ValueError, UnicodeError, RecursionError):
                    self.reply(400, b"{}")
                    return
                except Full:
                    self.reply(503, b"{}")
                    return
                self.reply(202, b"{}")

        self.server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       kwargs={"poll_interval": .1}, daemon=True)
        self.thread.start()
        print(f"Browser preview: http://127.0.0.1:{self.port} (forward this port over SSH)", flush=True)

    def poll(self):
        for _ in range(32):
            try:
                yield self.commands.get_nowait()
            except Empty:
                break

    def publish(self, canvas, state):
        # Pygame access stays on the render thread. HTTP threads only read bytes.
        from PIL import Image
        width, height = canvas.get_size()
        scale = min(1, 1280 / width, 960 / height)
        if scale < 1:
            canvas = pygame.transform.smoothscale(canvas, (max(1, int(width * scale)), max(1, int(height * scale))))
        image = Image.frombytes("RGB", canvas.get_size(), pygame.image.tobytes(canvas, "RGB"))
        output = BytesIO()
        image.save(output, format="JPEG", quality=85)
        with self.lock:
            self.frame = output.getvalue()
            self.state = {**state, "version": self.state["version"] + 1}

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=1)
