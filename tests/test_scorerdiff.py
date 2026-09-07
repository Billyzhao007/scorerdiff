from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from scorerdiff.cli import main
from scorerdiff.core import ScorerDiffError, compare
from scorerdiff.example_scorers import first_number_numeric, whole_text_numeric
from tests.fixture_scorers import (
    contains_a,
    contains_b,
    raises_error,
    returns_nan,
    returns_quarter,
    returns_three_quarters,
)


class CompareTests(unittest.TestCase):
    def _write_input(self, directory: Path, rows: list[dict[str, object]]) -> Path:
        path = directory / "input.jsonl"
        lines = [json.dumps(row, sort_keys=True) for row in rows]
        content = "\n".join(lines)
        path.write_text(f"{content}\n", encoding="utf-8")
        return path

    def test_classifies_all_outcomes_and_writes_stable_artifacts(self) -> None:
        rows = [
            {"id": "both", "prediction": "ab", "target": None},
            {"id": "a", "prediction": "a", "target": None},
            {"id": "b", "prediction": "b", "target": None},
            {"id": "neither", "prediction": "x", "target": None},
        ]
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            input_path = self._write_input(root, rows)
            first_output = root / "first"
            second_output = root / "second"

            summary = compare(
                input_path,
                scorer_a=contains_a,
                scorer_b=contains_b,
                scorer_a_id="tests.fixture_scorers:contains_a",
                scorer_b_id="tests.fixture_scorers:contains_b",
                output_dir=first_output,
            )
            compare(
                input_path,
                scorer_a=contains_a,
                scorer_b=contains_b,
                scorer_a_id="tests.fixture_scorers:contains_a",
                scorer_b_id="tests.fixture_scorers:contains_b",
                output_dir=second_output,
            )

            self.assertEqual(
                summary["counts"],
                {"a_only": 1, "b_only": 1, "both": 1, "neither": 1},
            )
            self.assertEqual(summary["differences"], 2)
            self.assertEqual(summary["decision_differences"], 2)
            self.assertEqual(
                summary["input"]["sha256"],
                hashlib.sha256(input_path.read_bytes()).hexdigest(),
            )
            differences = [
                json.loads(line)
                for line in (first_output / "differences.jsonl").read_text().splitlines()
            ]
            self.assertEqual([item["id"] for item in differences], ["a", "b"])
            for filename in ("summary.json", "differences.jsonl", "report.md"):
                self.assertEqual(
                    (first_output / filename).read_bytes(),
                    (second_output / filename).read_bytes(),
                )

    def test_reports_different_nonzero_scores(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            input_path = self._write_input(
                root, [{"id": "partial", "prediction": "x", "target": None}]
            )
            output = root / "output"

            summary = compare(
                input_path,
                scorer_a=returns_quarter,
                scorer_b=returns_three_quarters,
                scorer_a_id="quarter",
                scorer_b_id="three_quarters",
                output_dir=output,
            )

            self.assertEqual(summary["counts"]["both"], 1)
            self.assertEqual(summary["decision_differences"], 0)
            self.assertEqual(summary["differences"], 1)
            self.assertEqual(summary["score_means"], {"a": 0.25, "b": 0.75})
            self.assertEqual(summary["mean_delta_b_minus_a"], 0.5)
            [difference] = [
                json.loads(line) for line in (output / "differences.jsonl").read_text().splitlines()
            ]
            self.assertEqual(difference["category"], "both")

    def test_supports_field_mapping(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            input_path = self._write_input(
                root,
                [{"sample": 1, "output": "a", "answer": "unused"}],
            )
            summary = compare(
                input_path,
                scorer_a=contains_a,
                scorer_b=contains_b,
                scorer_a_id="a",
                scorer_b_id="b",
                output_dir=root / "output",
                id_field="sample",
                prediction_field="output",
                target_field="answer",
            )
            self.assertEqual(summary["counts"]["a_only"], 1)

    def test_rejects_nan(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            input_path = self._write_input(
                root, [{"id": "sample", "prediction": "a", "target": None}]
            )
            with self.assertRaisesRegex(ScorerDiffError, "NaN"):
                compare(
                    input_path,
                    scorer_a=returns_nan,
                    scorer_b=contains_b,
                    scorer_a_id="nan",
                    scorer_b_id="b",
                    output_dir=root / "output",
                )
            self.assertFalse((root / "output").exists())

    def test_fails_fast_on_scorer_exception(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            input_path = self._write_input(
                root, [{"id": "sample", "prediction": "a", "target": None}]
            )
            with self.assertRaisesRegex(ScorerDiffError, "synthetic failure"):
                compare(
                    input_path,
                    scorer_a=raises_error,
                    scorer_b=contains_b,
                    scorer_a_id="raises",
                    scorer_b_id="b",
                    output_dir=root / "output",
                )

    def test_rejects_duplicate_ids(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            input_path = self._write_input(
                root,
                [
                    {"id": "same", "prediction": "a", "target": None},
                    {"id": "same", "prediction": "b", "target": None},
                ],
            )
            with self.assertRaisesRegex(ScorerDiffError, "duplicate ID"):
                compare(
                    input_path,
                    scorer_a=contains_a,
                    scorer_b=contains_b,
                    scorer_a_id="a",
                    scorer_b_id="b",
                    output_dir=root / "output",
                )


class CliTests(unittest.TestCase):
    def test_packaged_example_scorers(self) -> None:
        record = {"id": "example", "prediction": "The answer is 17.", "target": "17"}
        self.assertFalse(whole_text_numeric("The answer is 17.", "17", record))
        self.assertTrue(first_number_numeric("The answer is 17.", "17", record))

    def test_fail_on_diff_returns_two_after_writing_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            input_path = root / "mapped.jsonl"
            input_path.write_text(
                '{"sample_id":"one","output":"a","answer":null}\n',
                encoding="utf-8",
            )
            output = root / "output"
            result = main(
                [
                    "compare",
                    str(input_path),
                    "--scorer-a",
                    "tests.fixture_scorers:contains_a",
                    "--scorer-b",
                    "tests.fixture_scorers:contains_b",
                    "--output-dir",
                    str(output),
                    "--id-field",
                    "sample_id",
                    "--prediction-field",
                    "output",
                    "--target-field",
                    "answer",
                    "--fail-on-diff",
                ]
            )
            self.assertEqual(result, 2)
            self.assertEqual(
                {path.name for path in output.iterdir()},
                {"summary.json", "differences.jsonl", "report.md"},
            )


if __name__ == "__main__":
    unittest.main()
