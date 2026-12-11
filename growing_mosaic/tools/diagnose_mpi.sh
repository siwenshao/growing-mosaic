#!/usr/bin/env bash
# Bounded startup checks only: no artwork windows, package installs or config edits.
set -uo pipefail
if [ "$#" = 0 ]; then
    set -- ginger1 ginger2 ginger3 ginger4
fi
for mosaic_host in "$@"; do
    if [[ ! "$mosaic_host" =~ ^[a-zA-Z0-9][a-zA-Z0-9.-]*$ ]]; then
        echo 'Use plain hostnames as arguments.' >&2
        exit 2
    fi
done
mosaic_report="$(mktemp /tmp/growing-mosaic-mpi.XXXXXX.log)" || exit 1
exec > >(tee "$mosaic_report") 2>&1
printf 'MPI startup diagnostic from %s; report: %s\n' "$(hostname)" "$mosaic_report"
for mosaic_host in "$@"; do
    printf '\nChecking %s\n' "$mosaic_host"
    timeout -k 3s 15s ssh -o BatchMode=yes -o ConnectTimeout=5 "pi@$mosaic_host" bash -s <<'REMOTE'
hostname
command -v mpirun orted
mpirun --version
ompi_info --version
python3 - <<'PY'
import importlib.metadata as metadata
import platform
import struct
import tempfile
print('Python:', platform.python_version(), platform.machine(), struct.calcsize('P') * 8, 'bits')
for name in ('pygame', 'Pillow', 'requests', 'mpi4py'):
    try:
        print(name, metadata.version(name))
    except metadata.PackageNotFoundError:
        print(name, 'MISSING')
try:
    with tempfile.TemporaryFile(dir='/tmp') as probe:
        probe.write(b'mosaic')
    print('/tmp write: OK')
except OSError as exc:
    print('/tmp write:', exc)
PY
REMOTE
    printf 'SSH check exit: %s\n' "$?"
done
mosaic_head="$1"
mosaic_worker="${2:-$1}"
for mosaic_host in "$mosaic_head" "$mosaic_worker"; do
    printf '\nOne-process MPI startup on %s\n' "$mosaic_host"
    timeout -k 5s 20s mpirun --mca plm_base_verbose 10 \
        --mca orte_base_help_aggregate 0 -n 1 --host "$mosaic_host" /bin/hostname
    printf 'MPI probe exit: %s (124 means timed out)\n' "$?"
done
printf '\nFull report: %s\n' "$mosaic_report"
