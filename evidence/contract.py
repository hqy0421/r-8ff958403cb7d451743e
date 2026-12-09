from lab.plan import bounded_text
from lab.policy import finite_number, whole


class Conflict(ValueError):
    pass


class Missing(LookupError):
    pass


def object_record(value, title):
    if not isinstance(value, dict):
        raise ValueError(f"{title} must be an object")
    return value


def array_record(value, title, maximum):
    if not isinstance(value, list) or len(value) > maximum:
        raise ValueError(f"Invalid {title} collection")
    return value


def instant(value, title):
    return finite_number(value, title, 0, 86_400_000)


def boolean(value, title):
    if type(value) is not bool:
        raise ValueError(f"{title} must be boolean")
    return value


def read_conditions(value):
    obj = object_record(value, "conditions")
    output = {}
    for field in ("agent", "platform", "language", "zone"):
        output[field] = bounded_text(obj.get(field), field, 512)
    for field in ("width", "height"):
        output[field] = whole(obj.get(field), field, 1, 65535)
    output["dpr"] = finite_number(obj.get("dpr"), "pixel ratio", 0.1, 64)
    output["threads"] = whole(obj.get("threads"), "thread count", 1, 2048)
    memory = obj.get("memory")
    if memory is not None:
        memory = finite_number(memory, "device memory", 0, 4096)
    output["memory"] = memory
    visibility = obj.get("visibility")
    if visibility not in ("visible", "hidden"):
        raise ValueError("Invalid visibility state")
    output["visibility"] = visibility
    output["reducedMotion"] = boolean(obj.get("reducedMotion"), "motion preference")
    output["timeOrigin"] = finite_number(obj.get("timeOrigin"), "time origin", 1, 1e14)
    net = object_record(obj.get("network"), "network")
    network = {"type": bounded_text(net.get("type"), "network class", 32)}
    for field in ("rtt", "downlink"):
        number = net.get(field)
        if number is not None:
            number = finite_number(number, field, 0, 1e7)
        network[field] = number
    saving = net.get("saveData")
    network["saveData"] = None if saving is None else boolean(saving, "saveData")
    output["network"] = network
    return output


def read_output(value):
    obj = object_record(value, "manifest result")
    output = {}
    for key in ("shown", "shipments", "weight"):
        output[key] = whole(obj.get(key), key, 0, 2 ** 52)
    for key in ("first", "last"):
        text = obj.get(key)
        if not isinstance(text, str) or len(text) > 256:
            raise ValueError(f"Invalid {key} reference")
        output[key] = text
    if output["shown"] == 0 and (output["first"] or output["last"]):
        raise ValueError("An empty manifest cannot have boundary rows")
    return output


def read_frames(value, start, end):
    obj = object_record(value, "frame delivery")
    first = instant(obj.get("first"), "first animation frame")
    second = instant(obj.get("second"), "second animation frame")
    # The callback timestamp can precede its callback's performance.now().
    if first > second or second > end + 1 or second < start - 1:
        raise ValueError("Frame delivery does not intersect the operation")
    return {"first": first, "second": second}


def read_navigation(value):
    if value is None:
        return None
    obj = object_record(value, "navigation")
    nav_type = obj.get("type")
    if nav_type not in ("navigate", "reload", "back_forward", "prerender"):
        raise ValueError("Unrecognised navigation type")
    result = {"type": nav_type}
    for key in ("responseStart", "responseEnd", "domInteractive"):
        result[key] = instant(obj.get(key), key)
    result["encodedBodySize"] = whole(obj.get("encodedBodySize"), "body bytes", 0, 1 << 32)
    return result
