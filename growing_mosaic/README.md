# Growing Mosaic

A Pygame artwork for one screen or one continuous four-screen wall. Enter a word,
phrase, or sentence; local CPU GPT-2
continues it, and literal Wikimedia Commons searches turn each word into a tile.
The configurable mosaic defaults to 4×4, fills one tile per second, then replaces
the oldest tiles in the same order. Each image carries its word in the center,
in regular white text on a small translucent gray backing. The normal caption
size is 96 px (`--caption-size`); only words that are too wide shrink to fit in
full. Shorter words keep the normal size. Very small tiles cap the size vertically.
The larger **Enter anything** placeholder and typed text are
centered above a thin gray underline. Long prompts wrap into centered lines;
very long prompts scroll vertically to keep the cursor visible without shrinking
the text. Enter still submits the complete prompt.

## Two physical clusters and sound on the Mac

See [DUAL_CLUSTER.md](DUAL_CLUSTER.md) for the complete setup: paprika 2×2,
ginger 4×1, two SSH tunnels, one common prompt controller, and one central
stereo mixer on the Mac. Each cluster generates independently from the same
prompt. Paprika/A is exclusively left; ginger/B exclusively right. Servers send
small token-driven sound events only after actual image presentation; no audio
is synthesized on cluster machines. Four voice slots per cluster, smooth
attack/release, master volume and output limiting bound the soundscape.

Server options: `--wall-layout 2 2` or `--wall-layout 4 1`, `--cluster-id A|B`,
and `--sound-events`. Mac options: `--cluster-b-port 8776 --audio --volume 0.25`.
The Mac audio controller adds NumPy to its existing Pygame dependency; it still
contains no model, Transformers or Wikimedia client. Ginger deployment and Mac
listening require the user's login/device; check the measured limits in the guide.

## Random memory decay

Each newly displayed real image independently has a **35% chance** of being
selected for decay. Unselected images stay intact until their chronological
replacement. The row-major placement order and one-new-image-per-second clock
are unchanged.

Selected images receive independent random onset delays, durations, seeds and
severity limits. They gradually pixelate, break into displaced fragments, and
acquire corrupt blocks. Every corruption color is sampled from that image/caption composite;
there are no arbitrary colors or black corruption fills. Some memories remain
recognizable and others become strongly fragmented. Their first visible decay
step is scheduled before their earliest normal slot replacement.

The render loop advances decay between word arrivals, at up to eight updates per
second. Image, caption and translucent gray backing are one composite and
decay together. Replacing or clearing a slot immediately
releases its previous decay state. Decay can finish after the language sequence
ends; Enter/Stop freezes it along with the mosaic during input editing. Escape
resumes that frozen mosaic without jumping forward in age.

Rank zero selects each schedule once and includes it in the new-tile MPI event.
Every rank uses the same root clock and deterministic steps, so tiles crossing
screen seams decay consistently. The browser preview shows this same state at
its existing two-frame-per-second refresh rate. Credits retain the selected
image's seed, delay, duration and severity (`decay: null` means intact).

Only selected images retain an extra clean tile copy. Effects use a working
image no larger than 192 pixels on its longest side, with precomputed block
positions and a bounded state per slot. Offscreen tiles update only for snapshots
or the full-wall preview. The effect uses Pygame alone and adds no model or
package dependency.

## Browser preview of all four screens

You can see the actual rendered canvas in a browser on your Mac, even when the
cluster screens are out of sight. The page also has prompt input and a Stop
button, so the separate Mac controller is optional for this workflow.

In **Mac Terminal**, open a tunnel and log into paprika1:

```sh
ssh -L 8766:127.0.0.1:8766 -L 8767:127.0.0.1:8767 -J sishao@vispi.ucsd.edu pi@paprika1
```

In that SSH session, run:

```sh
cd /home/pi/work/sishao
mpirun -n 4 -pernode -machinefile growing_mosaic/hosts/paprika \
  bash growing_mosaic/run_node.sh --four-screens --display :0.0 \
  --rows 10 --columns 10 --caption-size 96 --preview-port 8767 --control-port 8766
```

On your Mac, open **http://localhost:8767**. Type a prompt and click Start or
press Enter. Stop (or Enter during playback) interrupts the session. The image
shows the server's input, thinking screen, and mosaic, refreshed twice per second.
The image includes all four screen quadrants as one continuous canvas. A global
10×10 grid gives **5×5 images on each monitor**, 100 slots total. The status line
identifies **4 screens**. The model and Commons requests still run on paprika1. No additional Mac packages
or XQuartz are needed. Keep the SSH terminal open; Ctrl+C stops this server.

The existing Mac Pygame controller uses port 8766 and can run alongside this
browser preview. Stop the old artwork with Ctrl+C before launching a replacement;
both services belong to the same rank-zero process. The preview does not select
the screen count: the MPI launch and `--four-screens` do.

For an optional **single-screen simulation**, without a physical display or MPI:

```sh
bash growing_mosaic/run_node.sh --headless --size 1280 800 \
  --rows 5 --columns 5 --caption-size 96 --preview-port 8767 --control-port 8766
```

That command intentionally shows just one canvas with 25 images. `--headless`
uses `--size` as its canvas dimensions. It is separate from the four-screen launch.

Use `--rows R --columns C` (or `--cols C`) to tune the grid when launching:
`--rows 5 --columns 5` shows 25 images; `--rows 3 --columns 8` shows 24. These
parameters describe the entire canvas, including when using four-screen mode.
For example, 5×5 in four-screen mode means 25 images total across the wall; use
10×10 for 5×5 per monitor. Restart with different values to change the grid.
`--caption-size 112` increases the normal size; only oversized words shrink.

To preview the existing four-screen wall, forward port 8767 as above and add
`--preview-port 8767` to its MPI launch command. The preview shows the complete
wall, including all four quadrants, rather than only paprika1's screen. This
preview is for visual inspection, capped at 1280×960 and two JPEG frames per
second; it is not a full-resolution or frame-accurate remote display. Frames stay
in memory. The HTTP server binds only to `127.0.0.1` and uses the SSH tunnel.

## Single-screen launch

From the project root, on a machine with a desktop display:

```sh
cd /home/pi/work/sishao
HF_HOME=/home/pi/work/sishao/.cache/huggingface /home/pi/.local/share/growing-mosaic/venv/bin/python -m growing_mosaic
```

For fullscreen:

```sh
HF_HOME=/home/pi/work/sishao/.cache/huggingface /home/pi/.local/share/growing-mosaic/venv/bin/python -m growing_mosaic --fullscreen
```

The model environment lives on paprika1 at
`~/.local/share/growing-mosaic/venv`; the cache lives in the shared project
directory at `.cache/huggingface`. Both survive reboots. See the installation
below to recreate the environment if needed.
When launching through SSH into a Linux desktop, use that desktop's display and
authorization, for example `DISPLAY=:0` if that is its actual display. The Pygame
window appears on the project machine's screen. The initial interface loads
without importing PyTorch; the one model instance is loaded after submission.

## Mac text controller over SSH, like Tide

The Mac runs a small native Pygame text-input window. The mosaic, GPT-2, image
retrieval and session credits stay on `paprika1`. Only input and status messages
cross this controller's SSH tunnel; images are displayed on the server's attached
screen. The optional browser preview above forwards rendered images separately.
XQuartz is not used in this workflow.

First, download and install the controller **in your Mac's Terminal**:

```sh
scp -J sishao@vispi.ucsd.edu pi@paprika1:/home/pi/work/sishao/growing_mosaic/controller.zip ~/Downloads/
mkdir -p ~/GrowingMosaic
unzip -o ~/Downloads/controller.zip -d ~/GrowingMosaic
cd ~/GrowingMosaic
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

The archive contains the controller, shared text-input code, the central audio
engine, instructions, and Pygame/NumPy requirements. It includes no model, images
or Wikimedia API client.
Rebuild it after changing the controller with
`python3 growing_mosaic/tools/package_controller.py` on the server.

In a Mac Terminal, create the tunnel and log in:

```sh
ssh -L 8766:127.0.0.1:8766 -J sishao@vispi.ucsd.edu pi@paprika1
```

Inside that SSH session, start the artwork on the server's screen:

```sh
cd /home/pi/work/sishao
DISPLAY=:0 HF_HOME=/home/pi/work/sishao/.cache/huggingface \
  /home/pi/.local/share/growing-mosaic/venv/bin/python -m growing_mosaic --fullscreen --control-port 8766
```

Keep that terminal open. In a **second Mac Terminal**, launch the local controller:

```sh
~/GrowingMosaic/.venv/bin/python ~/GrowingMosaic/growing_mosaic_controller.py
```

Type in the Mac window. Characters appear immediately there and are mirrored in
the input on the server screen. Enter submits the prompt; thinking/playback status
returns to the Mac. Enter during thinking or playback interrupts the session and
opens an empty input while preserving the displayed mosaic. After completion,
Enter opens a new input on both sides, with
the blurred previous mosaic retained on the server. Escape from that new input
restores the completed mosaic. Closing the Mac controller leaves the server
artwork running. Reopening it reconnects and reads the current state without
resubmitting the previous prompt. Clipboard paste uses native Cmd+V (Ctrl+V on
Linux). Normal Enter submission and the ten-item prefetch remain unchanged.

The server socket binds only to `127.0.0.1`, serves one controller, validates
bounded newline-delimited JSON messages, and never waits for a network read in
the render loop. The controller coalesces adjacent text updates in a bounded
queue and performs socket I/O in one worker. A heartbeat handles disconnected
tunnels. Port 8766 is separate from Tide's default 8765. Change both
`--control-port` and the controller's `--port` if using another tunnel port.

## Four screens treated as one canvas

Run this in the paprika1 SSH session while keeping the same Mac tunnel on port 8766:

```sh
cd /home/pi/work/sishao
HF_HOME=/home/pi/work/sishao/.cache/huggingface mpirun -n 4 -pernode \
  -machinefile growing_mosaic/hosts/paprika \
  bash growing_mosaic/run_node.sh --four-screens --display :0.0 --control-port 8766
```

This uses Tide's existing hostfile and one process per node. It opens each node's
attached fullscreen display. Four 1920×1080 screens form one **3840×2160** canvas
with a single **4×4 grid**, sixteen tiles total. Each screen shows two rows and
two columns. Words advance once per second globally, left-to-right across the
whole wall:

```text
     paprika1       paprika2
       1  2    |    3  4
       5  6    |    7  8
     ----------+----------
       9 10    |   11 12
      13 14    |   15 16
     paprika3       paprika4
```

The default `--rank-map 0,1,2,3` maps ranks to top-left, top-right, bottom-left,
bottom-right. Reuse your Tide rank-map if its physical order is different, e.g.
`--rank-map 2,0,3,1`. Startup logs identify each host and assigned quadrant.
All four screens must have matching dimensions; a mismatch stops startup with
an explanation rather than stretching the wall.

Only rank zero (`paprika1`) owns GPT-2, image retrieval, deduplication, pacing,
controller input and credits. Other ranks create renderers only. New tile pixels
are sent when a word is displayed; normal frames exchange small UI/state packets.
All ranks use the same global tile coordinates and crop their own quarter.
Input, thinking animation and the blurred background also use that one canvas.
Closing any server window or Escape outside input editing stops the wall.

`run_node.sh` uses `~/.local/share/growing-mosaic/venv/bin/python` only on rank zero and
the existing system Python/Pygame/MPI on the other nodes. It defaults `HF_HOME`
to the project `.cache/huggingface` directory. Set `MOSAIC_PYTHON` or `HF_HOME`
to override those locations. Matching mpi4py 3.1.5 is installed in the
model environment; unrelated system packages remain isolated. To recreate that
MPI binding for this cluster, keep its build-tool constraint isolated too:

```sh
printf 'setuptools<70\n' > /tmp/mosaic-mpi-build.txt
PIP_CONSTRAINT=/tmp/mosaic-mpi-build.txt python3 -m pip \
  --python /home/pi/.local/share/growing-mosaic/venv install 'mpi4py==3.1.5'
```

For a small windowed check, add `--windowed --size 640 360 --frames 60`. For a
headless check, prefix `mpirun` with `SDL_VIDEODRIVER=dummy`. The normal one-screen
launch does not import or require MPI. An explicit `--screenshot` saves the global
canvas on rank zero and a `.rankN.png` viewport capture on each node; use a shared
directory to collect all captures in one place.

## Installing dependencies from scratch

Run these commands from the project root, keeping the adjacent
`growing_mosaic_feasibility/` folder because the application reuses its generator
and HTTP client:

```sh
python3 -m venv "$HOME/.local/share/growing-mosaic/venv"
. "$HOME/.local/share/growing-mosaic/venv/bin/activate"
python -m pip install --upgrade pip
python -m pip install --index-url https://download.pytorch.org/whl/cpu 'torch>=2.6,<3'
python -m pip install -r growing_mosaic/requirements.txt
HF_HOME="$PWD/.cache/huggingface" python -m growing_mosaic
```

Use the platform's supported CPU PyTorch wheel if the CPU index has no wheel for
your system. On Debian/Ubuntu, a missing `ensurepip` means `python3-venv` needs
installing. Alternatively, an existing pip can install into a pip-less venv:

```sh
python3 -m venv --without-pip "$HOME/.local/share/growing-mosaic/venv"
python3 -m pip --python "$HOME/.local/share/growing-mosaic/venv" install --index-url https://download.pytorch.org/whl/cpu 'torch>=2.6,<3'
python3 -m pip --python "$HOME/.local/share/growing-mosaic/venv" install -r growing_mosaic/requirements.txt
HF_HOME="$PWD/.cache/huggingface" "$HOME/.local/share/growing-mosaic/venv/bin/python" -m growing_mosaic
```

Use Python 3.10+ on Linux/macOS for the model host. On Ginger's Python 3.9 system,
`bash growing_mosaic/tools/setup_model.sh --private-python` installs a separate
Python 3.11 under `.runtime/ginger1/`; `run_node.sh` finds it automatically.
Render-only workers may keep Python 3.9 with current renderer dependencies.
See [DUAL_CLUSTER.md](DUAL_CLUSTER.md) for Ginger's MPI startup diagnostic.
All model generation runs on CPU. The initial
model download needs roughly 0.5 GiB of disk cache; a subsequent run reuses it.
`HF_HOME` selects the cache location; keep it consistent. `--local-only` requires
the model to already exist in that cache. No login is required.

## Controls

- Type into the initially focused input, then press **Enter**. Whitespace-only
  input is ignored. Backspace, Delete, arrows, Home/End, Ctrl/Cmd+A and Ctrl/Cmd+V work.
- The animated **thinking...** screen remains responsive during generation and
  initial image preparation. After it finishes, the first tile appears immediately.
- **Enter again** during thinking, initial preparation, or playback interrupts the
  session and brings back an empty input. Displayed tiles remain intact behind
  the blurred input. Escape reveals that frozen mosaic. The next prompt uses the
  same model instance; canceled words and downloads never enter the new session.
- Playback proceeds automatically. If retrieval falls behind, the mosaic holds
  until the next item is ready, then resumes one-second pacing without catching up
  in a burst or dropping words.
- At completion, the mosaic remains static. **Enter** opens a fresh input over a
  cached, genuinely blurred and dimmed snapshot. Submitting keeps that background
  until the next session is ready. **Escape** while editing restores the completed
  mosaic unchanged.
- **Escape** from the first input, playback, thinking, or completed mosaic closes
  the application. Closing the window also stops its workers.

Default generation uses `openai-community/gpt2`, temperature 1.0, top-k 50, raw
completion, and at most 512 **new** tokens. Only the model's EOS token ends it
early; punctuation does not. Reaching the cap finishes this continuation and
eventually its mosaic; it does not trigger another generation. The input tokens
are separate from the cap. GPT-2's 1024-token context leaves 512 tokens for the
prompt at the default cap; longer prompts receive a request to shorten them.
There is also a 4096-character editing bound to avoid oversized text surfaces.

All input words come first, followed by complete generated words. Internal
apostrophes and hyphens, case, and valid repeated words are retained. Numbers are
searchable. Punctuation by itself is ignored; unsupported symbol segments receive
a question-mark tile. At a safety cap, a final word without a closing separator
is conservatively discarded. If GPT-2 extends the input's final word with a
subword suffix, that suffix is represented by the original input word rather
than receiving a separate tile.

## Configuration and attribution

The developer-provided contact defaults to `sishao@ucsd.edu`. To change it:

```sh
WIKIMEDIA_CONTACT='your-contact@your-domain.org' python -m growing_mosaic
# Or: python -m growing_mosaic --contact 'your-contact@your-domain.org'
```

The client identifies itself as `GrowingMosaic/1.0 (contact)`. Change that contact
when running under a different maintainer. Requests are unauthenticated. Full
defaults are in [`config.py`](config.py): model, sampling, token cap, grid, buffer,
history, pixel/byte limits, metadata cache, request timeouts/retries, User-Agent,
blur/dimming and typography. Common options are also available through:

```sh
python -m growing_mosaic --help
python -m growing_mosaic --size 960 640 --workers 2
python -m growing_mosaic --temperature 1.0 --max-new-tokens 512
```

Each session automatically produces a UTF-8 `.jsonl` file in
`growing_mosaic/credits/` (change with `--credits-dir`). This is the exportable
credits file: copy it directly. Its first line records the prompt, generated text,
seed, model revision, EOS/cap status, word sequence and settings. Each subsequent
`displayed` line preserves the actual word, slot, time, source, author, license,
license URL and supplied attribution metadata. Fallbacks and recent-image reuse
are explicit. A final record marks completion or interruption. Prepared images
that never reached the screen do not enter the displayed credits. Files are
flushed incrementally and contain no downloaded pixels. The original prompt and
continuation are included so the session can be understood later.

## How the small pipeline works

- The main thread alone handles Pygame, state transitions, surface creation,
  tile replacement and captions.
- A single worker lazily loads and retains one model instance across sessions.
  Inference runs off the rendering thread.
- Two or three image workers share the tested Commons client, fetch up to twenty
  File-namespace candidates, and randomly try usable JPEG/PNG thumbnails. No
  contextual expansion or style filtering is applied.
- A ten-slot ordered future window includes in-flight jobs. The initial ten items
  (or the complete shorter sequence) finish before playback starts. Results that
  finish out of order wait behind their preceding words.
- The rolling ten-file history updates only after an image is actually displayed.
  A stale prefetched duplicate is reconsidered at the head of the queue. Usable
  nonrecent candidates are preferred; if all usable choices are recent, reuse is
  allowed. The sequence continues, with no word removed. History crosses sessions.
- A separate LRU cache holds at most 64 sets of search metadata. Only prepared
  tile-sized RGB bytes are buffered; there is no image download cache. The last
  128 HTTP attempt records are retained as bounded diagnostics.

Streams enforce the compressed **2,000,000-byte** bound even without a
Content-Length header. Headers are checked before reading when available. Decode
checks the independent **4,000,000-pixel** bound before loading pixels; JPEG/PNG
only. Cover/center crop preserves aspect ratio without stretching or letterboxing.
It uses one source crop and resize, avoiding huge intermediate panoramas. Tiny
images are allowed, with nearest-neighbor enlargement. Transparent PNG regions
are composited onto white. Prepared data is exactly the tile dimensions.

The default 1280×800 window has 320×200 tiles: ten prepared RGB items occupy at
most 1.83 MiB in pixels, with at most sixteen displayed tile surfaces (about
3.91 MiB for 32-bit surfaces). Decoder, model, UI and library overhead are
additional. Selected decay tiles also retain their clean RGB surface and a small
working image; this is bounded by the number of displayed slots. Slots release
overwritten surfaces and decay state. Blur is computed once when
opening the next input: downscale, Gaussian blur, dim, upscale, then cache it.
Window dimensions are rounded down to whole tiles when necessary.

Requests are globally spaced by 0.25 seconds and limited to three concurrent
operations. The reused client honors `Retry-After`, `maxlag=5`, retry budgets and
timeouts. Empty or exhausted searches, invalid images and download failures
produce a dark question-mark tile with the matching caption. On exit, the stop
event interrupts generation at a token boundary and wakes request cooldowns;
queued jobs are canceled and active workers are joined before sessions close.
A currently blocked HTTP read may take its timeout to finish. The initial
Hugging Face model acquisition/load must finish before its worker can exit.

No images are permanently downloaded. Preview frames are held only in memory.
Only the normal model cache and text
credits persist. A screenshot is saved only with the explicit `--screenshot`
option. The root Tide/Boids applications and feasibility reports remain separate.

## Focused verification

From the project root:

```sh
python -m unittest growing_mosaic.tests.test_artwork growing_mosaic.tests.test_control growing_mosaic.tests.test_interrupt_wall growing_mosaic.tests.test_input growing_mosaic.tests.test_preview growing_mosaic.tests.test_decay growing_mosaic.tests.test_audio -v
```

The eighteen artwork checks cover phrase/subword extraction, repeated words,
symbol fallbacks, portrait/landscape/square/panoramic/tiny crops, nearest-neighbor
enlargement, compressed/decoded limits, out-of-order preparation, display-time
deduplication and exhaustion reuse, cache bounds, model reuse, shutdown cooldown,
one-second timing with an empty queue, circular tile replacement, real blur,
input/edit/escape transitions and incremental credits.
Nine additional controller checks exercise real loopback sockets: live text and
submission order, fragmented/invalid packets, completed-mosaic editing/cancel,
disconnects during generation, reconnect without replay, native clipboard paste,
remote Enter interruption, and clean connection shutdown. Six cancellation/wall
checks cover stale-generation isolation, stale-image isolation, interruptible retry
waits, partial-mosaic preservation, quadrant geometry and global slot ordering.
Four multiline-input checks cover word wrapping without changing the prompt,
oversized words, caret visibility while scrolling, and matching clipped wall views.
Five preview/grid checks cover real HTTP frames and controls, bounded/invalid
commands, a 25-slot grid with centered fitted words, and full-wall capture while
preserving each rank's drawing clip. Ten memory-decay checks cover selection
frequency, onset bounds, independent progression, composite-image palette, caption/image
coupling, replacement cleanup, deterministic replay, pause/resume, blur seams,
caption shrinking, and unchanged placement pacing.
Eleven sound checks cover measured token distributions, BPE/Unicode alignment,
stereo isolation, four-slot voice stealing, envelopes/limiting, dummy playback,
and the same prompt reaching two loopback servers with notes deferred until flip.
The exported standalone controller is also smoke
tested without importing Torch, Transformers, Requests or Pillow.

The four-node fixture validates twenty global updates, wraparound, a permuted
rank map, matching viewport pixels, and a single pipeline without loading GPT-2:

```sh
mpirun -n 4 -pernode -machinefile growing_mosaic/hosts/paprika \
  python3 -m growing_mosaic.tests.mpi_wall_smoke
```

A separate MPI fixture verifies animated decay, unselected neighbors, replacement,
and matching blurred input across all four nodes:

```sh
mpirun -n 4 -pernode -machinefile growing_mosaic/hosts/paprika \
  python3 -m growing_mosaic.tests.mpi_decay_smoke
```

The 4×1 sound fixture verifies horizontal viewports and twenty sound events
committed after all four screens present:

```sh
mpirun -n 4 -pernode -machinefile growing_mosaic/hosts/paprika \
  python3 -m growing_mosaic.tests.mpi_layout_sound_smoke
```

Generate a stereo WAV from two real GPT-2 continuations without an audio device:

```sh
HF_HOME="$PWD/.cache/huggingface" "$HOME/.local/share/growing-mosaic/venv/bin/python" \
  -m growing_mosaic.tools.render_sound_demo --local-only --out /tmp/growing-mosaic-stereo.wav
```

This writes matching JSON with the actual seeds, token statistics, parameters,
levels and synthesis timing. It is an offline sound check, not a live Mac test.

A focused live check can run one short session without a long installation cycle:

```sh
python -m growing_mosaic --size 960 640 --local-only \
  --prompt 'The cat is dreaming...' --max-new-tokens 24 \
  --credits-dir /tmp/mosaic-check-credits --quit-when-done \
  --screenshot /tmp/mosaic-check.png
```

On a headless Linux host with Xvfb installed, prefix that command with
`xvfb-run -a`. The `--frames N` option limits a window-only smoke check. Normal
launches retain the completed mosaic and wait for Enter. The default artwork
remains a 512-token, one-image-per-second session.

See [`VALIDATION.md`](VALIDATION.md) for what actually ran during implementation.
The previous [feasibility findings](../growing_mosaic_feasibility/FINDINGS.md)
measured about 21.7 GPT-2 tokens/s, 957 MiB peak model-process RAM, and a successful
40-image 1 Hz buffer run on a Ryzen 5 5500U. They apply to that host and connection;
target installation hardware still needs its own check. The full feasibility
experiments were not repeated for this implementation.

## Display implementation

Generation and ordered preparation remain in `pipeline.py`, and `mosaic.py`
places fixed tiles. `wall.py` distributes updates and renders four synchronized
viewports of the same canvas. Each renderer keeps the bounded logical mosaic so
blurred input can span the screen seams; models, retrieval and credits are not
replicated. Interrupt uses a separate cancellation event for each session, keeping
the model, metadata cache, rate limiter and recent display history for the next
prompt. A currently blocked download may take its read timeout to finish, but its
result is detached immediately and cannot add a tile after interruption.
