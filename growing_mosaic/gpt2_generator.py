"""Reuse the tested CPU generator; turn complete words into display items."""
from __future__ import annotations

from dataclasses import dataclass
import codecs
import re
import secrets
import unicodedata

from growing_mosaic_feasibility.test_gpt2 import Generator

# Letter/number words with internal apostrophes or hyphens; symbol runs become
# fallback items. Punctuation runs by themselves do not become tiles.
SEGMENTS = re.compile(r"[^\W_]+(?:['’\-][^\W_]+)*|[^\w\s]+", re.UNICODE)


@dataclass(frozen=True)
class Word:
    text: str
    query: str | None
    tokens: tuple = ()


def token_spans(tokenizer, statistics, text):
    """Align original BPE IDs by bytes, including tokens splitting a word/Unicode character."""
    from transformers.models.gpt2.tokenization_gpt2 import bytes_to_unicode
    decoder = {value: key for key, value in bytes_to_unicode().items()}
    raw, records = bytearray(), []
    for record in statistics:
        token_id = record["token_id"]
        if token_id in tokenizer.all_special_ids:
            continue
        start = len(raw)
        raw.extend(decoder[c] for c in tokenizer.convert_ids_to_tokens(token_id))
        records.append((record, start, len(raw)))
    utf8 = codecs.getincrementaldecoder("utf-8")("replace")
    positions, pending, length = [0], [False], 0
    for value in raw:
        length += len(utf8.decode(bytes([value])))
        positions.append(length)
        pending.append(bool(utf8.getstate()[0]))
    positions[-1] += len(utf8.decode(b"", final=True))
    pending[-1] = False
    normalized = unicodedata.normalize("NFC", text)
    spans = []
    for record, start, end in records:
        left, right = positions[start], min(len(text), positions[end] + int(pending[end]))
        if normalized != text:
            left = len(unicodedata.normalize("NFC", text[:left]))
            right = len(unicodedata.normalize("NFC", text[:right]))
            if left == right:
                left = max(0, left - 1)
        spans.append({**record, "start": left, "end": right})
    return spans


def segments(text):
    for match in SEGMENTS.finditer(text):
        value = match.group()
        if any(c.isalnum() for c in value):
            yield match, Word(value, value)
        elif any(unicodedata.category(c).startswith("S") for c in value):
            yield match, Word(value, None)


def display_sequence(prompt, full_text, truncated, statistics=()):
    prompt = unicodedata.normalize("NFC", prompt)
    full_text = unicodedata.normalize("NFC", full_text)
    def annotated(match, item):
        tokens = tuple({key: value for key, value in record.items() if key not in ("start", "end")}
                       for record in statistics
                       if record["start"] < match.end() and record["end"] > match.start())
        return Word(item.text, item.query, tokens)
    items = [annotated(match, item) for match, item in segments(prompt)]
    for match, item in segments(full_text):
        # A token extending the prompt's last word is part of that input word,
        # rather than a separate displayable suffix.
        if match.start() < len(prompt):
            continue
        if truncated and item.query and match.end() == len(full_text):
            continue
        items.append(annotated(match, item))
    return items


class Language:
    """Construct and call only on the single model worker."""
    def __init__(self, config):
        self.config = config
        self.generator = Generator(config.cpu_threads, config.local_only, config.revision,
                                   model_name=config.model, top_k=config.top_k, warmup=False)

    def generate(self, prompt, stop):
        prompt = unicodedata.normalize("NFC", prompt)
        result = self.generator.generate(prompt, self.config.max_new_tokens,
                                         self.config.temperature, secrets.randbits(31), stop,
                                         collect_statistics=self.config.sound_events)
        result["model"] = self.config.model
        result["model_revision"] = self.generator.revision
        statistics = token_spans(self.generator.tokenizer, result["token_statistics"], result["full_text"]) if self.config.sound_events else ()
        result["words"] = display_sequence(prompt, result["full_text"], result["stop_reason"] != "eos", statistics)
        return result
