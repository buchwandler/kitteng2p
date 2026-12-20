"""Join reference/candidate records and report exact, feature, stress, and failure evidence."""

from __future__ import annotations

import argparse
import dataclasses
import json
from collections import Counter
from collections.abc import Callable, Iterable
from pathlib import Path
from statistics import mean, median
from typing import Any

from benchmarks.kitten_tts2.common import LANGUAGES
from benchmarks.kitten_tts2.ipa import IPAConversion, convert_model_notation

OUTPUT_SCHEMA = "kitten-frontend-benchmark/1"


def load_output_records(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as input_file:
        for line_number, line in enumerate(input_file, start=1):
            if not line.strip():
                raise ValueError(f"{path}:{line_number}: blank output lines are not valid")
            try:
                value = json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError(f"{path}:{line_number}: invalid JSON: {error.msg}") from error
            if not isinstance(value, dict):
                raise ValueError(f"{path}:{line_number}: output record must be a JSON object")
            records.append(value)
    return records


def _index_records(
    records: Iterable[dict[str, Any]], producer: str, label: str
) -> tuple[dict[str, dict[str, Any]], dict[str, Any] | None]:
    indexed: dict[str, dict[str, Any]] = {}
    run_ids: set[str] = set()
    provenance: dict[str, Any] | None = None
    for row_number, record in enumerate(records, start=1):
        if record.get("schema_version") != OUTPUT_SCHEMA:
            raise ValueError(f"{label} row {row_number}: unsupported schema version")
        if record.get("producer") != producer:
            raise ValueError(f"{label} row {row_number}: unexpected producer")
        case_id = record.get("case_id")
        if not isinstance(case_id, str) or not case_id:
            raise ValueError(f"{label} row {row_number}: case_id must be a non-empty string")
        if case_id in indexed:
            raise ValueError(f"{label} output contains duplicate case_id {case_id!r}")
        if record.get("language") not in LANGUAGES:
            raise ValueError(f"{label} row {row_number}: unsupported language")
        if not isinstance(record.get("input_text"), str):
            raise ValueError(f"{label} row {row_number}: input_text must be a string")
        if record.get("status") not in {"ok", "error"}:
            raise ValueError(f"{label} row {row_number}: status must be ok or error")
        run_id = record.get("run_id")
        if not isinstance(run_id, str) or not run_id:
            raise ValueError(f"{label} row {row_number}: run_id must be a non-empty string")
        run_ids.add(run_id)
        if provenance is None and isinstance(record.get("provenance"), dict):
            provenance = record["provenance"]
        indexed[case_id] = record
    if not indexed:
        raise ValueError(f"{label} output contains no records")
    if len(run_ids) > 1:
        raise ValueError(f"{label} output mixes multiple run IDs")
    return indexed, provenance


def _load_phonodist_comparator() -> tuple[Callable[[str, str], Any], tuple[type[Exception], ...]]:
    from phonodist import InvalidIPAError, UnknownSegmentError, compare_pronunciations

    def compare(source: str, target: str) -> Any:
        return compare_pronunciations(source, target, language=None, explain=True)

    return compare, (InvalidIPAError, UnknownSegmentError)


def _comparison_data(comparison: Any) -> dict[str, Any]:
    segmental = comparison.segmental
    return {
        "classification": str(comparison.classification),
        "segment_equal": comparison.segment_equal,
        "stress_equal": comparison.stress_equal,
        "segment_relation": str(comparison.segment_relation),
        "feature_distance": segmental.distance,
        "feature_raw_cost": segmental.raw_cost,
        "feature_denominator": segmental.denominator,
        "metric": segmental.metric,
        "metric_version": segmental.metric_version,
        "profile_version": segmental.profile_version,
        "backend": segmental.backend,
        "backend_version": segmental.backend_version,
        "feature_set": segmental.feature_set,
        "stress_operations": [dataclasses.asdict(item) for item in comparison.stress_operations],
    }


def _unscored_result(
    case_id: str,
    language: str,
    input_text: str,
    reference_phonemes: str,
    candidate_phonemes: str,
    reference_conversion: IPAConversion | None,
    candidate_conversion: IPAConversion | None,
    reason: str,
    reference_chunks: list[str],
) -> dict[str, Any]:
    return {
        "case_id": case_id,
        "language": language,
        "input_text": input_text,
        "status": "unscored",
        "exact_string_match": None,
        "reference_phonemes": reference_phonemes,
        "candidate_raw_phonemes": candidate_phonemes,
        "reference_chunks": reference_chunks,
        "conversions": {
            "reference": reference_conversion.to_dict() if reference_conversion else None,
            "candidate": candidate_conversion.to_dict() if candidate_conversion else None,
        },
        "comparison": None,
        "reason": reason,
    }


def _compare_pair(
    reference: dict[str, Any],
    candidate: dict[str, Any],
    compare_fn: Callable[[str, str], Any],
    scoring_errors: tuple[type[Exception], ...],
) -> dict[str, Any]:
    case_id = reference["case_id"]
    language = reference["language"]
    input_text = reference["input_text"]
    if candidate["language"] != language or candidate["input_text"] != input_text:
        return {
            "case_id": case_id,
            "language": language,
            "input_text": input_text,
            "status": "input_mismatch",
            "exact_string_match": None,
            "reference_phonemes": None,
            "candidate_raw_phonemes": None,
            "reference_chunks": [],
            "comparison": None,
            "reason": "reference and candidate language/input text differ",
            "candidate_input": {
                "language": candidate["language"],
                "text": candidate["input_text"],
            },
        }

    reference_status = reference["status"]
    candidate_status = candidate["status"]
    if reference_status != "ok" or candidate_status != "ok":
        status = (
            "both_error"
            if reference_status != "ok" and candidate_status != "ok"
            else "reference_error"
            if reference_status != "ok"
            else "candidate_error"
        )
        return {
            "case_id": case_id,
            "language": language,
            "input_text": input_text,
            "status": status,
            "exact_string_match": None,
            "reference_phonemes": None,
            "candidate_raw_phonemes": None,
            "reference_chunks": [],
            "comparison": None,
            "reference_error": reference.get("error"),
            "candidate_error": candidate.get("error"),
        }

    reference_output = reference.get("output")
    candidate_output = candidate.get("output")
    if not isinstance(reference_output, dict) or not isinstance(candidate_output, dict):
        raise ValueError(f"case {case_id!r}: successful record must contain an output object")
    reference_phonemes = reference_output.get("phonemes")
    reference_chunks = reference_output.get("phoneme_chunks")
    candidate_phonemes = candidate_output.get("raw_phonemes")
    if not isinstance(reference_phonemes, str) or not isinstance(candidate_phonemes, str):
        raise ValueError(f"case {case_id!r}: successful record is missing phoneme strings")
    if not isinstance(reference_chunks, list) or not all(
        isinstance(chunk, str) for chunk in reference_chunks
    ):
        raise ValueError(f"case {case_id!r}: reference phoneme_chunks must be a string list")
    if len(reference_chunks) != 1:
        reason = (
            "reference returned no phoneme chunks"
            if not reference_chunks
            else "reference chunk output was kept separate from whole-request candidate output"
        )
        return _unscored_result(
            case_id,
            language,
            input_text,
            reference_phonemes,
            candidate_phonemes,
            None,
            None,
            reason,
            reference_chunks,
        )

    reference_conversion = convert_model_notation(reference_phonemes)
    candidate_conversion = convert_model_notation(candidate_phonemes)
    exact_match = reference_phonemes == candidate_phonemes
    if reference_conversion.status != "converted":
        reason = f"reference IPA conversion: {reference_conversion.reason}"
    elif candidate_conversion.status != "converted":
        reason = f"candidate IPA conversion: {candidate_conversion.reason}"
    else:
        reason = ""
    if reason:
        result = _unscored_result(
            case_id,
            language,
            input_text,
            reference_phonemes,
            candidate_phonemes,
            reference_conversion,
            candidate_conversion,
            reason,
            reference_chunks,
        )
        result["exact_string_match"] = exact_match
        return result

    assert reference_conversion.ipa is not None
    assert candidate_conversion.ipa is not None
    try:
        comparison = compare_fn(reference_conversion.ipa, candidate_conversion.ipa)
    except Exception as error:
        if not isinstance(error, scoring_errors):
            raise
        result = _unscored_result(
            case_id,
            language,
            input_text,
            reference_phonemes,
            candidate_phonemes,
            reference_conversion,
            candidate_conversion,
            f"phonodist could not score converted IPA: {error}",
            reference_chunks,
        )
        result["exact_string_match"] = exact_match
        return result

    return {
        "case_id": case_id,
        "language": language,
        "input_text": input_text,
        "status": "scored",
        "exact_string_match": exact_match,
        "reference_phonemes": reference_phonemes,
        "candidate_raw_phonemes": candidate_phonemes,
        "reference_chunks": reference_chunks,
        "conversions": {
            "reference": reference_conversion.to_dict(),
            "candidate": candidate_conversion.to_dict(),
        },
        "comparison": _comparison_data(comparison),
        "reason": None,
    }


def _summary_for_language(language: str, results: list[dict[str, Any]]) -> dict[str, Any]:
    language_results = [result for result in results if result["language"] == language]
    scored = [result for result in language_results if result["status"] == "scored"]
    distances = sorted(result["comparison"]["feature_distance"] for result in scored)
    classifications = Counter(result["comparison"]["classification"] for result in scored)
    unscored_reasons = Counter(
        result.get("reason", "") for result in language_results if result["status"] == "unscored"
    )
    exact_count = sum(result["exact_string_match"] is True for result in scored)
    return {
        "case_count": len(language_results),
        "scored_count": len(scored),
        "unscored_count": sum(result["status"] == "unscored" for result in language_results),
        "reference_error_count": sum(
            result["status"] in {"reference_error", "both_error", "missing_reference"}
            for result in language_results
        ),
        "candidate_error_count": sum(
            result["status"] in {"candidate_error", "both_error", "missing_candidate"}
            for result in language_results
        ),
        "exact_string_match_count": exact_count,
        "exact_string_match_rate": exact_count / len(scored) if scored else None,

        "exact_string_match_rate_denominator": len(scored),
        "not_scored_count": len(language_results) - len(scored),
        "stress_classifications": dict(sorted(classifications.items())),
        "unscored_reasons": dict(sorted(unscored_reasons.items())),
        "feature_distance_distribution": {
            "values": distances,
            "minimum": min(distances) if distances else None,
            "median": median(distances) if distances else None,
            "mean": mean(distances) if distances else None,
            "maximum": max(distances) if distances else None,
        },
    }


def compare_records(
    reference_records: Iterable[dict[str, Any]],
    candidate_records: Iterable[dict[str, Any]],
    compare_fn: Callable[[str, str], Any] | None = None,
) -> dict[str, Any]:
    reference, reference_provenance = _index_records(
        reference_records, "kittenml-reference", "reference"
    )
    candidate, candidate_provenance = _index_records(
        candidate_records, "kitteng2p-candidate", "candidate"
    )
    if compare_fn is None:
        compare_fn, scoring_errors = _load_phonodist_comparator()
    else:
        scoring_errors = ()

    case_order = list(reference)
    case_order.extend(case_id for case_id in candidate if case_id not in reference)
    results: list[dict[str, Any]] = []
    for case_id in case_order:
        ref = reference.get(case_id)
        cand = candidate.get(case_id)
        if ref is None or cand is None:
            existing = cand or ref
            assert existing is not None
            status = "missing_reference" if ref is None else "missing_candidate"
            results.append(
                {
                    "case_id": case_id,
                    "language": existing["language"],
                    "input_text": existing["input_text"],
                    "status": status,
                    "exact_string_match": None,
                    "reference_phonemes": None,
                    "candidate_raw_phonemes": None,
                    "reference_chunks": [],
                    "comparison": None,
                    "reason": f"{status.replace('_', ' ')} for this case ID",
                }
            )
        else:
            results.append(_compare_pair(ref, cand, compare_fn, scoring_errors))

    scored = [result for result in results if result["status"] == "scored"]
    differences = [result for result in scored if not result["exact_string_match"]]
    differences.sort(
        key=lambda result: result["comparison"]["feature_distance"], reverse=True
    )
    all_languages = {
        language: _summary_for_language(language, results) for language in LANGUAGES
    }
    counts = {
        "case_ids": len(results),
        "scored": len(scored),
        "unscored": sum(result["status"] == "unscored" for result in results),

        "not_scored": len(results) - len(scored),
        "reference_failures": sum(
            result["status"] in {"reference_error", "both_error", "missing_reference"}
            for result in results
        ),
        "candidate_failures": sum(
            result["status"] in {"candidate_error", "both_error", "missing_candidate"}
            for result in results
        ),
        "input_mismatches": sum(result["status"] == "input_mismatch" for result in results),

        "missing_reference_records": sum(
            result["status"] == "missing_reference" for result in results
        ),
        "missing_candidate_records": sum(
            result["status"] == "missing_candidate" for result in results
        ),
        "exact_string_matches": sum(result["exact_string_match"] is True for result in scored),
    }
    return {
        "schema_version": "kitten-frontend-comparison/1",
        "phonodist_profile": "universal",
        "provenance": {
            "reference": reference_provenance,
            "candidate": candidate_provenance,
            "phonodist": {
                "metric": scored[0]["comparison"]["metric"],
                "metric_version": scored[0]["comparison"]["metric_version"],
                "backend": scored[0]["comparison"]["backend"],
                "backend_version": scored[0]["comparison"]["backend_version"],
                "feature_set": scored[0]["comparison"]["feature_set"],
                "profile_version": scored[0]["comparison"]["profile_version"],
            }
            if scored
            else None,
        },
        "counts": counts,
        "languages": all_languages,
        "results": results,
        "representative_differences": differences[:10],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)

    report = compare_records(
        load_output_records(args.reference),
        load_output_records(args.candidate),
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(
        "comparison cases: "
        f"{report['counts']['case_ids']}, scored: {report['counts']['scored']}, "
        f"unscored: {report['counts']['unscored']}, output: {args.output}"
    )
    missing_outputs = (
        report["counts"]["missing_reference_records"]
        or report["counts"]["missing_candidate_records"]
    )
    return 1 if report["counts"]["input_mismatches"] or missing_outputs else 0


if __name__ == "__main__":
    raise SystemExit(main())
