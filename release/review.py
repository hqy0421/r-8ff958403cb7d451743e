import time
from collections import Counter

from analysis.comparison import evaluate, inspect_costs
from analysis.observations import describe_sample
from lab.plan import ARMS, make_plan, utc_now
from release.channels import channel_head
from release.collection import collection_plan, expire_tickets


def register(store, options):
    plan = make_plan(options)
    with store.session(write=True) as session:
        session.insert_plan(plan)
        session.event(plan["id"], plan["created"], "registered", {
            "recipe": plan["recipe"],
            "builds": [plan["reference"], plan["candidate"]],
            "minimum": plan["minimum"],
        })
    return plan


def review_experiment(store, experiment):
    with store.session(write=True) as session:
        plan = session.plan(experiment)
        expire_tickets(session, experiment, time.time())
        tickets = session.tickets(experiment)
        report = evaluate(plan, tickets)
        return {
            "plan": plan,
            "assessment": report,
            "next": collection_plan(plan, tickets),
            "observations": [describe_sample(ticket) for ticket in tickets],
            "costs": inspect_costs(plan, tickets),
        }


def experiment_listing(store):
    listing = []
    with store.session() as session:
        for plan in session.plans():
            tickets = session.tickets(plan["id"])
            report = evaluate(plan, tickets)
            listing.append({
                "id": plan["id"],
                "title": plan["title"],
                "created": plan["created"],
                "scene": plan["scene"],
                "builds": [plan[arm] for arm in ARMS],
                "samples": report["attempts"],
                "outcome": report["outcome"],
                "missing": report["missing"],
                "order_recheck": bool(plan.get("order_recheck")),
                "order_outcomes": report.get("order_outcomes", {}),
            })
        heads = [channel_head(session, name) for name in ("trial", "stable")]
    return {
        "experiments": listing,
        "outcomes": dict(Counter(item["outcome"] for item in listing)),
        "channels": heads,
    }


def archive_evidence(store, experiment):
    with store.session() as session:
        plan = session.plan(experiment)
        tickets = session.tickets(experiment)
        events = []
        cursor = 0
        while True:
            page = session.events(experiment, cursor, 100)
            if not page:
                break
            events.extend(page)
            cursor = page[-1]["seq"]
        return {
            "schema": 1,
            "exported": utc_now(),
            "plan": plan,
            "tickets": tickets,
            "events": events,
            "assessment": evaluate(plan, tickets),
            "costs": inspect_costs(plan, tickets),
        }
