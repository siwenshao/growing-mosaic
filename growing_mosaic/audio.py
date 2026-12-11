"""One lightweight stereo synthesizer on the Mac; four fixed slots per cluster."""
import math
from queue import Empty, Full, Queue
import threading
import time

import numpy as np


class Voice:
    def __init__(self, parameters, sample_rate):
        self.parameters = parameters
        self.sample_rate = sample_rate
        self.phase = self.mod_phase = 0.0
        self.age = 0
        self.attack = max(1, int(.08 * sample_rate))
        self.release_left = None
        self.release_length = 1
        self.release_gain = 1.0

    def release(self, seconds):
        if self.release_left is None:
            self.release_length = max(1, int(seconds * self.sample_rate))
            self.release_left = self.release_length
            self.release_gain = min(1.0, self.age / self.attack)

    def render(self, count):
        p = self.parameters
        offsets = np.arange(count, dtype=np.float64)
        phase = self.phase + offsets * (2 * math.pi * p["frequency"] / self.sample_rate)
        modulation = self.mod_phase + offsets * (2 * math.pi * p["mod_rate"] / self.sample_rate)
        phase += p["mod_depth"] * np.sin(modulation)
        waveform = p["waveform"]
        if waveform == "sine":
            signal = np.sin(phase)
        elif waveform == "triangle":
            signal = sum((-1) ** ((k - 1) // 2) * np.sin(k * phase) / k**2 for k in (1, 3, 5, 7, 9)) * (8 / math.pi**2)
        elif waveform == "square":
            signal = sum(np.sin(k * phase) / k for k in (1, 3, 5, 7, 9)) * (4 / math.pi)
        else:
            signal = sum((-1) ** (k + 1) * np.sin(k * phase) / k for k in range(1, 9)) * (2 / math.pi)
        if self.release_left is None:
            envelope = np.minimum(1.0, (self.age + offsets) / self.attack)
        else:
            envelope = self.release_gain * np.maximum(0.0, (self.release_left - offsets) / self.release_length)
            self.release_left = max(0, self.release_left - count)
        self.age += count
        self.phase = (self.phase + count * 2 * math.pi * p["frequency"] / self.sample_rate) % (2 * math.pi)
        self.mod_phase = (self.mod_phase + count * 2 * math.pi * p["mod_rate"] / self.sample_rate) % (2 * math.pi)
        return signal * envelope * p["amplitude"]


class Slot:
    def __init__(self):
        self.voice = None
        self.pending = None
        self.order = -1

    def start(self, parameters, order, sample_rate):
        self.order = order
        if self.voice is None:
            self.voice = Voice(parameters, sample_rate)
        else:
            # A short release finishes before its successor starts: no fifth
            # oscillator or unbounded release tail is added to this cluster.
            self.voice.release(.035)
            self.pending = parameters

    def render(self, count, sample_rate):
        output = np.zeros(count, dtype=np.float64)
        if self.voice is None:
            return output
        split = count if self.voice.release_left is None else min(count, self.voice.release_left)
        output[:split] = self.voice.render(split)
        if self.voice.release_left == 0:
            self.voice = Voice(self.pending, sample_rate) if self.pending is not None else None
            self.pending = None
            if self.voice is not None and split < count:
                output[split:] = self.voice.render(count - split)
        return output


class StereoSynth:
    def __init__(self, sample_rate=44100, volume=.25):
        self.sample_rate = sample_rate
        self.volume = self.target_volume = min(1.0, max(0.0, volume))
        self.slots = [[Slot() for _ in range(4)] for _ in range(2)]
        self.sequence = 0

    def note(self, cluster, parameters):
        if cluster not in (0, 1) or not isinstance(parameters, dict):
            return
        p = dict(parameters)
        for name, low, high in (("frequency", 40, 1800), ("amplitude", 0, .2),
                                ("mod_rate", .05, 12), ("mod_depth", 0, 3)):
            try:
                value = float(p[name])
            except (KeyError, TypeError, ValueError):
                return
            if not math.isfinite(value):
                return
            p[name] = min(high, max(low, value))
        if p.get("waveform") not in ("sine", "triangle", "saw", "square"):
            return
        slot = min(self.slots[cluster], key=lambda s: (s.voice is not None, s.order))
        self.sequence += 1
        slot.start(p, self.sequence, self.sample_rate)

    def stop(self, cluster=None):
        for index in range(2) if cluster is None else (cluster,):
            for slot in self.slots[index]:
                slot.pending = None
                if slot.voice is not None:
                    slot.voice.release(.25)

    def render(self, count):
        output = np.zeros((count, 2), dtype=np.float64)
        for cluster in range(2):
            for slot in self.slots[cluster]:
                output[:, cluster] += slot.render(count, self.sample_rate)
        end_volume = self.volume + (self.target_volume - self.volume) * min(1, count / (self.sample_rate * .025))
        output *= np.linspace(self.volume, end_volume, count)[:, None]
        self.volume = end_volume
        # Smooth output limiting applies after both channel sums and volume.
        return (.85 * np.tanh(output / .85)).astype(np.float32)


class AudioEngine:
    def __init__(self, volume=.25, sample_rate=44100, block_size=512, device=None):
        import pygame
        self.pygame = pygame
        pygame.mixer.init(frequency=sample_rate, size=-16, channels=2,
                          buffer=block_size, allowedchanges=0, devicename=device)
        self.channel = pygame.mixer.Channel(0)
        self.synth = StereoSynth(sample_rate, volume)
        self.block_size = block_size
        self.events = Queue(maxsize=64)
        self.stopped = threading.Event()
        self.closing_at = None
        self.dropped_events = 0
        self.thread = threading.Thread(target=self._run, name="central-stereo-mixer", daemon=True)
        self.thread.start()

    def send(self, cluster, event):
        try:
            self.events.put_nowait((cluster, event))
        except Full:
            self.dropped_events += 1

    def set_volume(self, value):
        self.synth.target_volume = min(1.0, max(0.0, float(value)))

    def _run(self):
        try:
            while not self.stopped.is_set():
                while True:
                    try:
                        cluster, event = self.events.get_nowait()
                    except Empty:
                        break
                    if event["kind"] == "word":
                        self.synth.note(cluster, event["parameters"])
                    elif event["kind"] == "stop":
                        self.synth.stop(cluster)
                if self.closing_at is not None:
                    if time.monotonic() >= self.closing_at:
                        break
                if self.channel.get_busy() and self.channel.get_queue() is not None:
                    self.stopped.wait(.002)
                    continue
                pcm = np.ascontiguousarray(self.synth.render(self.block_size) * 32767, dtype=np.int16)
                sound = self.pygame.sndarray.make_sound(pcm)
                if self.channel.get_busy():
                    self.channel.queue(sound)
                else:
                    self.channel.play(sound)
        finally:
            self.channel.stop()

    def close(self):
        self.send(None, {"kind": "stop"})
        self.closing_at = time.monotonic() + .3
        self.thread.join(timeout=1)
        self.stopped.set()
        self.thread.join(timeout=1)
        self.pygame.mixer.quit()
