"""Convert known Kitten G2P notation to a conservative IPA scoring string."""

from __future__ import annotations

import unicodedata
from dataclasses import asdict, dataclass

IPA_SYMBOLS = frozenset(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
    "ɑɐɒæɓʙβɔɕçɗɖðəɘɚɛɜɝɞɟʄɡɠɢʛɦɧħɥʜɨɪʝɭɬɫɮʟɱɯɰŋɳɲɴøɵɸ"
    "θœɶʘɹɺɾɻʀʁɽʂʃʈʉʊʋⱱʌɣɤʍχʎʏʑʐʒʔʡʕʢǀǁǂǃ"
    "ˈˌːˑʼʴʰʱʲʷˠˤ˞ⁿˡʳʶˀˁ"
)
NOTATION_MAP = {
    "ε": ("ɛ", "Kitten phonemizer v1 folds Greek epsilon to IPA epsilon"),
    "ʤ": ("d͡ʒ", "canonical IPA tie-bar spelling for the affricate ligature"),
    "ʧ": ("t͡ʃ", "canonical IPA tie-bar spelling for the affricate ligature"),
}
PUNCTUATION_EXTRAS = frozenset("#$%&*+=^_`|~")


@dataclass(frozen=True, slots=True)
class IPAConversion:
    original: str
    ipa: str | None
    status: str
    mappings: tuple[dict[str, str | int], ...]
    removed_punctuation: tuple[dict[str, str | int], ...]
    unsupported_symbols: tuple[dict[str, str | int], ...]
    reason: str | None

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def convert_model_notation(value: str) -> IPAConversion:
    """Apply documented notation aliases and reject symbols outside the IPA repertoire."""
    if not isinstance(value, str):
        return IPAConversion(
            original=str(value),
            ipa=None,
            status="unscored",
            mappings=(),
            removed_punctuation=(),
            unsupported_symbols=(),
            reason="phoneme notation must be a string",
        )

    output: list[str] = []
    mappings: list[dict[str, str | int]] = []
    removed: list[dict[str, str | int]] = []
    unsupported: list[dict[str, str | int]] = []
    for offset, character in enumerate(value):
        mapping = NOTATION_MAP.get(character)
        if mapping is not None:
            target, reason = mapping
            output.append(target)
            mappings.append(
                {"offset": offset, "source": character, "target": target, "reason": reason}
            )
        elif (
            character.isspace()
            or character in IPA_SYMBOLS
            or unicodedata.category(character).startswith("M")
        ):
            output.append(character)
        elif unicodedata.category(character).startswith("P") or character in PUNCTUATION_EXTRAS:
            removed.append({"offset": offset, "symbol": character})
        else:
            unsupported.append(
                {
                    "offset": offset,
                    "symbol": character,
                    "codepoint": f"U+{ord(character):04X}",
                }
            )

    ipa = "".join(output)
    if unsupported:
        return IPAConversion(
            original=value,
            ipa=None,
            status="unscored",
            mappings=tuple(mappings),
            removed_punctuation=tuple(removed),
            unsupported_symbols=tuple(unsupported),
            reason="notation contains symbols without an evidence-backed IPA mapping",
        )
    if not ipa.strip():
        return IPAConversion(
            original=value,
            ipa=None,
            status="unscored",
            mappings=tuple(mappings),
            removed_punctuation=tuple(removed),
            unsupported_symbols=(),
            reason="no phonetic symbols remain after punctuation removal",
        )
    return IPAConversion(
        original=value,
        ipa=ipa,
        status="converted",
        mappings=tuple(mappings),
        removed_punctuation=tuple(removed),
        unsupported_symbols=(),
        reason=None,
    )
