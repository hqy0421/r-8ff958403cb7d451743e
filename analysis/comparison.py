from analysis.cohorts import select_cohort
from analysis.distribution import arm_metrics, arm_phases, resource_inventory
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


def evaluate(plan, tickets):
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
        "experiment": plan["id"],
        "scene": plan["scene"],
        "reference": plan["reference"],
        "candidate": plan["candidate"],
        "outcome": outcome,
        "reason": reason,
        "metrics": comparisons,
        "samples": selection.document(),
        "missing": deficits,
        "exceeded": exceeded,
        "attempts": len(tickets),
    }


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
