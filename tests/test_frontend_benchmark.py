import json
import unicodedata
from pathlib import Path

import pytest

from benchmarks.kitten_tts2.common import LANGUAGES, CorpusRecord, load_corpus

CORPUS_PATH = Path(__file__).parents[1] / "benchmarks" / "kitten_tts2" / "corpus.jsonl"
EXPECTED_SCRIPT_MARKERS = {
    "en": ("LATIN",),
    "de": ("LATIN",),
    "es": ("LATIN",),
    "it": ("LATIN",),
    "pt": ("LATIN",),
    "ru": ("CYRILLIC",),
    "hi": ("DEVANAGARI",),
    "da": ("LATIN",),
    "fi": ("LATIN",),
    "fr": ("LATIN",),
    "ja": ("HIRAGANA", "CJK UNIFIED"),
    "ko": ("HANGUL",),
    "nl": ("LATIN",),
    "sv": ("LATIN",),
    "sw": ("LATIN",),
    "tr": ("LATIN",),
}


def _write_corpus(path: Path, records: list[CorpusRecord]) -> None:
    path.write_text(
        "".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records),
        encoding="utf-8",
    )


def test_corpus_covers_all_mini_languages_with_stable_unique_ids():
    records = load_corpus(CORPUS_PATH)

    assert {record["language"] for record in records} == set(LANGUAGES)
    assert len({record["case_id"] for record in records}) == len(records)
    assert all(record["case_id"].startswith(f"{record['language']}-") for record in records)


def test_corpus_contains_native_scripts_numbers_case_punctuation_and_combining_marks():
    records = load_corpus(CORPUS_PATH)
    texts_by_language = {
        language: " ".join(record["text"] for record in records if record["language"] == language)
        for language in LANGUAGES
    }

    for language, markers in EXPECTED_SCRIPT_MARKERS.items():
        names = [unicodedata.name(character, "") for character in texts_by_language[language]]
        assert any(marker in name for marker in markers for name in names), language

    all_text = " ".join(record["text"] for record in records)
    assert any(character.isdigit() for character in all_text)
    assert any(unicodedata.category(character).startswith("P") for character in all_text)
    assert any(character.isupper() for character in all_text)
    assert any(character.islower() for character in all_text)
    assert any(unicodedata.category(character).startswith("M") for character in all_text)


def test_corpus_preserves_decomposed_input_text():
    records = load_corpus(CORPUS_PATH)
    case = next(record for record in records if record["case_id"] == "fr-combining")

    assert "e\u0301" in case["text"]


def test_load_corpus_rejects_duplicate_case_ids(tmp_path: Path):
    records = load_corpus(CORPUS_PATH)
    records.append(dict(records[0]))
    path = tmp_path / "duplicate.jsonl"
    _write_corpus(path, records)

    with pytest.raises(ValueError, match="duplicate case_id"):
        load_corpus(path)


def test_load_corpus_rejects_invalid_record_shape(tmp_path: Path):
    records = load_corpus(CORPUS_PATH)
    records[0]["extra"] = "not allowed"  # type: ignore[typeddict-unknown-key]
    path = tmp_path / "invalid-shape.jsonl"
    _write_corpus(path, records)

    with pytest.raises(ValueError, match="expected exactly"):
        load_corpus(path)


def test_load_corpus_rejects_unsupported_language(tmp_path: Path):
    records = load_corpus(CORPUS_PATH)
    records[0]["language"] = "xx"
    path = tmp_path / "unsupported-language.jsonl"
    _write_corpus(path, records)

    with pytest.raises(ValueError, match="unsupported language"):
        load_corpus(path)


def test_load_corpus_rejects_missing_language(tmp_path: Path):
    records = load_corpus(CORPUS_PATH)
    records = [record for record in records if record["language"] != "ko"]
    path = tmp_path / "missing-language.jsonl"
    _write_corpus(path, records)

    with pytest.raises(ValueError, match="missing language records: ko"):
        load_corpus(path)


def _reference_result(phonemes: str):
    from types import SimpleNamespace

    return SimpleNamespace(phonemes=phonemes, fallback=[], skipped=[], dropped=[])


def test_reference_capture_preserves_provenance_output_and_timing():
    from benchmarks.kitten_tts2.run_reference import capture_records

    records = load_corpus(CORPUS_PATH)
    provenance = {"code_commit": "pinned", "model_commit": "model-pinned"}

    def frontend(text: str, language: str):
        return [f"{language}:{text}"], _reference_result(f"{language}:{text}")

    results = capture_records(records, frontend, provenance)

    assert len(results) == len(records)
    assert all(result["schema_version"] == "kitten-frontend-benchmark/1" for result in results)
    assert all(result["status"] == "ok" for result in results)
    assert all(result["provenance"] == provenance for result in results)
    assert all(result["duration_seconds"] >= 0 for result in results)
    assert results[0]["case_id"] == records[0]["case_id"]
    assert results[0]["input_text"] == records[0]["text"]
    assert results[0]["output"]["phonemes"] == f"{records[0]['language']}:{records[0]['text']}"


def test_reference_capture_records_missing_resources_for_each_case():
    from benchmarks.kitten_tts2.run_reference import capture_records

    records = load_corpus(CORPUS_PATH)
    results = capture_records(records, None, {}, RuntimeError("pinned resources unavailable"))

    assert len(results) == len(records)
    assert all(result["status"] == "error" for result in results)
    assert all(result["error"]["message"] == "pinned resources unavailable" for result in results)
    assert [result["case_id"] for result in results] == [record["case_id"] for record in records]


def test_reference_capture_records_case_errors_and_continues():
    from benchmarks.kitten_tts2.run_reference import capture_records

    records = load_corpus(CORPUS_PATH)

    def frontend(text: str, language: str):
        if language == "ja":
            raise LookupError("Japanese G2P resource unavailable")
        return [text], _reference_result(text)

    results = capture_records(records, frontend, {})

    assert sum(result["status"] == "error" for result in results) == 1
    japanese = next(result for result in results if result["language"] == "ja")
    assert japanese["error"]["type"] == "LookupError"
    assert all(result["status"] == "ok" for result in results if result["language"] != "ja")


def test_reference_capture_rejects_unpinned_installed_source(monkeypatch):
    import benchmarks.kitten_tts2.run_reference as reference

    class Distribution:
        @staticmethod
        def read_text(name: str) -> str:
            assert name == "direct_url.json"
            return json.dumps({"vcs_info": {"commit_id": "different-commit"}})

    monkeypatch.setattr(reference.importlib.metadata, "distribution", lambda name: Distribution())

    with pytest.raises(RuntimeError, match="does not match pinned"):
        reference._installed_reference_commit()


def _candidate_session(language: str, fail_text: str | None = None):
    from types import SimpleNamespace

    from benchmarks.kitten_tts2.run_candidate import CandidateSession

    class Frontend:
        pronunciation_identity = ()

        def __init__(self) -> None:
            self.closed = False

        def phonemize_prepared(self, text: str):
            if text == fail_text:
                raise RuntimeError("candidate case failed")
            return SimpleNamespace(
                raw_phonemes=f"raw:{language}:{text}",
                phonemes=f"prepared:{language}:{text}",
                token_ids=(0, 10, 0),
                dropped_symbols=(),
                pronunciation_trace=(),
                diagnostics=(),
            )

        def close(self) -> None:
            self.closed = True

    frontend = Frontend()
    return CandidateSession(frontend, {"language": language}), frontend


def test_candidate_capture_keeps_raw_prepared_and_legacy_ids_distinct():
    from benchmarks.kitten_tts2.run_candidate import LEGACY_ID_CONTRACT, capture_records

    records = load_corpus(CORPUS_PATH)
    sessions = {}

    def factory(language: str):
        session, frontend = _candidate_session(language)
        sessions[language] = (session, frontend)
        return session

    results = capture_records(records, factory)
    first = results[0]

    assert all(result["status"] == "ok" for result in results)
    assert first["output"]["raw_phonemes"].startswith("raw:")
    assert first["output"]["prepared_phonemes"].startswith("prepared:")
    assert first["output"]["legacy_token_ids"] == [0, 10, 0]
    assert first["output"]["raw_phonemes"] != first["output"]["prepared_phonemes"]
    assert LEGACY_ID_CONTRACT in first["provenance"]["codec_contract"]
    assert set(sessions) == set(LANGUAGES)
    assert all(frontend.closed for _, frontend in sessions.values())


def test_candidate_capture_records_factory_and_case_errors():
    from benchmarks.kitten_tts2.run_candidate import capture_records

    records = load_corpus(CORPUS_PATH)
    failed_text = next(record["text"] for record in records if record["case_id"] == "fr-combining")
    sessions = {}

    def factory(language: str):
        if language == "ja":
            raise LookupError("candidate language unavailable")
        session, frontend = _candidate_session(language, failed_text)
        sessions[language] = (session, frontend)
        return session

    results = capture_records(records, factory)
    japanese = next(result for result in results if result["language"] == "ja")
    french = next(result for result in results if result["case_id"] == "fr-combining")
    french_basic = next(result for result in results if result["case_id"] == "fr-basic")

    assert japanese["status"] == "error"
    assert japanese["error"]["type"] == "LookupError"
    assert french["status"] == "error"
    assert french["error"]["message"] == "candidate case failed"
    assert french_basic["status"] == "ok"


def test_ipa_conversion_applies_only_explicit_mappings_and_preserves_input():
    from benchmarks.kitten_tts2.ipa import convert_model_notation

    original = "tεst, ʧat!"
    converted = convert_model_notation(original)

    assert converted.original == original
    assert converted.ipa == "tɛst t͡ʃat"
    assert converted.status == "converted"
    assert [mapping["source"] for mapping in converted.mappings] == ["ε", "ʧ"]
    assert [item["symbol"] for item in converted.removed_punctuation] == [",", "!"]


def test_ipa_conversion_preserves_stress_and_combining_marks():
    from benchmarks.kitten_tts2.ipa import convert_model_notation

    original = "ˈCafe\u0301"
    converted = convert_model_notation(original)

    assert converted.status == "converted"
    assert converted.ipa == original
    assert converted.original == original


def test_ipa_conversion_reports_unknown_symbols_as_unscored():
    from benchmarks.kitten_tts2.ipa import convert_model_notation

    converted = convert_model_notation("p⌘")

    assert converted.status == "unscored"
    assert converted.ipa is None
    assert converted.unsupported_symbols == (
        {"offset": 1, "symbol": "⌘", "codepoint": "U+2318"},
    )
    assert "evidence-backed" in converted.reason


def test_ipa_conversion_marks_punctuation_only_output_unscored():
    from benchmarks.kitten_tts2.ipa import convert_model_notation

    converted = convert_model_notation("!?…")

    assert converted.status == "unscored"
    assert converted.ipa is None
    assert converted.reason == "no phonetic symbols remain after punctuation removal"


def test_pinned_mini_vocabulary_and_framing_contract():
    from benchmarks.kitten_tts2.run_reference import (
        MINI_END_TOKEN,
        MINI_FRAME_PREFIX,
        MODEL_VOCAB_ENTRIES,
        MODEL_VOCAB_EXPECTED_IDS,
        MODEL_VOCAB_SHA256,
        encode_mini_token_ids,
    )

    vocab = {**MODEL_VOCAB_EXPECTED_IDS, "(": 12, ")": 13}

    assert MODEL_VOCAB_SHA256 == "b007200ac2a7973ac25c509f8346815076b9d9f33758cb0bfe4de99e2f58f851"
    assert MODEL_VOCAB_ENTRIES == 120
    assert MODEL_VOCAB_EXPECTED_IDS["a"] == 43
    assert MODEL_VOCAB_EXPECTED_IDS["ɡ"] == 92
    assert encode_mini_token_ids("a(),", vocab) == [0, 43, 12, 13, 3, 10, 0]
    assert encode_mini_token_ids("a⌘", vocab) == [0, 43, 10, 0]
    assert MINI_FRAME_PREFIX == 0
    assert MINI_END_TOKEN == 10


def test_pinned_vocabulary_validator_checks_digest_and_selected_ids(tmp_path: Path, monkeypatch):
    import hashlib

    from benchmarks.kitten_tts2 import run_reference

    raw = json.dumps({"a": 43, "ɡ": 92}, separators=(",", ":")).encode()
    path = tmp_path / "vocab.json"
    path.write_bytes(raw)
    monkeypatch.setattr(run_reference, "MODEL_VOCAB_SHA256", hashlib.sha256(raw).hexdigest())
    monkeypatch.setattr(run_reference, "MODEL_VOCAB_ENTRIES", 2)
    monkeypatch.setattr(run_reference, "MODEL_VOCAB_EXPECTED_IDS", {"a": 43, "ɡ": 92})

    vocab, digest = run_reference.validate_model_vocabulary(path)

    assert vocab == {"a": 43, "ɡ": 92}
    assert digest == hashlib.sha256(raw).hexdigest()


def _benchmark_output_record(
    producer: str,
    case_id: str,
    input_text: str = "Example text.",
    language: str = "en",
    phonemes: str = "pa",
    status: str = "ok",
    chunks: list[str] | None = None,
):
    record = {
        "schema_version": "kitten-frontend-benchmark/1",
        "run_id": f"{producer}-run",
        "producer": producer,
        "provenance": {"producer": producer},
        "case_id": case_id,
        "language": language,
        "input_text": input_text,
        "duration_seconds": 0.01,
        "status": status,
        "error": {"type": "RuntimeError", "message": "stub error"} if status == "error" else None,
    }
    if status == "error":
        record["output"] = None
    elif producer == "kittenml-reference":
        record["output"] = {
            "phonemes": phonemes,
            "phoneme_chunks": chunks if chunks is not None else [phonemes],
        }
    else:
        record["output"] = {
            "raw_phonemes": phonemes,
            "prepared_phonemes": phonemes,
            "legacy_token_ids": [0, 10, 0],
        }
    return record


def _fake_comparison(classification: str, distance: float):
    from types import SimpleNamespace

    segmental = SimpleNamespace(
        distance=distance,
        raw_cost=distance * 2,
        denominator=2.0,
        metric="feature-align/1",
        metric_version="1",
        profile_version=None,
        backend="panphon",
        backend_version="0.22.2",
        feature_set="ipa",
    )
    return SimpleNamespace(
        classification=classification,
        segment_equal=classification in {"stress_only", "exact"},
        stress_equal=classification != "stress_only",
        segment_relation="exact" if classification in {"stress_only", "exact"} else "different",
        segmental=segmental,
        stress_operations=(),
    )


def test_comparison_reports_stress_and_segmental_classifications_and_distributions():
    from benchmarks.kitten_tts2.compare import compare_records

    reference = [
        _benchmark_output_record("kittenml-reference", "en-stress", phonemes="ˈpa"),
        _benchmark_output_record("kittenml-reference", "en-segment", phonemes="pa"),
    ]
    candidate = [
        _benchmark_output_record("kitteng2p-candidate", "en-stress", phonemes="pa"),
        _benchmark_output_record("kitteng2p-candidate", "en-segment", phonemes="ta"),
    ]

    def compare(source: str, target: str):
        classification = "stress_only" if source.startswith("ˈ") else "segmental"
        return _fake_comparison(classification, 0.0 if classification == "stress_only" else 0.5)

    report = compare_records(reference, candidate, compare)

    assert report["phonodist_profile"] == "universal"
    assert report["counts"]["scored"] == 2
    assert report["languages"]["en"]["stress_classifications"] == {
        "segmental": 1,
        "stress_only": 1,
    }
    assert report["languages"]["en"]["feature_distance_distribution"]["values"] == [0.0, 0.5]
    assert report["languages"]["en"]["exact_string_match_count"] == 0


def test_comparison_reports_unknown_ipa_and_chunked_results_as_unscored():
    from benchmarks.kitten_tts2.compare import compare_records

    reference = [
        _benchmark_output_record("kittenml-reference", "en-unknown", phonemes="p⌘"),
        _benchmark_output_record(
            "kittenml-reference", "en-chunked", phonemes="pa | ta", chunks=["pa", "ta"]
        ),
    ]
    candidate = [
        _benchmark_output_record("kitteng2p-candidate", "en-unknown", phonemes="pa"),
        _benchmark_output_record("kitteng2p-candidate", "en-chunked", phonemes="pata"),
    ]

    report = compare_records(reference, candidate, lambda source, target: None)

    assert report["counts"]["unscored"] == 2

    assert report["counts"]["not_scored"] == 2
    assert report["languages"]["en"]["not_scored_count"] == 2
    unknown = next(result for result in report["results"] if result["case_id"] == "en-unknown")
    chunked = next(result for result in report["results"] if result["case_id"] == "en-chunked")
    assert unknown["conversions"]["reference"]["unsupported_symbols"][0]["codepoint"] == "U+2318"
    assert chunked["reference_chunks"] == ["pa", "ta"]
    assert "kept separate" in chunked["reason"]


def test_comparison_reports_input_mismatch_missing_ids_and_one_sided_failures():
    from benchmarks.kitten_tts2.compare import compare_records

    reference = [
        _benchmark_output_record("kittenml-reference", "en-same", input_text="one"),
        _benchmark_output_record("kittenml-reference", "en-ref-only"),
        _benchmark_output_record("kittenml-reference", "en-error"),
    ]
    candidate = [
        _benchmark_output_record("kitteng2p-candidate", "en-same", input_text="two"),
        _benchmark_output_record("kitteng2p-candidate", "en-candidate-only"),
        _benchmark_output_record("kitteng2p-candidate", "en-error", status="error"),
    ]

    report = compare_records(reference, candidate, lambda source, target: None)
    statuses = {result["case_id"]: result["status"] for result in report["results"]}

    assert statuses["en-same"] == "input_mismatch"
    assert statuses["en-ref-only"] == "missing_candidate"
    assert statuses["en-candidate-only"] == "missing_reference"
    assert statuses["en-error"] == "candidate_error"
    assert report["counts"]["input_mismatches"] == 1
    assert report["counts"]["reference_failures"] == 1
    assert report["counts"]["candidate_failures"] == 2


def test_comparison_rejects_duplicate_case_ids_and_mixed_runs():
    from benchmarks.kitten_tts2.compare import compare_records

    reference = _benchmark_output_record("kittenml-reference", "en-one")
    candidate = _benchmark_output_record("kitteng2p-candidate", "en-one")

    with pytest.raises(ValueError, match="duplicate case_id"):
        compare_records([reference, dict(reference)], [candidate], lambda source, target: None)

    other = dict(reference, case_id="en-two", run_id="another-run")
    with pytest.raises(ValueError, match="mixes multiple run IDs"):
        compare_records([reference, other], [candidate], lambda source, target: None)


def test_phonodist_integration_classifies_stress_and_segmental_differences():
    pytest.importorskip("phonodist")
    from benchmarks.kitten_tts2.compare import compare_records

    reference = [
        _benchmark_output_record("kittenml-reference", "en-stress", phonemes="ˈpa"),
        _benchmark_output_record("kittenml-reference", "en-segment", phonemes="pa"),
    ]
    candidate = [
        _benchmark_output_record("kitteng2p-candidate", "en-stress", phonemes="pa"),
        _benchmark_output_record("kitteng2p-candidate", "en-segment", phonemes="ta"),
    ]

    report = compare_records(reference, candidate)
    classifications = {
        result["case_id"]: result["comparison"]["classification"] for result in report["results"]
    }

    assert classifications == {"en-stress": "stress_only", "en-segment": "segmental"}


def test_comparison_counts_exact_raw_string_matches():
    from benchmarks.kitten_tts2.compare import compare_records

    reference = [_benchmark_output_record("kittenml-reference", "en-identical", phonemes="pa")]
    candidate = [_benchmark_output_record("kitteng2p-candidate", "en-identical", phonemes="pa")]

    report = compare_records(
        reference,
        candidate,
        lambda source, target: _fake_comparison("exact", 0.0),
    )

    assert report["counts"]["exact_string_matches"] == 1
    assert report["languages"]["en"]["exact_string_match_count"] == 1
    assert report["languages"]["en"]["exact_string_match_rate"] == 1.0
    assert report["representative_differences"] == []
