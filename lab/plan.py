from datetime import datetime, timezone
from uuid import uuid4

from lab.catalog import build_for, scene_for, scene_recipe
from lab.policy import read_budget, whole


ARMS = ("reference", "candidate")
CHANNELS = ("trial", "stable")
MAX_LEASE_SECONDS = 180

# Order-aware re-verification measures both execution sequences: the arm that
# runs first in a paired block changes the cold/warm state of the machine, so a
# regression that only appears when the candidate runs first must be checked
# separately from the reference-first sequence.
ORDER_KEYS = ("reference_first", "candidate_first")
ORDER_FIRST_ARM = {
    "reference_first": "reference",
    "candidate_first": "candidate",
}
ORDER_TITLES = {
    "reference_first": "Reference runs first",
    "candidate_first": "Candidate runs first",
}
ORDER_POSITIONS = ("first", "second")

# Configuration keys accepted for the order-aware recheck switch. The canonical
# plan field is ``order_recheck``; the aliases keep configuration written against
# the feature's earlier names working.
ORDER_RECHECK_OPTION = "order_recheck"
ORDER_RECHECK_ALIASES = (
    "order_check",
    "order_review",
    "order_aware",
    "ordered_recheck",
    "sequence_recheck",
    "sequential_recheck",
)
ORDER_OPTION_ALIASES = ("ordered", "sequential", "sequence", "ordering", "orders")


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def other_arm(arm):
    if arm == "reference":
        return "candidate"
    if arm == "candidate":
        return "reference"
    raise ValueError("Unknown experiment arm")


def order_for_first_arm(arm):
    for order, first_arm in ORDER_FIRST_ARM.items():
        if first_arm == arm:
            return order
    raise ValueError("Unknown experiment arm")


def normalize_order(value):
    """Return the canonical order key for an order/arm/sequence identifier."""
    if isinstance(value, str):
        if value in ORDER_FIRST_ARM:
            return value
        if value in ARMS:
            return order_for_first_arm(value)
        folded = value.replace("-", "_").replace(" ", "_").lower()
        if folded in ORDER_FIRST_ARM:
            return folded
        if folded in ("ref_first", "reference_first_run", "r_first", "rc"):
            return "reference_first"
        if folded in ("cand_first", "candidate_first_run", "c_first", "cr"):
            return "candidate_first"
    if isinstance(value, (list, tuple)) and len(value) == 2:
        first, second = value
        if first in ARMS and second == other_arm(first):
            return order_for_first_arm(first)
    raise ValueError("Unknown measurement order")


def order_sequence(order):
    first_arm = ORDER_FIRST_ARM[order]
    return [first_arm, other_arm(first_arm)]


def read_order_recheck(options):
    """Read the order-recheck switch from experiment options.

    Enabling the switch always requires both execution orders; there is no
    supported configuration that ships after measuring only one ordering.
    """
    enabled = False
    if ORDER_RECHECK_OPTION in options:
        value = options[ORDER_RECHECK_OPTION]
        if type(value) is not bool:
            raise ValueError("order_recheck must be a boolean")
        enabled = value
    for key in ORDER_RECHECK_ALIASES:
        if key in options and options[key]:
            enabled = True
    for key in ORDER_OPTION_ALIASES:
        if key not in options:
            continue
        value = options[key]
        if value is False:
            continue
        if value is True or isinstance(value, str) or isinstance(value, (list, tuple)):
            enabled = True
        else:
            raise ValueError(f"{key} must be a boolean or a list of orders")
    return enabled, list(ORDER_KEYS) if enabled else []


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
        ORDER_RECHECK_OPTION, *ORDER_RECHECK_ALIASES, *ORDER_OPTION_ALIASES,
    }
    if options.keys() - supported:
        raise ValueError("Unrecognised experiment option")
    reference = build_for(options.get("reference", "classic")).key
    candidate = build_for(options.get("candidate", "indexed")).key
    if reference == candidate:
        raise ValueError("A release comparison requires two different builds")
    scene = scene_for(options.get("scene", "dispatch"))
    minimum = whole(options.get("minimum", 3), "minimum", 1, 40)
    order_recheck, order_keys = read_order_recheck(options)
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
        "order_recheck": order_recheck,
        "orders": order_keys,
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


def issue_ticket(plan, arm, ordinal, now, order=None, position=None, round_no=None):
    build = select_arm(plan, arm)
    ticket = {
        "id": identifier("sample"),
        "experiment": plan["id"],
        "arm": arm,
        "ordinal": ordinal,
        "round": ordinal // 2 + 1 if round_no is None else round_no,
        "build": build.key,
        "scene": plan["scene"],
        "recipe": plan["recipe"],
        "issued": now,
        "expires": now + plan["timeout"],
        "status": "leased",
    }
    if order is not None:
        order_key = normalize_order(order)
        sequence = order_sequence(order_key)
        expected_first = sequence[0]
        if position is None:
            position = "first" if arm == expected_first else "second"
        if position not in ORDER_POSITIONS:
            raise ValueError("Unknown order position")
        if (position == "first") != (arm == expected_first):
            raise ValueError("Ticket arm does not match its order position")
        position_index = ORDER_POSITIONS.index(position)
        ticket.update({
            "order": order_key,
            "order_key": order_key,
            "order_alias": expected_first,
            "sequence": sequence,
            "order_position": position,
            "position": position,
            "position_index": position_index,
            "order_first_arm": expected_first,
        })
    return ticket
