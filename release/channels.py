import time

from analysis.comparison import evaluate
from evidence.contract import Conflict
from lab.catalog import scene_recipe
from lab.plan import ARMS, check_channel, utc_now
from release.collection import expire_tickets


def channel_head(session, channel):
    check_channel(channel)
    rows = session.deliveries(channel, 1)
    if rows:
        row = rows[0]
        return {
            "channel": channel,
            "revision": row["seq"],
            "build": row["build"],
            "experiment": row["experiment"],
            "stamp": row["stamp"],
            "kind": row["kind"],
        }
    return {
        "channel": channel, "revision": 0, "build": "classic",
        "experiment": None, "stamp": None, "kind": "initial",
    }


def _order_receipt(order):
    preferred = order["samples"]["preferred"]
    return {
        "outcome": order["outcome"],
        "reason": order["reason"],
        "first_arm": order["first_arm"],
        "second_arm": order["second_arm"],
        "sequence": order["sequence"],
        "counts": order["counts"],
        "sample_ids": preferred["samples"] if preferred else {arm: [] for arm in ARMS},
        "condition": preferred["conditions"] if preferred else None,
        "exceeded": order["exceeded"],
        "metrics": {
            item["key"]: {
                "median": item["candidate"]["median"],
                "reference": item["reference"]["median"],
                "limit": item["limit"],
                "state": item["state"],
            }
            for item in order["metrics"]
        },
    }


def receipt(report):
    preferred = report["samples"]["preferred"]
    result = {
        "scene": report["scene"],
        "reference": report["reference"],
        "candidate": report["candidate"],
        "sample_ids": preferred["samples"],
        "condition": preferred["conditions"],
        "metrics": {
            item["key"]: {
                "median": item["candidate"]["median"],
                "reference": item["reference"]["median"],
                "limit": item["limit"],
            }
            for item in report["metrics"]
        },
    }
    if report.get("order_recheck"):
        result["order_recheck"] = True
        result["order_outcomes"] = report.get("order_outcomes", {})
        result["orders"] = {
            order["order"]: _order_receipt(order)
            for order in report["order_reports"]
        }
    return result


def promote(store, experiment, channel, revision):
    check_channel(channel)
    with store.session(write=True) as session:
        plan = session.plan(experiment)
        head = channel_head(session, channel)
        if head["revision"] != revision:
            raise Conflict("Channel changed since review")
        if head["build"] != plan["reference"]:
            raise Conflict("Experiment baseline differs from the active channel build")
        expire_tickets(session, experiment, time.time())
        report = evaluate(plan, session.tickets(experiment))
        if report["outcome"] != "eligible":
            raise Conflict(report["reason"])
        evidence = receipt(report)
        evidence["previous"] = head
        seq = session.add_delivery(
            channel, utc_now(), "promotion", plan["candidate"], experiment, evidence,
        )
        session.event(experiment, utc_now(), "promoted", {
            "channel": channel, "revision": seq, "build": plan["candidate"],
        })
        return channel_head(session, channel)


def rollback(store, channel, revision):
    check_channel(channel)
    with store.session(write=True) as session:
        head = channel_head(session, channel)
        if head["revision"] != revision:
            raise Conflict("Rollback request names an old channel revision")
        if head["kind"] != "promotion":
            raise Conflict("No active promotion to roll back")
        promotion = session.deliveries(channel, 1)[0]
        previous = promotion["details"]["previous"]
        seq = session.add_delivery(
            channel, utc_now(), "rollback", previous["build"], previous["experiment"],
            {"reversed": revision, "restored": previous["revision"]},
        )
        session.event(promotion["experiment"], utc_now(), "rolled-back", {
            "channel": channel, "revision": seq, "reversed": revision,
        })
        return channel_head(session, channel)


def preview_config(session, channel):
    head = channel_head(session, channel)
    if head["experiment"]:
        plan = session.plan(head["experiment"])
        recipe = plan["recipe"]
    else:
        recipe = scene_recipe({"scene": "dispatch", "size": 2400, "seed": 71})
    return {
        "build": head["build"],
        "recipe": recipe,
        "channel": channel,
        "revision": head["revision"],
    }
