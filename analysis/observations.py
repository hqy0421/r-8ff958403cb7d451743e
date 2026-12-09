from dataclasses import dataclass


def intersect(start, end, lower, upper):
    return max(0.0, min(end, upper) - max(start, lower))


def measures(payload):
    trace = payload["timeline"]
    marks = {mark["name"]: mark["time"] for mark in trace["marks"]}
    start = trace["start"]
    end = trace["end"]
    blocking = 0.0
    for task in trace["tasks"]:
        # Count only the blocking tail that falls inside this operation.
        tail = task["start"] + 50
        finish = task["start"] + task["duration"]
        blocking += intersect(tail, finish, start, end)
    resources = [
        item for item in trace["resources"]
        if start <= item["start"] and item["end"] <= end
    ]
    return {
        "elapsed": end - start,
        "compute": marks["computed"] - marks["data-ready"],
        "blocking": blocking,
        "bytes": sum(item["transfer"] for item in resources),
    }


def phase_costs(payload):
    trace = payload["timeline"]
    marks = trace["marks"]
    phases = {}
    for previous, current in zip(marks, marks[1:]):
        phases[current["name"]] = current["time"] - previous["time"]
    phases["frame-gap"] = payload["frames"]["second"] - payload["frames"]["first"]
    return phases


@dataclass(frozen=True)
class ConditionsKey:
    agent: str
    platform: str
    width: int
    height: int
    dpr: float
    language: str
    threads: int
    network: str
    motion: bool

    @classmethod
    def from_sample(cls, payload):
        conditions = payload["conditions"]
        return cls(
            agent=conditions["agent"],
            platform=conditions["platform"],
            width=conditions["width"],
            height=conditions["height"],
            dpr=conditions["dpr"],
            language=conditions["language"],
            threads=conditions["threads"],
            network=conditions["network"]["type"],
            motion=conditions["reducedMotion"],
        )

    def label(self):
        return {
            "agent": self.agent,
            "platform": self.platform,
            "viewport": [self.width, self.height],
            "dpr": self.dpr,
            "language": self.language,
            "threads": self.threads,
            "network": self.network,
            "reducedMotion": self.motion,
        }


def exclusion(ticket, plan):
    if ticket["status"] != "complete":
        return ticket["status"]
    payload = ticket["payload"]
    if ticket["recipe"] != plan["recipe"]:
        return "different recipe"
    if payload["build"] != plan[ticket["arm"]] or payload["scene"] != plan["scene"]:
        return "different workload"
    if payload["conditions"]["visibility"] != "visible":
        return "page initially hidden"
    if not payload["timeline"]["supported"]:
        return "missing long task observer"
    return None


def describe_sample(ticket):
    description = {
        key: ticket[key]
        for key in ("id", "arm", "build", "status", "ordinal", "round", "note")
    }
    for key in ("order", "order_key", "order_position", "position", "position_index", "sequence"):
        if key in ticket:
            description[key] = ticket[key]
    if ticket["payload"] is not None:
        payload = ticket["payload"]
        description.update({
            "condition": ConditionsKey.from_sample(payload).label(),
            "metrics": measures(payload),
            "phases": phase_costs(payload),
            "output": payload["output"],
            "resources": len(payload["timeline"]["resources"]),
            "tasks": len(payload["timeline"]["tasks"]),
        })
    return description
