"""Capture the current KittenG2P pipeline without interpreting legacy IDs as Mini IDs."""

from __future__ import annotations

import argparse
import dataclasses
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
from kitteng2p.api import KittenG2P
from kitteng2p.config import KittenG2PConfig

OUTPUT_SCHEMA = "kitten-frontend-benchmark/1"
LEGACY_ID_CONTRACT = "kitteng2p.codec.SYMBOL_TO_ID; not verified Mini token IDs"


class CandidateSession:
    def __init__(self, frontend: KittenG2P, configuration: dict[str, Any]) -> None:
        self.frontend = frontend
        self.configuration = configuration


def _distribution_version(name: str) -> str | None:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def _configuration_dict(config: KittenG2PConfig) -> dict[str, Any]:
    value = dataclasses.asdict(config)
    value["g2lex_files"] = [dataclasses.asdict(reference) for reference in config.g2lex_files]
    return value


def _make_session(language: str) -> CandidateSession:
    config = KittenG2PConfig(language=language)
    return CandidateSession(KittenG2P(config), _configuration_dict(config))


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
        "producer": "kitteng2p-candidate",
        "provenance": provenance,
        "case_id": record["case_id"],
        "language": record["language"],
        "input_text": record["text"],
        "duration_seconds": duration_seconds,
        "status": "error",
        "configuration": {"language": record["language"]},
        "output": None,
        "error": {"type": type(error).__name__, "message": str(error)},
    }


def capture_records(
    records: Iterable[CorpusRecord],
    session_factory: Callable[[str], CandidateSession] = _make_session,
    provenance: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Capture candidate rows while retaining raw, prepared, and legacy ID values."""
    run_id = uuid.uuid4().hex
    run_provenance = (
        provenance
        if provenance is not None
        else {
            "package": "kitteng2p",
            "package_version": _distribution_version("kitteng2p"),
            "backend": "KittenG2P default eSpeak backend",
            "codec_contract": LEGACY_ID_CONTRACT,
            "dependencies": {
                name: _distribution_version(name)
                for name in ("espeakng-runtime", "g2lex", "lexphon")
            },
            "python": sys.version,
            "platform": platform.platform(),
        }
    )
    sessions: dict[str, CandidateSession] = {}
    session_errors: dict[str, Exception] = {}
    results: list[dict[str, Any]] = []
    try:
        for record in records:
            started = time.perf_counter()
            try:
                language = record["language"]
                if language in session_errors:
                    raise session_errors[language]
                if language not in sessions:
                    sessions[language] = session_factory(language)
                session = sessions[language]
                result = session.frontend.phonemize_prepared(record["text"])
                traces = [dataclasses.asdict(trace) for trace in result.pronunciation_trace]
                diagnostics = [dataclasses.asdict(item) for item in result.diagnostics]
                row = {
                    "schema_version": OUTPUT_SCHEMA,
                    "run_id": run_id,
                    "producer": "kitteng2p-candidate",
                    "provenance": run_provenance,
                    "case_id": record["case_id"],
                    "language": record["language"],
                    "input_text": record["text"],
                    "duration_seconds": time.perf_counter() - started,
                    "status": "ok",
                    "configuration": session.configuration,
                    "output": {
                        "raw_phonemes": result.raw_phonemes,
                        "prepared_phonemes": result.phonemes,
                        "legacy_token_ids": list(result.token_ids),
                        "dropped_symbols": list(result.dropped_symbols),
                        "pronunciation_trace": traces,
                        "diagnostics": diagnostics,
                        "pronunciation_identity": list(session.frontend.pronunciation_identity),
                    },
                    "error": None,
                }
            except Exception as error:
                if record["language"] not in sessions:
                    session_errors[record["language"]] = error
                row = _failure_record(
                    record,
                    run_id,
                    run_provenance,
                    error,
                    time.perf_counter() - started,
                )
            results.append(row)
    finally:
        for session in sessions.values():
            session.frontend.close()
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
    args = parser.parse_args(argv)

    records = load_corpus(args.corpus)
    results = capture_records(records)
    _write_records(args.output, results)
    failed = sum(record["status"] != "ok" for record in results)
    print(f"candidate records: {len(results)}, failures: {failed}, output: {args.output}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
