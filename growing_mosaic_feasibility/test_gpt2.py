#!/usr/bin/env python3
"""Experiment 1: unadorned word continuations using local CPU GPT-2."""
from __future__ import annotations

import argparse
import random
import secrets
import time
from pathlib import Path

if __package__:
    from .common import (display_words, environment, esc, peak_ram_mib, repetition,
                         stats, table, words, write_report)
else:
    from common import (display_words, environment, esc, peak_ram_mib, repetition,
                        stats, table, words, write_report)

PROMPTS = ["water", "dream", "the", "love", "computer", "banana", "nothing"]


class Generator:
    def __init__(self, threads=2, local_only=False, revision="main", *,
                 model_name="openai-community/gpt2", top_k=50, warmup=True):
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer
        self.torch = torch
        self.top_k = top_k
        torch.set_num_threads(threads)
        start = time.perf_counter()
        self.tokenizer = AutoTokenizer.from_pretrained(
            model_name, revision=revision, local_files_only=local_only)
        self.model = AutoModelForCausalLM.from_pretrained(
            model_name, revision=revision, local_files_only=local_only,
            use_safetensors=True).to("cpu").eval()
        self.load_seconds = time.perf_counter() - start
        self.revision = self.model.config._commit_hash
        # Separate warmup from timed generations; record it rather than hiding it.
        start = time.perf_counter()
        if warmup:
            self.generate("water", 8, 1.0, 0)
        self.warmup_seconds = time.perf_counter() - start

    def generate(self, prompt: str, cap: int, temperature: float, seed: int,
                 stop_event=None, *, collect_statistics=False) -> dict:
        torch = self.torch
        torch.manual_seed(seed)
        inputs = self.tokenizer(prompt, return_tensors="pt")
        if inputs.input_ids.shape[1] + cap > self.model.config.n_positions:
            raise ValueError("Please try a shorter prompt; it exceeds the model's available context.")
        options = {}
        observer, hook = None, None
        if collect_statistics:
            if __package__:
                from .token_statistics import TokenStatistics
            else:
                from token_statistics import TokenStatistics
            observer = TokenStatistics(torch, inputs.input_ids[0].tolist(), temperature, self.top_k)
            options["logits_processor"] = [observer]
            options["logits_to_keep"] = 0
            hook = self.model.register_forward_hook(observer.observe_prompt)
        if stop_event is not None:
            from transformers import StoppingCriteria, StoppingCriteriaList
            class Cancelled(StoppingCriteria):
                def __call__(self, input_ids, scores, **kwargs):
                    return stop_event.is_set()
            options["stopping_criteria"] = StoppingCriteriaList([Cancelled()])
        start = time.perf_counter()
        try:
            with torch.inference_mode():
                output = self.model.generate(
                    **inputs, do_sample=True, top_k=self.top_k, top_p=1.0, temperature=temperature,
                    max_new_tokens=cap, pad_token_id=self.tokenizer.eos_token_id,
                    eos_token_id=self.tokenizer.eos_token_id, use_cache=True, **options)
        finally:
            if hook is not None:
                hook.remove()
        duration = time.perf_counter() - start
        tokens = output[0, inputs.input_ids.shape[1]:].tolist()
        eos = bool(tokens and tokens[-1] == self.tokenizer.eos_token_id)
        text = self.tokenizer.decode(output[0], skip_special_tokens=True, clean_up_tokenization_spaces=False)
        continuation = self.tokenizer.decode(tokens, skip_special_tokens=True, clean_up_tokenization_spaces=False)
        # Extract from the joined text, so a BPE suffix is never treated as a word.
        full_words = words(text, truncated=not eos)
        continued_words = full_words[1:]
        statistics = observer.finish(tokens) if observer is not None else []
        return {"prompt": prompt, "seed": seed, "temperature": temperature,
                "token_statistics": statistics,
                "top_k": self.top_k, "top_p": 1.0, "do_sample": True,
                "max_new_tokens": cap, "generated_tokens": len(tokens),
                "new_token_ids": tokens, "stop_reason": "eos" if eos else (
                    "cancelled" if len(tokens) < cap and stop_event is not None and stop_event.is_set() else "safety_limit"),
                "full_text": text, "generated_text": continuation,
                "extracted_words": full_words, "continuation_words": continued_words,
                "display_words": display_words(prompt, text, not eos),
                "generation_seconds": duration, "tokens_per_second": len(tokens) / duration,
                "word_repetition": repetition(continued_words),
                "token_repetition": repetition(tokens), "peak_process_ram_mib": peak_ram_mib()}


def gpt_summary(samples):
    result = []
    for cap in sorted({s["max_new_tokens"] for s in samples}):
        for temp in sorted({s["temperature"] for s in samples}):
            group = [s for s in samples if s["max_new_tokens"] == cap and s["temperature"] == temp]
            if group:
                result.append({"cap": cap, "temperature": temp, "samples": len(group),
                               "EOS": sum(s["stop_reason"] == "eos" for s in group),
                               "median tokens/s": round(stats(s["tokens_per_second"] for s in group)["median"], 2),
                               "median seconds": round(stats(s["generation_seconds"] for s in group)["median"], 2),
                               "mean repeated words": round(sum(s["word_repetition"]["duplicate_fraction"] for s in group) / len(group), 3),
                               "mean repeated trigrams": round(sum(s["word_repetition"]["repeated_trigram_fraction"] for s in group) / len(group), 3)})
    return result


def report(data, out):
    body = "<p>CPU, batch size 1, literal input words; load and warmup excluded from generation timing.</p>"
    body += table(gpt_summary(data["samples"]))
    for s in data["samples"]:
        body += (f'<h2>{esc(s["prompt"])} — T={s["temperature"]}, cap={s["max_new_tokens"]}, '
                 f'seed={s["seed"]}</h2><p>{s["generation_seconds"]:.3f}s; '
                 f'{s["tokens_per_second"]:.2f} tokens/s; {s["stop_reason"]}</p>'
                 f'<pre>{esc(s["full_text"])}</pre><p>Words: {esc(s["extracted_words"])}</p>')
    write_report(out, "gpt2", data, body)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", default="reports")
    p.add_argument("--samples", type=int, default=5, help="Per word per temperature at 100 new tokens")
    p.add_argument("--long-samples", type=int, default=1, help="Per temperature for water at 512 new tokens")
    p.add_argument("--threads", type=int, default=2)
    p.add_argument("--seed", type=int, default=None, help="Master seed; sample seeds remain independent")
    p.add_argument("--local-only", action="store_true")
    p.add_argument("--revision", default="main", help="Use a commit hash to reproduce model weights")
    args = p.parse_args()
    if min(args.samples, args.threads) < 1 or args.long_samples < 0:
        p.error("samples/threads must be positive; long-samples must be nonnegative")
    seed = args.seed if args.seed is not None else secrets.randbits(63)
    data = {"status": "in_progress", "environment": environment(), "config": vars(args),
            "master_seed": seed, "model": "openai-community/gpt2", "samples": []}
    rng = random.Random(seed)
    jobs = [(word, 100, t) for word in PROMPTS for t in (.7, 1.0, 1.3) for _ in range(args.samples)]
    jobs += [("water", 512, t) for t in (.7, 1.0, 1.3) for _ in range(args.long_samples)]
    seeds = rng.sample(range(1, 2**31), len(jobs))
    data["planned_samples"] = len(jobs)
    try:
        generator = Generator(args.threads, args.local_only, args.revision)
        data.update(model_revision=generator.revision, load_seconds=generator.load_seconds,
                    warmup_seconds=generator.warmup_seconds)
        for (word, cap, temp), sample_seed in zip(jobs, seeds):
            sample = generator.generate(word, cap, temp, sample_seed)
            data["samples"].append(sample)
            print(f'{len(data["samples"])}/{len(jobs)} {word} T={temp} cap={cap}: '
                  f'{sample["tokens_per_second"]:.1f} tok/s, {sample["stop_reason"]}', flush=True)
            # Checkpoint JSON and HTML so interrupted CPU runs remain inspectable.
            report(data, args.out)
        data["status"] = "measured"
    except (Exception, KeyboardInterrupt) as exc:
        data["status"] = "partial" if data["samples"] else "blocked"
        data["error"] = f"{type(exc).__name__}: {exc}"
        print(data["error"], flush=True)
    report(data, args.out)
    return 0 if data["status"] == "measured" else 1


if __name__ == "__main__":
    raise SystemExit(main())
