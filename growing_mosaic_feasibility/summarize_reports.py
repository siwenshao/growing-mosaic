#!/usr/bin/env python3
"""Build a compact index of measured JSON results, without repeating experiments."""
import argparse
import json
from pathlib import Path

from common import esc, stats, table, write_report
from test_gpt2 import gpt_summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default="reports")
    args = parser.parse_args()
    out = Path(args.out)
    reports = {name: json.loads((out / f"{name}.json").read_text())
               for name in ("gpt2", "wikimedia", "throughput", "pipeline")}
    gpt, wiki, throughput, pipeline = (reports[n] for n in reports)
    short = [s for s in gpt["samples"] if s["max_new_tokens"] == 100]
    long = [s for s in gpt["samples"] if s["max_new_tokens"] == 512]
    summary = {
        "status": "measured" if all(r["status"] == "measured" for r in reports.values()) else "incomplete",
        "note": "Measured means executed, including failures. Artistic judgments and limitations are in ../FINDINGS.md.",
        "source_statuses": {n: r["status"] for n, r in reports.items()},
        "gpt2": {"samples_100_tokens": len(short), "samples_512_tokens": len(long),
                 "short_tokens_per_second": stats(s["tokens_per_second"] for s in short),
                 "long_tokens_per_second": stats(s["tokens_per_second"] for s in long),
                 "short_eos_count": sum(s["stop_reason"] == "eos" for s in short),
                 "long_eos_count": sum(s["stop_reason"] == "eos" for s in long),
                 "by_cap_and_temperature": gpt_summary(gpt["samples"]),
                 "peak_process_ram_mib": gpt["peak_process_ram_mib"]},
        "wikimedia": wiki.get("summary"),
        "throughput": throughput.get("summary"),
        "pipeline": pipeline.get("verification"),
        "peak_process_ram_mib_by_experiment": {n: r["peak_process_ram_mib"] for n, r in reports.items()},
        "network_totals": {k: sum(r.get("network", {}).get(k, 0) for r in reports.values())
                           for k in ("attempts", "retry_attempts", "rate_limit_responses")},
    }
    body = "<p>Four feasibility experiments; no mosaic interface. Read <a href='../FINDINGS.md'>FINDINGS.md</a> for interpretation.</p>"
    body += table([{"experiment": name, "status": report["status"], "peak RAM MiB": round(report["peak_process_ram_mib"], 1)}
                   for name, report in reports.items()])
    body += "<ul>" + "".join(f"<li><a href='{n}.html'>{esc(n)} report</a> · <a href='{n}.json'>JSON</a></li>" for n in reports) + "</ul>"
    body += "<h2>CPU GPT-2</h2>" + table(summary["gpt2"]["by_cap_and_temperature"])
    body += "<h2>Commons</h2>" + table([summary["wikimedia"] or {}])
    body += "<h2>Buffer simulation</h2>" + table([{k: v for k, v in (summary["throughput"] or {}).items() if not isinstance(v, dict)}])
    body += "<h2>Pipeline</h2>" + table([summary["pipeline"] or {}])
    write_report(out, "summary", summary, body)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
