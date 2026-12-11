"""Export actual two-seed GPT-2 statistics as a stereo WAV without speakers."""
import argparse
import json
from pathlib import Path
import threading
import time
import wave

import numpy as np

from growing_mosaic.audio import StereoSynth
from growing_mosaic.config import Config
from growing_mosaic.gpt2_generator import Language
from growing_mosaic.sonification import sound_parameters


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prompt", default="water")
    parser.add_argument("--tokens", type=int, default=24)
    parser.add_argument("--seconds", type=int, default=16)
    parser.add_argument("--out", type=Path, default=Path("/tmp/growing-mosaic-stereo.wav"))
    parser.add_argument("--local-only", action="store_true")
    args = parser.parse_args()
    config = Config(sound_events=True, max_new_tokens=args.tokens, local_only=args.local_only)
    config.validate()
    if args.seconds < 1:
        parser.error("seconds must be positive")
    language = Language(config)
    generations = [language.generate(args.prompt, threading.Event()) for _ in range(2)]
    events, summaries = [], []
    for cluster, result in enumerate(generations):
        words = []
        for index, word in enumerate(result["words"]):
            parameters = sound_parameters(word)
            words.append({"text": word.text, "tokens": word.tokens, "sound": parameters})
            at = index + cluster * .2
            if parameters is not None and at < args.seconds - .3:
                events.append((at, cluster, parameters))
        summaries.append({key: result[key] for key in ("seed", "full_text", "generated_tokens", "generation_seconds")})
        summaries[-1]["words"] = words
    events.sort(key=lambda event: event[0])
    synth = StereoSynth(volume=.25)
    sample_rate, offset, next_event, peak = synth.sample_rate, 0, 0, 0.0
    total = sample_rate * args.seconds
    energy = np.zeros(2)
    timings = []
    args.out.parent.mkdir(parents=True, exist_ok=True)
    stopped = False
    with wave.open(str(args.out), "wb") as output:
        output.setparams((2, 2, sample_rate, 0, "NONE", "not compressed"))
        while offset < total:
            at = offset / sample_rate
            while next_event < len(events) and events[next_event][0] <= at:
                _, cluster, parameters = events[next_event]
                synth.note(cluster, parameters)
                next_event += 1
            if at >= args.seconds - .3 and not stopped:
                synth.stop()
                stopped = True
            count = min(512, total - offset)
            start = time.perf_counter()
            samples = synth.render(count)
            timings.append((time.perf_counter() - start) * 1000)
            peak = max(peak, float(np.max(np.abs(samples))))
            energy += np.sum(samples.astype(np.float64)**2, axis=0)
            output.writeframes((samples * 32767).astype("<i2").tobytes())
            offset += count
    report = {"prompt": args.prompt, "generations": summaries, "sound_events": len(events),
              "sample_rate": sample_rate, "seconds": args.seconds, "peak": peak,
              "channel_rms": np.sqrt(energy / total).tolist(),
              "median_512_frame_synthesis_ms": float(np.median(timings)),
              "p95_512_frame_synthesis_ms": float(np.percentile(timings, 95)),
              "scope": "Offline stereo synthesis from real GPT-2 statistics; not a live image or Mac playback test"}
    args.out.with_suffix(".json").write_text(json.dumps(report, indent=2))
    print(json.dumps({key: value for key, value in report.items() if key != "generations"}, indent=2))
    print(args.out)


if __name__ == "__main__":
    main()
