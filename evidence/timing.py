from evidence.contract import (
    array_record, boolean, instant, object_record, read_conditions,
    read_frames, read_navigation, read_output,
)
from lab.plan import bounded_text
from lab.policy import whole


PHASES = ("start", "module-ready", "data-ready", "computed", "committed", "presented")


def read_marks(value, start, end):
    records = array_record(value, "operation marks", 64)
    marks = []
    last = start
    for item in records:
        obj = object_record(item, "mark")
        name = bounded_text(obj.get("name"), "mark name", 48)
        time = instant(obj.get("time"), name)
        if time < last or time > end:
            raise ValueError(f"Mark {name} outside operation order")
        marks.append({"name": name, "time": time})
        last = time
    if tuple(mark["name"] for mark in marks) != PHASES:
        raise ValueError("Expected the complete ordered manifest operation")
    return marks


def read_resources(value):
    entries = array_record(value, "resource entries", 512)
    resources = []
    for item in entries:
        obj = object_record(item, "resource timing")
        path = bounded_text(obj.get("path"), "resource path", 256)
        if not path.startswith("/assets/"):
            raise ValueError("Resource outside the packaged laboratory")
        resource = {
            "path": path,
            "initiator": bounded_text(obj.get("initiator"), "initiator", 64),
            "protocol": bounded_text(obj.get("protocol") or "unknown", "protocol", 32),
        }
        for key in ("start", "end", "duration"):
            resource[key] = instant(obj.get(key), key)
        if resource["end"] < resource["start"]:
            raise ValueError("Resource finished before request start")
        for key in ("transfer", "encoded", "decoded"):
            resource[key] = whole(obj.get(key), key, 0, 1 << 36)
        resources.append(resource)
    return resources


def read_tasks(value):
    entries = array_record(value, "long tasks", 2048)
    tasks = []
    for item in entries:
        obj = object_record(item, "task timing")
        tasks.append({
            "name": bounded_text(obj.get("name"), "task context", 128),
            "start": instant(obj.get("start"), "task start"),
            "duration": instant(obj.get("duration"), "task duration"),
        })
    return tasks


def read_timeline(value):
    obj = object_record(value, "timeline")
    start = instant(obj.get("start"), "operation start")
    end = instant(obj.get("end"), "operation end")
    if end < start:
        raise ValueError("Operation end precedes the start")
    supported = boolean(obj.get("supported"), "long task support")
    tasks = read_tasks(obj.get("tasks"))
    if not supported and tasks:
        raise ValueError("Task records require observer support")
    return {
        "start": start,
        "end": end,
        "supported": supported,
        "marks": read_marks(obj.get("marks"), start, end),
        "tasks": tasks,
        "resources": read_resources(obj.get("resources")),
    }


def read_sample(value, ticket):
    obj = object_record(value, "sample")
    for key in ("scene", "build"):
        if obj.get(key) != ticket[key]:
            raise ValueError(f"Sample {key} does not belong to ticket")
    timeline = read_timeline(obj.get("timeline"))
    return {
        "scene": ticket["scene"],
        "build": ticket["build"],
        "conditions": read_conditions(obj.get("conditions")),
        "timeline": timeline,
        "frames": read_frames(obj.get("frames"), timeline["start"], timeline["end"]),
        "output": read_output(obj.get("output")),
        "navigation": read_navigation(obj.get("navigation")),
    }
