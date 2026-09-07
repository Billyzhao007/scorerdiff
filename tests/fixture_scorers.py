from collections.abc import Mapping


def contains_a(prediction: str, target: object, record: Mapping[str, object]) -> bool:
    del target, record
    return "a" in prediction


def contains_b(prediction: str, target: object, record: Mapping[str, object]) -> bool:
    del target, record
    return "b" in prediction


def returns_nan(prediction: str, target: object, record: Mapping[str, object]) -> float:
    del prediction, target, record
    return float("nan")


def returns_quarter(prediction: str, target: object, record: Mapping[str, object]) -> float:
    del prediction, target, record
    return 0.25


def returns_three_quarters(prediction: str, target: object, record: Mapping[str, object]) -> float:
    del prediction, target, record
    return 0.75


def raises_error(prediction: str, target: object, record: Mapping[str, object]) -> bool:
    del prediction, target, record
    raise RuntimeError("synthetic failure")
