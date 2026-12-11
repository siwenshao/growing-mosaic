"""Tested HTTP client plus bounded metadata caching and display-time selection."""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, field
import random
import secrets
import threading

from growing_mosaic_feasibility.commons import CommonsClient, RetrievalError
from .image_loader import prepare_tile


def file_id(candidate):
    return str(candidate.get("pageid") or candidate["identity"])


@dataclass
class Prepared:
    word: object
    rgb: bytes | None = None
    metadata: dict | None = None
    candidates: list = field(default_factory=list)
    failed_ids: set = field(default_factory=set)
    failure: str | None = None
    reused_recent: bool = False


class WikimediaClient(CommonsClient):
    def __init__(self, config, tile_size, stop):
        super().__init__(config.contact, config.image_workers, config.request_interval, config.retries,
                         download_limit=config.max_download_bytes, candidate_limit=config.candidate_limit,
                         thumbnail_size=tile_size, timeout=config.http_timeout,
                         stream_deadline=config.stream_deadline, stop_event=stop, event_history=128)
        self.user_agent = config.user_agent or f"GrowingMosaic/1.0 ({config.contact})"
        self.config = config
        self.tile_size = tile_size
        self.cache = OrderedDict()
        self.cache_lock = threading.Lock()

    def candidates(self, query):
        with self.cache_lock:
            if query in self.cache:
                self.cache.move_to_end(query)
                return self.cache[query]
        accepted, _, _ = self.search(query)
        with self.cache_lock:
            self.cache[query] = accepted
            self.cache.move_to_end(query)
            while len(self.cache) > self.config.metadata_cache:
                self.cache.popitem(last=False)
        return accepted

    def prepare_item(self, word, recent, failed_ids=frozenset()):
        item = Prepared(word, failed_ids=set(failed_ids))
        if word.query is None:
            item.failure = "unsearchable_segment"
            return item
        try:
            self.check_cancelled()
            item.candidates = self.candidates(word.query)
            if not item.candidates:
                item.failure = "no_usable_results"
                return item
            available = [c for c in item.candidates if file_id(c) not in item.failed_ids]
            rng = random.Random(secrets.randbits(64))
            rng.shuffle(available)
            # Reuse becomes the fallback when every usable alternative is recent.
            available.sort(key=lambda c: file_id(c) in recent)
            for candidate in available:
                self.check_cancelled()
                try:
                    raw = self.fetch(candidate["url"], word=word.query, stage="download")
                    item.rgb = prepare_tile(raw, self.tile_size, self.config.max_download_bytes,
                                            self.config.max_decoded_pixels)
                    del raw
                    item.metadata = candidate
                    item.reused_recent = file_id(candidate) in recent
                    item.failure = None
                    return item
                except RetrievalError as exc:
                    item.failed_ids.add(file_id(candidate))
                    item.failure = str(exc)
            item.failure = item.failure or "no_downloadable_results"
        except RetrievalError as exc:
            item.failure = str(exc)
        return item


def needs_reselection(item, recent):
    if item.metadata is None or file_id(item.metadata) not in recent:
        return False
    return any(file_id(c) not in recent and file_id(c) not in item.failed_ids for c in item.candidates)
