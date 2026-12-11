# Growing Mosaic — measured feasibility findings

Executed October 29, 2026. All four experiments ran to completion. The saved
reports contain actual model outputs and live unauthenticated Commons requests.
No Pygame, mosaic interface, MPI, or rendering was implemented.

Measured host: AMD Ryzen 5 5500U, x86-64, 12 logical CPUs, about 15 GiB physical
RAM, Python 3.12.3. GPT-2 used two CPU threads and batch size one. Installed
versions included CPU PyTorch 2.15.0+cpu, Transformers 4.57.6, Pillow 12.3.0,
requests 2.34.2 and psutil 7.2.2. The resolved model commit was
`607a30d783dfa663caf39e06633721c8d4cfcd7e`.

| Experiment | Measured result | Peak process RAM |
| --- | --- | --- |
| GPT-2 | 105 short samples + 3 long samples | 957 MiB |
| Commons contact sheet | 29 terms, 265 successful report images | 277 MiB |
| Network/buffer | 40/40 images; no playback underflows | 50 MiB |
| Ordered integration | 10/10 images; word order and image deduplication verified | 908 MiB |

The contact-sheet memory includes building a large self-contained HTML artifact.
The buffer experiment better represents image preparation without the model or
report-image accumulation. These are separate process peaks, not a simultaneous
whole-system measurement.

1. **GPT-2 offers usable artistic material, with repetition and drift.** This is
   a qualitative judgment from the saved continuations, not an automated quality
   score. The words led into descriptions, invented stories, technical prose,
   names, and abrupt associations. For example, `dream` continued into reflections
   on stories and interpretation; `love` into an invented karaoke festival.
   The low-temperature `water` samples sometimes looped familiar phrases.
   Mean duplicate word-trigram fractions for the 100-token runs were 11.4% at
   temperature 0.7, 1.8% at 1.0, and 0.3% at 1.3. Temperature 1.0 is a reasonable
   starting choice for further artistic evaluation; 1.3 increases unpredictability.
   These small samples do not establish an optimal temperature.

2. **Literal Commons searches produced varied, sometimes surprising images.**
   All nine specified terms and twenty sampled GPT-2 words were searched, with
   up to twenty candidates each. Examples included water reflections, Andromeda
   images for `and`, baseball imagery for `of`, and a cloud photograph for
   `xyzabc`. The generated word `pemutils` had no results. There were 61 rejected
   candidate formats, two selection stops from strict deduplication exhaustion,
   and one stop from missing results. The final sheets contain 265 successful
   selections across 28 terms with images; selections across distant terms can
   repeat after leaving the rolling history. Diversity is a visual judgment and
   is constrained by Commons ranking: `running`, for example, returned several
   photographs of the same event. Random selection over twenty ranked results
   does not sample Commons uniformly or ensure semantic relevance.

3. **One real image per second was feasible with the ten-item buffer in the
   measured 40-word run.** All forty words retrieved images, with zero underflow
   ticks and a 4.90-second initial prefill. API search latency, including client
   waits, was 0.018 s median / 1.333 s p95. Selected-thumbnail download time was
   0.348 s / 1.130 s; decode and preparation added 0.014 s / 0.021 s. Total image
   preparation was 0.413 s / 2.434 s, with a 4.128-second maximum. Three workers
   and prefetching absorbed the latency tail. After prefill, in-flight work counted
   toward the ten slots, making this conservative relative to ten ready images
   plus extra in-flight jobs. Playback was a real one-second clock simulation
   without rendering. This supports feasibility on this connection, not an uptime
   guarantee under other network conditions.

4. **This host supports local CPU GPT-2 comfortably in these tests.** The median
   generation speed was 21.67 tokens/s for short samples and 19.83 tokens/s for
   long samples. A capped 100-token sample typically took 4.61–4.62 seconds;
   512-token samples took 25.75–25.85 seconds. Peak process RAM remained below
   1 GiB. Model/tokenizer acquisition and loading took 7.05 seconds in this run,
   with warmup measured separately. This directly supports using this host for
   buffered generation. Target display nodes and other hardware need their own
   benchmark before assigning generation to them.

5. **Keep generation and network preparation ahead of playback.** Only 7 of 105
   short samples stopped at EOS; all three long samples hit the safety limit.
   Explicit token caps and complete-word boundaries are necessary. The 512-token
   temperature-0.7 sample repeated 46.0% of its word trigrams, so longer generation
   is not automatically better material. Generate bounded chunks ahead of time,
   feed words to asynchronous retrieval, and retain the ten-image buffer. Keep
   the rolling deduplication policy explicit when candidate pools are small, and
   use placeholders for missing images or exhausted pools. Preserve attribution
   through the eventual display pipeline. The measured results do not require a
   replacement for GPT-2 or Commons before proceeding to a small prototype.

The ordered integration sequence was:

`water → and → at → the → time → the → city → had → a → total`

Both `the` occurrences stayed in position and received different images. All ten
successful image identities were distinct. No live placeholder was needed in
this sequence. The generated question-mark fallback was exercised separately by
an offline test that forced missing results and retained repeated words.

Across the final three live network reports, all 394 HTTP attempts returned 200;
there were no rate-limit responses or retries. Retry-After handling, backoff,
maxlag, retry exhaustion, oversized streams, invalid images, and queue underflow
were verified using synthetic offline cases, rather than claimed as observed
live behavior. Thirteen helper tests and sixteen saved-report checks passed.

The throughput measurement was a repeat live run, and upstream caches may have
been warm; the client used no search or image cache. Parts of the CPU generation
run overlapped separate network-only experiments, so these are practical session
measurements rather than isolated laboratory benchmarks. Forty playback items
and three long generations are limited evidence for sustained operation.
Wikimedia and throughput word lists came from actual GPT-2 checkpoints containing
105 and 91 samples respectively; provenance and final-report reproduction were
verified. Bounds on image decode working memory are estimates backed by pixel
limits; the process RAM measurements are the observed values.

Start with the [report index](reports/summary.html), then inspect the
[language output](reports/gpt2.html), [Commons contact sheet](reports/wikimedia.html),
[clock trace](reports/throughput.html), and [ordered sequence](reports/pipeline.html).
See [README.md](README.md) for installation and reproduction commands.
