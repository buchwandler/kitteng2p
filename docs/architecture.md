# Architecture

`kitteng2p` is the Kitten-specific frontend between prepared text and KittenTTS input IDs. It owns source selection and occurrence-level pronunciation decisions without depending on KittenSynth or VoiceRender.

## Kitten TTS 2 profiles

The package includes the model-specific G2P profile metadata and phoneme
vocabularies used by KittenSynth's supported TTS 2 families. Nano and Pico use
v1 folding and the v1 vocabulary for English, German, Spanish, French, Hindi,
Italian, Portuguese, and Russian. Mini uses v2 folding and the v2 vocabulary
for Danish, German, English, Spanish, Finnish, French, Hindi, Italian, Japanese,
Korean, Dutch, Portuguese, Russian, Swedish, Swahili, and Turkish. Each profile
maps the model language to its eSpeak voice and declares the shared frame
`(0, *ids, 10, 0)`. The v1/v2 fold sets and vocabulary are model assets, not
runtime dependencies on Misaki or kokorog2p.

`kitteng2p` owns these G2P profiles and vocabularies. KittenSynth continues to
own synthesis models, voice aliases, and English raw-text normalization. The
normalization runs before calling the prepared-text G2P API.

The TTS 2 fold mappings are adapted from KittenML's `phonemize_multi.py` and
`phonemize_v2.py` training frontends (Apache-2.0). The runtime uses
`espeakng-runtime` and reuses `g2lex`/`lexphon` for optional pronunciation
sources. `kitteng2p` applies the model-specific folding and vocabulary encoding;
it has no Misaki or kokorog2p runtime dependency.

```text
prepared text + optional linguistic tokens / request-local IPA spans
       |
       v
explicit span -> ordered local G2Lex files -> ordered named Lexphon sources
       |                   |                         |
       +-------------------+-------------------------+
                           |
                           v
          exact tag -> broad POS -> context selector -> DEFAULT
                           |
                           v
       contextual English rule (when no source reading applies)
                           |
                           v
       eSpeak for maximal contiguous fallback text runs
                           |
                           v
       assemble IPA / preserve punctuation / prepare once
                           |
                           v
       Kitten v0.8 character table + [0] ... [10, 0] framing
                           |
                           v
                    tuple[int, ...]
```

For TTS 2, `KittenTTS2G2P` uses the selected profile's eSpeak voice, applies the
family's v1/v2 folds, encodes directly with that family's packaged vocabulary,
and adds the model frame. It does not pass TTS 2 IDs through the v0.8 codec.

With no selected lexicons, tokens, or explicit overrides, the original whole-request eSpeak path is retained. Catalog discovery is metadata-only; named data is provisioned only when selected and allowed by the configured data policy. Local files are explicit paths, validated by content hash, logical hash, locale, and IPA encoding. No filesystem scan is performed.

The G2Lex runtime uses ordered source precedence: request-local override, local files, named sources, contextual fallback, then eSpeak. Within each tagged record, the selector order is exact tag, broad POS, context/sense selector, and `DEFAULT`. Every non-eSpeak decision is represented in the per-occurrence pronunciation trace. Selected lexicon IPA and explicit IPA overrides are rejected if encoding would drop unsupported Kitten symbols; ordinary eSpeak output retains its existing `dropped_symbols` behavior.

Kitteng2p owns word segmentation for lexicon lookup, heteronym/context resolution, traces, and pronunciation-override validation. Caller linguistic tokens are optional annotations projected onto those internal words only when one complete word can be identified safely. Non-word punctuation, partial tokenizer pieces, and multiword hints do not redefine segmentation or fail synthesis; corrupted offsets, mismatched source text, and overlapping caller spans remain strict errors.

## Backend boundary

`PhonemeBackend` remains structural:

```python
phonemize(text, *, language) -> str
close() -> None
```

Tests can inject a deterministic backend. Production defaults to `espeakng-runtime`; fallback calls remain phrase-sized rather than issuing one eSpeak call per ordinary word.

## Dependency boundaries

The dependency direction is `g2lex + lexphon -> kitteng2p -> kittensynth -> voicerender`. Kitteng2p does not import OnnxVoice, NumPy, KittenSynth, VoiceRender, or KokoroG2P.

## Compatibility policy

The character inventory and framing are exact translations of the public v0.8 code. The default eSpeak execution layer is modernized from upstream `phonemizer` to shared `espeakng-runtime`. Existing eSpeak-only calls and codec behavior remain unchanged; selected lexicon data is validated strictly before encoding.
