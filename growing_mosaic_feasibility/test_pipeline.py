#!/usr/bin/env python3
"""Experiment 4: ten ordered word/image pairs, without a GUI."""
import argparse
import collections
import time

from common import contact_card, environment, placeholder, table, write_report
from commons import Selector, add_client_args, make_client
from test_gpt2 import Generator


def retrieve_sequence(sequence, client, seed):
    selector = Selector(seed)
    fallback = placeholder()
    items, cards = [], []
    for index, word in enumerate(sequence):
        row, image = client.prepare(word, selector)
        row.update(index=index, placeholder=image is None)
        items.append(row)
        cards.append(contact_card(word, row, image if image is not None else fallback, index))
        print(f'{index + 1}. {word}: {(row.get("selected") or {}).get("title", "placeholder")}', flush=True)
    return items, "".join(cards)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--word", default="water")
    p.add_argument("--seed", type=int, default=20261031)
    p.add_argument("--threads", type=int, default=2)
    p.add_argument("--out", default="reports")
    p.add_argument("--local-only", action="store_true")
    p.add_argument("--revision", default="main")
    add_client_args(p)
    args = p.parse_args()
    if not args.word.isalpha() or args.threads < 1:
        p.error("--word must be one alphabetic word; threads must be positive")
    data = {"status": "in_progress", "environment": environment(), "config": vars(args), "items": []}
    body = "<p>The original input is first; repeated words retain their positions. Image history is strict and rolling (10).</p><div class='sheet'>"
    client = None
    start = time.perf_counter()
    try:
        client = make_client(args)
        generator = Generator(args.threads, args.local_only, args.revision)
        generation = generator.generate(args.word, 100, 1.0, args.seed)
        data.update(generation=generation, model_revision=generator.revision,
                    load_seconds=generator.load_seconds, warmup_seconds=generator.warmup_seconds)
        sequence = generation["display_words"][:10]
        if len(sequence) < 10:
            raise ValueError(f"Only {len(sequence)} complete words generated; cannot run a ten-item sequence")
        data["word_sequence"] = sequence
        data["items"], cards = retrieve_sequence(sequence, client, args.seed)
        body += cards
        identities = [r["selected"]["identity"] for r in data["items"] if r["selected"]]
        data["verification"] = {
            "first_is_input": sequence[0] == args.word,
            "word_order_preserved": [r["word"] for r in data["items"]] == sequence,
            "complete_display_items": len(sequence) == 10,
            "duplicate_word_positions": {w: [i for i, x in enumerate(sequence) if x.casefold() == w]
                                         for w, n in collections.Counter(x.casefold() for x in sequence).items() if n > 1},
            "successful_image_identities_unique_within_ten": len(identities) == len(set(identities)),
            "placeholder_count": sum(r["placeholder"] for r in data["items"]),
            "real_image_count": len(identities)}
        if not all(data["verification"][k] for k in ("first_is_input", "word_order_preserved", "complete_display_items", "successful_image_identities_unique_within_ten")):
            raise AssertionError("Pipeline ordering or deduplication invariant failed")
        data["status"] = "measured"
    except (Exception, KeyboardInterrupt) as exc:
        data.update(status="partial" if data["items"] else "blocked", error=f"{type(exc).__name__}: {exc}")
    data["elapsed_seconds"] = time.perf_counter() - start
    if client:
        data.update(network=client.summary(), requests=client.events)
    body += "</div>"
    if "verification" in data:
        body += "<h2>Verification</h2>" + table([data["verification"]])
    write_report(args.out, "pipeline", data, body)
    print(data.get("verification") or data.get("error"), flush=True)
    return 0 if data["status"] == "measured" else 1


if __name__ == "__main__":
    raise SystemExit(main())
