"""Real loopback socket checks for the Tide-style text controller."""
from dataclasses import replace
import json
import os
from pathlib import Path
import socket
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame

from growing_mosaic.config import Config
from growing_mosaic.control import ControlServer
from growing_mosaic.controller import Connection
from growing_mosaic.main import App
from growing_mosaic.tests.test_artwork import FakePipeline


class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.pipeline = FakePipeline()
        self.app = App(replace(Config(), size=(640, 480), credits_dir=Path(self.directory.name)),
                       pipeline=self.pipeline, control_port=0)
    def tearDown(self):
        self.app.close()
        self.directory.cleanup()
    def connect(self):
        connection = Connection(self.app.control.port)
        self.addCleanup(connection.close)
        self.wait(lambda: connection.snapshot()[0])
        return connection
    def wait(self, predicate):
        deadline = time.monotonic() + 3
        while not predicate():
            self.app.update(time.monotonic())
            time.sleep(.005)
            self.assertLess(time.monotonic(), deadline)

    def test_live_typing_and_enter_cross_the_socket_in_order(self):
        connection = self.connect()
        self.assertEqual(self.app.control.listener.getsockname()[0], "127.0.0.1")
        connection.send({"type": "edit", "text": "The cat", "cursor": 7})
        self.wait(lambda: self.app.input.text == "The cat")
        self.assertEqual(self.pipeline.starts, [])
        connection.send({"type": "edit", "text": "The cat is dreaming", "cursor": 19})
        connection.send({"type": "key", "key": "enter"})
        self.wait(lambda: self.app.state == "THINKING")
        self.assertEqual(self.pipeline.starts, ["The cat is dreaming"])
        self.wait(lambda: connection.snapshot()[2].get("state") == "THINKING")

    def test_fragmented_messages_and_invalid_input_do_not_submit(self):
        sock = socket.create_connection(("127.0.0.1", self.app.control.port))
        self.addCleanup(sock.close)
        sock.sendall(b'{"type":"edit","text":"water",')
        self.app.update(0)
        self.assertEqual(self.app.input.text, "")
        sock.sendall(b'"cursor":5}\n')
        self.wait(lambda: self.app.input.text == "water")
        invalid = [{"type": "edit", "text": "bad", "cursor": 999},
                   {"type": "edit", "text": "bad", "cursor": True},
                   {"type": "edit", "text": "x" * 4097, "cursor": 0},
                   {"type": "key", "key": "quit"}]
        sock.sendall("".join(json.dumps(m) + "\n" for m in invalid).encode())
        for _ in range(5):
            self.app.update(0)
        self.assertEqual(self.app.input.text, "water")
        self.assertTrue(self.app.running)
        self.assertEqual(self.pipeline.starts, [])

    def test_complete_new_input_and_cancel_keep_server_mosaic(self):
        connection = self.connect()
        connection.send({"type": "edit", "text": "water", "cursor": 5})
        connection.send({"type": "key", "key": "enter"})
        self.wait(lambda: self.app.state == "THINKING")
        self.pipeline.ready(["water"])
        self.wait(lambda: self.app.state == "COMPLETE")
        tile = self.app.mosaic.tiles[0]
        connection.send({"type": "key", "key": "enter"})
        self.wait(lambda: self.app.state == "INPUT")
        self.assertIsNotNone(self.app.background)
        connection.send({"type": "edit", "text": "new prompt", "cursor": 10})
        connection.send({"type": "key", "key": "cancel"})
        self.wait(lambda: self.app.state == "COMPLETE")
        self.assertIs(self.app.mosaic.tiles[0], tile)

    def test_disconnect_during_generation_does_not_restart_or_stop_it(self):
        connection = self.connect()
        connection.send({"type": "edit", "text": "water", "cursor": 5})
        connection.send({"type": "key", "key": "enter"})
        self.wait(lambda: self.app.state == "THINKING")
        connection.close()
        self.wait(lambda: self.app.control.client is None)
        self.assertEqual(self.app.state, "THINKING")
        replacement = self.connect()
        self.assertEqual(replacement.snapshot()[2]["state"], "THINKING")
        self.assertEqual(self.pipeline.starts, ["water"])

    def test_reconnect_does_not_replay_a_submission(self):
        connection = self.connect()
        connection.send({"type": "edit", "text": "water", "cursor": 5})
        connection.send({"type": "key", "key": "enter"})
        self.wait(lambda: self.app.state == "THINKING")
        first_epoch = connection.snapshot()[1]
        self.app.control.disconnect()
        self.wait(lambda: connection.snapshot()[1] > first_epoch)
        self.assertEqual(self.pipeline.starts, ["water"])

    def test_native_paste_preserves_unicode_and_replaces_selected_text(self):
        self.app.input.text = "old"
        self.app.input.cursor = 3
        self.app.input.select_all = True
        with patch("pygame.scrap.get_init", return_value=True), patch("pygame.scrap.set_mode"), \
             patch("pygame.scrap.get", return_value="café\nwater\0".encode()):
            self.app.input.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_v, mod=pygame.KMOD_META))
        self.assertEqual(self.app.input.text, "café water")
        self.assertEqual(self.app.input.cursor, 10)

    def test_controller_cancels_connection_attempts_cleanly(self):
        connection = Connection(self.app.control.port)
        connection.close()
        self.assertFalse(connection.thread.is_alive())

    def test_remote_enter_interrupts_thinking_and_allows_a_new_prompt(self):
        connection = self.connect()
        connection.send({"type": "edit", "text": "old", "cursor": 3})
        connection.send({"type": "key", "key": "enter"})
        self.wait(lambda: self.app.state == "THINKING")
        connection.send({"type": "key", "key": "enter"})
        self.wait(lambda: self.app.state == "INPUT")
        self.assertEqual(self.app.input.text, "")
        connection.send({"type": "edit", "text": "new", "cursor": 3})
        connection.send({"type": "key", "key": "enter"})
        self.wait(lambda: self.app.state == "THINKING")
        self.assertEqual(self.pipeline.starts, ["old", "new"])

    def test_remote_enter_freezes_playback_and_preserves_partial_mosaic(self):
        connection = self.connect()
        connection.send({"type": "edit", "text": "water", "cursor": 5})
        connection.send({"type": "key", "key": "enter"})
        self.wait(lambda: self.app.state == "THINKING")
        self.pipeline.ready(["water", "dream", "moon"])
        self.wait(lambda: self.app.state == "PLAYBACK")
        count = self.app.mosaic.count
        connection.send({"type": "key", "key": "enter"})
        self.wait(lambda: self.app.state == "INPUT")
        self.app.update(time.monotonic() + 100)
        self.assertEqual(self.app.mosaic.count, count)
        self.assertIsNotNone(self.app.background)


if __name__ == "__main__":
    unittest.main(verbosity=2)
