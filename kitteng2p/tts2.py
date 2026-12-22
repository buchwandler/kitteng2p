from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any

from .api import KittenG2P
from .backends.base import PhonemeBackend
from .config import KittenG2PConfig
from .profiles import KittenTTS2Profile, load_tts2_profile
from .types import (
    LinguisticToken,
    PhonemizeResult,
    PronunciationDiagnostic,
    PronunciationOverride,
)

_V1_FOLD = {
    "\u032a": "",
    "\u0329": "",
    "\u030d": "",
    "\u032f": "",
    "\u026d": "l",
    "\u026b": "l",
    "\u0275": "ø",
    "\u03b5": "ɛ",
    "\u0005": "",
    "\u0006": "",
    "\u0007": "",
    "\u0008": "",
    "{": "",
    "}": "",
    "[": "",
    "]": "",
    "\u00bf": "",
    "\u00a1": "",
    "\u202f": " ",
}
_V2_FOLD_EXTRA = {
    "\u2009": " ",
    "\t": " ",
    "«": "",
    "»": "",
    "‘": "",
    "’": "",
    "'": "",
    "~": "",
    "·": "",
    "#": "",
    "g": "ɡ",
}
_TEXT_MAP = {
    "hi": {"।": ".", "॥": "."},
    "ar": {"؟": "?"},
}
_HI_FLAP = re.compile("[ड़ढ़]|[डढ]़")
_CJK_STRIP = frozenset("-0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ")
_WORD_RE = re.compile(r"[^\W_]+(?:['’][^\W_]+)*", re.UNICODE)


class KittenTTS2G2P:
    """Convert prepared text to model-specific Kitten TTS 2 phonemes and IDs."""

    def __init__(
        self,
        family: str,
        language: str,
        config: KittenG2PConfig | None = None,
        *,
        backend: PhonemeBackend | None = None,
    ) -> None:
        self.profile: KittenTTS2Profile = load_tts2_profile(family, language)
        self.config = replace(
            config or KittenG2PConfig(language=language),
            language=language,
        )
        self._frontend = KittenG2P(
            self.config,
            backend=backend,
            backend_language=self.profile.espeak_language,
            phoneme_symbols=self.profile.vocabulary,
        )
        self._closed = False

    @property
    def backend(self) -> Any:
        return self._frontend.backend

    @property
    def pronunciation_identity(self) -> tuple[dict[str, str | None], ...]:
        return self._frontend.pronunciation_identity

    def phonemize_prepared(
        self,
        text: str,
        *,
        tokens: (
            Sequence[LinguisticToken | Mapping[str, Any]]
            | LinguisticToken
            | Mapping[str, Any]
            | None
        ) = None,
        pronunciation_overrides: (
            Sequence[PronunciationOverride | Mapping[str, Any]]
            | PronunciationOverride
            | Mapping[str, Any]
            | None
        ) = None,
    ) -> PhonemizeResult:
        if self._closed:
            raise RuntimeError("KittenTTS2G2P is closed")
        if not isinstance(text, str):
            raise TypeError("prepared text must be a string")

        backend_text = text
        if self.profile.phonemizer_version == "v2":
            for source, target in _TEXT_MAP.get(self.profile.language, {}).items():
                backend_text = backend_text.replace(source, target)

        result = self._frontend.phonemize_prepared(
            backend_text,
            tokens=tokens,
            pronunciation_overrides=pronunciation_overrides,
        )
        folded = self._fold(result.raw_phonemes, text)
        dropped = tuple(
            dict.fromkeys(symbol for symbol in folded if symbol not in self.profile.vocabulary)
        )
        phonemes = "".join(symbol for symbol in folded if symbol in self.profile.vocabulary)
        ids = tuple(self.profile.vocabulary[symbol] for symbol in phonemes)
        framed_ids = (
            self.profile.frame_prefix_id,
            *ids,
            *self.profile.frame_suffix_ids,
        )

        words = tuple(match.group() for match in _WORD_RE.finditer(text))
        representable = any(
            not symbol.isspace() and symbol in self.profile.vocabulary for symbol in phonemes
        )
        unpronounceable = words if words and not representable else ()
        diagnostics = list(result.diagnostics)
        if dropped:
            diagnostics.append(
                PronunciationDiagnostic(
                    code="unrepresentable_symbols",
                    message=(
                        "Dropped phoneme symbols absent from the "
                        f"{self.profile.family} vocabulary: {dropped!r}"
                    ),
                )
            )
        if unpronounceable:
            diagnostics.append(
                PronunciationDiagnostic(
                    code="unpronounceable_words",
                    message=(f"No representable phonemes were produced for: {unpronounceable!r}"),
                )
            )

        return PhonemizeResult(
            text=text,
            raw_phonemes=result.raw_phonemes,
            phonemes=phonemes,
            token_ids=framed_ids,
            language=self.profile.language,
            dropped_symbols=dropped,
            pronunciation_trace=result.pronunciation_trace,
            diagnostics=tuple(diagnostics),
            unpronounceable_words=unpronounceable,
        )

    def _fold(self, phonemes: str, source_text: str) -> str:
        folds = _V1_FOLD
        if self.profile.phonemizer_version == "v2":
            folds = {**_V1_FOLD, **_V2_FOLD_EXTRA}
        for source, target in folds.items():
            phonemes = phonemes.replace(source, target)

        if self.profile.phonemizer_version == "v2" and self.profile.language == "hi":
            phonemes = phonemes.replace("r.h", "ɽʰ")
            phonemes = re.sub(r"r\.(?=[^\s.,?!;:…])", "ɽ", phonemes)
            if _HI_FLAP.search(source_text):
                phonemes = phonemes.replace("r.", "ɽ")
        if self.profile.phonemizer_version == "v2" and self.profile.language in {"ja", "zh"}:
            phonemes = "".join(symbol for symbol in phonemes if symbol not in _CJK_STRIP)
        return phonemes

    def close(self) -> None:
        if self._closed:
            return
        self._frontend.close()
        self._closed = True

    def __enter__(self) -> KittenTTS2G2P:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()
