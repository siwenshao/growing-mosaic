#!/usr/bin/env bash
# Use the persistent model environment only on rank zero; render nodes use their
# existing Python/Pygame/MPI installations and never load Torch.
set -euo pipefail
project_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project_root"
export HF_HOME="${HF_HOME:-$project_root/.cache/huggingface}"
if [ "${OMPI_COMM_WORLD_RANK:-0}" = 0 ]; then
    mosaic_private_python="$project_root/.runtime/$(hostname -s)/venv/bin/python"
    if [ -x "$mosaic_private_python" ]; then
        mosaic_default_python="$mosaic_private_python"
    else
        mosaic_default_python="$HOME/.local/share/growing-mosaic/venv/bin/python"
    fi
    mosaic_python="${MOSAIC_PYTHON:-$mosaic_default_python}"
    if [ ! -x "$mosaic_python" ]; then
        printf 'Missing model Python: %s\nSee growing_mosaic/README.md for installation, or set MOSAIC_PYTHON.\n' "$mosaic_python" >&2
        exit 127
    fi
    exec "$mosaic_python" -m growing_mosaic "$@"
else
    exec python3 -m growing_mosaic "$@"
fi
