from __future__ import annotations

import argparse
import importlib
import sys
from collections.abc import Sequence
from pathlib import Path

from .core import Scorer, ScorerDiffError, compare


def _load_scorer(specification: str) -> Scorer:
    module_name, separator, attribute_path = specification.partition(":")
    if not separator or not module_name or not attribute_path:
        raise ScorerDiffError(f"scorer must use module:callable syntax: {specification!r}")
    try:
        value: object = importlib.import_module(module_name)
        for part in attribute_path.split("."):
            value = getattr(value, part)
    except (ImportError, AttributeError) as exc:
        raise ScorerDiffError(f"could not import scorer {specification!r}: {exc}") from exc
    if not callable(value):
        raise ScorerDiffError(f"scorer {specification!r} is not callable")
    return value


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="scorerdiff",
        description="Compare two scorers on a fixed JSONL prediction set.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    compare_parser = commands.add_parser("compare", help="Run both scorers and write a diff")
    compare_parser.add_argument("input", type=Path, help="Input JSONL file")
    compare_parser.add_argument("--scorer-a", required=True, help="Scorer A as module:callable")
    compare_parser.add_argument("--scorer-b", required=True, help="Scorer B as module:callable")
    compare_parser.add_argument("--output-dir", required=True, type=Path, help="Output directory")
    compare_parser.add_argument("--id-field", default="id", help="Sample ID field")
    compare_parser.add_argument("--prediction-field", default="prediction", help="Prediction field")
    compare_parser.add_argument("--target-field", default="target", help="Target field")
    compare_parser.add_argument(
        "--fail-on-diff",
        action="store_true",
        help="Exit with status 2 when raw scorer outputs differ",
    )
    return parser


def main(arguments: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    namespace = parser.parse_args(arguments)

    try:
        scorer_a = _load_scorer(namespace.scorer_a)
        scorer_b = _load_scorer(namespace.scorer_b)
        summary = compare(
            namespace.input,
            scorer_a=scorer_a,
            scorer_b=scorer_b,
            scorer_a_id=namespace.scorer_a,
            scorer_b_id=namespace.scorer_b,
            output_dir=namespace.output_dir,
            id_field=namespace.id_field,
            prediction_field=namespace.prediction_field,
            target_field=namespace.target_field,
        )
    except ScorerDiffError as exc:
        print(f"scorerdiff: {exc}", file=sys.stderr)
        return 1

    print(
        f"Comparison complete: {summary['differences']} differences; output: {namespace.output_dir}"
    )
    if namespace.fail_on_diff and summary["differences"]:
        return 2
    return 0


def entrypoint() -> None:
    raise SystemExit(main())
