from datetime import datetime, timezone
from uuid import uuid4

from lab.catalog import build_for, scene_for, scene_recipe
from lab.policy import read_budget, whole


ARMS = ("reference", "candidate")
CHANNELS = ("trial", "stable")
MAX_LEASE_SECONDS = 180


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def identifier(prefix):
    return f"{prefix}-{uuid4().hex[:16]}"


def bounded_text(value, field, maximum):
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise ValueError(f"{field} must contain 1..{maximum} characters")
    return value.strip()


def make_plan(options):
    if not isinstance(options, dict):
        raise ValueError("Experiment configuration must be an object")
    supported = {
        "title", "scene", "reference", "candidate", "size", "seed",
        "minimum", "attempt_limit", "timeout", "budget",
    }
    if options.keys() - supported:
        raise ValueError("Unrecognised experiment option")
    reference = build_for(options.get("reference", "classic")).key
    candidate = build_for(options.get("candidate", "indexed")).key
    if reference == candidate:
        raise ValueError("A release comparison requires two different builds")
    scene = scene_for(options.get("scene", "dispatch"))
    minimum = whole(options.get("minimum", 3), "minimum", 1, 40)
    plan = {
        "id": identifier("exp"),
        "created": utc_now(),
        "title": bounded_text(options.get("title", scene.title), "title", 90),
        "scene": scene.key,
        "reference": reference,
        "candidate": candidate,
        "minimum": minimum,
        "attempt_limit": whole(
            options.get("attempt_limit", minimum * 4 + 4),
            "attempt_limit", minimum * 2, 240,
        ),
        "size": whole(options.get("size", 2400), "size", 40, 40000),
        "seed": whole(options.get("seed", 71), "seed", 1, 2147483646),
        "timeout": whole(options.get("timeout", 35), "timeout", 5, MAX_LEASE_SECONDS),
        "budget": read_budget(options.get("budget", {})),
    }
    plan["recipe"] = scene_recipe(plan)
    return plan


def select_arm(plan, arm):
    if arm not in ARMS:
        raise ValueError("Unknown experiment arm")
    return build_for(plan[arm])


def check_channel(channel):
    if channel not in CHANNELS:
        raise ValueError("Select trial or stable")
    return channel


def issue_ticket(plan, arm, ordinal, now):
    build = select_arm(plan, arm)
    return {
        "id": identifier("sample"),
        "experiment": plan["id"],
        "arm": arm,
        "ordinal": ordinal,
        "round": ordinal // 2 + 1,
        "build": build.key,
        "scene": plan["scene"],
        "recipe": plan["recipe"],
        "issued": now,
        "expires": now + plan["timeout"],
        "status": "leased",
    }
