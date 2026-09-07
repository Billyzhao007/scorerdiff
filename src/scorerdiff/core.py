from __future__ import annotations

import copy
import hashlib
import json
import math
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import TypeAlias

Score: TypeAlias = bool | int | float
Scorer: TypeAlias = Callable[[str, object, Mapping[str, object]], Score]

_CATEGORIES = ("a_only", "b_only", "both", "neither")


class ScorerDiffError(ValueError):
    """Input data or a scorer does not satisfy the ScorerDiff contract."""


def _reject_json_constant(value: str) -> None:
    raise ScorerDiffError(f"JSON does not allow non-finite value: {value}")


def _load_records(input_path: Path) -> tuple[bytes, list[tuple[int, dict[str, object]]]]:
    try:
        raw = input_path.read_bytes()
    except OSError as exc:
        raise ScorerDiffError(f"could not read input file {input_path}: {exc}") from exc

    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ScorerDiffError(f"input file must be UTF-8: {input_path}") from exc

    records: list[tuple[int, dict[str, object]]] = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            value = json.loads(line, parse_constant=_reject_json_constant)
        except (json.JSONDecodeError, ScorerDiffError) as exc:
            raise ScorerDiffError(f"line {line_number} is not valid JSON: {exc}") from exc
        if not isinstance(value, dict):
            raise ScorerDiffError(f"line {line_number} must be a JSON object")
        records.append((line_number, value))

    return raw, records


def _validate_score(value: object, scorer_id: str, line_number: int) -> Score:
    if not isinstance(value, (bool, int, float)):
        raise ScorerDiffError(
            f"scorer {scorer_id!r} returned unsupported type "
            f"{type(value).__name__} on line {line_number}"
        )
    if isinstance(value, float) and not math.isfinite(value):
        raise ScorerDiffError(
            f"scorer {scorer_id!r} returned NaN or infinity on line {line_number}"
        )
    return value


def _run_scorer(
    scorer: Scorer,
    scorer_id: str,
    prediction: str,
    target: object,
    record: Mapping[str, object],
    line_number: int,
) -> Score:
    try:
        value = scorer(
            prediction,
            copy.deepcopy(target),
            copy.deepcopy(record),
        )
    except Exception as exc:
        raise ScorerDiffError(f"scorer {scorer_id!r} failed on line {line_number}: {exc}") from exc
    return _validate_score(value, scorer_id, line_number)


def _write_json(path: Path, value: object) -> None:
    content = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False)
    path.write_text(f"{content}\n", encoding="utf-8")


def _write_jsonl(path: Path, values: list[dict[str, object]]) -> None:
    lines = [
        json.dumps(
            value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
        )
        for value in values
    ]
    content = "\n".join(lines)
    path.write_text(f"{content}\n" if content else "", encoding="utf-8")


def _write_report(path: Path, summary: Mapping[str, object]) -> None:
    counts = summary["counts"]
    assert isinstance(counts, dict)
    scorers = summary["scorers"]
    assert isinstance(scorers, dict)
    input_info = summary["input"]
    assert isinstance(input_info, dict)
    rates = summary["match_rates"]
    assert isinstance(rates, dict)
    means = summary["score_means"]
    assert isinstance(means, dict)

    lines = [
        "# ScorerDiff comparison report",
        "",
        f"- Input SHA-256: `{input_info['sha256']}`",
        f"- Records: {input_info['records']}",
        f"- Scorer A: `{scorers['a']}`",
        f"- Scorer B: `{scorers['b']}`",
        f"- A match rate: {rates['a']:.6f}",
        f"- B match rate: {rates['b']:.6f}",
        f"- A mean score: {means['a']:.6f}",
        f"- B mean score: {means['b']:.6f}",
        f"- Mean score change (B - A): {summary['mean_delta_b_minus_a']:.6f}",
        f"- Raw score differences: {summary['differences']}",
        f"- Zero/non-zero decision differences: {summary['decision_differences']}",
        "",
        "| Category | Count |",
        "| --- | ---: |",
    ]
    lines.extend(f"| `{category}` | {counts[category]} |" for category in _CATEGORIES)
    content = "\n".join(lines)
    path.write_text(f"{content}\n", encoding="utf-8")


def _score_mean(values: list[Score], scorer_id: str) -> float:
    if not values:
        return 0.0
    try:
        mean = math.fsum(float(value) for value in values) / len(values)
    except (OverflowError, ValueError) as exc:
        raise ScorerDiffError(f"scorer {scorer_id!r} has no finite representable mean") from exc
    if not math.isfinite(mean):
        raise ScorerDiffError(f"scorer {scorer_id!r} has a non-finite mean")
    return mean


def compare(
    input_path: str | Path,
    *,
    scorer_a: Scorer,
    scorer_b: Scorer,
    scorer_a_id: str,
    scorer_b_id: str,
    output_dir: str | Path,
    id_field: str = "id",
    prediction_field: str = "prediction",
    target_field: str = "target",
) -> dict[str, object]:
    """Compare two scorers and write deterministic artifacts to output_dir."""
    source = Path(input_path)
    raw, records = _load_records(source)
    counts = {category: 0 for category in _CATEGORIES}
    differences: list[dict[str, object]] = []
    scores_a: list[Score] = []
    scores_b: list[Score] = []
    seen_ids: set[tuple[type[object], object]] = set()

    for line_number, record in records:
        missing = [
            field for field in (id_field, prediction_field, target_field) if field not in record
        ]
        if missing:
            raise ScorerDiffError(
                f"line {line_number} is missing fields: "
                f"{', '.join(repr(field) for field in missing)}"
            )

        record_id = record[id_field]
        if isinstance(record_id, bool) or not isinstance(record_id, (str, int)):
            raise ScorerDiffError(f"ID on line {line_number} must be a string or integer")
        identity = (type(record_id), record_id)
        if identity in seen_ids:
            raise ScorerDiffError(f"duplicate ID on line {line_number}: {record_id!r}")
        seen_ids.add(identity)

        prediction = record[prediction_field]
        if not isinstance(prediction, str):
            raise ScorerDiffError(f"prediction field on line {line_number} must be a string")
        target = record[target_field]

        score_a = _run_scorer(scorer_a, scorer_a_id, prediction, target, record, line_number)
        score_b = _run_scorer(scorer_b, scorer_b_id, prediction, target, record, line_number)
        scores_a.append(score_a)
        scores_b.append(score_b)
        matched_a = score_a != 0
        matched_b = score_b != 0

        if matched_a and matched_b:
            category = "both"
        elif matched_a:
            category = "a_only"
        elif matched_b:
            category = "b_only"
        else:
            category = "neither"
        counts[category] += 1

        if score_a != score_b:
            differences.append(
                {
                    "category": category,
                    "id": record_id,
                    "input_line": line_number,
                    "prediction": prediction,
                    "score_a": score_a,
                    "score_b": score_b,
                    "target": target,
                }
            )

    total = len(records)
    matches_a = counts["a_only"] + counts["both"]
    matches_b = counts["b_only"] + counts["both"]
    mean_a = _score_mean(scores_a, scorer_a_id)
    mean_b = _score_mean(scores_b, scorer_b_id)
    summary: dict[str, object] = {
        "counts": counts,
        "decision_differences": counts["a_only"] + counts["b_only"],
        "differences": len(differences),
        "fields": {
            "id": id_field,
            "prediction": prediction_field,
            "target": target_field,
        },
        "input": {
            "records": total,
            "sha256": hashlib.sha256(raw).hexdigest(),
        },
        "match_rates": {
            "a": matches_a / total if total else 0.0,
            "b": matches_b / total if total else 0.0,
        },
        "mean_delta_b_minus_a": mean_b - mean_a,
        "schema_version": 1,
        "score_means": {"a": mean_a, "b": mean_b},
        "scorers": {"a": scorer_a_id, "b": scorer_b_id},
    }

    destination = Path(output_dir)
    try:
        destination.mkdir(parents=True, exist_ok=True)
        _write_json(destination / "summary.json", summary)
        _write_jsonl(destination / "differences.jsonl", differences)
        _write_report(destination / "report.md", summary)
    except OSError as exc:
        raise ScorerDiffError(f"could not write output directory {destination}: {exc}") from exc

    return summary
