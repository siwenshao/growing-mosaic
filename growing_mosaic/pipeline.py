"""One model instance, three I/O workers, and an ordered bounded future window."""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
import threading

from .gpt2_generator import Language
from .wikimedia_client import WikimediaClient, file_id, needs_reselection


class Pipeline:
    def __init__(self, config, tile_size, *, client=None, language_factory=Language):
        self.config = config
        self.stop = threading.Event()
        self.session_stop = threading.Event()
        self.client = client or WikimediaClient(config, tile_size, self.stop)
        self.language_factory = language_factory
        self.language = None
        self.model_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="gpt2")
        self.image_workers = ThreadPoolExecutor(max_workers=config.image_workers, thread_name_prefix="commons")
        self.generation_future = None
        self.result = None
        self.sequence = []
        self.pending = deque()
        self.recent = deque(maxlen=config.recent_history)
        self.submitted = 0

    def _generate(self, prompt, cancelled):
        if self.language is None:
            self.language = self.language_factory(self.config)
        if self.stop.is_set() or cancelled.is_set():
            return None
        return self.language.generate(prompt, cancelled)

    def start(self, prompt):
        if self.pending or self.generation_future is not None:
            raise RuntimeError("Previous session is still running")
        self.result = None
        self.sequence = []
        self.submitted = 0
        self.session_stop = threading.Event()
        self.generation_future = self.model_worker.submit(self._generate, prompt, self.session_stop)

    def cancel(self):
        """Detach this session immediately; workers observe its own stop event."""
        self.session_stop.set()
        if self.generation_future is not None:
            self.generation_future.cancel()
        for future in self.pending:
            future.cancel()
        self.pending.clear()
        self.generation_future = None
        self.result = None
        self.sequence = []
        self.submitted = 0

    def _prepare(self, word, recent, failed_ids, cancelled):
        # Per-worker cancellation leaves the shared HTTP client, cache and rate
        # limiter alive for the next prompt.
        self.client.thread_local.cancel_event = cancelled
        try:
            return self.client.prepare_item(word, recent, failed_ids)
        finally:
            self.client.thread_local.cancel_event = None

    def poll_generation(self):
        if self.generation_future is not None and self.generation_future.done():
            future, self.generation_future = self.generation_future, None
            self.result = future.result()
            if self.result is not None:
                self.sequence = self.result["words"]
                self._fill()
            return self.result
        return None

    def _fill(self):
        # Count in-flight items inside the buffer bound, so a slow head never
        # allows an unbounded backlog of later decoded images.
        while len(self.pending) < self.config.prefetch and self.submitted < len(self.sequence):
            word = self.sequence[self.submitted]
            self.pending.append(self.image_workers.submit(self._prepare, word, tuple(self.recent),
                                                         frozenset(), self.session_stop))
            self.submitted += 1

    @property
    def prefilled(self):
        return self.result is not None and all(f.done() for f in self.pending)

    @property
    def finished(self):
        return self.result is not None and self.submitted == len(self.sequence) and not self.pending

    def take(self):
        if not self.pending or not self.pending[0].done():
            return None
        item = self.pending[0].result()
        if needs_reselection(item, self.recent):
            # History changed while this future was downloading. Recheck only
            # the head item, with the actual displayed history; never skip it.
            self.pending[0] = self.image_workers.submit(self._prepare, item.word,
                                                       tuple(self.recent), item.failed_ids, self.session_stop)
            return None
        self.pending.popleft()
        return item

    def displayed(self, item):
        if item.metadata is not None:
            item.reused_recent = file_id(item.metadata) in self.recent
            self.recent.append(file_id(item.metadata))
        self._fill()

    def close(self):
        self.stop.set()
        self.session_stop.set()
        self.model_worker.shutdown(wait=True, cancel_futures=True)
        self.image_workers.shutdown(wait=True, cancel_futures=True)
        self.pending.clear()
        self.client.close()
        self.language = None
