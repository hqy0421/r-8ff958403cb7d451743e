from dataclasses import asdict, dataclass
from math import isfinite


@dataclass(frozen=True)
class Metric:
    key: str
    title: str
    unit: str
    absolute: float
    relative: float
    precision: int

    def document(self):
        return asdict(self)


METRICS = {
    metric.key: metric
    for metric in (
        Metric("elapsed", "Operation to second frame", "ms", 120, 20, 2),
        Metric("compute", "Build computation", "ms", 18, 25, 2),
        Metric("blocking", "Blocking portion of long tasks", "ms", 30, 10, 2),
        Metric("bytes", "Transferred resource bytes", "B", 8192, 10, 0),
    )
}


def finite_number(value, name, lower, upper):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be numeric")
    if not isfinite(value) or value < lower or value > upper:
        raise ValueError(f"{name} outside {lower}..{upper}")
    return value


def whole(value, name, lower, upper):
    if type(value) is not int:
        raise ValueError(f"{name} must be an integer")
    return finite_number(value, name, lower, upper)


def read_budget(value):
    if not isinstance(value, dict):
        raise ValueError("Budget must be an object")
    extra = value.keys() - METRICS.keys()
    if extra:
        raise ValueError(f"Unknown budget measures {sorted(extra)}")
    result = {}
    for name, metric in METRICS.items():
        override = value.get(name, {})
        if not isinstance(override, dict):
            raise ValueError(f"Invalid {name} budget")
        unexpected = override.keys() - {"absolute", "relative"}
        if unexpected:
            raise ValueError(f"Unexpected budget fields {sorted(unexpected)}")
        result[name] = {
            "absolute": finite_number(
                override.get("absolute", metric.absolute),
                f"{name} absolute margin", 0, 100_000_000,
            ),
            "relative": finite_number(
                override.get("relative", metric.relative),
                f"{name} percentage margin", 0, 1000,
            ),
        }
    return result


def allowed_value(reference, rule):
    return reference + rule["absolute"] + reference * rule["relative"] / 100


def metric_catalog():
    return [metric.document() for metric in METRICS.values()]
