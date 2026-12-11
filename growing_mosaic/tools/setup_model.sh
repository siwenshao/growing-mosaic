#!/usr/bin/env bash
# Run once on each cluster's rank-zero host. Render-only nodes use system Python.
set -euo pipefail
project_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$project_root"
export HF_HOME="${HF_HOME:-$project_root/.cache/huggingface}"
# Keep Raspberry Pi's system/user mirror settings out of this isolated install.
export PIP_CONFIG_FILE=/dev/null
unset PIP_INDEX_URL PIP_EXTRA_INDEX_URL
echo 'Growing Mosaic setup: isolated PyPI/CPU indexes and a private current pip'
command -v mpicc >/dev/null || { echo 'MPI development tools (mpicc) are required on this host.' >&2; exit 1; }
mosaic_bootstrap_python="${MOSAIC_BOOTSTRAP_PYTHON:-python3}"
mosaic_venv="${MOSAIC_VENV:-$HOME/.local/share/growing-mosaic/venv}"
if [ "${1:-}" = --private-python ] && [ "$#" = 1 ]; then
    # Keep ARM and x86 environments separate even on a shared project mount.
    mosaic_runtime="$project_root/.runtime/$(hostname -s)"
    mkdir -p "$mosaic_runtime"
    if [ ! -x "$mosaic_runtime/bootstrap/bin/uv" ]; then
        python3 -m pip install --disable-pip-version-check --no-cache-dir \
            --index-url https://pypi.org/simple --only-binary=:all: --no-deps \
            --target "$mosaic_runtime/bootstrap" 'uv>=0.8,<1'
    fi
    export UV_PYTHON_INSTALL_DIR="$mosaic_runtime/python"
    export UV_PYTHON_INSTALL_BIN=0
    export UV_CACHE_DIR="$mosaic_runtime/cache"
    "$mosaic_runtime/bootstrap/bin/uv" --no-config python install 3.11
    mosaic_bootstrap_python="$("$mosaic_runtime/bootstrap/bin/uv" --no-config python find --managed-python 3.11)"
    mosaic_venv="${MOSAIC_VENV:-$mosaic_runtime/venv}"
elif [ "$#" != 0 ]; then
    echo 'Usage: bash growing_mosaic/tools/setup_model.sh [--private-python]' >&2
    exit 2
fi
"$mosaic_bootstrap_python" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else "Python 3.10+ is required. Rerun with --private-python, or set MOSAIC_BOOTSTRAP_PYTHON.")'
if [ ! -x "$mosaic_venv/bin/python" ]; then
    "$mosaic_bootstrap_python" -m venv --without-pip "$mosaic_venv"
fi
"$mosaic_venv/bin/python" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else "Existing model environment is too old; set MOSAIC_VENV to a new directory.")'
"$mosaic_bootstrap_python" -m pip --python "$mosaic_venv" install --no-cache-dir \
    --index-url https://pypi.org/simple --upgrade 'pip>=25.3,<27'
"$mosaic_venv/bin/python" -m pip install --no-compile \
    --index-url https://download.pytorch.org/whl/cpu 'torch>=2.6,<3'
"$mosaic_venv/bin/python" -m pip install --no-compile \
    --index-url https://pypi.org/simple -r growing_mosaic/requirements.txt
mosaic_constraint="$(mktemp)"
trap 'rm -f "$mosaic_constraint"' EXIT
printf 'setuptools<70\n' > "$mosaic_constraint"
"$mosaic_venv/bin/python" -m pip install --no-compile --index-url https://pypi.org/simple \
    --build-constraint "$mosaic_constraint" 'mpi4py==3.1.5'
"$mosaic_venv/bin/python" -m pip check
HF_HUB_DISABLE_XET=1 "$mosaic_venv/bin/python" - <<'PY'
from growing_mosaic_feasibility.test_gpt2 import Generator
model = Generator(threads=2, warmup=False)
print('CPU GPT-2 ready:', model.revision)
PY
