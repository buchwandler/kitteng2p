"""Capture official Kitten TTS 2 Mini frontend outputs from pinned local assets."""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import platform
import sys
import time
import uuid
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from benchmarks.kitten_tts2.common import CorpusRecord, load_corpus

REFERENCE_CODE_REPOSITORY = "https://github.com/KittenML/KittenTTS.git"
REFERENCE_CODE_COMMIT = "7dbd28f8d5183a2c1657675977813c91fb6d2c0c"
MODEL_REPOSITORY = "KittenML/kitten-tts-2-mini"
MODEL_COMMIT = "8e89ae2a718ee4bb893c67d67657e520e6112faf"

MODEL_VOCAB_SHA256 = "b007200ac2a7973ac25c509f8346815076b9d9f33758cb0bfe4de99e2f58f851"
MODEL_VOCAB_ENTRIES = 120
MODEL_VOCAB_EXPECTED_IDS = {
    ",": 3,
    ".": 4,
    " ": 16,
    "a": 43,
    "ɛ": 86,
    "ɡ": 92,
    "ʉ": 29,
    "ʤ": 82,
    "ʧ": 133,
    "ˈ": 156,
    "ˌ": 157,
}
MINI_FRAME_PREFIX = 0
MINI_END_TOKEN = 10
MODEL_LANGUAGES = {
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
}
MODEL_FILES = ["config.json", "vocab.json", "g2p/**", "README.md", "LICENSE*"]
OUTPUT_SCHEMA = "kitten-frontend-benchmark/1"
Frontend = Callable[[str, str], tuple[list[str], Any]]


def validate_model_vocabulary(path: Path) -> tuple[dict[str, int], str]:
    """Verify the complete vocabulary asset against the pinned Mini snapshot contract."""
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != MODEL_VOCAB_SHA256:
        raise RuntimeError(f"Mini vocabulary SHA-256 mismatch: {digest}")
    vocab = json.loads(raw)
    if not isinstance(vocab, dict) or len(vocab) != MODEL_VOCAB_ENTRIES:
        raise RuntimeError(f"Mini vocabulary must contain {MODEL_VOCAB_ENTRIES} symbols")
    if any(
        not isinstance(symbol, str) or type(token_id) is not int
        for symbol, token_id in vocab.items()
    ):
        raise RuntimeError("Mini vocabulary must map symbols to integer token IDs")
    if len(set(vocab.values())) != len(vocab):
        raise RuntimeError("Mini vocabulary contains duplicate token IDs")
    for symbol, expected_id in MODEL_VOCAB_EXPECTED_IDS.items():
        if vocab.get(symbol) != expected_id:
            raise RuntimeError(f"Mini vocabulary ID mismatch for {symbol!r}")
    return vocab, digest


def encode_mini_token_ids(phonemes: str, vocab: dict[str, int]) -> list[int]:
    """Mirror the pinned model's character mapping and prefix/end/pad framing."""
    ids: list[int] = []
    for character in phonemes:
        if character in vocab:
            ids.append(vocab[character])
        elif character in "()":
            ids.append(vocab[","])
    return [MINI_FRAME_PREFIX, *ids, MINI_END_TOKEN, MINI_FRAME_PREFIX]


def _distribution_version(name: str) -> str | None:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def _installed_reference_commit() -> str:
    distribution = importlib.metadata.distribution("kittenml")
    direct_url = distribution.read_text("direct_url.json")
    if direct_url is None:
        raise RuntimeError(
            "kittenml direct_url.json is missing; install the pinned VCS requirement"
        )
    source = json.loads(direct_url)
    commit = source.get("vcs_info", {}).get("commit_id")
    if commit != REFERENCE_CODE_COMMIT:
        raise RuntimeError(
            f"kittenml source commit {commit!r} does not match pinned {REFERENCE_CODE_COMMIT}"
        )
    return commit


def _load_pinned_frontend(cache_dir: Path | None) -> tuple[Frontend, dict[str, Any]]:
    installed_commit = _installed_reference_commit()
    from huggingface_hub import snapshot_download
    from kittenml.kittentts2_tiny.model import KittenTTS2Tiny

    model_dir = snapshot_download(
        repo_id=MODEL_REPOSITORY,
        revision=MODEL_COMMIT,
        cache_dir=str(cache_dir) if cache_dir else None,
        allow_patterns=MODEL_FILES,
        local_files_only=True,
    )
    config_path = Path(model_dir) / "config.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))

    vocab_path = Path(model_dir) / "vocab.json"
    vocab, vocab_digest = validate_model_vocabulary(vocab_path)
    if config.get("name") != "Kitten TTS 2 Mini":
        raise RuntimeError(f"unexpected model name in {config_path}: {config.get('name')!r}")
    if set(config.get("languages", {})) != MODEL_LANGUAGES:
        raise RuntimeError("pinned model config does not contain the expected 16 Mini languages")
    if config.get("phonemizer") != "v2":
        raise RuntimeError(f"unexpected model phonemizer: {config.get('phonemizer')!r}")

    model = KittenTTS2Tiny(model_dir)

    if model.vocab != vocab:
        raise RuntimeError("KittenML loaded a vocabulary different from the verified pinned asset")
    provenance = {
        "code_repository": REFERENCE_CODE_REPOSITORY,
        "code_commit": installed_commit,
        "code_version": _distribution_version("kittenml"),
        "model_repository": MODEL_REPOSITORY,
        "model_commit": MODEL_COMMIT,
        "model_name": config["name"],
        "phonemizer": config["phonemizer"],
        "languages": sorted(config["languages"]),
        "model_config": str(config_path),

        "vocabulary_sha256": vocab_digest,
        "vocabulary_entries": len(vocab),
        "token_framing": {
            "prefix_id": MINI_FRAME_PREFIX,
            "suffix_ids": [MINI_END_TOKEN, MINI_FRAME_PREFIX],
        },
        "dependencies": {
            name: _distribution_version(name)
            for name in ("misaki", "huggingface-hub", "torch", "espeakng_loader")
        },
        "python": sys.version,
        "platform": platform.platform(),
    }
    return model.frontend, provenance


def _failure_record(
    record: CorpusRecord,
    run_id: str,
    provenance: dict[str, Any],
    error: Exception,
    duration_seconds: float,
) -> dict[str, Any]:
    return {
        "schema_version": OUTPUT_SCHEMA,
        "run_id": run_id,
        "producer": "kittenml-reference",
        "provenance": provenance,
        "case_id": record["case_id"],
        "language": record["language"],
        "input_text": record["text"],
        "duration_seconds": duration_seconds,
        "status": "error",
        "output": None,
        "error": {"type": type(error).__name__, "message": str(error)},
    }


def capture_records(
    records: Iterable[CorpusRecord],
    frontend: Frontend | None,
    provenance: dict[str, Any],
    setup_error: Exception | None = None,
) -> list[dict[str, Any]]:
    """Capture one joinable success or explicit failure record for each corpus case."""
    run_id = uuid.uuid4().hex
    results: list[dict[str, Any]] = []
    for record in records:
        started = time.perf_counter()
        try:
            if setup_error is not None:
                raise setup_error
            if frontend is None:
                raise RuntimeError("reference frontend was not initialized")
            chunks, frontend_result = frontend(record["text"], record["language"])
            result = {
                "schema_version": OUTPUT_SCHEMA,
                "run_id": run_id,
                "producer": "kittenml-reference",
                "provenance": provenance,
                "case_id": record["case_id"],
                "language": record["language"],
                "input_text": record["text"],
                "duration_seconds": time.perf_counter() - started,
                "status": "ok",
                "output": {
                    "phoneme_chunks": list(chunks),
                    "phonemes": frontend_result.phonemes,
                    "fallback": list(frontend_result.fallback),
                    "skipped": list(frontend_result.skipped),
                    "dropped": list(frontend_result.dropped),
                },
                "error": None,
            }
        except Exception as error:
            result = _failure_record(
                record,
                run_id,
                provenance,
                error,
                time.perf_counter() - started,
            )
        results.append(result)
    return results


def _write_records(path: Path, records: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as output_file:
        for record in records:
            output_file.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cache-dir", type=Path)
    args = parser.parse_args(argv)

    records = load_corpus(args.corpus)
    provenance: dict[str, Any] = {
        "code_repository": REFERENCE_CODE_REPOSITORY,
        "code_commit": REFERENCE_CODE_COMMIT,
        "model_repository": MODEL_REPOSITORY,
        "model_commit": MODEL_COMMIT,
        "dependencies": {
            name: _distribution_version(name)
            for name in ("kittenml", "misaki", "huggingface-hub", "torch", "espeakng_loader")
        },
        "python": sys.version,
        "platform": platform.platform(),
    }
    frontend = None
    setup_error = None
    try:
        frontend, loaded_provenance = _load_pinned_frontend(args.cache_dir)
        provenance.update(loaded_provenance)
    except Exception as error:
        setup_error = error
    results = capture_records(records, frontend, provenance, setup_error)
    _write_records(args.output, results)
    failed = sum(record["status"] != "ok" for record in results)
    print(f"reference records: {len(results)}, failures: {failed}, output: {args.output}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
