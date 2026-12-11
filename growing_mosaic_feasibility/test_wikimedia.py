#!/usr/bin/env python3
"""Experiment 2: literal Commons searches and an embedded-image contact sheet."""
import argparse
import collections
import time

from common import contact_card, environment, esc, sample_gpt_words, table, write_report
from commons import RetrievalError, Selector, add_client_args, make_client

FIXED_WORDS = ["water", "the", "and", "of", "because", "although", "running", "beautiful", "xyzabc"]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--gpt-report", default="reports/gpt2.json")
    p.add_argument("--out", default="reports")
    p.add_argument("--word-count", type=int, default=20)
    p.add_argument("--images-per-word", type=int, default=10, choices=range(1, 11))
    p.add_argument("--seed", type=int, default=20261029)
    add_client_args(p)
    args = p.parse_args()
    if args.word_count < 20:
        p.error("Use at least 20 GPT-2 words")
    data = {"status": "in_progress", "environment": environment(), "config": vars(args), "searches": []}
    client = None
    body = "<p>Literal search terms, up to 20 candidates per term. Strict rolling history of 10 successful images.</p>"
    start = time.perf_counter()
    try:
        data["gpt_word_source"] = {}
        sampled = sample_gpt_words(args.gpt_report, args.word_count, args.seed, unique=True,
                                   provenance=data["gpt_word_source"])
        data["sampled_gpt_words"] = sampled
        client = make_client(args)
        selector = Selector(args.seed)
        # Sequential contact-sheet production keeps only one decoded image alive.
        # The throughput experiment separately exercises up to three workers.
        for word in FIXED_WORDS + sampled:
            item = {"word": word, "selections": []}
            body += f"<h2>Literal search: {esc(word)}</h2><div class='sheet'>"
            search_start = time.perf_counter()
            try:
                cached = client.search(word)
                item.update(search_seconds=time.perf_counter() - search_start,
                            candidate_count=cached[2], candidates=cached[0], rejected_candidates=cached[1])
                for _ in range(args.images_per_word):
                    row, image = client.prepare(word, selector, cached=cached)
                    item["selections"].append(row)
                    if image:
                        body += contact_card(word, row, image)
                    else:
                        body += f'<p>{esc(word)}: {esc(row["failure"])}</p>'
                        break
            except RetrievalError as exc:
                item.update(failure=f"search_failure:{exc}", search_seconds=time.perf_counter() - search_start)
                body += f"<p>{esc(item['failure'])}</p>"
            body += "</div>"
            data["searches"].append(item)
            print(f'{word}: {sum(bool(x["selected"]) for x in item["selections"])} images', flush=True)
            write_report(args.out, "wikimedia", data, body)
        data["status"] = "measured"
    except (Exception, KeyboardInterrupt) as exc:
        data.update(status="partial" if data["searches"] else "blocked", error=f"{type(exc).__name__}: {exc}")
    data["elapsed_seconds"] = time.perf_counter() - start
    data["summary"] = {"searches": len(data["searches"]),
                       "search_failures": sum(bool(s.get("failure")) for s in data["searches"]),
                       "missing_results": sum(s.get("candidate_count") == 0 for s in data["searches"]),
                       "successful_images": sum(bool(r["selected"]) for s in data["searches"] for r in s["selections"]),
                       "selection_failures": dict(collections.Counter(r["failure"] for s in data["searches"]
                                                                        for r in s["selections"] if r["failure"]))}
    if client:
        data.update(network=client.summary(), requests=client.events)
    write_report(args.out, "wikimedia", data, table([data["summary"]]) + body)
    print(data["summary"], flush=True)
    return 0 if data["status"] == "measured" else 1


if __name__ == "__main__":
    raise SystemExit(main())
