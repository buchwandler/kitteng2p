from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache
from importlib.resources import files
from types import MappingProxyType
from typing import Literal


@dataclass(frozen=True, slots=True)
class KittenTTS2Profile:
    family: str
    language: str
    phonemizer_version: Literal["v1", "v2"]
    espeak_language: str
    vocabulary: Mapping[str, int]
    frame_prefix_id: int
    frame_suffix_ids: tuple[int, ...]


@cache
def load_tts2_profile(family: str, language: str) -> KittenTTS2Profile:
    """Load a packaged Kitten TTS 2 family and language profile."""
    data_dir = files("kitteng2p").joinpath("data", "tts2")
    with data_dir.joinpath("profiles.json").open(encoding="utf-8") as file:
        profiles = json.load(file)

    try:
        family_config = profiles["families"][family]
    except KeyError as exc:
        raise ValueError(f"unsupported Kitten TTS 2 family {family!r}") from exc
    try:
        espeak_language = family_config["languages"][language]
    except KeyError as exc:
        supported = ", ".join(sorted(family_config["languages"]))
        raise ValueError(
            f"Kitten TTS 2 {family} does not support language {language!r}; "
            f"supported languages: {supported}"
        ) from exc

    with data_dir.joinpath(family_config["vocabulary"]).open(encoding="utf-8") as file:
        vocabulary = MappingProxyType(json.load(file))
    framing = profiles["framing"]
    return KittenTTS2Profile(
        family=family,
        language=language,
        phonemizer_version=family_config["phonemizer_version"],
        espeak_language=espeak_language,
        vocabulary=vocabulary,
        frame_prefix_id=framing["prefix_id"],
        frame_suffix_ids=tuple(framing["suffix_ids"]),
    )
