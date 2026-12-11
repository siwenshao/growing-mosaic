# Development notes and evidence

These are retrospective notes based on experiments, implementation files, test logs and installation troubleshooting. They are not a reconstructed Git commit history. The repository begins with the submission snapshot.

| Stage | Work and reason |
| --- | --- |
| Feasibility, October 29 | Tested bare-word CPU GPT-2, literal Commons retrieval, a playback buffer and a ten-word integration before building a GUI. |
| Initial artwork | Connected extraction, in-memory retrieval, placeholders, captions and chronological replacement in Pygame. Background workers kept generation and downloads off the render loop. |
| Remote access | X11/GLX/shared-memory forwarding errors led to physical server displays plus a Mac controller over SSH. Added a browser preview. |
| Multi-screen | Four MPI ranks render viewports of one canvas; root manages the pipeline and distributes tiles, state, timing and decay seeds. |
| Readability | Enlarged text, centered translucent caption backings, configurable grids, input wrapping and shrinking of individual long captions. |
| Memory decay | Selected 35% of incoming images for independently timed pixelation/corruption. Used image colors, then revised captions to decay with images. |
| Sound, December 2 | Observed token sampling statistics and added one Mac stereo engine with four fixed voice slots per cluster. |
| Second wall, December 2 | Prepared a horizontal Ginger wall and common-prompt control. The physical installation was blocked by machine problems. |
| Submission, December 10 | Organized a separate source repository and documentation; reran offline checks without disturbing the physical installation. |

## Measured feasibility

Sources: `evidence/feasibility-summary.json` and `growing_mosaic_feasibility/FINDINGS.md`. These October 29 measurements were separate experiments on an x86-64 Ryzen 5 5500U host with approximately 15 GiB RAM. They are not a simultaneous whole-wall or Ginger benchmark.

- Language: **105 samples capped at 100 new tokens**, plus **three capped at 512**. Median speeds: **21.67** and **19.83 tokens/second**. Language process peak: **957 MiB**. Seven short samples reached EOS; all three long samples reached the cap.
- At 100 tokens, mean repeated-word-trigram fractions were **11.4%, 1.8%, 0.3%** for temperatures **0.7, 1.0, 1.3**. Temperature 1.0 became an initial default, not a proven universal optimum.
- Commons: **29 test terms**, **265 successful report-image selections**, and one term with no results. Literal searches could produce surprising associations.
- Throughput: **40/40 images**, zero simulated underflows after **4.90 seconds** of prefill. Median preparation **0.413 seconds**, p95 **2.434 seconds**.
- Integration: **10/10 images** with word order and recent-image deduplication verified. Both occurrences of `the` stayed in place. A forced-failure fixture separately checked placeholders.

Large contact sheets with embedded retrieved images are omitted. Their generating scripts remain available. The bundled numeric summary contains no images.

## Implementation checks

Earlier logs include four-node headless MPI viewport/decay fixtures on Paprika and a simulated 4×1 layout. An offline stereo WAV used two actual GPT-2 continuations; this verifies synthesis calculations rather than physical Mac playback. See `VALIDATION_HISTORY.md` for historical observations.

On December 10, **63 offline application tests and 13 shared helper tests passed from the submission copy**. Logs: `evidence/offline-tests.txt` and `evidence/helper-tests.txt`. The tests use fixtures, dummy displays/audio and local servers, not a live two-wall installation. Launcher syntax and application CLI help also passed.

## Last documented Ginger condition

The December 2 user-provided diagnostics showed:

- 64-bit ARM, glibc 2.31, Python 3.9.2 and Open MPI 4.1.0.
- Successful one-process hostname jobs on ginger1 and ginger2.
- A three-node job printed ginger1/2/4, but with PMIx resource errors.
- Ginger1's 11 GiB root filesystem was **100% full**, including `/tmp`, with approximately **5.4 GiB RAM available**.
- Ginger3 had repeated `/dev/sda` read errors, read-only-filesystem messages and I/O errors reading installed programs/modules.
- Older Pygame/Pillow dependencies also required updates.

These are recorded conditions, not a fresh December 10 hardware diagnosis. A private Python installer and software support were prepared, but a completed physical Ginger run is unverified. Two-cluster software support must not be presented as a verified two-wall installation.

## Student-supplied media

Provide genuine photos/video separately: the complete Paprika wall, the Mac controller, readable captions, and intact versus decaying tiles. A recording can demonstrate audio and Enter interruption. Synthetic headless screenshots are test evidence and are not substituted for installation photos.
