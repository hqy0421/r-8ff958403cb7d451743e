import time

from analysis.cohorts import select_cohort
from evidence.contract import Conflict, object_record
from evidence.timing import read_sample
from lab.plan import ARMS, bounded_text, issue_ticket, utc_now
from release.orders import order_collection_plan


def expire_tickets(session, experiment, now):
    expired = []
    for ticket in session.tickets(experiment):
        if ticket["status"] != "leased" or ticket["expires"] > now:
            continue
        if session.settle(ticket["id"], "timeout", note="Lease expired before delivery"):
            expired.append(ticket["id"])
    if expired:
        session.event(experiment, utc_now(), "expired", {"samples": expired})
    return expired


def collection_plan(plan, tickets):
    if plan.get("order_recheck"):
        return order_collection_plan(plan, tickets)
    live = next((item for item in tickets if item["status"] == "leased"), None)
    selection = select_cohort(plan, tickets)
    deficits = selection.uncovered(plan["minimum"])
    result = {
        "remaining": max(0, plan["attempt_limit"] - len(tickets)),
        "missing": deficits,
        "arm": None,
        "active": live["id"] if live else None,
        "expires": live["expires"] if live else None,
    }
    if live:
        result["state"] = "in-flight"
    elif not any(deficits.values()):
        result["state"] = "covered"
    elif result["remaining"] == 0:
        result["state"] = "exhausted"
    else:
        result["state"] = "ready"
        # Prefer the arm with a larger deficit; alternate ties after a failure.
        last = tickets[-1]["arm"] if tickets else None
        result["arm"] = max(ARMS, key=lambda arm: (deficits[arm], arm != last))
    return result


def claim_sample(store, experiment, now=None):
    now = time.time() if now is None else now
    with store.session(write=True) as session:
        plan = session.plan(experiment)
        expire_tickets(session, experiment, now)
        tickets = session.tickets(experiment)
        schedule = collection_plan(plan, tickets)
        ticket = None
        if schedule["state"] == "ready":
            ticket = issue_ticket(
                plan,
                schedule["arm"],
                len(tickets),
                now,
                order=schedule.get("order"),
                position=schedule.get("order_position"),
            )
            session.add_ticket(ticket)
            event_detail = {
                "sample": ticket["id"], "arm": ticket["arm"], "round": ticket["round"],
            }
            if ticket.get("order"):
                event_detail["order"] = ticket["order"]
                event_detail["order_position"] = ticket["order_position"]
                event_detail["sequence"] = ticket["sequence"]
            session.event(experiment, utc_now(), "claimed", event_detail)
        return {"schedule": schedule, "ticket": ticket}


def settle_sample(store, sample, envelope, now=None):
    now = time.time() if now is None else now
    obj = object_record(envelope, "delivery")
    expired = False
    with store.session(write=True) as session:
        ticket = session.ticket(sample)
        state = obj.get("state")
        if state not in ("complete", "failed"):
            raise ValueError("Unknown delivery state")
        payload = None
        message = None
        if state == "complete":
            payload = read_sample(obj.get("payload"), ticket)
        else:
            message = bounded_text(obj.get("message"), "failure message", 1024)
        if ticket["status"] == state:
            if ticket["payload"] == payload and ticket["note"] == message:
                return {"id": sample, "state": state, "repeated": True}
        if ticket["status"] != "leased":
            raise Conflict("Ticket has already been settled")
        if now >= ticket["expires"]:
            expire_tickets(session, ticket["experiment"], now)
            expired = True
        else:
            session.settle(sample, state, payload, message)
            session.event(ticket["experiment"], utc_now(), state, {
                "sample": sample, "arm": ticket["arm"], "note": message,
            })
    if expired:
        raise Conflict("Collection arrived after the lease expired")
    return {"id": sample, "state": state, "repeated": False}


def withdraw_sample(store, sample, reason):
    note = bounded_text(reason, "withdrawal reason", 256)
    with store.session(write=True) as session:
        ticket = session.ticket(sample)
        if ticket["status"] == "withdrawn" and ticket["note"] == note:
            return {"id": sample, "state": "withdrawn"}
        if ticket["status"] != "complete":
            raise Conflict("Only a completed observation can be withdrawn")
        session.db.execute(
            "UPDATE samples SET state = 'withdrawn', note = ? WHERE id = ?",
            (note, sample),
        )
        session.event(ticket["experiment"], utc_now(), "withdrawn", {
            "sample": sample, "reason": note,
        })
        return {"id": sample, "state": "withdrawn"}
