"""Token-driven stereo synthesis and display-triggered, two-server transport."""
from collections import deque
from dataclasses import replace
import math
import os
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import numpy as np
import pygame

from growing_mosaic.audio import StereoSynth, AudioEngine
from growing_mosaic.config import Config
from growing_mosaic.controller import Connection
from growing_mosaic.gpt2_generator import Word, display_sequence, token_spans
from growing_mosaic.main import App
from growing_mosaic.sonification import sound_parameters
from growing_mosaic.tests.test_artwork import FakePipeline, prepared
from growing_mosaic.wall import quadrant_rect


PARAMETERS = {"frequency": 220, "amplitude": .12, "waveform": "sine", "mod_rate": 1, "mod_depth": .5}


def record(token_id=100, probability=.2, uncertainty=.5):
    return {"token_id": token_id, "probability": probability, "entropy": 2,
            "uncertainty": uncertainty, "provided": False}


class Synthesis(unittest.TestCase):
    def test_cluster_channels_are_independent(self):
        synth = StereoSynth()
        synth.note(0, PARAMETERS)
        output = synth.render(5000)
        self.assertTrue(np.any(output[:, 0]))
        self.assertFalse(np.any(output[:, 1]))
        synth.note(1, {**PARAMETERS, "frequency": 330})
        output = synth.render(5000)
        self.assertTrue(np.any(output[:, 1]))
        self.assertFalse(np.array_equal(output[:, 0], output[:, 1]))

    def test_fifth_note_releases_oldest_without_a_fifth_oscillator(self):
        synth = StereoSynth()
        for frequency in (110, 220, 330, 440):
            synth.note(0, {**PARAMETERS, "frequency": frequency})
        synth.render(5000)
        synth.note(0, {**PARAMETERS, "frequency": 550})
        oldest = min(synth.slots[0], key=lambda slot: slot.voice.parameters["frequency"])
        self.assertEqual(oldest.voice.parameters["frequency"], 110)
        self.assertEqual(oldest.pending["frequency"], 550)
        self.assertIsNotNone(oldest.voice.release_left)
        self.assertEqual(sum(slot.voice is not None for slot in synth.slots[0]), 4)
        synth.render(2000)
        self.assertEqual(oldest.voice.parameters["frequency"], 550)
        for index in range(100):
            synth.note(index % 2, PARAMETERS)
            synth.render(512)
            self.assertTrue(all(sum(s.voice is not None for s in group) <= 4 for group in synth.slots))

    def test_volume_envelopes_stop_and_limiting(self):
        synth = StereoSynth(volume=1)
        for cluster in range(2):
            for _ in range(4):
                synth.note(cluster, {**PARAMETERS, "amplitude": 100, "waveform": "square"})
        output = synth.render(12000)
        self.assertTrue(np.isfinite(output).all())
        self.assertLess(np.max(np.abs(output)), .85)
        self.assertEqual(float(output[0, 0]), 0)
        synth.stop(0)
        synth.render(12000)
        output = synth.render(512)
        self.assertFalse(np.any(output[:, 0]))
        self.assertTrue(np.any(output[:, 1]))
        synth.target_volume = 0
        synth.render(4000)
        self.assertFalse(np.any(synth.render(512)))

    def test_invalid_parameters_cannot_poison_the_mixer(self):
        synth = StereoSynth()
        for p in ({}, {**PARAMETERS, "frequency": float("nan")}, {**PARAMETERS, "waveform": "bad"}):
            synth.note(0, p)
        self.assertFalse(np.any(synth.render(512)))

    def test_measured_probability_and_uncertainty_drive_parameters(self):
        low = sound_parameters(Word("water", "water", (record(probability=.01, uncertainty=.1),)))
        high = sound_parameters(Word("water", "water", (record(probability=.8, uncertainty=.9),)))
        self.assertEqual(low["frequency"], high["frequency"])
        self.assertLess(low["amplitude"], high["amplitude"])
        self.assertLess(low["mod_rate"], high["mod_rate"])
        self.assertLess(low["mod_depth"], high["mod_depth"])
        other = sound_parameters(Word("dream", "dream", (record(token_id=101),)))
        self.assertNotEqual(other["frequency"], low["frequency"])
        self.assertIsNone(sound_parameters(Word("unknown", "unknown")))

    def test_dummy_playback_runs_in_background_and_closes(self):
        engine = AudioEngine(volume=.05)
        try:
            engine.send(0, {"kind": "word", "parameters": PARAMETERS})
            engine.send(1, {"kind": "word", "parameters": {**PARAMETERS, "frequency": 330}})
            time.sleep(.07)
            self.assertTrue(engine.thread.is_alive())
        finally:
            engine.close()
        self.assertFalse(engine.thread.is_alive())


class TokenMeasurements(unittest.TestCase):
    def test_observer_records_the_actual_top_k_distribution(self):
        import torch
        from growing_mosaic_feasibility.token_statistics import TokenStatistics
        observer = TokenStatistics(torch, [1], .7, 2)
        scores = torch.tensor([[0., 1., 2., 3.]])
        self.assertTrue(torch.equal(observer(torch.tensor([[1]]), scores), scores))
        observer(torch.tensor([[1, 3]]), torch.tensor([[3., 2., 1., 0.]]))
        records = observer.finish([3, 0])
        expected = float(torch.softmax(torch.tensor([2., 3.]) / .7, -1)[1])
        self.assertAlmostEqual(records[1]["probability"], expected, places=6)
        self.assertIsNone(records[0]["probability"])
        self.assertEqual([r["token_id"] for r in records], [1, 3, 0])
        self.assertTrue(all(0 <= r["uncertainty"] <= 1 for r in records[1:]))

    def test_provided_prompt_tokens_use_real_base_model_logits(self):
        import torch
        from growing_mosaic_feasibility.token_statistics import TokenStatistics
        observer = TokenStatistics(torch, [1, 2, 3], 1.0, 2)
        logits = torch.tensor([[[0., 1., 2., 3.], [3., 2., 1., 0.], [1., 1., 1., 1.]]])
        observer.observe_prompt(None, None, SimpleNamespace(logits=logits))
        self.assertAlmostEqual(observer.prompt[1]["probability"], float(logits[0, 0].softmax(-1)[2]))
        self.assertTrue(observer.prompt[1]["provided"])

    def test_split_bpe_and_unicode_tokens_stay_with_the_displayed_word(self):
        from transformers.models.gpt2.tokenization_gpt2 import bytes_to_unicode
        encoded = bytes_to_unicode()
        class Tokenizer:
            all_special_ids = [99]
            mapping = {1: "wa", 2: "ter", 3: encoded[32] + "dream",
                       4: encoded[0xe6], 5: encoded[0xb0], 6: encoded[0xb4]}
            def convert_ids_to_tokens(self, token_id):
                return self.mapping[token_id]
        spans = token_spans(Tokenizer(), [record(i) for i in (1, 2, 3)], "water dream")
        words = display_sequence("water", "water dream", False, spans)
        self.assertEqual([[r["token_id"] for r in word.tokens] for word in words], [[1, 2], [3]])
        spans = token_spans(Tokenizer(), [record(i) for i in (4, 5, 6)], "水")
        words = display_sequence("水", "水", False, spans)
        self.assertEqual([r["token_id"] for r in words[0].tokens], [4, 5, 6])

    def test_horizontal_garlic_has_four_adjacent_viewports(self):
        views = [quadrant_rect((1920, 1080), index, columns=4) for index in range(4)]
        self.assertEqual([r.x for r in views], [0, 1920, 3840, 5760])
        self.assertTrue(all(r.y == 0 and r.height == 1080 for r in views))


class DisplaySoundTransport(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.apps, self.connections = [], []
        for cluster in ("A", "B"):
            config = replace(Config(), size=(640, 480), sound_events=True,
                             cluster_id=cluster, credits_dir=Path(self.folder.name))
            app = App(config, pipeline=FakePipeline(), control_port=0)
            self.apps.append(app)
            self.connections.append(Connection(app.control.port))
        self.wait(lambda: all(connection.snapshot()[0] for connection in self.connections))

    def tearDown(self):
        for connection in self.connections:
            connection.close()
        for app in self.apps:
            app.close()
        self.folder.cleanup()

    def wait(self, predicate):
        deadline = time.monotonic() + 3
        while not predicate():
            for app in self.apps:
                app.update(time.monotonic())
            time.sleep(.005)
            self.assertLess(time.monotonic(), deadline)

    def test_one_prompt_reaches_both_and_audio_waits_for_actual_presentation(self):
        for connection in self.connections:
            connection.send({"type": "submit", "text": "water dream"})
        self.wait(lambda: all(app.pipeline.starts for app in self.apps))
        self.assertEqual([app.pipeline.starts for app in self.apps], [["water dream"], ["water dream"]])
        for index, app in enumerate(self.apps):
            app.pipeline.ready(["water"])
            word = Word("water", "water", (record(100 + index),))
            app.pipeline.queue = deque([prepared(word)])
            app.pipeline.allow_take = False
        for connection in self.connections:
            connection.drain_audio()
        for app in self.apps:
            app.update(time.monotonic())
            app.presented(time.monotonic())
            self.assertEqual(app.pending_sounds, [])
            app.pipeline.allow_take = True
            app.update(time.monotonic())
            self.assertEqual(len(app.pending_sounds), 1)
        # Publishing a displayed count never itself emits a note before flip.
        for app in self.apps:
            app.control.poll()
        time.sleep(.04)
        self.assertFalse(any(event["kind"] == "word" for c in self.connections for event in c.drain_audio()))
        for app in self.apps:
            app.presented(time.monotonic())
        received = [[], []]
        def have_notes():
            for index, connection in enumerate(self.connections):
                received[index].extend(connection.drain_audio())
            return all(any(e["kind"] == "word" for e in events) for events in received)
        self.wait(have_notes)
        notes = [[e for e in events if e["kind"] == "word"] for events in received]
        self.assertEqual([len(events) for events in notes], [1, 1])
        self.assertNotEqual(notes[0][0]["parameters"]["frequency"], notes[1][0]["parameters"]["frequency"])
        for connection in self.connections:
            connection.send({"type": "stop"})
        self.wait(lambda: all(app.state == "INPUT" for app in self.apps))
