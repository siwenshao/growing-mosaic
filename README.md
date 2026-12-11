# Growing Mosaic

An interactive artwork that turns a text continuation into an ordered image
mosaic, lets selected images and captions deteriorate, and translates GPT-2's
prediction statistics into electronic sound.

**Repository:** [siwenshao/growing-mosaic](https://github.com/siwenshao/growing-mosaic).

**Author:** Lulu Shao. **Primary installation:** Paprika, four screens in a 2×2
wall. A second, independent 4×1 Ginger wall is implemented in the software, but
its complete physical run remains unverified because of the recorded machine
storage and dependency problems.

## Read first

- [Project documentation](docs/PROJECT_DOCUMENTATION.md): concept, behavior,
  tools, parallel computing, and development process. Ready to copy into Google Docs.
- [Development notes](docs/DEVELOPMENT.md): stages, measurements, and known limits.
- [Detailed two-cluster guide](growing_mosaic/DUAL_CLUSTER.md): Ginger, stereo
  routing, prerequisites, and troubleshooting.
- [Code guide](docs/CODE_GUIDE.md): where each part is implemented.

## Requirements

Run commands from the repository root. Keep **both Python package folders**:
the artwork imports the tested generator and Commons client from
`growing_mosaic_feasibility`.

The cluster needs a working Open MPI installation, passwordless SSH between
nodes, matching screen dimensions, physical X11 displays, and the same source
path on all four nodes. Render nodes need Python 3.9+, Pygame 2.5+, Pillow 9.1+,
requests, and a compatible mpi4py. The model host needs Python 3.10+ or the
private-Python installer below, pip, `mpicc`, and enough disk space for Python,
CPU PyTorch and the downloaded model. The model uses no GPU. Network access is
needed for the initial model download and live Commons image searches.

Before first use, replace the Wikimedia developer contact with your own contact:

```bash
export WIKIMEDIA_CONTACT='your-contact@example.org'
bash growing_mosaic/tools/setup_model.sh
```

The script installs CPU PyTorch, Transformers and mpi4py in a private model venv,
and loads/caches GPT-2. It does not set up the render-only nodes. If the model
host's system Python is too old, use `setup_model.sh --private-python` instead;
it installs Python 3.11 under `.runtime/<hostname>/` and the launcher finds it.
For a direct pip installation, install CPU Torch first, then use a current pip
with `--build-constraint build-constraints.txt -r requirements.txt`.

## Paprika: launch the four-screen wall

In **Mac Terminal 1**, forward the controller and preview ports, then log in:

```bash
ssh -o ExitOnForwardFailure=yes \
  -L 8876:127.0.0.1:8766 -L 8877:127.0.0.1:8767 \
  -J sishao@vispi.ucsd.edu pi@paprika1
```

On **paprika1**, change to the repository folder. The existing installation uses
`/home/pi/work/sishao`; a separate clone has its own path. The commands below
assume the current directory contains `growing_mosaic/` and
`growing_mosaic_feasibility/`:

```bash
mpirun -n 4 -pernode -machinefile growing_mosaic/hosts/paprika \
  bash growing_mosaic/run_node.sh \
  --four-screens --wall-layout 2 2 --display :0.0 \
  --rows 10 --columns 10 --caption-size 96 \
  --cluster-id A --sound-events \
  --preview-port 8767 --control-port 8766
```

This makes one 10×10 image grid across the whole wall: **5×5 tiles per screen**.
Keep the terminal open; Ctrl+C stops the cluster run. Rows and columns describe
the entire wall, not each monitor. Change them to tune the grid.

## Mac: input and sound

In **Mac Terminal 2**, from a local copy of this repository:

```bash
python3 -m venv .venv-controller
.venv-controller/bin/python -m pip install -r requirements-controller.txt
.venv-controller/bin/python -m growing_mosaic.controller \
  --port 8876 --audio --volume 0.25
```

Type a prompt and press Enter. Enter again interrupts generation/playback.
The Mac synthesizes the sound; no audio hardware is required on the cluster.
Paprika alone uses the left channel. Use the volume slider or `--volume` to
adjust loudness. The optional complete-wall preview is
**http://localhost:8877**; its browser input controls that server but supplies
no browser audio.

For two clusters, forward Ginger's control port to a different Mac port and add
`--cluster-b-port PORT` to this same controller. Paprika goes left, Ginger right.
See the detailed guide before attempting the second cluster.

## Single-screen and headless checks

On a configured model host, without MPI:

```bash
bash growing_mosaic/run_node.sh --fullscreen --display :0.0 \
  --rows 5 --columns 5 --caption-size 96 \
  --preview-port 8767 --control-port 8766 --sound-events
```

To render without a physical screen:

```bash
bash growing_mosaic/run_node.sh --headless --size 1280 800 \
  --rows 5 --columns 5 --preview-port 8767 --control-port 8766
```

These are separate single-screen runs. Stop an existing run before reusing its
ports. `python -m growing_mosaic --help` lists all options.

## Tests and feasibility experiments

With the model environment's Python available, run the offline checks from here:

```bash
python -m unittest discover -s growing_mosaic/tests -p 'test_*.py'
python growing_mosaic_feasibility/check_helpers.py
```

The first command needs NumPy for the audio tests. It uses dummy displays/audio,
local test servers and fixtures; it does not require a physical wall or play
sound through the room. The original four feasibility experiments and commands
are in [their README](growing_mosaic_feasibility/README.md). A small saved numeric
summary is included in `evidence/`; large image contact sheets can be regenerated.

## Source and credits

Normal images are downloaded and prepared in memory. Sessions write image source,
author and license metadata, when provided, to `growing_mosaic/credits/*.jsonl`.
Those session files, model weights, caches, photos, recordings and generated
archives are excluded from Git. See [third-party notices](THIRD_PARTY_NOTICES.md).
Your physical-installation photos/video can be submitted separately.

