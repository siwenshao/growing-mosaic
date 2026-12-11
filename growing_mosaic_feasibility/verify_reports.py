#!/usr/bin/env python3
"""Check that saved reports cover the requested experiment, without network use."""
import argparse
import collections
import json
from pathlib import Path
import random
import re

from common import table, write_report
from commons import MAX_BYTES, MAX_PIXELS, MAX_SIDE
from test_gpt2 import PROMPTS
from test_wikimedia import FIXED_WORDS


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default="reports")
    args = parser.parse_args()
    out = Path(args.out)
    reports = {name: json.loads((out / f"{name}.json").read_text())
               for name in ("gpt2", "wikimedia", "throughput", "pipeline")}
    checks = []
    def check(name, passed):
        checks.append({"check": name, "passed": bool(passed)})
    gpt = reports["gpt2"]
    check("all four experiments executed fully", all(x["status"] == "measured" for x in reports.values()))
    short = [s for s in gpt["samples"] if s["max_new_tokens"] == 100]
    counts = collections.Counter((s["prompt"], s["temperature"]) for s in short)
    check("105 short samples: seven words × three temperatures × five seeds",
          counts == collections.Counter({(w, t): 5 for w in PROMPTS for t in (.7, 1.0, 1.3)}))
    long = [s for s in gpt["samples"] if s["max_new_tokens"] == 512]
    check("512-token tests present at all three temperatures", {.7, 1.0, 1.3} <= {s["temperature"] for s in long})
    check("independent unique GPT-2 seeds", len({s["seed"] for s in gpt["samples"]}) == len(gpt["samples"]))
    check("literal prompts and EOS/cap stopping evidence", all(
        s["full_text"].startswith(s["prompt"]) and s["generated_tokens"] == len(s["new_token_ids"])
        and ((s["stop_reason"] == "eos" and s["new_token_ids"][-1] == 50256)
             or (s["stop_reason"] == "safety_limit" and s["generated_tokens"] == s["max_new_tokens"]))
        for s in gpt["samples"]))
    for name in ("wikimedia", "throughput"):
        report = reports[name]
        source = report["gpt_word_source"]
        pool = [w for s in gpt["samples"][:source["source_samples"]] for w in s["continuation_words"]]
        if source["unique_casefolded_words"]:
            pool = list(dict.fromkeys(w.casefold() for w in pool))
        actual = report["sampled_gpt_words"]
        expected = random.Random(report["config"]["seed"]).sample(pool, len(actual))
        check(f"{name}: sampled words reproduce from actual GPT-2 checkpoint", actual == expected)
        check(f"{name}: request concurrency configured at most three", report["network"]["concurrency_limit"] <= 3)
    wiki = reports["wikimedia"]
    check("all fixed Commons words and at least twenty GPT-2 words searched",
          [s["word"] for s in wiki["searches"][:9]] == FIXED_WORDS and len(wiki["sampled_gpt_words"]) >= 20)
    check("candidate and contact sheet limits", all(s.get("candidate_count", 0) <= 20
          and sum(bool(r.get("selected")) for r in s["selections"]) <= 10 for s in wiki["searches"]))
    all_items = ([r for s in wiki["searches"] for r in s["selections"]]
                 + reports["throughput"]["items"] + reports["pipeline"]["items"])
    successful = [r for r in all_items if r.get("selected")]
    check("all downloaded/decoded images meet byte, type, and dimension bounds", all(
        r["image"]["download_bytes"] <= MAX_BYTES and r["image"]["decoded_format"] in ("JPEG", "PNG")
        and max(r["image"]["decoded_size"]) <= MAX_SIDE
        and r["image"]["decoded_size"][0] * r["image"]["decoded_size"][1] <= MAX_PIXELS
        and r["image"]["prepared_rgb_bytes"] <= 320 * 240 * 3 for r in successful))
    check("rolling history excludes every successful image identity", all(
        r["selected"]["identity"] not in r["history_before"] and len(r["history_before"]) <= 10 for r in successful))
    tp = reports["throughput"]
    check("30–50 throughput words, bounded ten-item buffer, preserved order",
          30 <= len(tp["items"]) <= 50 and tp["max_prepared_items"] <= 10 and tp["consumed_in_order"])
    pipeline = reports["pipeline"]
    check("ten ordered pipeline items including the input", len(pipeline["items"]) == 10
          and pipeline["word_sequence"][0] == pipeline["config"]["word"]
          and pipeline["word_sequence"] == [r["word"] for r in pipeline["items"]])
    check("contact sheets contain the recorded images/placeholders",
          len(re.findall('<img src="data:image/png;base64,', (out / "wikimedia.html").read_text())) == wiki["summary"]["successful_images"]
          and len(re.findall('<img src="data:image/png;base64,', (out / "pipeline.html").read_text())) == 10)
    data = {"status": "passed" if all(c["passed"] for c in checks) else "failed",
            "note": "Checks validate report coverage and invariants, not artistic quality or long-term reliability.",
            "checks": checks}
    write_report(out, "verification", data, table(checks))
    print(json.dumps(data, indent=2))
    return 0 if data["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
