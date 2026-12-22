"""Music generation: the MusicGenerator interface and its factory."""

from __future__ import annotations

from trame.config import FAL_KEY_NAME, Config, get_secret
from trame.costs import CostLog
from trame.music.base import GeneratedAudio, MusicGenerator, MusicRequest

__all__ = ["GeneratedAudio", "MusicGenerator", "MusicRequest", "make_music_generator"]


def make_music_generator(config: Config, costs: CostLog) -> MusicGenerator:
    """Build the configured generator. The key is passed explicitly, never via os.environ."""
    import fal_client

    from trame.music.fal import ElevenLabsMusicGenerator, FalMusicGenerator

    client = fal_client.SyncClient(key=get_secret(FAL_KEY_NAME))
    cls = ElevenLabsMusicGenerator if config.music.active.api == "elevenlabs" else FalMusicGenerator
    return cls(config.music, client, costs)
