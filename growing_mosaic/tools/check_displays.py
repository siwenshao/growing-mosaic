"""Inspect display routing without opening windows or changing the running art."""
import argparse
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--display", default=":0.0")
    args = parser.parse_args()
    keys = ("DISPLAY", "SDL_VIDEODRIVER", "WAYLAND_DISPLAY", "XDG_RUNTIME_DIR", "XAUTHORITY")
    report = {"host": socket.gethostname(), "rank": os.getenv("OMPI_COMM_WORLD_RANK"),
              "shell_environment": {key: os.getenv(key) for key in keys},
              "requested_display": args.display,
              "x_sockets": [p.name for p in sorted(Path('/tmp/.X11-unix').glob('X*'))],
              "artwork_processes": []}
    for path in Path('/proc').iterdir():
        if not path.name.isdigit():
            continue
        try:
            if path.stat().st_uid != os.getuid():
                continue
            arguments = (path / 'cmdline').read_bytes().split(b'\0')
            if b'growing_mosaic' not in arguments:
                continue
            environment = dict(value.split(b'=', 1) for value in (path / 'environ').read_bytes().split(b'\0') if b'=' in value)
            report['artwork_processes'].append({"pid": int(path.name), "headless": b'--headless' in arguments,
                "launch_environment": {key: environment.get(key.encode(), b'').decode(errors='replace') for key in keys}})
        except (OSError, ValueError):
            continue
    os.environ['DISPLAY'] = args.display
    os.environ['PYGAME_HIDE_SUPPORT_PROMPT'] = '1'
    try:
        import pygame
        pygame.display.init()
        report['probe_driver'] = pygame.display.get_driver()
        report['desktop_sizes'] = pygame.display.get_desktop_sizes()
        report['pygame'] = pygame.version.ver
        pygame.display.quit()
    except Exception as exc:
        report['probe_error'] = str(exc)
    for name, arguments in (("mosaic_x_windows", ['xwininfo', '-root', '-tree']),
                            ("active_x_window", ['xprop', '-root', '_NET_ACTIVE_WINDOW'])):
        if not shutil.which(arguments[0]):
            report[name] = 'tool unavailable'
            continue
        try:
            result = subprocess.run(arguments, capture_output=True, text=True, timeout=4)
            lines = result.stdout.splitlines()
            report[name] = ([line.strip() for line in lines if 'Growing Mosaic' in line][:8]
                            if name == 'mosaic_x_windows' else result.stdout.strip())
            if result.returncode:
                report[name + '_error'] = result.stderr.strip()[:300]
        except (OSError, subprocess.TimeoutExpired) as exc:
            report[name + '_error'] = str(exc)
    print(json.dumps(report), flush=True)


if __name__ == '__main__':
    main()
