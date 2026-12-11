# Growing Mosaic: Predictive Language and Fragile Memory

**Lulu Shao**

## 1. What the program does

Growing Mosaic is an interactive audiovisual artwork. A visitor enters a word or phrase on a Mac. GPT-2 continues the text, and the program turns the input and continuation into an ordered sequence of words. Each word becomes a literal Wikimedia Commons search and receives a randomly selected image from the results.

Images appear approximately once per second, filling the grid from left to right and top to bottom. Each tile has a centered word caption. When the grid fills, new images replace the oldest ones in the same order. Missing images become question-mark placeholders; repeated words stay in the sequence. Enter starts a session, and Enter again interrupts it.

The primary installation uses Paprika's four screens as one continuous 2×2 wall. The grid is configurable: a 10×10 overall grid gives 5×5 images per screen. A browser preview lets me inspect the full wall remotely.

## 2. What the artwork expresses

The project explores prediction, association and memory. Language advances in an orderly sequence, while literal image searches produce associations that may be familiar, unexpected or loosely related. The images become an unstable visual interpretation of the text.

Each arriving image has a 35% chance of being selected for memory decay. Selected tiles deteriorate at different times, speeds and strengths through pixelation, colored blocks and displaced fragments. Both image and caption decay together, using colors from the tile itself. Some neighbors remain intact while others become barely recognizable, even as new words continue arriving.

Sound expresses aspects of the prediction process. GPT-2 produces tokens: whole words or word fragments with numeric IDs. Those IDs determine pitch and waveform, selected-token probabilities influence amplitude, and uncertainty among possible next tokens controls modulation speed and depth. Higher uncertainty creates faster, stronger sound movement. These are artistic mapping choices; token IDs have no inherent musical meaning. Four active layers per cluster create a changing but bounded soundscape.

The contrast between chronological accumulation and uneven deterioration suggests how an experience can grow while parts of it lose clarity.

## 3. Tools, data sources and how the code works

**Language:** The pretrained `openai-community/gpt2` model runs locally on the main cluster computer's CPU through PyTorch and Hugging Face Transformers. Its continuation behavior suits the project's associative writing. After the initial model download, inference needs no remote text-generation service. The default uses temperature 1.0, top-k 50, and a 512-new-token safety cap; generation can also finish earlier at the end-of-text token. [GPT-2 model card](https://huggingface.co/openai-community/gpt2).

**Images:** The code uses Wikimedia Commons through the unauthenticated MediaWiki Action API. For each word, it requests up to 20 candidates and available thumbnail, source, author and license information. It downloads bounded JPEG/PNG images into memory, discourages reuse of the last ten displayed images when alternatives exist, and saves attribution metadata with each session. The pictures are retrieved rather than generated. [Search API](https://www.mediawiki.org/wiki/API:Search), [image information API](https://www.mediawiki.org/wiki/API:Imageinfo).

**Parallel computing:** Generation and downloads run in background workers so Pygame stays responsive. A ten-item prefetch window prepares upcoming images; playback waits for a delayed item instead of changing word order. MPI (Message Passing Interface) coordinates four display processes: the main process, called rank zero, manages the pipeline and distributes new tiles, state, timing and decay seeds; the other three render their screen regions. The language model itself is not distributed across the four computers.

**Control and audio:** SSH tunnels connect the Mac controller to the server. Sound events are sent after an image is displayed. A background NumPy synthesizer on the Mac produces the audio, with smooth fades, master volume and output limiting. The code supports two independent clusters from the same prompt: Paprika feeds the left channel and Ginger the right.

## 4. Development process

1. **Feasibility:** I tested GPT-2 continuations, Commons retrieval, buffering and an ordered ten-word pipeline before building the interface. Short generation ran at a median of about 21.7 tokens/second on the tested CPU, peaking around 957 MiB of process RAM. A 40-word retrieval run sustained one image/second after prefill without buffer underflows. These are measured runs, not universal performance guarantees.
2. **Prototype and cluster:** I built the single-screen Pygame pipeline, moved input to a Mac controller over SSH, added a browser preview, and extended the canvas across four screens using MPI.
3. **Visual revisions:** I made the grid configurable, enlarged and centered captions, added shrinking for long words, and improved input wrapping. Decay evolved toward source-colored pixelation and fragments, then included captions.
4. **Sound and expansion:** I reused token statistics for sound and implemented central stereo mixing. Ginger's proposed horizontal 1×4 wall remains physically unverified in the available tests because its setup encountered storage, disk-space and dependency problems. Paprika is the primary configuration.

The repository includes feasibility scripts, offline tests, measured summary data and development notes. Installation photos/video accompany the submission separately.
