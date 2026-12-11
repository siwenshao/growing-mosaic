# Focused implementation checks

## Ginger live diagnostic: node read failures

The user's `/tmp/growing-mosaic-mpi.RJrB6U.log` shows successful one-process
hostname launches on ginger1 and ginger2 with Open MPI 4.1.0. All four SSH checks
reached their nodes. Ginger3 failed to execute `/usr/bin/ompi_info` with
`Input/output error`, and its Python import also failed reading a file with
`OSError: [Errno 5] Input/output error`. A node filesystem/storage investigation
is required; neither the physical cause nor the earlier scanner error's exact
origin has been established. A three-node launch excluding ginger3 remains to be
tested. The four-node application has not run successfully on Ginger.

Reported render packages: ginger1 Pygame 2.6.1, Pillow 8.1.2, requests 2.32.5,
mpi4py 3.0.3; ginger2/4 Pygame 1.9.6, Pillow 8.1.2, requests 2.25.1, mpi4py
3.0.3. Ginger3's package list failed. Pygame/Pillow on the older workers need
updating for the current renderer. The attachment contained no private Python
model installation output; completion remains unverified.

## Ginger Python 3.9 and MPI startup preparation

User-provided measurements identify Ginger as 64-bit aarch64, glibc 2.31,
Python 3.9.2, and Open MPI 4.1.0. Passwordless SSH from ginger1 to the three
workers succeeds and finds `/usr/bin/orted`. MPI cannot yet launch even hostname;
hostfile bypass and Open MPI parameter-file bypass both failed with the flex
scanner error. The specific startup fault remains unknown.

The model installer now accepts `--private-python`, bootstrapping uv and a
separate Python 3.11 under `.runtime/<hostname>/`, with no system or shell-profile
changes. The launcher selects this host-specific model venv automatically;
an explicit `MOSAIC_PYTHON` still takes precedence. Deferred annotations in three
modules allow renderer imports on Python 3.9, with compatible dependencies.

Measured here on paprika's x86_64: private Python 3.9.25 and 3.11.18 downloaded;
Python 3.11 created a pip-less venv and bootstrapped pip 26.3. **52 offline tests
passed under Python 3.9.25**, covering rendering, input, caption/image decay,
interruption, preview and control. **35 focused tests passed under Python 3.12**,
including sonification. Shell syntax passed. The bounded diagnostic ran against
paprika1/2 and both one-process hostname jobs succeeded. It creates no artwork
windows and does not change ports or MPI configuration.

These are compatibility/preparation checks, not a successful Ginger installation
or MPI run. Ginger's live setup, native ARM dependency installation and physical
screens remain unverified. The earlier Garlic setup below describes a different
host; its Python 3.11 result must not be attributed to Ginger.

## Garlic installer mirror/metadata repair

The user's garlic log identified Python 3.11 on aarch64, with pip rejecting
`typing-extensions` metadata and then invalid `flit_core` metadata from inherited
piwheels indexes. The installer now disables inherited pip configuration only
within its own process, bootstraps private pip 25.3–26.x from PyPI, and uses that
private pip for every subsequent install. CPU Torch uses its explicit wheel
index; other dependencies use PyPI. MPI now uses `--build-constraint` for
`setuptools<70`, since modern pip no longer applies runtime constraints to builds.

Measured checks: private pip 26.3 bootstrapped in a temporary pip-less venv;
CPU Torch dependency resolution succeeded with Python 3.11/cp311/aarch64 target
tags, including typing_extensions 4.16.0, without consulting piwheels; mpi4py 3.1.5
successfully built from source with the new pip and isolated constraint on
paprika's x86_64/Python 3.12. Installer syntax passed and archives were refreshed.
Garlic's actual installation/runtime still requires rerunning the script there.
Neither system pip nor the running artwork environment was modified.

## Coupled decay, two physical clusters, and central Mac sound — December 2, 2026

The current behavior supersedes the earlier caption-isolation experiment below:
caption, gray backing and image now decay as one composite. Source colors,
35% selection, chronology and slot replacement remain unchanged.

- **63 focused tests passed**, plus **13 shared feasibility helper checks**.
  The eleven added sound tests cover true top-k probabilities and prompt logits,
  BPE/Unicode token alignment, stereo channel separation, exactly four voice slots
  per cluster, oldest-slot release, smooth start/stop, master gain/limiting,
  invalid parameters, dummy audio playback, and one prompt reaching two loopback
  servers with sound deferred until presentation.
- A cached real GPT-2 check generated the same 12 sampled token IDs for seed 831
  with and without statistics collection. Actual token statistics aligned with
  all displayed words. Only scalar records and one pending distribution are kept;
  full vocabulary score histories are not retained. No second model was added.
- The two-seed offline demo produced distinct continuations for `water` using
  seeds **36707249** and **1763025365**. It rendered a **16-second, 44.1 kHz stereo
  WAV**, with 32 word events. Peak was **0.10317 full scale**, and channel RMS was
  **0.02279 left / 0.02460 right**. Median synthesis time for a 512-frame block was
  **0.682 ms**, p95 **0.783 ms**, versus its **11.61 ms** playback duration. These
  measurements exclude actual Mac playback and live network/image timing.
- The four-node combined-decay fixture passed: matching viewport hashes through
  caption/image decay, blurred interruption/resume, and replacement.
- The new horizontal **4×1 MPI fixture** passed on paprika's nodes with dummy
  displays: a **2560×360** logical canvas, four matching viewports, and all
  **20 sound events** timestamped after cluster-wide presentation. No sound was
  synthesized by these render processes. This simulates garlic's layout; it is
  not a test of garlic hardware.
- The exported Mac controller started from its standalone ZIP with two server
  connections and silent dummy audio. The source-only server archive was checked
  to include the statistics helper and exclude credits, caches, photos and WAVs.
  Both archives and the setup script are ready for manual installation.

Only the Mac controller creates the stereo audio engine. A/left and B/right have
four slots each. A stolen slot releases for 35 ms before its replacement attacks
for 80 ms, so fading does not create a fifth oscillator. Server events commit
after all four display flips and stay bounded; reconnects do not replay audio.
Network/audio-buffer latency remains and the 2 Hz preview may lag the real wall.

**Not verified:** agent SSH to `pi@garlic1` failed authentication. DNS resolves
all four garlic hosts, and the garlic machinefile exists, but garlic CPU, package
availability, source sharing, physical display order and live MPI launch were
not inspected. The installer was prepared and syntax checked, not run there.
No listening test on the user's Mac or a live two-physical-cluster session was
possible here. Existing user artwork was not restarted or interrupted.

Artifacts:

- `/tmp/growing-mosaic-stereo.wav`
- `/tmp/growing-mosaic-stereo.json` (real seeds, words, token statistics, parameters)
- `/tmp/growing-mosaic-stereo-controller.png`
- `/tmp/growing-mosaic-linear-sound.png`
- `growing_mosaic/controller.zip` (Mac, Pygame + NumPy only)
- `growing_mosaic/server.zip` (source only, optional nonshared garlic deployment)
- [DUAL_CLUSTER.md](DUAL_CLUSTER.md) (complete manual setup and limits)

## Random memory decay and selective caption shrinking — December 2, 2026

- **52 focused checks passed**, including ten decay checks: seeded selection rate
  near 35%, onset before normal replacement, gradual independent progression,
  clear caption pixels, source-image-only corruption colors, replacement cleanup,
  deterministic reconstruction after skipped frames, frozen input/resume without
  an age jump, matching blur snapshots, selective font shrinking, and unchanged
  one-second word order. No network or model was needed for these checks.
- The dedicated four-node decay fixture passed with the production mix of
  Pygame/Python versions. All viewport hashes matched the full canvas at each
  decay stage, through blurred interruption/resume, and after replacement. Only
  selected image quadrants changed; replacing a selected image stopped its decay.
- The original chronological-placement MPI fixture also passed: twenty updates,
  wraparound, a permuted rank map, and four matching viewport hashes. Its decay
  selection is disabled deliberately so image-placement assertions stay isolated.
- A synthetic **3840×2160, 10×10** rendering benchmark exercised 100 displayed
  images (31 selected), one 1920×1080 viewport, and full-wall JPEG previews twice
  per second over 180 simulated frames. With cached corruption-block geometry:
  median render **2.051 ms**, p95 **33.069 ms**, maximum **59.805 ms**, and peak
  benchmark-process RAM **184.25 MiB**. This excludes MPI, GPT-2, retrieval, and
  realtime sleep; it is a short rendering measurement, not a full live-load or
  long-running installation guarantee. The slowest frames included preview work.
- Corrupt blocks now use colors sampled directly from their own image, including
  heavy fragmented cases. Captions keep their translucent gray backing. The
  normal caption size is now **96 px**; only words that do not fit shrink.
- Temporary test artifacts: `/tmp/growing-mosaic-decay-wall.png` and
  `/tmp/growing-mosaic-decay-benchmark.json`. The test image is synthetic.

No production server or physical display was stopped, restarted, or replaced.
Restart the user's four-node command to load the changes, using
`--caption-size 96` instead of the previous explicit size of 72. Existing Mac
controller and browser tunnels work unchanged. Full GPT-2/Commons feasibility
experiments were not rerun for this rendering change.

## Restored caption style and four-screen preview instructions

Captions now share one regular font, default 72 px and configurable with
`--caption-size`. A small translucent gray backing is centered with each word.
There is no per-word font resizing or outline. Overlong words retain the same
size and use an ellipsis; very small tiles uniformly cap all captions vertically.
The browser status includes the physical-screen count. The primary launch example
now uses four MPI ranks and a global 10×10 grid for 5×5 images per monitor.

All 42 focused checks passed after this change. The four-node fixture passed with
all four viewport pixel hashes matching the global canvas, including the restored
caption styling. The five preview checks also passed after adding an assertion
that full-wall preview metadata identifies four physical screens. Checks ran
headlessly and did not stop, replace, or launch the user's live artwork.

## Browser preview, configurable grid, and centered words — December 2, 2026

- All **42** focused offline checks passed, including five new checks of real
  loopback HTTP frames/controls, bounded invalid commands, a 25-slot grid,
  fitted centered words, and whole-wall preview capture with a preserved draw clip.
- A real CPU GPT-2 + Commons session ran headlessly at **1280×800**, with
  `--rows 5 --columns 5 --preview-port 18767`. HTTP controls submitted a prompt,
  interrupted generation, and started the next session. The completed session
  displayed **32 images, zero placeholders**; the first 25 words matched the input
  order, and image 26 replaced slot 1. Playback gaps were **1.000–1.033 seconds**.
- A 25-image JPEG frame was retrieved over HTTP and visually inspected. It showed
  all 25 photos with large centered words. The live driver lost its final HTTP
  connection because `--quit-when-done` closed the server immediately upon
  completion; completed status and word/slot order were independently verified
  from the credits. Normal launches retain the completed preview.
- The four-node fixture ran with the production mix of Python/Pygame versions.
  Synthetic bold initially differed between Pygame builds. Using the installed
  DejaVu Sans Bold font corrected this: all **four viewport pixel hashes matched**
  the global canvas, including text, after twenty updates and wraparound.
- CLI help exposed the grid/preview/headless options; an invalid zero-row grid was
  rejected. The full feasibility matrix was not repeated. A browser automation
  runtime was unavailable, so browser JavaScript was reviewed but not automated;
  actual HTTP transport, controls, JPEG decoding, and rendering were exercised.

Temporary live artifacts (may disappear after reboot):

- `/tmp/growing-mosaic-preview-5x5.jpg`
- `/tmp/growing-mosaic-preview-live.png`
- `/tmp/growing-mosaic-preview-state.json`
- `/tmp/growing-mosaic-preview-credits/20261202T094107Z-dcac1781.jsonl`

Executed October 29, 2026, using the existing feasibility virtual environment
and cached GPT-2 model, with Pygame 2.6.1 added. The large feasibility experiments
were not repeated.

## Automated checks

- **18 artwork tests passed:** word order and subword boundaries, repeated words,
  punctuation/symbol handling, five image shapes, cover/crop geometry, tiny-image
  pixelation, byte/pixel/format limits, ordered concurrent preparation, display-time
  deduplication and exhausted-pool reuse, bounded prefetch and metadata cache,
  single-model reuse, input/edit/cancel transitions, immediate first display,
  one-second pacing, underflow without catch-up, tile wraparound, captions,
  real blur/dimming, and credits for displayed items only.
- **13 existing offline feasibility helper tests passed** after the shared
  generator and HTTP client received optional configuration/cancellation support.
- The app and shared modules compiled successfully; `python -m growing_mosaic
  --help` and a two-frame initial-window smoke check succeeded.

## Live application session

One complete application session ran in an isolated Xvfb desktop, using real
local CPU GPT-2 and real unauthenticated Commons requests:

```sh
HF_HOME=/tmp/growing-mosaic-hf HF_HUB_DISABLE_XET=1 \
HF_HUB_DISABLE_PROGRESS_BARS=1 xvfb-run -a \
  /tmp/growing-mosaic-venv/bin/python -m growing_mosaic \
  --size 960 640 --local-only --prompt 'The cat is dreaming...' \
  --max-new-tokens 24 --credits-dir /tmp/growing-mosaic-app-credits \
  --quit-when-done --screenshot /tmp/growing-mosaic-live.png
```

Measured outcome:

- Generation stopped at the configured **24-new-token safety cap**. The production
  default remains 512; this was a short integration check, not another language
  benchmark.
- **19 display items** completed, starting `The → cat → is → dreaming`, matching
  the original input. Repeated words and case were retained.
- **18 actual images and one question-mark fallback** were displayed. The fallback
  corresponded to `Peyotty` in the generated continuation.
- The first item appeared at playback **t=0.000 s**. Subsequent recorded intervals
  ranged from **1.000 to 1.034 s**; no burst catch-up occurred.
- Nineteen updates exercised the wrap from slot 16 back to slots 1, 2 and 3.
- All eighteen displayed images had source URLs and license metadata in the
  exported credits. The file ended with `status: completed, displayed: 19`.
- The final screenshot was visually inspected for a fixed 4×4 grid, cover crops,
  bottom-right captions, sequential replacement and the fallback tile.

The initial centered input screen was inspected separately. The live mosaic
snapshot was then loaded into the renderer to inspect the new-input overlay:
actual Gaussian blur and dimming behind the centered placeholder, followed by
sharp white typed text. These overlay captures reused the completed screenshot;
they did not make further model or network calls. Enter/Escape transitions and
preserving the previous mosaic until the next prefill were tested through the
actual application state machine with offline worker fixtures.

## Shutdown check

A separate real model job was configured for 512 new tokens and interrupted
after inference began. It stopped after **6 tokens**, recorded `cancelled`, and
joined its worker in **0.041 s**. No image requests were submitted. A synthetic
600-second retry cooldown was also interrupted promptly in the offline checks.

## Tide-style controller and tunnel

The remote setup now follows Tide: a native text controller runs on the Mac,
the artwork uses the server's attached screen, and an ordinary SSH port tunnel
carries text and status messages. XQuartz forwarding is no longer the setup path.
The experimental native SDL patch/build was removed because this design does not
need it. The server retains ordinary 2D software rendering defaults.

All **25 focused tests passed**: the eighteen original artwork checks plus seven
real-loopback controller checks for text mirroring, ordered Enter submission,
fragmented/invalid packets, new-input cancellation, disconnect/reconnect without
replay, clipboard paste, and clean shutdown.

A new live test ran the server on its attached display with
`--control-port 8766 --max-new-tokens 8`, and used the actual controller connection
to type `water and dreams` one character at a time. The full text was mirrored
before Enter was sent. INPUT, THINKING and PLAYBACK states returned over the
connection. The session completed **10 images with zero fallbacks**, preserving
`water → and → dreams` as the first three items, with at least one second between
updates. Credits ended with `completed, displayed: 10`. That test used the short
8-token cap; the normal default remains 512.

The 5.4 KiB `controller.zip` archive was unpacked and smoke tested independently.
It contained only the two Python files, instructions and a Pygame requirements
file. The running extracted controller imported none of Torch, Transformers,
Requests or Pillow. The local controller window also passed a frame-limited
smoke check. These client/socket checks ran on Linux; the final native Mac window
and Mac-to-vispi-to-paprika SSH route still need the user's laptop-side run.

## Interruption and the four-screen wall

The new behavior passed **33 focused offline tests**, plus the **13 reused
feasibility helper tests**. Enter stops thinking/preparation/playback, detaches
the old session's results, and opens a new input while retaining the mosaic.
Separate per-session cancellation events prevent a new prompt from re-enabling
an old generation. Tests cover stale images, stale model results, remote Enter,
partial-mosaic credits, and canceling a long retry cooldown.

A real 512-token GPT-2 job was canceled with six tokens generated. The cancel
call returned in about **0.055 ms** (nonblocking detachment); the worker then
stopped at its token boundary. A new `dream` prompt generated eight tokens using
the **same model instance**, without setting the lifetime shutdown event.

Four-node checks ran on paprika1–paprika4 using Open MPI 4.1.6 and matching
mpi4py 3.1.5. The model virtual environment remains isolated from unrelated
system packages. An eight-frame headless check passed on all four nodes.
A deterministic twenty-tile fixture then passed global row-major order,
slot-16 wraparound and the permuted rank map `2,0,3,1`. Only rank zero created
a pipeline; other ranks loaded no model.

The live installation check used all four **1920×1080 attached displays** as one
**3840×2160 canvas** with a **single 4×4 grid**. Through the real controller socket,
Enter first interrupted thinking. A new sixteen-word input then filled all
sixteen global slots. Enter interrupted playback, and the count stayed frozen
at sixteen while the new input was shown. Escape restored the unblurred frozen
mosaic and ended this frame-limited test. All sixteen images succeeded; credits
ended with `interrupted, displayed: 16`. Measured intervals were **1.010–1.022 s**.
This check used a 24-new-token generation cap; the normal default remains 512.

Pixel comparison confirmed the image bodies matched every physical viewport.
It also exposed different bundled default fonts in Pygame 2.6.1 (model node)
and 2.5.2 (render nodes). The app now selects the common installed DejaVu Sans
font. After that correction, a mixed-environment four-node fixture verified
**all four complete viewport images matched their exact global-canvas crops**,
including captions. All 33 focused tests still passed.

New temporary artifacts are `/tmp/growing-mosaic-wall-live.png`, its
`.rankN.png` physical viewport captures on each node,
`/tmp/growing-mosaic-wall-live-credits/20261030T011958Z-950e8a23.jsonl`,
`/tmp/growing-mosaic-wall-unit.log`, `/tmp/growing-mosaic-wall-font-check.log`,
and `/tmp/growing-mosaic-wall-fixture.png`. The Mac controller archive must be
downloaded again to receive the new Enter-to-stop handler. The existing SSH
port tunnel remains unchanged.

## Artifacts and limits

Temporary artifacts from this session:

- `/tmp/growing-mosaic-input.png`
- `/tmp/growing-mosaic-live.png`
- `/tmp/growing-mosaic-overlay.png`
- `/tmp/growing-mosaic-typed.png`
- `/tmp/growing-mosaic-fullscreen.png`
- `/tmp/growing-mosaic-app-credits/20261029T234942Z-cc4db6b6.jsonl`
- `/tmp/growing-mosaic-app-tests.log`
- `/tmp/growing-mosaic-app-live.log`
- `/tmp/growing-mosaic-controller.png`
- `/tmp/growing-mosaic-tunnel-live.png`
- `/tmp/growing-mosaic-tunnel-credits/20261030T004042Z-29ee2e46.jsonl`
- `/tmp/growing-mosaic-tunnel-tests.log`

These `/tmp` files may disappear after reboot. Normal application runs save only
text credits and the model cache, unless a screenshot is explicitly requested.

The original short playback check used a virtual display, and a fullscreen
input-screen check used HDMI-A-0 at 1920×1080. Subsequent four-screen checks above
used all four real attached displays. Long-running reliability, a complete
512-token playback session, and the user's physical monitor arrangement still
need installation review. The rank map is configurable. The original feasibility
measurements remain recorded separately and were not rerun wholesale.
