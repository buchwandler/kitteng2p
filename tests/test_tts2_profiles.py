from __future__ import annotations

import pytest

from kitteng2p import load_tts2_profile


@pytest.mark.parametrize(
    ("family", "languages", "version"),
    [
        ("nano", {"en", "de", "es", "fr", "hi", "it", "pt", "ru"}, "v1"),
        ("pico", {"en", "de", "es", "fr", "hi", "it", "pt", "ru"}, "v1"),
        (
            "mini",
            {
                "da",
                "de",
                "en",
                "es",
                "fi",
                "fr",
                "hi",
                "it",
                "ja",
                "ko",
                "nl",
                "pt",
                "ru",
                "sv",
                "sw",
                "tr",
            },
            "v2",
        ),
    ],
)
def test_packaged_tts2_profiles_preserve_family_language_contract(
    family: str, languages: set[str], version: str
) -> None:
    profile = load_tts2_profile(family, "en")

    assert profile.family == family
    assert profile.phonemizer_version == version
    assert profile.frame_prefix_id == 0
    assert profile.frame_suffix_ids == (10, 0)
    assert {language for language in languages if _supports(family, language)} == languages
    assert profile.espeak_language == "en-us"
    assert profile.vocabulary[" "] == 16
    if family == "mini":
        assert profile.vocabulary["ʉ"] == 29
    else:
        assert "ʉ" not in profile.vocabulary


def _supports(family: str, language: str) -> bool:
    try:
        load_tts2_profile(family, language)
    except ValueError:
        return False
    return True


def test_tts2_profile_rejects_unknown_family_and_unsupported_language() -> None:
    with pytest.raises(ValueError, match="unsupported Kitten TTS 2 family"):
        load_tts2_profile("large", "en")
    with pytest.raises(ValueError, match="does not support language"):
        load_tts2_profile("nano", "ja")
