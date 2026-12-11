"""Small shared reporting, word extraction, and measurement helpers. No GUI."""
from __future__ import annotations

import base64
import collections
import datetime as dt
import html
import hashlib
import importlib.metadata
import json
import math
import platform
import random
import re
import resource
import sys
from pathlib import Path

WORDS = re.compile(r"[^\W\d_]+(?:['’\-][^\W\d_]+)*", re.UNICODE)


def words(text: str, truncated: bool = False) -> list[str]:
    """Keep letter words, internal apostrophes/hyphens, case and order.

    At a token cap, discard the last word if there is no terminating separator:
    a BPE token boundary is not evidence of a complete word.
    """
    matches = list(WORDS.finditer(text))
    if truncated and matches and matches[-1].end() == len(text):
        matches.pop()
    return [m.group() for m in matches]


def display_words(prompt: str, text: str, truncated: bool) -> list[str]:
    extracted = words(text, truncated)
    # The first full word can extend the prompt (water -> waterfall). The input
    # remains the first display item; that extended first word is represented by it.
    return [prompt] + extracted[1:]


def repetition(items: list) -> dict:
    lowered = [x.casefold() if isinstance(x, str) else x for x in items]
    grams = list(zip(lowered, lowered[1:], lowered[2:]))
    counts = collections.Counter(lowered)
    return {
        "count": len(items),
        "duplicate_fraction": (len(items) - len(counts)) / len(items) if items else 0,
        "repeated_trigram_fraction": (len(grams) - len(set(grams))) / len(grams) if grams else 0,
        "most_common": counts.most_common(10),
    }


def peak_ram_mib() -> float:
    value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return value / (1024 * 1024 if sys.platform == "darwin" else 1024)


def environment() -> dict:
    import psutil
    versions = {}
    for name in ("torch", "transformers", "Pillow", "requests", "psutil"):
        try:
            versions[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            versions[name] = None
    cpu = platform.processor()
    if Path("/proc/cpuinfo").exists():
        cpu = next((line.split(":", 1)[1].strip() for line in
                    Path("/proc/cpuinfo").read_text().splitlines()
                    if line.startswith("model name")), cpu)
    return {"utc": dt.datetime.now(dt.timezone.utc).isoformat(),
            "python": sys.version, "platform": platform.platform(), "cpu": cpu,
            "logical_cpus": psutil.cpu_count(),
            "total_ram_mib": psutil.virtual_memory().total / 1024**2,
            "available_ram_mib": psutil.virtual_memory().available / 1024**2,
            "versions": versions}


def stats(values) -> dict:
    values = sorted(x for x in values if x is not None)
    if not values:
        return {"n": 0, "median": None, "p95": None}
    def quantile(q):
        pos = (len(values) - 1) * q
        lo, hi = math.floor(pos), math.ceil(pos)
        return values[lo] + (values[hi] - values[lo]) * (pos - lo)
    return {"n": len(values), "median": quantile(.5), "p95": quantile(.95),
            "min": values[0], "max": values[-1], "mean": sum(values) / len(values)}


def sample_gpt_words(path: str, count: int, seed: int, unique: bool, provenance=None) -> list[str]:
    raw = Path(path).read_bytes()
    data = json.loads(raw)
    pool = [w for sample in data.get("samples", []) for w in sample["continuation_words"]]
    if unique:
        pool = list(dict.fromkeys(w.casefold() for w in pool))
    if len(pool) < count:
        raise ValueError(f"Need {count} actual GPT-2 words; found {len(pool)} in {path}. Run test_gpt2.py first.")
    if provenance is not None:
        provenance.update(report_path=str(path), sha256=hashlib.sha256(raw).hexdigest(),
                          source_samples=len(data.get("samples", [])), source_status=data.get("status"),
                          pool_size=len(pool), unique_casefolded_words=unique)
    return random.Random(seed).sample(pool, count)


def esc(value) -> str:
    return html.escape(str(value), quote=True)


def table(rows: list[dict]) -> str:
    if not rows:
        return "<p>No measurements.</p>"
    keys = list(rows[0])
    return "<table><tr>" + "".join(f"<th>{esc(k)}</th>" for k in keys) + "</tr>" + "".join(
        "<tr>" + "".join(f"<td>{esc(r.get(k, ''))}</td>" for k in keys) + "</tr>" for r in rows) + "</table>"


def contact_card(word: str, result: dict, image_bytes: bytes, index=None) -> str:
    uri = "data:image/png;base64," + base64.b64encode(image_bytes).decode("ascii")
    meta = result.get("selected") or {}
    caption = f"{index + 1}. " if index is not None else ""
    caption += word
    details = {k: meta.get(k) for k in ("title", "source", "author", "license", "license_url")}
    return (f'<figure><img src="{uri}" alt="{esc(word)}"><figcaption><b>{esc(caption)}</b><br>'
            f'{esc(meta.get("title", "? — retrieval failed"))}<br>{esc(result.get("failure") or "")}<br>'
            f'<small>{esc(details)}</small></figcaption></figure>')


def write_report(out: str | Path, name: str, data: dict, body: str = "") -> None:
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    data["peak_process_ram_mib"] = peak_ram_mib()
    content = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)
    temporary = out / f".{name}.json.tmp"
    temporary.write_text(content, encoding="utf-8")
    temporary.replace(out / f"{name}.json")
    page = ("<!doctype html><html lang='en'><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>{esc(name)}</title><style>"
            "body{font:16px system-ui;margin:2em;max-width:1500px;background:#f5f4ef;color:#202020}"
            "table{border-collapse:collapse}td,th{border:1px solid #aaa;padding:.4em;vertical-align:top}"
            "pre{white-space:pre-wrap;overflow-wrap:anywhere;background:white;padding:1em}"
            ".sheet{display:flex;flex-wrap:wrap;gap:1em}figure{margin:0;width:240px;overflow-wrap:anywhere}"
            "img{width:240px;height:180px;object-fit:contain;background:#ddd}small{font-size:11px}"
            f"</style><h1>{esc(name)}</h1><p>Status: <b>{esc(data.get('status', 'measured'))}</b></p>"
            + body + f"<details><summary>All measurements and configuration</summary><pre>{esc(content)}</pre></details></html>")
    temporary = out / f".{name}.html.tmp"
    temporary.write_text(page, encoding="utf-8")
    temporary.replace(out / f"{name}.html")


def placeholder() -> bytes:
    from io import BytesIO
    from PIL import Image, ImageDraw
    image = Image.new("RGB", (192, 144), "#292c35")
    ImageDraw.Draw(image).text((78, 40), "?", fill="white", font_size=64)
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()
