# Kitten TTS 2 Mini frontend benchmark

This isolated benchmark compares the phoneme strings produced by the official Kitten TTS 2 Mini frontend with KittenG2P. It does not generate audio, change the production API, or set a pronunciation-quality threshold. Reference and candidate runners are intended to run in separate virtual environments so the upstream model stack and its dependencies do not enter the KittenG2P runtime dependency set.

## Pinned reference and licensing

The reference source is `KittenML/KittenTTS` at code commit `7dbd28f8d5183a2c1657675977813c91fb6d2c0c`. The model/configuration snapshot is `KittenML/kitten-tts-2-mini` at model commit `8e89ae2a718ee4bb893c67d67657e520e6112faf`. The pinned model card identifies the 16 language codes as `en`, `de`, `es`, `it`, `pt`, `ru`, `hi`, `da`, `fi`, `fr`, `ja`, `ko`, `nl`, `sv`, `sw`, and `tr`, and its config selects phonemizer `v2`.


The pinned Mini `vocab.json` has SHA-256 `b007200ac2a7973ac25c509f8346815076b9d9f33758cb0bfe4de99e2f58f851` and 120 symbol entries. Selected contract IDs include `a` = 43, `ɡ` = 92, `ɛ` = 86, `ˈ` = 156, and `ˌ` = 157. The reference contract verifies the whole-file digest and selected IDs before capture; the pinned source frames Mini IDs as `[0, *character_ids, 10, 0]`. This contract is separate from KittenG2P's legacy mapping.

The pinned GitHub source has an Apache-2.0 `LICENSE`; the pinned Hugging Face model card declares Apache-2.0 for the model, voice packs, and bundled G2P files. The source `setup.py` at the pinned code revision still carries an MIT classifier, which conflicts with the repository license file. Preserve this discrepancy in any redistribution review and obtain maintainer clarification if legal certainty is required. Do not copy upstream model files into this repository.

Source records:

- [Pinned KittenTTS source](https://github.com/KittenML/KittenTTS/tree/7dbd28f8d5183a2c1657675977813c91fb6d2c0c)
- [Pinned upstream license](https://github.com/KittenML/KittenTTS/blob/7dbd28f8d5183a2c1657675977813c91fb6d2c0c/LICENSE)
- [Pinned Mini model card](https://huggingface.co/KittenML/kitten-tts-2-mini/tree/8e89ae2a718ee4bb893c67d67657e520e6112faf)
- [Pinned Mini configuration](https://huggingface.co/KittenML/kitten-tts-2-mini/blob/8e89ae2a718ee4bb893c67d67657e520e6112faf/config.json)

## Isolated environments and provisioning

Use distinct environments. The reference package declares a broad dependency set, including PyTorch, even though the benchmark only calls the text frontend. That dependency is confined to the reference environment. The candidate environment installs this repository and the phonodist v0.1.2 release only.

```bash
python -m venv .venv-kitten-reference
. .venv-kitten-reference/bin/activate
python -m pip install -r benchmarks/kitten_tts2/requirements-reference.txt
python - <<'PY'
from huggingface_hub import snapshot_download
snapshot_download(
    repo_id="KittenML/kitten-tts-2-mini",
    revision="8e89ae2a718ee4bb893c67d67657e520e6112faf",
    allow_patterns=["config.json", "vocab.json", "g2p/**", "README.md", "LICENSE*"],
)
PY
deactivate

python -m venv .venv-kitten-benchmark
. .venv-kitten-benchmark/bin/activate
python -m pip install -e . -r benchmarks/kitten_tts2/requirements-benchmark.txt
```

Provision the exact model snapshot and reference dependencies while network access is available. The runner must resolve the fixed model revision with `local_files_only=True`; benchmark execution must not download or update resources. Hugging Face cache files and generated results stay outside tracked source files. Record `pip freeze`, Python/platform details, resource revision, and commands with the result bundle. Do not delete user-provisioned cache files during cleanup.

## Corpus and execution

`corpus.jsonl` is versioned input data authored for this benchmark. Each record has a stable case ID, one supported Mini language code, and short text. The corpus should contain native writing systems and relevant punctuation, numbers, case variation, and combining marks. These prompts are original benchmark examples, not copied from an external corpus.

Run the reference and candidate commands from separate environments against the same corpus. Store generated JSONL and reports in an output directory outside the checkout. Reference and candidate JSONL rows share `schema_version`, `run_id`, `case_id`, `language`, exact `input_text`, provenance, per-case timing, status, output, and error fields. Join by `case_id` and compare only when language and exact input text also match.

```bash
# In the pinned KittenML reference environment.
python -m benchmarks.kitten_tts2.run_reference \
  --corpus benchmarks/kitten_tts2/corpus.jsonl \
  --output /tmp/kitteng2p-mini-reference.jsonl

# In the KittenG2P candidate environment.
python -m benchmarks.kitten_tts2.run_candidate \
  --corpus benchmarks/kitten_tts2/corpus.jsonl \
  --output /tmp/kitteng2p-mini-candidate.jsonl

# In the candidate/benchmark environment.
python -m benchmarks.kitten_tts2.compare \
  --reference /tmp/kitteng2p-mini-reference.jsonl \
  --candidate /tmp/kitteng2p-mini-candidate.jsonl \
  --output /tmp/kitteng2p-mini-report.json
```

A capture command writes one record per corpus case even when setup or an individual case fails, then returns non-zero if failures were recorded. Preserve that file and run the comparison separately so the report includes both sides' errors. The comparison rejects missing or mismatched joins with a non-zero status; unsupported IPA and reference chunking remain explicit unscored report rows.


The report includes raw-string exact-match counts and rates over scored pairs, per-language feature-distance distributions and stress classifications, both failure counts, and explicit scored/not-scored denominators. It also retains conversion evidence, representative mismatches, and reference/candidate/phonodist provenance.

The initial corpus is short to avoid changing or conflating production chunking. If the reference returns multiple chunks for a longer input, retain the chunks as a separate diagnostic and do not silently flatten them into whole-request output. Record unavailable resources, unsupported languages, per-case errors, unknown notation, and unscored comparisons rather than presenting them as successful coverage.

## Comparison limits

KittenG2P's legacy codec framing and token IDs are not verified Mini IDs. Preserve candidate raw phonemes, prepared phonemes, and legacy IDs under distinct names. IPA conversion must be evidence-backed; retain original notation and count any unknown or ambiguous mapping as unscored. Use phonodist universal feature mode unless a justified profile is explicitly identified. Its feature distance ignores stress, so report structural stress diagnostics separately. A zero feature distance is not proof of raw-string identity, correct pronunciation, or correct synthesis.


The scoring conversion records every change and keeps the original model string. The pinned Kitten phonemizer folds Greek epsilon `ε` to `ɛ` in its `FOLD` table. The benchmark also canonicalizes IPA affricate ligatures `ʤ` and `ʧ` to `d͡ʒ` and `t͡ʃ`, which the pinned phonodist/PanPhon backend supports, and removes punctuation only from the scoring view. Other symbols without an evidence-backed mapping are marked unscored with their codepoints; they are not silently discarded. Stress marks and combining IPA marks are preserved for structural comparison.

- [Pinned Kitten phonemizer v1 conversion table](https://github.com/KittenML/KittenTTS/blob/7dbd28f8d5183a2c1657675977813c91fb6d2c0c/kittenml/kittentts2_tiny/frontend/phonemize_v1.py)

- [Pinned shared Kitten Mini frontend implementation](https://github.com/KittenML/KittenTTS/blob/7dbd28f8d5183a2c1657675977813c91fb6d2c0c/kittenml/kittentts2_tiny/frontend/__init__.py)
- [Pinned Kitten Mini phonemizer v2](https://github.com/KittenML/KittenTTS/blob/7dbd28f8d5183a2c1657675977813c91fb6d2c0c/kittenml/kittentts2_tiny/frontend/phonemize_v2.py)
- [phonodist v0.1.2 IPA comparison contract](https://github.com/buchwandler/phonodist/blob/v0.1.2/docs/COMPARISON.md)

The benchmark does not add Misaki, PyTorch, synthesis, model downloads, voice selection, audio comparison, multilingual production support, API changes, or a distance threshold to KittenG2P. Frontend and BART decisions are deferred until the measurements are reviewed.


## Current offline execution evidence

The capture runners were exercised against all 17 corpus cases. Candidate capture completed 17/17 with no failures in Python 3.13.17, KittenG2P 0.1.3, `espeakng-runtime` 0.1.7.dev1+g96be60546, `g2lex` 0.1.9, and `lexphon` 0.2.5. The checkout revision was `f1f001ca2dffef51d25369de1fc1001bb247faea`.

The reference capture was not provisioned. `kittenml`, `torch`, and `misaki` are absent, and the current user's Hugging Face cache has no `models--KittenML--kitten-tts-2-mini` snapshot. The attempted reference runner recorded 17 `PackageNotFoundError` failures with message `No package metadata was found for kittenml`. The isolated `vocab.json` digest check passed, but it does not supply the pinned frontend or model files.

The comparison joined all 17 case IDs across the 16 languages with no input mismatches or missing rows. It reported 17 reference failures, 0 candidate failures, and 0 scored pairs. Per-language distance distributions and representative phoneme differences are therefore empty. This is diagnostic evidence for the capture and failure paths, not a completed Kitten Mini frontend benchmark. Capture outputs and the JSON comparison report were written outside the checkout under `/tmp`.

The attempted commands were:

```bash
python -m benchmarks.kitten_tts2.run_reference \
  --corpus benchmarks/kitten_tts2/corpus.jsonl \
  --output /tmp/kitteng2p-mini-reference.jsonl
python -m benchmarks.kitten_tts2.run_candidate \
  --corpus benchmarks/kitten_tts2/corpus.jsonl \
  --output /tmp/kitteng2p-mini-candidate.jsonl
env PYTHONPATH=../phonodist python -m benchmarks.kitten_tts2.compare \
  --reference /tmp/kitteng2p-mini-reference.jsonl \
  --candidate /tmp/kitteng2p-mini-candidate.jsonl \
  --output /tmp/kitteng2p-mini-report.json
```

The comparison used the sibling phonodist checkout at commit `8889ab888680454934e6ae84acc9de3f20530a67`, which corresponds to the v0.1.2 release tag. The benchmark requirements use the published `phonodist==0.1.2` release. Re-run in the separately provisioned pinned reference environment before interpreting any phoneme or feature-distance result.
