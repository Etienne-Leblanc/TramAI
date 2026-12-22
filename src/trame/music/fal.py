"""fal.ai implementations of MusicGenerator: Stable Audio 3 Medium and ElevenLabs Music."""

from __future__ import annotations

import io
import re
import time
import urllib.request
import wave
from collections.abc import Callable
from typing import Any, Protocol

from trame.config import MusicConfig
from trame.costs import CostLog
from trame.music.base import GeneratedAudio, MusicGenerator, MusicRequest

DOWNLOAD_TIMEOUT_S = 120


class FalClientLike(Protocol):
    def subscribe(self, application: str, arguments: Any, **kwargs: Any) -> Any: ...

    def upload(self, data: bytes, content_type: str, **kwargs: Any) -> str: ...


def download(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=DOWNLOAD_TIMEOUT_S) as response:
        return response.read()


class FalMusicGenerator(MusicGenerator):
    """Stable Audio 3 on fal.ai. Subclasses change the arguments and how the audio is decoded."""

    def __init__(
        self,
        music: MusicConfig,
        client: FalClientLike,
        costs: CostLog,
        fetch: Callable[[str], bytes] = download,
    ) -> None:
        self.music = music
        self.model = music.active
        self.client = client
        self.costs = costs
        self.fetch = fetch

    def build_arguments(self, request: MusicRequest) -> dict[str, Any]:
        args: dict[str, Any] = {
            "prompt": request.prompt,
            "negative_prompt": request.negative_prompt,
            "duration": request.duration_s,
            "num_inference_steps": self.music.num_inference_steps,
            "enable_prompt_expansion": self.music.enable_prompt_expansion,
            "output_format": self.music.active_output_format,
        }
        if request.seed is not None:
            args["seed"] = request.seed
        return args

    def decode(self, audio: bytes, request: MusicRequest) -> tuple[bytes, str]:
        """The downloaded file as saved, and its format."""
        return audio, self.music.active_output_format

    def generate(self, request: MusicRequest, *, step: str) -> GeneratedAudio:
        start = time.monotonic()
        endpoint, price = self.model.text_to_audio, self.model.price_for(request.duration_s)
        arguments = self.build_arguments(request)
        if request.guide is not None:
            if self.model.audio_to_audio is None:
                raise ValueError(f"'{self.music.model}' cannot follow an audio guide")
            endpoint, price = self.model.audio_to_audio, self.model.price_per_guided_generation
            arguments["audio_url"] = self.client.upload(request.guide, "audio/wav")
            arguments["init_noise_level"] = request.guide_noise
        result = self.client.subscribe(endpoint, arguments=arguments)
        # The call is billed as soon as it returns: log it before anything else can fail.
        entry = self.costs.record_music(
            step=step,
            model=self.music.model,
            price_per_generation=price,
            generations=1,
            audio_seconds=request.duration_s,
        )
        try:
            url = result["audio"]["url"]
        except (KeyError, TypeError):
            raise RuntimeError(f"Unexpected fal.ai response: {result!r}") from None
        audio, audio_format = self.decode(self.fetch(url), request)
        return GeneratedAudio(
            audio=audio,
            format=audio_format,
            model=self.music.model,
            seed=result.get("seed"),
            generation_time_s=time.monotonic() - start,
            cost_usd=entry.cost_usd,
        )


_PCM_FORMAT = re.compile(r"^pcm_(?P<rate>\d+)$")


def pcm_to_wav(pcm: bytes, sample_rate: int, expected_s: float) -> bytes:
    """Wrap raw 16-bit little-endian PCM in a WAV header.

    Raw PCM does not say how many channels it holds: the count whose length is
    closest to the requested duration wins.
    """
    mono_s = len(pcm) / (2 * sample_rate)
    channels = 2 if abs(mono_s / 2 - expected_s) < abs(mono_s - expected_s) else 1
    frame = 2 * channels
    pcm = pcm[: len(pcm) - len(pcm) % frame]
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(sample_rate)
        w.writeframes(pcm)
    return out.getvalue()


class ElevenLabsMusicGenerator(FalMusicGenerator):
    """ElevenLabs Music on fal.ai: a plain prompt, always instrumental, PCM wrapped in WAV.

    It has no negative prompt, and its seed only works with a composition plan.
    """

    supports_negative_prompt = False

    def build_arguments(self, request: MusicRequest) -> dict[str, Any]:
        return {
            "prompt": request.prompt,
            "force_instrumental": True,
            "music_length_ms": round(request.duration_s * 1000),
            "output_format": self.music.active_output_format,
        }

    def decode(self, audio: bytes, request: MusicRequest) -> tuple[bytes, str]:
        if audio[:4] == b"RIFF":  # already a WAV file
            return audio, "wav"
        match = _PCM_FORMAT.match(self.music.active_output_format)
        if not match:
            return audio, self.music.active_output_format.split("_")[0]
        return pcm_to_wav(audio, int(match["rate"]), request.duration_s), "wav"
