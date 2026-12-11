"""Defaults live here; commonly changed options are also command-line flags."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import os


@dataclass
class Config:
    size: tuple[int, int] = (1280, 800)
    fullscreen: bool = False
    rows: int = 4
    columns: int = 4
    physical_screens: int = 1
    wall_layout: tuple[int, int] = (2, 2)
    cluster_id: str = "A"
    sound_events: bool = False
    image_fitting: str = "cover_center_crop"
    model: str = "openai-community/gpt2"
    temperature: float = 1.0
    top_k: int = 50
    max_new_tokens: int = 512
    cpu_threads: int = 2
    local_only: bool = False
    revision: str = "main"
    candidate_limit: int = 20
    recent_history: int = 10
    metadata_cache: int = 64
    prefetch: int = 10
    playback_interval: float = 1.0
    image_workers: int = 3
    max_download_bytes: int = 2_000_000
    max_decoded_pixels: int = 4_000_000
    contact: str = os.getenv("WIKIMEDIA_CONTACT", "sishao@ucsd.edu")
    user_agent: str | None = None
    request_interval: float = .25
    http_timeout: tuple[float, float] = (5, 10)
    stream_deadline: float = 30
    retries: int = 2
    input_font_size: int = 168
    caption_font_size: int = 96
    blur_strength: float = 4.0
    blur_downscale: int = 6
    dim_opacity: int = 100
    credits_dir: Path = Path(__file__).parent / "credits"

    def validate(self):
        if min(self.size) < 320 or self.rows < 1 or self.columns < 1:
            raise ValueError("Window dimensions must be at least 320; grid dimensions must be positive.")
        if self.rows > self.size[1] or self.columns > self.size[0]:
            raise ValueError("Grid rows/columns cannot exceed the canvas dimensions in pixels.")
        if self.caption_font_size < 1:
            raise ValueError("Caption font size must be positive.")
        if self.cluster_id not in ("A", "B"):
            raise ValueError("Cluster ID must be A or B.")
        if min(self.wall_layout) < 1 or self.wall_layout[0] * self.wall_layout[1] != 4:
            raise ValueError("Wall layout must describe four screens, e.g. 2 2 or 4 1.")
        if self.physical_screens not in (1, 4) or self.image_fitting != "cover_center_crop":
            raise ValueError("Use one or four screens with cover/center cropping.")
        if self.image_workers not in (2, 3) or not 1 <= self.candidate_limit <= 20:
            raise ValueError("Use 2–3 image workers and 1–20 candidates.")
        if not 1 <= self.max_new_tokens <= 512 or self.temperature <= 0 or self.top_k < 1:
            raise ValueError("Use 1–512 new tokens, a positive temperature and top-k.")
        if min(self.prefetch, self.metadata_cache, self.recent_history, self.cpu_threads) < 1:
            raise ValueError("Buffer, cache, history and CPU thread counts must be positive.")
        if self.playback_interval <= 0 or not 1 <= self.max_download_bytes <= 2_000_000:
            raise ValueError("Playback interval must be positive; image downloads may not exceed 2 MB.")
        if self.max_decoded_pixels < 1 or min(self.http_timeout) <= 0 or self.stream_deadline <= 0:
            raise ValueError("Pixel and HTTP limits must be positive.")
        if self.request_interval < 0 or self.retries not in range(4):
            raise ValueError("Request spacing must be nonnegative; retries must be 0–3.")
        if not 0 <= self.dim_opacity <= 255 or self.blur_downscale < 1 or self.blur_strength < 0:
            raise ValueError("Invalid blur/dimming settings.")
        if self.user_agent is not None and (self.contact not in self.user_agent or "\n" in self.user_agent or "\r" in self.user_agent):
            raise ValueError("A custom User-Agent must contain the configured contact and no line breaks.")
