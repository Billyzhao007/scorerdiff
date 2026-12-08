# ScorerDiff

[![Tests](https://github.com/Billyzhao007/scorerdiff/actions/workflows/test.yml/badge.svg)](https://github.com/Billyzhao007/scorerdiff/actions/workflows/test.yml)

ScorerDiff replays one fixed prediction set through two scoring functions and emits a deterministic, sample-level diff. It is designed for evaluation migrations, scorer fixes, and benchmark-alignment audits where rerunning a model would add cost or confound the comparison.

## Background

ScorerDiff came out of an audit of the [Inspect Evals](https://github.com/UKGovernmentBEIS/inspect_evals) InfiniteBench scorers against the official InfiniteBench scoring code. The audit replayed 9,380 published predictions through both scorers without rerunning any model. It led to three public reports:

- [#2338](https://github.com/UKGovernmentBEIS/inspect_evals/issues/2338): retrieval tasks used looser substring matching than the official rule, inflating scores by up to 2.54 percentage points.
- [#2343](https://github.com/UKGovernmentBEIS/inspect_evals/issues/2343): Math.Find used whole-completion exact match instead of first-number extraction, undercounting by up to 19.43 percentage points.
- [#2379](https://github.com/UKGovernmentBEIS/inspect_evals/issues/2379): Code.Run used a template regex instead of the official rule, a net difference of 50 of 2,800 predictions. A maintainer reproduced the result, and the scorer was fixed upstream in [#2429](https://github.com/UKGovernmentBEIS/inspect_evals/pull/2429).

## Features

- Reads one independent sample per JSONL line.
- Loads framework-agnostic scorers by `module:callable` identifier.
- Writes `summary.json`, `differences.jsonl`, and `report.md`.
- Preserves input order, sorts JSON keys, and records the input SHA-256.
- Fails before writing output when a scorer raises or returns an unsupported, `NaN`, or infinite value.
- Exits with status 2 under `--fail-on-diff` when any raw score changes.
- Uses only the Python standard library at runtime and supports Python 3.11 or later.

## Quick start

```bash
python -m pip install -e .
scorerdiff compare examples/fixtures/infinitebench_predictions.jsonl \
  --scorer-a scorerdiff.example_scorers:whole_text_numeric \
  --scorer-b scorerdiff.example_scorers:first_number_numeric \
  --output-dir comparison-output
```

The bundled fixture is synthetic. The example scorers demonstrate whole-completion numeric matching versus first-number extraction; they are not a complete reproduction of any third-party benchmark.

The default input fields are `id`, `prediction`, and `target`. Map a different schema explicitly:

```bash
scorerdiff compare predictions.jsonl \
  --scorer-a my_scorers:before \
  --scorer-b my_scorers:after \
  --id-field sample_id \
  --prediction-field output \
  --target-field answer \
  --output-dir comparison-output \
  --fail-on-diff
```

## Scorer contract

A scorer must be a synchronous callable with this interface:

```python
from collections.abc import Mapping


def score(
    prediction: str,
    target: object,
    record: Mapping[str, object],
) -> bool | int | float:
    ...
```

The return value must be a finite `bool`, `int`, or `float`. Zero is treated as a miss and non-zero as a match. Any unequal raw scores are recorded as a difference, even when both are non-zero. ScorerDiff deep-copies the target and record for each scorer so one scorer cannot mutate the other's input.

Scorers are imported and executed in the current Python process. Only load scorer modules you trust.

## Output semantics

Every sample belongs to one exclusive category:

- `a_only`: only scorer A has a non-zero result.
- `b_only`: only scorer B has a non-zero result.
- `both`: both results are non-zero.
- `neither`: both results are zero.

`summary.json` contains category counts, decision differences, raw-score differences, mean scores, the mean `B - A` delta, field mappings, scorer identifiers, and the input hash. `differences.jsonl` contains every sample whose raw scores differ. `report.md` is the human-readable summary. Existing files with those three names in the output directory are overwritten.

## Continuous integration

Use `--fail-on-diff` to make a scorer change visible in CI:

```bash
scorerdiff compare predictions.jsonl \
  --scorer-a my_scorers:released \
  --scorer-b my_scorers:candidate \
  --output-dir scorer-diff \
  --fail-on-diff
```

## Development

```bash
PYTHONPATH=src:. python -m unittest discover -s tests -v
PYTHONPATH=src:. python -m compileall -q src examples tests
python -m pip wheel . --no-deps --wheel-dir dist
```

## License

MIT
