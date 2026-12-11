# Growing Mosaic — Mac controller and stereo sound

This native Pygame window sends one prompt to one or two physical cluster servers.
With audio enabled it also runs the one central stereo mixer: paprika/A left,
ginger/B right. The Mac needs only Pygame and NumPy; GPT-2 and Wikimedia retrieval
stay on each cluster's root. XQuartz and server audio hardware are not needed.

**Use [DUAL_CLUSTER.md](DUAL_CLUSTER.md) for the full two-cluster setup**, including
both SSH tunnels, each server's MPI launch, ginger installation/preflight, and
browser previews.

From this unpacked folder in a **Mac Terminal**, install/update dependencies:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

With paprika forwarded to local port 8766 and ginger to local port 8776, launch:

```sh
.venv/bin/python growing_mosaic_controller.py --port 8766 --cluster-b-port 8776 --audio --volume 0.25
```

Both connections must be ready before a paired submission. Type or Cmd+V and
press Enter to start both. Enter again stops both. The master volume slider is
at the bottom right. The initial gain is configurable with `--volume 0..1`;
`--audio-device NAME` optionally selects the Mac's SDL output device. Each server
must be launched with `--sound-events` to supply token-driven sound parameters.

For silent paprika-only control with the existing port-8766 tunnel:

```sh
.venv/bin/python growing_mosaic_controller.py --port 8766
```

Add `--audio` for a left-channel-only sound check. Close the window to end local
sound; server artworks continue. Reconnecting does not replay old submissions or
sound events. Optional `--size 960 640` controls this local window.

The browser previews are http://localhost:8767 (paprika) and
http://localhost:8777 (ginger), when their corresponding tunnels are open. Use
this Mac controller for common prompts; each browser's own input controls only
its own server. Image and caption decay together on selected tiles.
