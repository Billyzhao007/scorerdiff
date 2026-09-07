"""Small numeric scorers used by the repository quick start."""

import re
from collections.abc import Mapping

_FIRST_NUMBER = re.compile(r"\d+\.\d+|\d+")


def _target_text(target: object) -> str:
    if isinstance(target, list):
        if not target:
            raise ValueError("target list must not be empty")
        target = target[0]
    if not isinstance(target, (str, int, float)) or isinstance(target, bool):
        raise TypeError("target must be a string or number")
    return str(target)


def _same_number(prediction_number: str, target: object) -> bool:
    target_text = _target_text(target)
    try:
        if "." in target_text:
            return float(prediction_number) == float(target_text)
        return int(prediction_number) == int(target_text)
    except ValueError:
        return False


def whole_text_numeric(
    prediction: str,
    target: object,
    record: Mapping[str, object],
) -> bool:
    """Compare the whole stripped prediction with a numeric target."""
    del record
    return _same_number(prediction.strip(), target)


def first_number_numeric(
    prediction: str,
    target: object,
    record: Mapping[str, object],
) -> bool:
    """Compare the first unsigned number in a prediction with a numeric target."""
    del record
    match = _FIRST_NUMBER.search(prediction)
    return match is not None and _same_number(match.group(), target)
