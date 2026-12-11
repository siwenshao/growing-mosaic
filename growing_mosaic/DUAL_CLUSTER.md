# Paprika + ginger, with one stereo mixer on the Mac

Paprika is Cluster A: four screens arranged 2×2. Ginger is Cluster B: four
screens in a horizontal row. Each root host owns one local CPU GPT-2, its own
random generation seed, image retrieval, and mosaic. They receive the same
prompt but generate independently. Only the Mac synthesizes sound.

| Service | Paprika local Mac port | Ginger local Mac port |
|---|---:|---:|
| Keyboard + sound events | 8766 | 8776 |
| Browser preview | 8767 | 8777 |

The actual remote services use ports 8766/8767 on both root hosts; the Mac's
different local port numbers keep the two SSH forwards separate. Do not run SSH
tunnel commands from inside a server shell. Close old tunnel sessions before
replacing them, and stop an old artwork process with Ctrl+C before launching its
replacement. These instructions leave all launches under your terminal control.

## 1. Paprika: Mac Terminal window 1

```sh
ssh -L 8766:127.0.0.1:8766 -L 8767:127.0.0.1:8767 -J sishao@vispi.ucsd.edu pi@paprika1
```

After login, on paprika1:

```sh
cd /home/pi/work/sishao
mpirun -n 4 -pernode -machinefile growing_mosaic/hosts/paprika \
  bash growing_mosaic/run_node.sh --four-screens --wall-layout 2 2 --display :0.0 \
  --rows 10 --columns 10 --caption-size 96 --cluster-id A --sound-events \
  --preview-port 8767 --control-port 8766
```

This keeps 5×5 images per monitor (100 slots over the wall). Keep this window open.
Paprika's existing model environment and cache can be reused.

## 2. Ginger: Mac Terminal window 2

```sh
ssh -L 8776:127.0.0.1:8766 -L 8777:127.0.0.1:8767 -J sishao@vispi.ucsd.edu pi@ginger1
```

After login, check that the shared source and the renderer dependencies exist:

```sh
cd /home/pi/work/sishao
mpirun -n 4 -pernode -machinefile growing_mosaic/hosts/ginger \
  python3 -c 'import socket, pygame, mpi4py, requests, PIL; print(socket.gethostname(), pygame.version.ver)'
```

The machinefiles are included at `growing_mosaic/hosts/paprika` and
`growing_mosaic/hosts/ginger`; no Desktop examples folder is required.
If `/home/pi/work/sishao` is not shared with paprika, use the source archive
instructions below before continuing. If the MPI preflight fails, resolve its
SSH/dependency error first; the model installer only sets up the rank-zero host.

Ginger currently has Python 3.9.2. Run this once on ginger1 to install a private
Python 3.11 model environment and acquire/reuse GPT-2:

```sh
bash growing_mosaic/tools/setup_model.sh --private-python
```

With `--private-python`, uv and Python 3.11 are stored under the project
`.runtime/ginger1/` folder, and the launcher automatically chooses its `venv`.
System Python, the shared home folder and shell startup files are not modified.
Render workers can continue using Python 3.9 with their renderer dependencies
(Pygame 2.5+, Pillow 9.1+, requests, mpi4py); they never load Torch.
Without the flag, the installer uses `~/.local/share/growing-mosaic/venv` and
requires an existing Python 3.10+. Both modes install CPU PyTorch, Transformers,
and mpi4py 3.1.5. They require pip and MPI development tools
(`mpicc`), and an available CPU PyTorch wheel for this machine's architecture.
The model cache defaults to the project `.cache/huggingface` directory. If the
project mount is shared, the existing cached weights can be reused without a new
model download. Never expose unrelated system packages in the model environment.

The installer bootstraps its own pip (25.3+) and uses explicit PyPI/CPU indexes,
bypassing inherited `piwheels` mirror configuration for this script only. This
avoids stale mirror metadata errors such as inconsistent `typing-extensions` or
`flit_core` names. It does not change system pip or the machine's pip configuration.
If an earlier install failed with those errors, rerun the updated script; the
existing environment and model cache can be reused. MPI's older build tools are
constrained only inside its isolated build environment.

Then launch ginger's 1×4 wall:

```sh
mpirun -n 4 -pernode -machinefile growing_mosaic/hosts/ginger \
  bash growing_mosaic/run_node.sh --four-screens --wall-layout 4 1 --display :0.0 \
  --rows 5 --columns 20 --caption-size 96 --cluster-id B --sound-events \
  --preview-port 8767 --control-port 8766
```

The global 5×20 grid gives 5×5 images per monitor. `--wall-layout` is **columns,
rows**; `--rows`/`--columns` describe the entire image grid. `--rank-map 0,1,2,3`
orders ginger's monitors left to right. Change it if physical cabling differs.
All screens within a cluster must have matching dimensions.

Keep this SSH window open too. Neither cluster needs audio hardware.

## 3. Mac Terminal window 3: update the controller

These commands run on the Mac, not inside either SSH session:

```sh
scp -J sishao@vispi.ucsd.edu pi@paprika1:/home/pi/work/sishao/growing_mosaic/controller.zip ~/Downloads/
mkdir -p ~/GrowingMosaic
unzip -o ~/Downloads/controller.zip -d ~/GrowingMosaic
```

If this is the first controller installation:

```sh
python3 -m venv ~/GrowingMosaic/.venv
```

Install/update its small local dependencies, then launch:

```sh
~/GrowingMosaic/.venv/bin/python -m pip install -r ~/GrowingMosaic/requirements.txt
~/GrowingMosaic/.venv/bin/python ~/GrowingMosaic/growing_mosaic_controller.py \
  --port 8766 --cluster-b-port 8776 --audio --volume 0.25
```

Both connections must be ready before submitting. Type one prompt and press
Enter: it is submitted to both servers. Each keeps its own generation and one-word-
per-second image clock. Enter again stops both. A slow search holds only its own
cluster and introduces no sound until its corresponding image really appears.
The Mac mixer routes **A exclusively left, B exclusively right**. Use the master
volume slider at the bottom right; initial volume is also configurable with
`--volume 0..1`. Output uses the Mac's selected audio device, optionally overridden
with `--audio-device NAME`. The server flag `--sound-events` is required for audio.

Closing the Mac window fades its sound out and leaves the servers running.
Disconnecting one cluster fades that cluster's channel. Reconnection does not
replay old submissions or cached sound events. For a paprika-only test, omit
`--cluster-b-port 8776`; only the left channel is used. Omit `--audio` for silent
keyboard control.

Open either preview on the Mac:

- Paprika: http://localhost:8767
- Ginger: http://localhost:8777

The Mac controller is the common input for both clusters. Each browser page's
own input controls only that page's server, so use the Mac window for paired runs.

## Sound mapping and bounded mixing

Generated token probabilities and entropy are observed from the same GPT-2
generation, with its actual temperature/top-k sampling distribution. Prompt tokens
after the first have conditional probabilities from that generation's first
forward pass. The first context token has no preceding distribution, so its
probability remains null and its sound uses neutral defaults. No probability is
invented. Word statistics include all overlapping original BPE tokens, including
tokens splitting Unicode characters.

| Token information | Sound parameter |
|---|---|
| Weighted token-ID sum | Log-spaced frequency, 55–1661 Hz; waveform choice |
| Mean available token probability | Amplitude, 0.04–0.14 before master volume |
| Normalized sampling entropy | Modulation rate, 0.15–6 Hz; depth, 0.1–2 radians |

Only small parameter events travel to the Mac. No PCM is sent by the servers and
no synthesis runs on render nodes. There is one stereo PCM engine with exactly
four voice slots per cluster. On a fifth word, the oldest slot fades out over
35 ms before its replacement starts an 80 ms attack; there is never a fifth
oscillator/release tail. Layers sustain until replaced or stopped. Stop uses a
250 ms release. Waveforms are sine and limited-harmonic triangle/saw/square.
Smoothed master gain and a final tanh limiter bound both output channels below
0.85 full scale.

Events are committed only after a display flip; MPI additionally waits for all
screens in that cluster to present. Thus image-retrieval delays never advance the
sound ahead of the image. SSH/network latency and the Mac's short PCM queue still
add delay; this is not hardware-clock audiovisual synchronization. The default
512-frame blocks at 44.1 kHz are about 11.6 ms, with at most one queued block.
Queues are bounded and stale server-queued events are discarded.
The browser previews refresh at 2 Hz and can therefore appear behind the live
wall/audio; the actual cluster display is the sound event's timing source.

Caption and image now decay as **one composite**, including the gray backing.
Chronological placement, 35% selection, source-image colors, and replacement
cleanup are unchanged. The stored word remains intact in metadata and sound
events even while its visual caption fragments.

## If ginger does not share the source folder

`server.zip` contains only the Python source, requirements, and instructions for
both packages; it includes no model cache, credits, photos, or test reports.
From a Mac Terminal:

```sh
scp -J sishao@vispi.ucsd.edu pi@paprika1:/home/pi/work/sishao/growing_mosaic/server.zip ~/Downloads/growing-mosaic-server.zip
scp -J sishao@vispi.ucsd.edu ~/Downloads/growing-mosaic-server.zip pi@ginger1:/tmp/growing-mosaic-server.zip
```

Inside the ginger1 SSH session:

```sh
mkdir -p /home/pi/work/sishao
cd /home/pi/work/sishao
unzip -o /tmp/growing-mosaic-server.zip
```

Then run the preflight, installer, and ginger launch above. The source folder must
also be available at that same path on ginger2–4, as for any MPI artwork.

## Ginger MPI fails before Python starts

The user's checks confirmed 64-bit aarch64, glibc 2.31, Python 3.9.2 and Open MPI
4.1.0. Passwordless SSH from ginger1 to ginger2–4 works, and each worker has
`/usr/bin/orted`. However, even `/bin/hostname` fails under MPI with
`input in flex scanner failed`. Using a host list instead of a hostfile and
bypassing Open MPI parameter files did not resolve it. The exact failing
component/file was initially unknown; installing Python does not repair this failure.

The subsequent diagnostic found **Input/output error on ginger3**, both when
executing `/usr/bin/ompi_info` and when Python read an imported module. One-process
MPI hostname jobs on ginger1 and ginger2 both succeeded. This makes ginger3 a
likely blocker for the four-node launch; the exact storage/filesystem fault and
its connection to the earlier scanner error still need confirmation.

On ginger1, test the three other nodes together:

```sh
mpirun -n 3 -pernode --host ginger1,ginger2,ginger4 /bin/hostname
```

Collect kernel messages from ginger3 without changing its configuration:

```sh
ssh pi@ginger3 'dmesg --ctime | tail -n 40'
```

If kernel-log access is denied, provide the diagnostic's I/O errors to the cluster
maintainer. Ginger3 needs investigation before relying on a four-screen run.
The user's package listing also shows Pygame 1.9.6 on ginger2/4 and Pillow 8.1.2
on ginger1/2/4, below this app's renderer requirements; these need private
environment updates after node health is addressed. No private model installer
output was included in that diagnostic report, so its completion is unknown.

On ginger1, collect the startup evidence with:

```sh
bash growing_mosaic/tools/diagnose_mpi.sh
```

This records versions, dependencies, temporary-directory writability, and bounded
one-process launches locally and on ginger2. It saves a report under `/tmp` and
enables Open MPI's recommended `plm_base_verbose=10` startup logging. It does not
start the artwork or alter the MPI installation. Send the output/report before
changing MPI system configuration.

## VS Code login succeeds but server installation is denied

A log showing successful SSH authentication followed by
`mkdir: cannot create directory /home/pi/.vscode-server: Permission denied`
means the editor could not install its remote helper in the default home folder.
A normal terminal SSH connection still works. Use a separate writable helper
folder rather than changing permissions on the shared account's home directory.

In a Mac Terminal, log into ginger1:

```sh
ssh -J sishao@vispi.ucsd.edu pi@ginger1
```

After login, on ginger1:

```sh
mkdir -p /tmp/sishao-vscode-ginger1
```

On the Mac, open **Preferences: Open User Settings (JSON)** in VS Code and add
this property inside the existing outer braces, preserving other settings:

```json
"remote.SSH.serverInstallPath": {
  "ginger1": "/tmp/sishao-vscode-ginger1"
}
```

Merge the `ginger1` entry into that map if it already exists. Reconnect with
**Remote-SSH: Connect to Host… → ginger1**. This temporary directory holds VS
Code's helper and may be recreated after a reboot; keep project source in its
normal work folder. This workaround is prepared from the user's log, not a
remotely verified permission change. The shared account's login explicitly says
not to use sudo.

## If the processes start but physical screens do not change

Startup size messages alone do not prove the selected display backend/session
is visible on HDMI. Keep the artwork running. From another shell on ginger1:

```sh
cd /home/pi/work/sishao
mpirun -n 4 -pernode -machinefile growing_mosaic/hosts/ginger \\
  bash growing_mosaic/tools/check_displays.sh --display :0.0
```

This opens no windows and does not change the artwork. It reports each node's
SDL backend, available X sockets, selected display/environment, existing Growing
Mosaic X windows, and the active X window ID. A `dummy`/`offscreen` backend,
missing Mosaic windows, another active window, or a wrong X display requires
different fixes; inspect this output before changing launch flags. In a 4×1
layout the centered initial input spans screens 2 and 3, while outer screens
remain blank until images arrive.

## What was accessible during development

Ginger host names resolve. The machinefiles are now included in the project;
the Desktop examples hostfile was found only on paprika. Agent-side SSH to `pi@ginger1` was rejected for authentication, so ginger's
CPU, Python environment, shared mount, MPI launch, and physical monitor order
have not been verified here. The 4×1 layout can be tested on paprika's nodes with
dummy displays, and stereo synthesis can be tested silently/offline. Actual
listening on the Mac and the full cross-cluster installation require your login.
