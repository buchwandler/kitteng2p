"""Shared corpus contract for Kitten TTS 2 frontend benchmark runners."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import TypedDict

LANGUAGES = (
    "en",
    "de",
    "es",
    "it",
    "pt",
    "ru",
    "hi",
    "da",
    "fi",
    "fr",
    "ja",
    "ko",
    "nl",
    "sv",
    "sw",
    "tr",
)
CASE_ID_PATTERN = re.compile(r"[a-z]{2}-[a-z0-9]+(?:-[a-z0-9]+)*\Z")


class CorpusRecord(TypedDict):
    case_id: str
    language: str
    text: str


def load_corpus(path: Path) -> list[CorpusRecord]:
    """Load a complete, validated Mini-language corpus without normalizing its text."""
    records: list[CorpusRecord] = []
    seen_ids: set[str] = set()
    found_languages: set[str] = set()

    with path.open(encoding="utf-8") as corpus_file:
        for line_number, line in enumerate(corpus_file, start=1):
            if not line.strip():
                raise ValueError(f"{path}:{line_number}: blank lines are not valid corpus records")
            try:
                value = json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError(f"{path}:{line_number}: invalid JSON: {error.msg}") from error
            if not isinstance(value, dict) or set(value) != {"case_id", "language", "text"}:
                raise ValueError(
                    f"{path}:{line_number}: expected exactly case_id, language, and text fields"
                )

            case_id = value["case_id"]
            language = value["language"]
            text = value["text"]
            if not isinstance(case_id, str) or not CASE_ID_PATTERN.fullmatch(case_id):
                raise ValueError(f"{path}:{line_number}: invalid case_id {case_id!r}")
            if case_id in seen_ids:
                raise ValueError(f"{path}:{line_number}: duplicate case_id {case_id!r}")
            if not isinstance(language, str) or language not in LANGUAGES:
                raise ValueError(f"{path}:{line_number}: unsupported language {language!r}")
            if not isinstance(text, str) or not text.strip():
                raise ValueError(f"{path}:{line_number}: text must be a non-empty string")

            record: CorpusRecord = {"case_id": case_id, "language": language, "text": text}
            records.append(record)
            seen_ids.add(case_id)
            found_languages.add(language)

    if not records:
        raise ValueError(f"{path}: corpus is empty")
    missing_languages = sorted(set(LANGUAGES) - found_languages)
    if missing_languages:
        raise ValueError(f"{path}: missing language records: {', '.join(missing_languages)}")
    return records
