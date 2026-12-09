from collections import defaultdict

from analysis.observations import exclusion, intersect, measures
from lab.catalog import build_for, scene_for
from lab.policy import METRICS


def phase_intervals(timeline):
    marks = timeline["marks"]
    start = timeline["start"]
    result = []
    for previous, current in zip(marks, marks[1:]):
        lower = previous["time"]
        upper = current["time"]
        result.append({
            "until": current["name"],
            "offset": lower - start,
            "duration": upper - lower,
            "start": lower,
            "end": upper,
        })
    return result


def task_breakdown(timeline, phases):
    start = timeline["start"]
    end = timeline["end"]
    records = []
    for entry in sorted(timeline["tasks"], key=lambda entry: (entry["start"], entry["duration"])):
        finish = entry["start"] + entry["duration"]
        overlap = intersect(entry["start"], finish, start, end)
        if overlap == 0:
            continue
        tail = entry["start"] + 50
        phase_costs = {
            phase["until"]: intersect(tail, finish, phase["start"], phase["end"])
            for phase in phases
            if phase["start"] < finish and phase["end"] > tail
        }
        records.append({
            "context": entry["name"],
            "offset": entry["start"] - start,
            "duration": entry["duration"],
            "overlap": overlap,
            "blocking": intersect(tail, finish, start, end),
            "touches_before": entry["start"] < start,
            "touches_after": finish > end,
            "phase_blocking": {key: value for key, value in phase_costs.items() if value},
        })
    return records


def transfer_mode(resource):
    if resource["transfer"] > 0:
        return "transferred"
    if resource["decoded"] > 0 or resource["encoded"] > 0:
        return "no-transfer"
    return "unknown"


def resource_breakdown(timeline):
    start = timeline["start"]
    end = timeline["end"]
    resources = []
    for resource in sorted(timeline["resources"], key=lambda item: item["start"]):
        resources.append({
            "path": resource["path"],
            "initiator": resource["initiator"],
            "offset": resource["start"] - start,
            "duration": resource["duration"],
            "transfer": resource["transfer"],
            "encoded": resource["encoded"],
            "decoded": resource["decoded"],
            "protocol": resource["protocol"],
            "delivery": transfer_mode(resource),
            "counted": start <= resource["start"] and resource["end"] <= end,
        })
    return resources


def phase_blocking(tasks):
    totals = defaultdict(float)
    for task in tasks:
        for phase, amount in task["phase_blocking"].items():
            totals[phase] += amount
    return dict(totals)


def operation_details(payload):
    timeline = payload["timeline"]
    phases = phase_intervals(timeline)
    tasks = task_breakdown(timeline, phases)
    blocking = phase_blocking(tasks)
    for phase in phases:
        phase["blocking"] = blocking.get(phase["until"], 0.0)
    measured = measures(payload)
    return {
        "metrics": [
            {"key": name, "title": metric.title, "unit": metric.unit, "value": measured[name]}
            for name, metric in METRICS.items()
        ],
        "phases": phases,
        "frames": {
            "first": payload["frames"]["first"] - timeline["start"],
            "second": payload["frames"]["second"] - timeline["start"],
            "gap": payload["frames"]["second"] - payload["frames"]["first"],
        },
        "long_tasks_supported": timeline["supported"],
        "tasks": tasks,
        "resources": resource_breakdown(timeline),
        "conditions": payload["conditions"],
        "output": payload["output"],
        "navigation": payload["navigation"],
    }


def inspect_ticket(plan, ticket):
    payload = ticket["payload"]
    return {
        "ticket": {key: ticket[key] for key in (
            "id", "experiment", "arm", "ordinal", "round", "status", "note",
            "order", "order_position", "position", "sequence",
        ) if key in ticket},
        "recipe": ticket["recipe"],
        "scene": scene_for(ticket["scene"]).document(),
        "build": build_for(ticket["build"]).document(),
        "outside_comparison": exclusion(ticket, plan),
        "measurement": operation_details(payload) if payload is not None else None,
    }
