from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from g2lex.format import pack_typed

from kitteng2p import (
    KittenG2PConfig,
    KittenTTS2G2P,
    PronunciationOverride,
)


@dataclass
class FakeBackend:
    output: str = "hə"
    calls: list[tuple[str, str]] | None = None
    close_calls: int = 0

    def __post_init__(self) -> None:
        if self.calls is None:
            self.calls = []

    def phonemize(self, text: str, *, language: str) -> str:
        assert self.calls is not None
        self.calls.append((text, language))
        return self.output

    def close(self) -> None:
        self.close_calls += 1


def test_model_profile_encodes_with_its_vocabulary_and_reports_dropped_symbols() -> None:
    nano_backend = FakeBackend("həʉg🙂")
    with KittenTTS2G2P("nano", "en", backend=nano_backend) as nano:
        nano_result = nano.phonemize_prepared("text")

    mini_backend = FakeBackend("həʉg🙂")
    with KittenTTS2G2P("mini", "en", backend=mini_backend) as mini:
        mini_result = mini.phonemize_prepared("text")

    assert nano_result.phonemes == "hə"
    assert nano_result.dropped_symbols == ("ʉ", "g", "🙂")
    assert nano_result.token_ids == (
        0,
        nano.profile.vocabulary["h"],
        nano.profile.vocabulary["ə"],
        10,
        0,
    )
    assert mini_result.phonemes == "həʉɡ"
    assert mini_result.dropped_symbols == ("🙂",)
    assert mini_result.token_ids == (
        0,
        mini.profile.vocabulary["h"],
        mini.profile.vocabulary["ə"],
        mini.profile.vocabulary["ʉ"],
        mini.profile.vocabulary["ɡ"],
        10,
        0,
    )
    assert nano_backend.calls == [("text", "en-us")]
    assert mini_backend.calls == [("text", "en-us")]


def test_model_profile_accepts_model_representable_pronunciation_overrides() -> None:
    backend = FakeBackend("ignored")
    with KittenTTS2G2P("mini", "en", backend=backend) as g2p:
        result = g2p.phonemize_prepared(
            "x",
            pronunciation_overrides=(PronunciationOverride(0, 1, "ʉ"),),
        )

    assert result.phonemes == "ʉ"
    assert result.token_ids == (0, 29, 10, 0)
    assert backend.calls == []


def test_lexicon_hit_and_espeak_fallback_are_both_used(tmp_path: Path) -> None:
    path = tmp_path / "words.g2lex"
    path.write_bytes(
        pack_typed(
            {"hello": "hə"},
            metadata={"language": "en", "phoneme_encoding": "ipa", "display_name": "test"},
        )
    )
    backend = FakeBackend("wɜːld")
    config = KittenG2PConfig(g2lex_files=(path,))

    with KittenTTS2G2P("nano", "en", config, backend=backend) as g2p:
        result = g2p.phonemize_prepared("hello world")

    assert result.pronunciation_trace[0].source == "local-g2lex"
    assert result.pronunciation_trace[1].source == "espeak"
    assert backend.calls == [(" world", "en-us")]
    assert result.phonemes == "hə wɜːld"


def test_unpronounceable_words_and_unrepresentable_symbols_are_reported() -> None:
    backend = FakeBackend("🙂")
    with KittenTTS2G2P("nano", "en", backend=backend) as g2p:
        result = g2p.phonemize_prepared("unknown")

    assert result.phonemes == ""
    assert result.dropped_symbols == ("🙂",)
    assert result.unpronounceable_words == ("unknown",)
    assert {item.code for item in result.diagnostics} == {
        "unpronounceable_words",
        "unrepresentable_symbols",
    }


def test_close_is_idempotent_and_injected_backend_remains_caller_owned() -> None:
    backend = FakeBackend()
    g2p = KittenTTS2G2P("nano", "en", backend=backend)

    g2p.close()
    g2p.close()

    assert backend.close_calls == 0
