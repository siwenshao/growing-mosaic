"""Offline checks for boundaries that would invalidate feasibility measurements.

Run with `python check_helpers.py`. No model or live requests are needed.
"""
import datetime as dt
from io import BytesIO
import unittest
import time
from unittest.mock import patch

from PIL import Image

from common import display_words, words
from commons import (CommonsClient, MAX_BYTES, RetrievalError, Selector,
                     decode_image, retry_after)
from test_throughput import playback
from test_pipeline import retrieve_sequence


class Response:
    def __init__(self, status=200, chunks=(), headers=None):
        self.status_code = status
        self.chunks = chunks
        self.headers = headers or {}
        self.closed = False
        self.chunks_read = 0

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.closed = True

    def iter_content(self, size):
        for chunk in self.chunks:
            self.chunks_read += 1
            yield chunk


class Helpers(unittest.TestCase):
    def test_complete_words_and_prompt_extension(self):
        self.assertEqual(words("water flows gent", truncated=True), ["water", "flows"])
        self.assertEqual(words("water flows gently.", truncated=True), ["water", "flows", "gently"])
        self.assertEqual(words("water flows", truncated=False), ["water", "flows"])
        self.assertEqual(display_words("water", "waterfall falls, water falls.", True),
                         ["water", "falls", "water", "falls"])
        self.assertEqual(words("l’amour can't blue-green café"), ["l’amour", "can't", "blue-green", "café"])

    def test_rolling_dedup_and_exhaustion(self):
        selector = Selector(8)
        items = [{"identity": str(i)} for i in range(11)]
        for i in range(10):
            self.assertIsNotNone(selector.commit(str(i)))
        self.assertIsNone(selector.choose(items[:10], set()))
        self.assertIsNone(selector.commit("0"))
        self.assertEqual(selector.choose(items, set())["identity"], "10")
        selector.commit("10")
        self.assertIsNotNone(selector.commit("0"))
        self.assertEqual(len(selector.snapshot()), 10)

    def test_tiny_image_and_real_format(self):
        buffer = BytesIO()
        Image.new("RGB", (1, 1)).save(buffer, "PNG")
        _, meta = decode_image(buffer.getvalue())
        self.assertEqual(meta["decoded_size"], [1, 1])
        self.assertEqual(meta["prepared_rgb_bytes"], 3)
        buffer = BytesIO()
        Image.new("RGB", (1, 1)).save(buffer, "GIF")
        with self.assertRaisesRegex(RetrievalError, "invalid_decoded_format"):
            decode_image(buffer.getvalue())
        with self.assertRaisesRegex(RetrievalError, "decode_failure"):
            decode_image(b"not an image")

    def test_dimension_rejection_before_decode(self):
        buffer = BytesIO()
        Image.new("RGB", (4097, 1)).save(buffer, "PNG")
        with self.assertRaisesRegex(RetrievalError, "decoded_dimension_limit"):
            decode_image(buffer.getvalue())

    def test_stream_limit_without_content_length(self):
        client = CommonsClient("developer@localhost.test", interval=0, retries=0)
        response = Response(chunks=[b"x" * 1_000_000] * 4)
        with patch.object(client._session(), "get", return_value=response):
            with self.assertRaisesRegex(RetrievalError, "download_size_limit"):
                client.fetch("https://thumb.wikimedia.org/test", word="water", stage="download")
        self.assertTrue(response.closed)
        self.assertEqual(response.chunks_read, 3)
        self.assertGreater(client.events[0]["bytes"], MAX_BYTES)

    def test_content_length_early_rejection(self):
        client = CommonsClient("developer@localhost.test", interval=0, retries=0)
        response = Response(chunks=[b"x"], headers={"Content-Length": str(MAX_BYTES + 1)})
        with patch.object(client._session(), "get", return_value=response):
            with self.assertRaisesRegex(RetrievalError, "download_size_limit"):
                client.fetch("https://upload.wikimedia.org/test", word="water", stage="download")
        self.assertEqual(response.chunks_read, 0)

    def test_retry_after_delta_and_date(self):
        self.assertEqual(retry_after("12"), 12)
        self.assertEqual(retry_after("bad"), 0)
        now = dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc).timestamp()
        self.assertEqual(retry_after("Thu, 01 Jan 2026 00:00:30 GMT", now), 30)

    def test_rate_limit_and_maxlag_retry_events(self):
        client = CommonsClient("developer@localhost.test", interval=0, retries=2)
        responses = [Response(429, headers={"Retry-After": "7"}),
                     Response(chunks=[b'{"error":{"code":"maxlag"}}']),
                     Response(chunks=[b'{"query":{"pages":[]}}'])]
        with patch.object(client._session(), "get", side_effect=responses), patch.object(client, "_defer") as defer:
            value = client.fetch("https://commons.wikimedia.org/w/api.php", word="water", stage="search", json_response=True)
        self.assertEqual(value["query"]["pages"], [])
        self.assertEqual(len(client.events), 3)
        self.assertEqual(client.summary()["retry_attempts"], 2)
        self.assertEqual(client.summary()["rate_limit_responses"], 1)
        self.assertTrue(any(call.args[0] >= 7 for call in defer.call_args_list))
        self.assertTrue(all(r.closed for r in responses))

    def test_retry_budget(self):
        client = CommonsClient("developer@localhost.test", interval=0, retries=2)
        with patch.object(client._session(), "get", return_value=Response(503)), patch.object(client, "_defer"):
            with self.assertRaisesRegex(RetrievalError, "http_503"):
                client.fetch("https://commons.wikimedia.org/w/api.php", word="water", stage="search")
        self.assertEqual(len(client.events), 3)
        self.assertFalse(client.events[-1]["will_retry"])

    def test_shared_cooldown_waits_before_new_request(self):
        client = CommonsClient("developer@localhost.test", interval=0)
        clock = [100.0]
        def advance(seconds):
            clock[0] += seconds
        with patch("commons.time.monotonic", side_effect=lambda: clock[0]), patch("commons.time.sleep", side_effect=advance) as sleep:
            client._defer(7)
            client._gate()
        sleep.assert_called_once_with(7)

    def test_underflow_preserves_head_word(self):
        def prepare(word):
            if word == "slow":
                time.sleep(.025)
            return {"word": word, "selected": {"identity": word}}, b"image"
        result = playback(["a", "b", "slow", "c"], prepare, capacity=2, period=.001)
        self.assertGreater(result["underflow_ticks"], 0)
        self.assertTrue(result["consumed_in_order"])
        self.assertTrue(all(t["word"] == "slow" for t in result["ticks"] if t["underflow"]))

    def test_pipeline_failure_placeholders_and_repeated_words(self):
        class MissingClient:
            def prepare(self, word, selector):
                return {"word": word, "selected": None, "failure": "no_results"}, None
        sequence = ["water", "the", "water"]
        with patch("builtins.print"):
            items, cards = retrieve_sequence(sequence, MissingClient(), 5)
        self.assertEqual([r["word"] for r in items], sequence)
        self.assertTrue(all(r["placeholder"] for r in items))
        self.assertEqual(cards.count('<img src="data:image/png;base64,'), 3)
        self.assertIn("? — retrieval failed", cards)

    def test_clock_and_failure_slots(self):
        # Fast synthetic clock run verifies ordered slots; never a network benchmark.
        def prepare(word):
            return {"word": word, "selected": {"identity": word} if word != "missing" else None}, b"image"
        result = playback(["a", "missing", "a", "b"], prepare, capacity=2, period=.001)
        self.assertTrue(result["consumed_in_order"])
        self.assertEqual([t["real_image"] for t in result["ticks"] if not t["underflow"]], [True, False, True, True])
        self.assertLessEqual(result["max_prepared_items"], 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
