from analysis.cohorts import select_cohort
from analysis.distribution import arm_metrics, arm_phases, resource_inventory
from lab.plan import ARMS, ORDER_KEYS, ORDER_TITLES, normalize_order, order_sequence
from lab.policy import METRICS, allowed_value


def compare_metric(metric, reference, candidate, rule):
    base = reference["median"]
    current = candidate["median"]
    limit = None if base is None else allowed_value(base, rule)
    delta = None
    percent = None
    state = "unmeasured"
    if base is not None and current is not None:
        delta = current - base
        percent = None if base == 0 else delta * 100 / base
        state = "within" if current <= limit else "over"
    return {
        "key": metric.key,
        "title": metric.title,
        "unit": metric.unit,
        "reference": reference,
        "candidate": candidate,
        "limit": limit,
        "margin": rule,
        "delta": delta,
        "percent": percent,
        "state": state,
    }


def evaluate_group(plan, tickets):
    """Evaluate one comparable group: per-arm medians and the release margin."""
    selection = select_cohort(plan, tickets)
    cohort = selection.preferred
    arms = cohort.arms if cohort else {"reference": [], "candidate": []}
    reference = arm_metrics(arms["reference"])
    candidate = arm_metrics(arms["candidate"])
    comparisons = []
    for name, metric in METRICS.items():
        comparisons.append(compare_metric(
            metric, reference[name], candidate[name], plan["budget"][name],
        ))
    deficits = selection.uncovered(plan["minimum"])
    exceeded = [metric["key"] for metric in comparisons if metric["state"] == "over"]
    if any(deficits.values()):
        outcome = "insufficient"
        reason = "Comparable arms have not both reached the planned sample size."
    elif exceeded:
        outcome = "regression"
        reason = "Median exceeds the release margin for " + ", ".join(exceeded) + "."
    else:
        outcome = "eligible"
        reason = "Both arms cover the plan and every median fits its margin."
    return {
        "outcome": outcome,
        "reason": reason,
        "metrics": comparisons,
        "samples": selection.document(),
        "missing": deficits,
        "exceeded": exceeded,
        "counts": selection.counts(),
    }


def ticket_order(ticket):
    """Canonical order key carried by a ticket, or None for legacy tickets."""
    value = ticket.get("order") or ticket.get("order_key")
    if not value:
        return None
    try:
        return normalize_order(value)
    except ValueError:
        return None


def evaluate_order(plan, order, tickets):
    """Evaluate a single execution order using only its own measurements."""
    order_tickets = [ticket for ticket in tickets if ticket_order(ticket) == order]
    group = evaluate_group(plan, order_tickets)
    sequence = order_sequence(order)
    first_arm, second_arm = sequence
    # A regression verdict only becomes stable once the order's own quota is
    # covered; failed/disconnected/withdrawn attempts never reach the medians.
    stable = group["outcome"] == "regression"
    return {
        "order": order,
        "key": order,
        "alias": first_arm,
        "title": ORDER_TITLES[order],
        "sequence": sequence,
        "first_arm": first_arm,
        "second_arm": second_arm,
        "required": plan["minimum"],
        "stable": stable,
        "stable_over_budget": stable,
        "outcome": group["outcome"],
        "reason": group["reason"],
        "metrics": group["metrics"],
        "samples": group["samples"],
        "missing": group["missing"],
        "exceeded": group["exceeded"],
        "counts": group["counts"],
    }


def _order_aggregate(plan, pooled, tickets):
    orders = [evaluate_order(plan, order, tickets) for order in ORDER_KEYS]
    by_key = {order["order"]: order for order in orders}
    # Compatibility aliases: callers may address an order by its first arm or
    # by the ordered arm pair rather than the canonical slug.
    for order in orders:
        by_key[order["alias"]] = order
        by_key["-".join(order["sequence"])] = order
        by_key[">".join(order["sequence"])] = order
    blocking = [order for order in orders if order["outcome"] == "regression"]
    lacking = [order for order in orders if order["outcome"] == "insufficient"]
    metric_order = list(METRICS)
    if blocking:
        details = []
        for order in blocking:
            details.append(
                f"Order {order['order']} ({order['first_arm']} first) median "
                f"exceeds the release margin for {', '.join(order['exceeded'])}."
            )
        outcome = "regression"
        reason = "Order-aware recheck blocks cutover: " + " ".join(details)
        exceeded = sorted(
            {key for order in orders for key in order["exceeded"]},
            key=metric_order.index,
        )
    elif lacking:
        bits = []
        for order in lacking:
            needs = ", ".join(
                f"{arm} {order['missing'][arm]}" for arm in ARMS if order["missing"][arm]
            )
            bits.append(f"Order {order['order']} needs {needs} more sample(s)")
        outcome = "insufficient"
        reason = (
            "Both execution orders must be measured and pass separately before "
            "cutover; " + "; ".join(bits) + "."
        )
        exceeded = []
    else:
        outcome = "eligible"
        reason = (
            "Both execution orders (reference first and candidate first) cover "
            "the plan and every median fits its margin separately."
        )
        exceeded = []
    missing = {arm: sum(order["missing"][arm] for order in orders) for arm in ARMS}
    outcomes = {order["order"]: order["outcome"] for order in orders}
    return {
        **pooled,
        "mode": "order_recheck",
        "order_recheck": True,
        "outcome": outcome,
        "reason": reason,
        "exceeded": exceeded,
        "missing": missing,
        "orders": by_key,
        "order_reports": orders,
        "order_outcomes": outcomes,
    }


def evaluate(plan, tickets):
    pooled = evaluate_group(plan, tickets)
    report = {
        "experiment": plan["id"],
        "scene": plan["scene"],
        "reference": plan["reference"],
        "candidate": plan["candidate"],
        **pooled,
        "attempts": len(tickets),
    }
    if plan.get("order_recheck"):
        return _order_aggregate(plan, report, tickets)
    return report


def inspect_costs(plan, tickets):
    selection = select_cohort(plan, tickets)
    if not selection.preferred:
        return {}
    breakdown = {}
    for arm, rows in selection.preferred.arms.items():
        breakdown[arm] = {
            "samples": len(rows),
            "phases": arm_phases(rows),
            "resources": resource_inventory(rows),
            "reported_rows": [row["payload"]["output"]["shown"] for row in rows],
        }
    return breakdown
