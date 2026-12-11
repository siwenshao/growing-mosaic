# Growing Mosaic feasibility experiments

Four independent command-line experiments for CPU GPT-2 and Wikimedia Commons.
There is no Pygame, MPI, mosaic interface, or real-time rendering here. The other
artworks in the parent directory are unchanged.

Use Python 3.10+ on Linux or macOS. The measured host and exact installed versions
are recorded in each report. These scripts use the process RAM high-water mark
from `resource` (Linux/macOS), not GPU memory. The initial model download requires
about 0.5 GiB of cache space; installation also needs space for CPU PyTorch.

## Installation

From this directory:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install --index-url https://download.pytorch.org/whl/cpu 'torch>=2.6,<3'
python -m pip install -r requirements.txt
```

Use the CPU wheel index to avoid downloading CUDA libraries. On platforms where
that index has no compatible wheel, install the platform's official CPU PyTorch
wheel, then the remaining requirements. If Debian/Ubuntu lacks `ensurepip`,
install its `python3-venv` package, or create a venv without pip and target it with
an existing pip:

```sh
python3 -m venv --without-pip .venv
python3 -m pip --python .venv install --index-url https://download.pytorch.org/whl/cpu 'torch>=2.6,<3'
python3 -m pip --python .venv install -r requirements.txt
```

In the commands below, `python` means the virtual environment's interpreter.
Model files can be kept outside the project using `HF_HOME`; keep the same value
for all model runs. `HF_HUB_DISABLE_XET=1` is optional if the download transport
causes trouble. No Hugging Face login or Wikimedia authentication is needed.

## Run the four experiments

```sh
export HF_HOME=/tmp/growing-mosaic-hf
export WIKIMEDIA_CONTACT='sishao@ucsd.edu'
python check_helpers.py
python test_gpt2.py --seed 20261029 --threads 2
python test_wikimedia.py
python test_throughput.py
python test_pipeline.py --word water --local-only
python summarize_reports.py
python verify_reports.py
```

The contact above was provided by the developer for this project. Change it when
reusing the scripts under a different maintainer. `--contact` overrides the
environment variable. The User-Agent identifies `GrowingMosaicFeasibility/0.1`,
that contact, and the requests library. Contact is mandatory; no invented contact
is sent. Run the network scripts sequentially so their shared-host concurrency
stays at most three. Use `--help` on any script for options. All scripts default
to the `reports/` directory; `--out` changes it and overwrites that experiment's
previous JSON/HTML pair.

`test_gpt2.py` runs all seven requested words, three temperatures, and five
independently seeded 100-new-token samples per combination (105 total). It then
runs one 512-new-token sample of `water` per temperature (3 more). `--samples`
and `--long-samples` allow explicitly smaller exploratory runs; those are not the
complete default experiment. A separate eight-token warmup precedes timing.
Generation uses batch size one, CPU, sampling, top-k 50, top-p 1, the EOS token,
and no repetition penalty or instruction text. The cap is the only safety stop.
The master seed and all distinct sample seeds are saved. Model load time,
warmup, resolved model commit, versions and thread count are saved too. Use
`--revision COMMIT` and the recorded versions to reproduce a run. CPU sampling
may differ between library versions or hardware even with the same seed.

`test_wikimedia.py` tests all nine fixed words and at least 20 distinct words
sampled from actual generated continuations. It requests at most 20 file search
results per term, then produces up to ten successful random selections per word.
The strict rolling ten-image history crosses word boundaries and uses file SHA-1
identity (page ID fallback). Exhaustion is recorded rather than silently allowing
duplicates. Candidate source formats outside JPEG/PNG are counted and rejected;
the actual downloaded bytes must also decode as JPEG/PNG. The report includes
literal terms, image titles, sources, authors, licenses, and the raw attribution
metadata when supplied. Search and selection seeds, selected words, failures,
and retry attempts are in JSON. Review the HTML to judge diversity artistically;
randomness is over the first twenty search results and is not uniform over Commons.

`test_throughput.py` samples 40 word occurrences from actual GPT-2 output (30–50
configurable). Repeated words are retained. It uses three workers, real requests,
and a real one-second playback clock with ordered consumption. Ten outcomes are
prefetched before the clock starts; startup time and the number that are real
images are reported. A ten-slot window bounds prepared plus in-flight items,
so refill is conservative compared with ten ready images plus three extra jobs.
At underflow, the head word waits for the next clock tick. Failed retrievals
consume explicit missing-image slots and never count as successful images.
Reports distinguish slot throughput from sustaining **real images** at 1 Hz.
API, download and total preparation median/p95 include retries and client waits;
the combined download phase includes decoding and trying alternative candidates.
Selected-thumbnail transfer and decode/prepare timings are also reported separately.
Individual HTTP attempt durations and client waits are saved. Successful-only total
preparation statistics are separate from all-outcome statistics. No search cache
is used here. The shared image history follows completion order, which can differ
from display order; the sequential pipeline separately verifies display history.
Concurrent scheduling means a seed alone cannot reproduce selection order.

`test_pipeline.py` generates a fresh 100-token continuation from `water`, takes
the first ten display items, retrieves sequentially, and embeds a generated `?`
image for every failure. It verifies input-first ordering, repeated-word positions,
and unique successful images within the ten-item sequence. Placeholder counts
are explicit: an ordered contact sheet is not proof of successful retrieval.

## Word and memory rules

Display words contain Unicode letters, with internal apostrophes and hyphens;
punctuation and numbers are not display items. Case and repeated words are kept.
At a token cap, the final alphabetic fragment without a trailing separator is
dropped conservatively, because BPE tokens do not prove word completion. At EOS
it is retained. Words are extracted from the joined prompt and continuation so
a subword suffix is not mistaken for a new word. If `water` continues as
`waterfall`, the first item still displays the requested `water`; that extended
first word is represented by the input item. Full unmodified text is preserved
in JSON for review. Word repetition is the duplicate occurrence fraction and
duplicate trigram fraction (case insensitive); token repetition uses token IDs.
These measure repetition, not semantic quality.

Downloads enforce a **2,000,000-byte** limit both from Content-Length (when
present) and while streaming. There is no minimum image resolution. Thumbnail
URLs returned by the API are preferred; original URLs are fallback only when no
thumbnail is supplied. A decode is limited to 4,000,000 pixels and 4096 pixels per
side before pixel loading. JPEG/PNG only, first frame only, resized to at most
320×240 RGB in memory. A rough decode working-memory allowance is 12 bytes per
source pixel (about 46 MiB per worker); this is an estimate, not an allocator or
OS memory limit. Measured process peak RAM captures actual high-water usage.
PNG transparency is composited against white before RGB preparation.
Prepared RGB pixels need at most 230,400 bytes per image, plus encoded PNG bytes
and library overhead. The test queue keeps bounded PNG data in memory and no
image download cache. Contact sheets embed small report images as data URLs;
they are self-contained and need no later network access. Report files are
intentional test artifacts, not a permanent image collection.

The client limits active requests to three and spaces all starts by at least
0.25 seconds by default. It sets `maxlag=5`, retries transient transport failures,
HTTP 429/500/502/503/504 and API maxlag/ratelimited/readonly responses, with at most
two retries per request by default. A shared cooldown honors numeric or HTTP-date
`Retry-After` and exponential backoff. There are connect/read timeouts and a
45-second streaming deadline. Server-requested cooldowns are not shortened.
Permanent errors, invalid formats and size violations are recorded without
retrying that URL. Requests are unauthenticated, with no changes to Wikimedia.

## Reports and interpretation

Open the HTML files directly in a browser:

- [GPT-2 text and timing](reports/gpt2.html) / [JSON](reports/gpt2.json)
- [Wikimedia contact sheet](reports/wikimedia.html) / [JSON](reports/wikimedia.json)
- [Throughput and clock trace](reports/throughput.html) / [JSON](reports/throughput.json)
- [Ordered pipeline contact sheet](reports/pipeline.html) / [JSON](reports/pipeline.json)
- [Measured findings and feasibility assessment](FINDINGS.md)
- [Compact report index](reports/summary.html) / [JSON](reports/summary.json)
- [Report coverage and invariant checks](reports/verification.html) / [JSON](reports/verification.json)

`status: measured` means an experiment ran, including recorded failures; it does
not mean the proposed architecture passed. `blocked` or `partial` reports carry
the reason and any usable measurements. Nonzero exit status signals an incomplete
experiment. GPT-2 and contact-sheet runs checkpoint results during execution.
Word-source provenance records the source report hash and sample count. If the
source was still `in_progress`, the recorded words came from that actual checkpoint;
its pool can be reconstructed from the first `source_samples` entries of the final
GPT-2 report. The word list and selection seed are saved independently.
Network quality and artistic usefulness need interpretation; a small measured
sample cannot establish long-term uptime or suitability on different hardware.

The offline helper checks exercise streaming size rejection without a length
header, early rejection with one, tiny images, invalid formats, pre-decode
dimension limits, word boundaries, duplicate history, retry budgets, Retry-After,
API maxlag, and ordered clock failure slots. They are not live network benchmarks.

Sources used to implement the client and generator:
[MediaWiki API etiquette](https://www.mediawiki.org/wiki/API:Etiquette),
[imageinfo parameters](https://www.mediawiki.org/wiki/API:Imageinfo),
[maxlag and Retry-After](https://www.mediawiki.org/wiki/Manual:Maxlag_parameter),
[Transformers generation](https://huggingface.co/docs/transformers/main_classes/text_generation).

Exact installed versions from this execution are in
[`reports/environment-lock.txt`](reports/environment-lock.txt); install torch
from the CPU index first when using that freeze file.

To remove image artifacts, delete `reports/*.html`; JSON retains attribution and
measurements but no pixel data. Delete the report directory to remove all test
artifacts. Remove the temporary `HF_HOME` cache and venv separately when finished.
