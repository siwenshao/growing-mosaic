#!/usr/bin/env python3
"""Experiment 3: bounded concurrent preparation and a 1 Hz playback clock."""
from __future__ import annotations

import argparse
import collections
import concurrent.futures
import time

from common import environment, sample_gpt_words, stats, table, write_report
from commons import Selector, add_client_args, make_client


def playback(words, prepare, workers=3, capacity=10, period=1.0):
    """Real network workers; real clock, no rendering.

    Ten prepared outcomes are prefetched before playback. Thereafter a bounded
    window includes both prepared and in-flight items (a conservative buffer).
    Failed retrievals consume missing-image slots and never count as real images.
    At an underrun the head word stays queued, preserving language order.
    """
    origin = time.perf_counter()
    rows, ticks = [], []
    pending = collections.deque()
    next_index = 0
    max_prepared = 0

    def job(index):
        row, image = prepare(words[index])
        row.update(index=index, completed_at_seconds=time.perf_counter() - origin)
        return row, image

    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        def fill():
            nonlocal next_index
            while next_index < len(words) and len(pending) < capacity:
                pending.append((next_index, pool.submit(job, next_index)))
                next_index += 1
        fill()
        # Actual ten-item startup, explicitly including any failed outcomes.
        for _, future in pending:
            future.result()
        prefill_seconds = time.perf_counter() - origin
        initial_successes = sum(bool(f.result()[0].get("selected")) for _, f in pending)
        next_tick = time.perf_counter()
        tick_number = 0
        while pending:
            time.sleep(max(0, next_tick - time.perf_counter()))
            now = time.perf_counter()
            prepared_count = sum(f.done() for _, f in pending)
            max_prepared = max(max_prepared, prepared_count)
            tick = {"tick": tick_number, "at_seconds": now - origin,
                    "scheduled_at_seconds": next_tick - origin,
                    "clock_lateness_seconds": max(0, now - next_tick),
                    "prepared_items_before": prepared_count,
                    "outstanding_items_before": len(pending), "underflow": False}
            index, future = pending[0]
            if future.done():
                pending.popleft()
                row, image = future.result()
                row["consumed_at_seconds"] = now - origin
                rows.append(row)
                tick.update(index=index, word=words[index], real_image=bool(row.get("selected")))
                # Release prepared bytes immediately at simulated consumption.
                del image, future
                fill()
            else:
                tick.update(underflow=True, waiting_for_index=index, word=words[index])
            ticks.append(tick)
            tick_number += 1
            next_tick += period
    return {"items": rows, "ticks": ticks, "prefill_seconds": prefill_seconds,
            "prefill_real_images": initial_successes, "max_prepared_items": max_prepared,
            "wall_seconds": time.perf_counter() - origin,
            "underflow_ticks": sum(t["underflow"] for t in ticks),
            "consumed_in_order": [r["word"] for r in rows] == words}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--gpt-report", default="reports/gpt2.json")
    p.add_argument("--out", default="reports")
    p.add_argument("--word-count", type=int, default=40, choices=range(30, 51))
    p.add_argument("--seed", type=int, default=20261030)
    add_client_args(p)
    args = p.parse_args()
    data = {"status": "in_progress", "environment": environment(), "config": vars(args),
            "method": "10 prefetched outcomes; 10 bounded slots including in-flight; ordered consumption; real 1-second clock; no renderer"}
    client = None
    try:
        data["gpt_word_source"] = {}
        sampled = sample_gpt_words(args.gpt_report, args.word_count, args.seed, unique=False,
                                   provenance=data["gpt_word_source"])
        data["sampled_gpt_words"] = sampled
        client = make_client(args)
        selector = Selector(args.seed)
        data.update(playback(sampled, lambda word: client.prepare(word, selector), args.concurrency))
        items = data["items"]
        successes = [r for r in items if r["selected"]]
        data["summary"] = {
            "attempted_words": len(items), "successful_images": len(successes),
            "successful_retrieval_rate": len(successes) / len(items),
            "search_seconds_all": stats(r["search_seconds"] for r in items),
            "download_seconds_all_attempted": stats(r["download_seconds"] for r in items),
            "thumbnail_download_seconds_successes": stats(r["image"]["thumbnail_download_seconds"] for r in successes),
            "decode_prepare_seconds_successes": stats(r["image"]["decode_prepare_seconds"] for r in successes),
            "preparation_seconds_all": stats(r["total_seconds"] for r in items),
            "preparation_seconds_successes": stats(r["total_seconds"] for r in successes),
            "failure_reasons": dict(collections.Counter(r["failure"] for r in items if r["failure"])),
            "underflow_ticks": data["underflow_ticks"],
            "sustained_one_real_image_per_second_in_this_run": data["underflow_ticks"] == 0 and len(successes) == len(items),
            "sustained_outcome_slots_in_this_run": data["underflow_ticks"] == 0,
            "order_verified": data["consumed_in_order"]}
        data["status"] = "measured"
    except (Exception, KeyboardInterrupt) as exc:
        data.update(status="blocked", error=f"{type(exc).__name__}: {exc}")
    if client:
        data.update(network=client.summary(), requests=client.events)
    summary = data.get("summary", {})
    body = ("<p>Network retrieval is measured; playback uses a real one-second clock with no rendering. "
            "Failed retrievals count as missing-image slots. A full set of ten outcomes is prepared before starting. "
            "The refill window counts in-flight work within its ten slots, making this a conservative buffer test. "
            "Deduplication history follows preparation completion order in this concurrent experiment.</p>")
    body += table([{k: v for k, v in summary.items() if not isinstance(v, dict)}]) if summary else ""
    body += table([{"phase": k, **v} for k, v in summary.items() if k.endswith("seconds_all") or k.endswith("seconds_successes") or k.endswith("seconds_all_attempted")])
    body += "<h2>Playback clock</h2>" + table(data.get("ticks", []))
    body += "<h2>Each word</h2>" + table([{k: r.get(k) for k in ("index", "word", "search_seconds", "download_seconds", "total_seconds", "failure")} for r in data.get("items", [])])
    write_report(args.out, "throughput", data, body)
    print(summary or data.get("error"), flush=True)
    return 0 if data["status"] == "measured" else 1


if __name__ == "__main__":
    raise SystemExit(main())
