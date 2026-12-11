#!/usr/bin/env bash
# Read-only probe using the same per-rank Python selection as the artwork.
set -euo pipefail
project_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$project_root"
if [ "${OMPI_COMM_WORLD_RANK:-0}" = 0 ]; then
    mosaic_python="${MOSAIC_PYTHON:-$HOME/.local/share/growing-mosaic/venv/bin/python}"
else
    mosaic_python=python3
fi
exec "$mosaic_python" -m growing_mosaic.tools.check_displays "$@"
