from math import ceil, floor
from statistics import fmean, median

from analysis.observations import measures, phase_costs
from lab.policy import METRICS


def quantile(ordered, probability):
    if not ordered:
        return None
    if not 0 <= probability <= 1:
        raise ValueError("Probability must be between zero and one")
    index = probability * (len(ordered) - 1)
    low = floor(index)
    high = ceil(index)
    if low == high:
        return ordered[low]
    fraction = index - low
    return ordered[low] + (ordered[high] - ordered[low]) * fraction


def distribution(points):
    ordered = sorted(points)
    if not ordered:
        return {
            "count": 0, "minimum": None, "maximum": None,
            "median": None, "mean": None, "p90": None, "mad": None,
        }
    center = median(ordered)
    deviation = [abs(value - center) for value in ordered]
    return {
        "count": len(ordered),
        "minimum": ordered[0],
        "maximum": ordered[-1],
        "median": center,
        "mean": fmean(ordered),
        "p90": quantile(ordered, 0.9),
        "mad": median(deviation),
    }


def arm_metrics(tickets):
    observations = [measures(ticket["payload"]) for ticket in tickets]
    return {
        name: distribution([row[name] for row in observations])
        for name in METRICS
    }


def arm_phases(tickets):
    samples = [phase_costs(ticket["payload"]) for ticket in tickets]
    if not samples:
        return {}
    return {
        name: distribution([sample[name] for sample in samples])
        for name in samples[0]
    }


def resource_inventory(tickets):
    resources = {}
    for ticket in tickets:
        seen = set()
        for entry in ticket["payload"]["timeline"]["resources"]:
            path = entry["path"]
            if path not in resources:
                resources[path] = {
                    "path": path, "requests": 0, "samples": 0,
                    "transfer": 0, "encoded": 0, "durations": [],
                }
            item = resources[path]
            item["requests"] += 1
            item["samples"] += int(path not in seen)
            seen.add(path)
            item["transfer"] += entry["transfer"]
            item["encoded"] += entry["encoded"]
            item["durations"].append(entry["duration"])
    result = []
    for item in resources.values():
        durations = item.pop("durations")
        item["duration"] = distribution(durations)
        result.append(item)
    return sorted(result, key=lambda item: (-item["transfer"], item["path"]))
