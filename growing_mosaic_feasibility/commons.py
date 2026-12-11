"""Bounded, unauthenticated Wikimedia Commons client shared by experiments."""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import email.utils
import html
from io import BytesIO
import os
import random
import re
import threading
import time
import warnings
from urllib.parse import urlparse

import requests
from PIL import Image

API = "https://commons.wikimedia.org/w/api.php"
MAX_BYTES = 2_000_000
MAX_PIXELS = 4_000_000
MAX_SIDE = 4096
Image.MAX_IMAGE_PIXELS = MAX_PIXELS


class RetrievalError(Exception):
    pass


def plain(value):
    return html.unescape(re.sub(r"<[^>]*>", "", str(value or "")))


def retry_after(value, now=None):
    if not value:
        return 0.0
    try:
        return max(0.0, float(value))
    except ValueError:
        try:
            parsed = email.utils.parsedate_to_datetime(value)
            return max(0.0, parsed.timestamp() - (now if now is not None else time.time()))
        except (ValueError, TypeError, OverflowError):
            return 0.0


def decode_image(raw: bytes) -> tuple[bytes, dict]:
    if len(raw) > MAX_BYTES:
        raise RetrievalError("download_size_limit")
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        try:
            with Image.open(BytesIO(raw)) as source:
                if source.format not in ("JPEG", "PNG"):
                    raise RetrievalError(f"invalid_decoded_format:{source.format}")
                w, h = source.size
                if w < 1 or h < 1 or max(w, h) > MAX_SIDE or w * h > MAX_PIXELS:
                    raise RetrievalError(f"decoded_dimension_limit:{w}x{h}")
                # First frame only; no animation retained. Limit before load/convert.
                source.load()
                if "transparency" in source.info or source.mode in ("RGBA", "LA"):
                    rgba = source.convert("RGBA")
                    prepared = Image.new("RGB", source.size, "white")
                    prepared.paste(rgba, mask=rgba.getchannel("A"))
                else:
                    prepared = source.convert("RGB")
                prepared.thumbnail((320, 240))
                output = BytesIO()
                prepared.save(output, "PNG")
                return output.getvalue(), {"download_bytes": len(raw), "decoded_format": source.format,
                                           "decoded_size": [w, h], "prepared_size": list(prepared.size),
                                           "prepared_rgb_bytes": prepared.width * prepared.height * 3}
        except RetrievalError:
            raise
        except Exception as exc:
            raise RetrievalError(f"decode_failure:{type(exc).__name__}:{exc}") from exc


class CommonsClient:
    def __init__(self, contact: str, concurrency=3, interval=.25, retries=2, *,
                 download_limit=MAX_BYTES, candidate_limit=20, thumbnail_size=(320, 240),
                 timeout=(5, 15), stream_deadline=45, stop_event=None, event_history=None):
        if not contact or not (re.search(r"[^\s@]+@[^\s@]+\.[^\s@]+", contact)
                               or urlparse(contact).scheme in ("http", "https")):
            raise ValueError("Provide a real developer contact via --contact or WIKIMEDIA_CONTACT")
        if any(c in contact for c in "\r\n"):
            raise ValueError("Contact may not contain line breaks")
        if not 1 <= concurrency <= 3 or interval < 0 or not 0 <= retries <= 3:
            raise ValueError("concurrency must be 1–3; interval >= 0; retries 0–3")
        self.user_agent = f"GrowingMosaicFeasibility/0.1 ({contact}) requests/{requests.__version__}"
        self.concurrency = concurrency
        self.interval = interval
        self.retries = retries
        self.download_limit = download_limit
        self.candidate_limit = candidate_limit
        self.thumbnail_size = thumbnail_size
        self.timeout = timeout
        self.stream_deadline = stream_deadline
        self.stop_event = stop_event
        self.semaphore = threading.BoundedSemaphore(concurrency)
        self.lock = threading.Lock()
        self.thread_local = threading.local()
        self.next_start = 0.0
        self.cooldown = 0.0
        self.events = [] if event_history is None else collections.deque(maxlen=event_history)
        self.sessions = []

    def _session(self):
        if not hasattr(self.thread_local, "session"):
            session = requests.Session()
            session.headers.update({"User-Agent": self.user_agent, "Accept": "*/*"})
            with self.lock:
                self.sessions.append(session)
            self.thread_local.session = session
        return self.thread_local.session

    def _gate(self):
        while True:
            self.check_cancelled()
            with self.lock:
                now = time.monotonic()
                delay = max(self.next_start, self.cooldown) - now
                if delay <= 0:
                    self.next_start = now + self.interval
                    return
            if self.stop_event is None:
                time.sleep(delay)
            else:
                self.stop_event.wait(min(delay, .1))

    def check_cancelled(self):
        session_stop = getattr(self.thread_local, "cancel_event", None)
        if (self.stop_event is not None and self.stop_event.is_set()) or (session_stop is not None and session_stop.is_set()):
            raise RetrievalError("cancelled")

    def close(self):
        """Call after workers stop, so no live response is closed underneath them."""
        for session in self.sessions:
            session.close()
        self.sessions.clear()

    def _defer(self, seconds):
        with self.lock:
            self.cooldown = max(self.cooldown, time.monotonic() + seconds)

    def fetch(self, url, *, word, stage, params=None, json_response=False):
        parsed = urlparse(url)
        if parsed.scheme != "https" or parsed.hostname not in (
                "commons.wikimedia.org", "upload.wikimedia.org", "thumb.wikimedia.org"):
            raise RetrievalError("unexpected_download_host")
        limit = 4_000_000 if json_response else self.download_limit
        for attempt in range(self.retries + 1):
            self.check_cancelled()
            event = {"word": word, "stage": stage, "attempt": attempt + 1,
                     "url": url, "status": None, "bytes": 0, "failure": None,
                     "rate_limited": False, "retry_after_seconds": 0.0}
            transient = False
            queued = time.perf_counter()
            start = queued
            try:
                with self.semaphore:
                    self._gate()
                    start = time.perf_counter()
                    event["client_wait_seconds"] = start - queued
                    with self._session().get(url, params=params, stream=True, timeout=self.timeout,
                                             allow_redirects=False) as response:
                        event["status"] = response.status_code
                        after = retry_after(response.headers.get("Retry-After"))
                        event["retry_after_seconds"] = after
                        if after:
                            self._defer(after)
                        if response.status_code in (429, 500, 502, 503, 504):
                            transient = True
                            event["rate_limited"] = response.status_code == 429
                            raise RetrievalError(f"http_{response.status_code}")
                        if not 200 <= response.status_code < 300:
                            raise RetrievalError(f"http_{response.status_code}")
                        if int(response.headers.get("Content-Length", "0")) > limit:
                            raise RetrievalError("download_size_limit")
                        buffer = BytesIO()
                        for chunk in response.iter_content(16384):
                            self.check_cancelled()
                            event["bytes"] += len(chunk)
                            if event["bytes"] > limit:
                                raise RetrievalError("download_size_limit")
                            if time.perf_counter() - start > self.stream_deadline:
                                transient = True
                                raise RetrievalError("stream_deadline")
                            buffer.write(chunk)
                        raw = buffer.getvalue()
                        if json_response:
                            import json
                            value = json.loads(raw)
                            if "error" in value:
                                error = value["error"]
                                code = error.get("code", "unknown")
                                transient = code in ("maxlag", "ratelimited", "readonly")
                                event["rate_limited"] = code == "ratelimited"
                                if transient:
                                    event["retry_after_seconds"] = max(after, 5.0)
                                raise RetrievalError(f"api_{code}:{error.get('info', '')}")
                            return value
                        return raw
            except (requests.RequestException, RetrievalError, ValueError) as exc:
                transient = transient or isinstance(exc, (requests.Timeout, requests.ConnectionError))
                event["failure"] = str(exc)
                if transient:
                    delay = max(event["retry_after_seconds"], 2**attempt)
                    self._defer(delay)
                    event["backoff_seconds"] = delay
                if not transient or attempt == self.retries:
                    raise RetrievalError(str(exc)) from exc
            finally:
                event["seconds"] = time.perf_counter() - start
                event["will_retry"] = transient and attempt < self.retries
                with self.lock:
                    self.events.append(event)
        raise AssertionError("unreachable")

    def search(self, word: str):
        data = self.fetch(API, word=word, stage="search", json_response=True, params={
            "action": "query", "format": "json", "formatversion": 2, "maxlag": 5,
            "generator": "search", "gsrsearch": word, "gsrnamespace": 6, "gsrlimit": self.candidate_limit,
            "prop": "imageinfo", "iiprop": "url|mime|size|extmetadata|sha1",
            "iiurlwidth": self.thumbnail_size[0], "iiurlheight": self.thumbnail_size[1],
            "iiextmetadatafilter": "Artist|LicenseShortName|LicenseUrl|Credit|ImageDescription|AttributionRequired|UsageTerms"})
        pages = sorted(data.get("query", {}).get("pages", []), key=lambda x: x.get("index", 0))[:self.candidate_limit]
        accepted, rejected = [], []
        for page in pages:
            info = (page.get("imageinfo") or [{}])[0]
            if info.get("mime") not in ("image/jpeg", "image/png"):
                rejected.append({"title": page.get("title"), "failure": "invalid_source_format", "mime": info.get("mime")})
                continue
            ext = info.get("extmetadata", {})
            def field(key):
                return plain(ext.get(key, {}).get("value"))
            accepted.append({"pageid": page.get("pageid"), "title": page.get("title"),
                             "identity": info.get("sha1") or str(page.get("pageid")),
                             "url": info.get("thumburl") or info.get("url"),
                             "is_thumbnail": bool(info.get("thumburl")),
                             "source": info.get("descriptionurl"), "original_url": info.get("url"),
                             "mime": info.get("mime"), "author": field("Artist"),
                             "license": field("LicenseShortName"), "license_url": field("LicenseUrl"),
                             "credit": field("Credit"), "extmetadata": ext})
        return accepted, rejected, len(pages)

    def download(self, word, candidate):
        start = time.perf_counter()
        raw = self.fetch(candidate["url"], word=word, stage="download")
        downloaded = time.perf_counter()
        image, dimensions = decode_image(raw)
        dimensions.update(thumbnail_download_seconds=downloaded - start,
                          decode_prepare_seconds=time.perf_counter() - downloaded)
        return image, dimensions

    def prepare(self, word, selector, cached=None):
        start = time.perf_counter()
        row = {"word": word, "selected": None, "failure": None, "download_failures": []}
        search_start = time.perf_counter()
        try:
            candidates, rejected, count = cached if cached is not None else self.search(word)
            row.update(candidate_count=count, accepted_formats=len(candidates), rejected_candidates=rejected)
        except RetrievalError as exc:
            row.update(failure=f"search_failure:{exc}", search_seconds=time.perf_counter() - search_start,
                       download_seconds=None, total_seconds=time.perf_counter() - start)
            return row, None
        row["search_seconds"] = 0.0 if cached is not None else time.perf_counter() - search_start
        row["search_cached"] = cached is not None
        row["download_seconds"] = None
        attempted = set()
        download_start = time.perf_counter()
        while True:
            chosen = selector.choose(candidates, attempted)
            if chosen is None:
                row["failure"] = ("no_results" if not count else "no_accepted_formats" if not candidates
                                  else "dedup_exhausted" if not attempted else "all_available_downloads_failed_or_deduped")
                break
            identity = chosen["identity"]
            attempted.add(identity)
            try:
                image, dimensions = self.download(word, chosen)
                # Concurrent jobs reserve only at commit, so two in-flight copies
                # of one file cannot both enter the rolling display history.
                history_before = selector.commit(identity)
                if history_before is None:
                    row["download_failures"].append({"title": chosen["title"], "failure": "dedup_race"})
                    continue
                row.update(selected=chosen, image=dimensions, history_before=history_before,
                           history_after=selector.snapshot())
                row["download_seconds"] = time.perf_counter() - download_start
                row["total_seconds"] = time.perf_counter() - start
                return row, image
            except RetrievalError as exc:
                row["download_failures"].append({"title": chosen["title"], "failure": str(exc)})
        row["download_seconds"] = time.perf_counter() - download_start if attempted else None
        row["total_seconds"] = time.perf_counter() - start
        return row, None

    def summary(self):
        if __package__:
            from .common import stats
        else:
            from common import stats
        return {"attempts": len(self.events), "retry_attempts": sum(e["attempt"] > 1 for e in self.events),
                "rate_limit_responses": sum(e["rate_limited"] for e in self.events),
                "http_statuses": dict(collections.Counter(str(e["status"]) for e in self.events)),
                "failure_reasons": dict(collections.Counter(e["failure"] for e in self.events if e["failure"])),
                "user_agent": self.user_agent, "concurrency_limit": self.concurrency,
                "minimum_request_spacing_seconds": self.interval,
                "download_limit_bytes": MAX_BYTES, "decoded_pixel_limit": MAX_PIXELS,
                "decoded_side_limit": MAX_SIDE,
                "search_http_attempt_seconds": stats(e["seconds"] for e in self.events if e["stage"] == "search"),
                "thumbnail_http_attempt_seconds": stats(e["seconds"] for e in self.events if e["stage"] == "download"),
                "decode_working_memory_estimate_bound_mib": MAX_PIXELS * 12 / 1024**2}


class Selector:
    """Strict rolling ten successful selections; no relaxation when exhausted."""
    def __init__(self, seed, history=10):
        self.history = collections.deque(maxlen=history)
        self.rng = random.Random(seed)
        self.lock = threading.Lock()

    def choose(self, candidates, attempted):
        with self.lock:
            available = [c for c in candidates if c["identity"] not in self.history and c["identity"] not in attempted]
            return self.rng.choice(available) if available else None

    def commit(self, identity):
        with self.lock:
            if identity in self.history:
                return None
            before = list(self.history)
            self.history.append(identity)
            return before

    def snapshot(self):
        with self.lock:
            return list(self.history)


def add_client_args(parser: argparse.ArgumentParser):
    parser.add_argument("--contact", default=os.getenv("WIKIMEDIA_CONTACT"))
    parser.add_argument("--concurrency", type=int, default=3, choices=(1, 2, 3))
    parser.add_argument("--interval", type=float, default=.25, help="Global seconds between request starts")
    parser.add_argument("--retries", type=int, default=2, choices=range(4))


def make_client(args):
    return CommonsClient(args.contact, args.concurrency, args.interval, args.retries)
