"""Order-aware collection schedule for order re-verification.

An order is one paired execution sequence identified by the arm that runs
first (``reference_first`` or ``candidate_first``). Each order needs the plan's
``minimum`` comparable observations on BOTH arms inside that order.

Collection fills one order at a time in canonical order and, within an order,
fills the first (leading) arm quota before the second arm. When one order is
complete and the other is not, the next claim therefore always issues the
first arm of the missing order. A failed, expired or disconnected attempt does
not advance any quota, so the same leading arm is offered again on the next
claim until that measurement succeeds.
"""

from analysis.cohorts import select_cohort
from analysis.comparison import ticket_order
from lab.plan import (
    ARMS,
    ORDER_KEYS,
    ORDER_TITLES,
    order_sequence,
)


def order_progress(plan, order, tickets):
    """Progress of one order against the plan's per-arm minimum."""
    order_tickets = [ticket for ticket in tickets if ticket_order(ticket) == order]
    selection = select_cohort(plan, order_tickets)
    counts = selection.counts()
    deficits = selection.uncovered(plan["minimum"])
    first_arm, second_arm = order_sequence(order)

    # Strict sequence discipline: the leading arm's quota is secured first.
    if deficits[first_arm] > 0:
        next_arm, position = first_arm, "first"
    elif deficits[second_arm] > 0:
        next_arm, position = second_arm, "second"
    else:
        next_arm, position = None, None

    return {
        "order": order,
        "key": order,
        "alias": first_arm,
        "title": ORDER_TITLES[order],
        "sequence": [first_arm, second_arm],
        "first_arm": first_arm,
        "second_arm": second_arm,
        "counts": counts,
        "deficits": deficits,
        "missing": deficits,
        "next_arm": next_arm,
        "arm": next_arm,
        "position": position,
        "order_position": position,
        "position_index": None if position is None else (0 if position == "first" else 1),
        "complete": next_arm is None,
        "samples": selection.document(),
        "states": selection.states,
    }


def order_collection_plan(plan, tickets):
    """Build the ``collection_plan`` payload for an order-recheck experiment."""
    live = next((ticket for ticket in tickets if ticket["status"] == "leased"), None)
    remaining = max(0, plan["attempt_limit"] - len(tickets))
    progresses = [order_progress(plan, order, tickets) for order in ORDER_KEYS]
    by_order = {progress["order"]: progress for progress in progresses}
    # Address an order by its leading arm or arm pair as well.
    for progress in progresses:
        by_order[progress["alias"]] = progress
        by_order["-".join(progress["sequence"])] = progress
        by_order[">".join(progress["sequence"])] = progress

    combined_missing = {
        arm: sum(progress["deficits"][arm] for progress in progresses) for arm in ARMS
    }
    result = {
        "remaining": remaining,
        "missing": combined_missing,
        "arm": None,
        "order": None,
        "order_key": None,
        "sequence": None,
        "order_position": None,
        "position": None,
        "position_index": None,
        "active": live["id"] if live else None,
        "expires": live["expires"] if live else None,
        "state": "ready",
        "mode": "order_recheck",
        "order_recheck": True,
        "orders": by_order,
        "order_progress": progresses,
        "order_keys": list(ORDER_KEYS),
    }

    if live:
        # Only one ticket can be leased at a time; the UI follows its receipt.
        result["state"] = "in-flight"
        result["arm"] = live["arm"]
        result["order"] = live.get("order")
        result["order_key"] = live.get("order_key", live.get("order"))
        result["sequence"] = live.get("sequence")
        result["order_position"] = live.get("order_position")
        result["position"] = live.get("position", live.get("order_position"))
        result["position_index"] = live.get("position_index")
        return result

    incomplete = next((progress for progress in progresses if not progress["complete"]), None)
    if incomplete is None:
        result["state"] = "covered"
        return result
    if remaining == 0:
        result["state"] = "exhausted"
        return result

    # Fill the earliest unfinished order; its next slot is the leading arm
    # whenever that quota is not yet met.
    result["state"] = "ready"
    result["arm"] = incomplete["next_arm"]
    result["order"] = incomplete["order"]
    result["order_key"] = incomplete["order"]
    result["sequence"] = incomplete["sequence"]
    result["order_position"] = incomplete["position"]
    result["position"] = incomplete["position"]
    result["position_index"] = incomplete["position_index"]
    return result
