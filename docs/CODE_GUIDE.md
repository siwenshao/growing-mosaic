# Code guide

| File | Responsibility |
| --- | --- |
| `growing_mosaic/main.py` | Input, thinking, playback, completion and interruption; commits sound events after presentation. |
| `config.py` | Defaults and configuration validation. |
| `gpt2_generator.py` | CPU generation wrapper, token-to-word alignment and display-word extraction. |
| `pipeline.py` | One generation worker, up to three retrieval workers and the ordered ten-item prefetch window. |
| `wikimedia_client.py` | Candidate caching, randomized selection, download preparation and recent-image checking. |
| `image_loader.py` | Bounded JPEG/PNG decode and cover/center crop. |
| `mosaic.py` | Fixed grid, chronological replacement and centered captions. |
| `decay.py` | Seeded, gradual source-colored tile/caption corruption. |
| `wall.py` | Four MPI ranks, screen viewports, state/seed distribution and presentation synchronization. |
| `control.py`, `controller.py` | Loopback control protocol and Mac input/audio controller. |
| `preview.py` | Low-rate browser preview and per-server browser controls. |
| `ui.py` | Input wrapping, cursor, typography and blurred background. |
| `sonification.py` | Maps token statistics into lightweight sound-event parameters. |
| `audio.py` | Mac stereo synthesis, four voice slots per cluster, fades, volume and limiting. |
| `growing_mosaic_feasibility/test_gpt2.py` | Shared local GPT-2 implementation and language experiment. |
| `growing_mosaic_feasibility/token_statistics.py` | Observes actual selected-token probabilities and normalized entropy. |
| `growing_mosaic_feasibility/commons.py` | Shared bounded HTTP client, API search, retries and metadata parsing. |
| `growing_mosaic/tools/` | Setup, archive packaging and cluster diagnostics. |
| `growing_mosaic/tests/` | Offline checks and separate headless MPI fixtures. |

The remaining `test_wikimedia.py`, `test_throughput.py` and `test_pipeline.py`
scripts are the original feasibility experiments. They are not required on the
Mac controller, but the two package directories must remain together on the server.

