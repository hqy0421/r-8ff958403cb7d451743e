import json
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

from capture.driver import serve_for_capture
from desk.http import open_desk
from evidence.contract import Conflict
from evidence.store import LaboratoryStore
from lab.plan import make_plan
from release.channels import channel_head, promote
from release.collection import claim_sample, settle_sample, withdraw_sample
from release.review import register, review_experiment
from tests.helpers import observation

SCRATCH = Path(__file__).resolve().parent.parent / ".local"


class OrderRecheckTests(unittest.TestCase):
    def setUp(self):
        SCRATCH.mkdir(exist_ok=True)
        self.folder = tempfile.TemporaryDirectory(dir=SCRATCH)
        self.addCleanup(self.folder.cleanup)
        self.store = LaboratoryStore(Path(self.folder.name) / "orders.sqlite3")
        self.plan = register(self.store, {
            "scene": "manifest",
            "minimum": 1,
            "attempt_limit": 64,
            "order_recheck": True,
        })

    # -- helpers ---------------------------------------------------------

    def claim(self, now=None):
        return claim_sample(self.store, self.plan["id"], now)["ticket"]

    def complete(self, ticket, **values):
        result = settle_sample(self.store, ticket["id"], {
            "state": "complete",
            "payload": observation(ticket, **values),
        })
        self.assertFalse(result["repeated"])

    def fail(self, ticket, message="Chromium disconnected mid-run"):
        settle_sample(self.store, ticket["id"], {"state": "failed", "message": message})

    def review(self):
        return review_experiment(self.store, self.plan["id"])

    def next_slot(self):
        return self.review()["next"]

    def drive_order(self, latencies):
        """Claim and settle tickets until the schedule reports covered.

        ``latencies`` maps ``(order, position, arm)`` to the elapsed ms used
        for every successful ticket of that slot. Returns the claimed ticket
        descriptors in issuance order.
        """
        sequence = []
        for _ in range(64):
            claimed = claim_sample(self.store, self.plan["id"])
            ticket = claimed["ticket"]
            if ticket is None:
                break
            slot = (ticket["order"], ticket["order_position"], ticket["arm"])
            sequence.append(slot)
            self.complete(ticket, elapsed=latencies[slot])
        return sequence

    # -- configuration ---------------------------------------------------

    def test_switch_defaults_off_and_accepts_aliases(self):
        self.assertFalse(make_plan({})["order_recheck"])
        self.assertEqual(make_plan({})["orders"], [])
        enabled = make_plan({"order_recheck": True})
        self.assertTrue(enabled["order_recheck"])
        self.assertEqual(enabled["orders"], ["reference_first", "candidate_first"])
        for key in ("order_check", "order_review", "order_aware", "orders"):
            with self.subTest(key=key):
                self.assertTrue(make_plan({key: True})["order_recheck"])
        with self.assertRaises(ValueError):
            make_plan({"order_recheck": "yes"})

    # -- scheduling discipline ------------------------------------------

    def test_claims_fill_reference_first_then_missing_order_leading_arm(self):
        first = self.claim()
        self.assertEqual((first["order"], first["order_position"], first["arm"]),
                         ("reference_first", "first", "reference"))
        self.assertEqual(first["sequence"], ["reference", "candidate"])
        self.assertEqual(first["position_index"], 0)
        self.complete(first, elapsed=50)

        second = self.claim()
        self.assertEqual((second["order"], second["order_position"], second["arm"]),
                         ("reference_first", "second", "candidate"))
        self.assertEqual(second["position_index"], 1)
        self.complete(second, elapsed=60)

        # One order is fully collected: the next claim must give the first
        # arm of the missing order (candidate leads candidate_first).
        nxt = self.next_slot()
        self.assertEqual(nxt["state"], "ready")
        self.assertEqual((nxt["order"], nxt["order_position"], nxt["arm"]),
                         ("candidate_first", "first", "candidate"))

        third = self.claim()
        self.assertEqual((third["order"], third["order_position"], third["arm"]),
                         ("candidate_first", "first", "candidate"))
        self.assertEqual(third["sequence"], ["candidate", "reference"])
        self.complete(third, elapsed=300)

        fourth = self.claim()
        self.assertEqual((fourth["order"], fourth["order_position"], fourth["arm"]),
                         ("candidate_first", "second", "reference"))
        self.complete(fourth, elapsed=50)

        self.assertEqual(self.next_slot()["state"], "covered")

    def test_failed_leading_attempt_is_retried_and_does_not_credit_quota(self):
        self.complete(self.claim(), elapsed=50)   # RF first  (reference)
        self.complete(self.claim(), elapsed=60)   # RF second (candidate)

        leading = self.claim()                    # CF first  (candidate)
        self.assertEqual(leading["order_position"], "first")
        self.fail(leading)

        schedule = self.next_slot()
        self.assertEqual(schedule["state"], "ready")
        self.assertEqual((schedule["order"], schedule["order_position"], schedule["arm"]),
                         ("candidate_first", "first", "candidate"))
        cf = schedule["orders"]["candidate_first"]
        self.assertEqual(cf["counts"], {"reference": 0, "candidate": 0})
        self.assertEqual(cf["deficits"], {"reference": 1, "candidate": 1})

        retry = self.claim()
        self.assertNotEqual(retry["id"], leading["id"])
        self.assertEqual((retry["order"], retry["order_position"], retry["arm"]),
                         ("candidate_first", "first", "candidate"))
        self.complete(retry, elapsed=300)

        second_arm = self.claim()
        self.assertEqual((second_arm["order"], second_arm["order_position"], second_arm["arm"]),
                         ("candidate_first", "second", "reference"))

    def test_expired_disconnected_attempt_does_not_fill_other_order_quota(self):
        now = time.time()
        self.complete(self.claim(now), elapsed=50)   # RF first
        self.complete(self.claim(now), elapsed=60)   # RF second

        stuck = self.claim(now)                      # CF first, leased
        # The delivery arrives after the lease expired: the ticket is settled
        # as timeout and the delivery is rejected.
        with self.assertRaises(Conflict):
            settle_sample(self.store, stuck["id"], {
                "state": "complete", "payload": observation(stuck, elapsed=300),
            }, stuck["expires"])

        view = self.review()
        self.assertEqual(view["assessment"]["orders"]["candidate_first"]["counts"],
                         {"reference": 0, "candidate": 0})
        nxt = view["next"]
        self.assertEqual((nxt["order"], nxt["order_position"], nxt["arm"]),
                         ("candidate_first", "first", "candidate"))

        replacement = self.claim(stuck["expires"] + 1)
        self.assertNotEqual(replacement["id"], stuck["id"])
        self.assertEqual(replacement["order"], "candidate_first")
        self.assertEqual(replacement["order_position"], "first")

    def test_failure_in_one_order_never_counts_toward_the_other(self):
        # Complete the reference-first order only.
        self.complete(self.claim(), elapsed=50)
        self.complete(self.claim(), elapsed=50)
        # Several failed candidate-first leading attempts.
        for _ in range(3):
            ticket = self.claim()
            self.assertEqual(ticket["order"], "candidate_first")
            self.fail(ticket)

        view = self.review()
        orders = view["assessment"]["orders"]
        self.assertEqual(orders["reference_first"]["outcome"], "eligible")
        self.assertEqual(orders["reference_first"]["counts"],
                         {"reference": 1, "candidate": 1})
        self.assertEqual(orders["candidate_first"]["counts"],
                         {"reference": 0, "candidate": 0})
        # The scheduler keeps filling the missing order's leading arm and never
        # goes back to the already complete order.
        self.assertEqual((view["next"]["order"], view["next"]["arm"]),
                         ("candidate_first", "candidate"))

    # -- decision gate ---------------------------------------------------

    def test_order_regression_blocks_promotion_even_when_pooled_passes(self):
        latencies = {
            ("reference_first", "first", "reference"): 50,
            ("reference_first", "second", "candidate"): 60,
            ("candidate_first", "first", "candidate"): 300,  # slow when candidate leads
            ("candidate_first", "second", "reference"): 50,
        }
        sequence = self.drive_order(latencies)
        self.assertEqual(sequence, [
            ("reference_first", "first", "reference"),
            ("reference_first", "second", "candidate"),
            ("candidate_first", "first", "candidate"),
            ("candidate_first", "second", "reference"),
        ])

        view = self.review()
        report = view["assessment"]
        orders = report["orders"]

        self.assertEqual(orders["reference_first"]["outcome"], "eligible")
        self.assertEqual(orders["candidate_first"]["outcome"], "regression")
        self.assertIn("elapsed", orders["candidate_first"]["exceeded"])
        self.assertTrue(orders["candidate_first"]["stable_over_budget"])
        self.assertEqual(report["outcome"], "regression")
        self.assertIn("candidate_first", report["reason"])

        # The old mixed calculation pools both orders: candidate medians
        # [60, 300] -> 180 ms against reference median 50 and the default
        # elapsed limit 50 + 120 + 20% = 180, i.e. exactly within budget.
        pooled_elapsed = report["metrics"][0]
        self.assertEqual(pooled_elapsed["key"], "elapsed")
        self.assertEqual(pooled_elapsed["candidate"]["median"], 180.0)
        self.assertEqual(pooled_elapsed["limit"], 180.0)
        self.assertEqual(pooled_elapsed["state"], "within")

        # Order aliases address the same per-order report.
        self.assertIs(report["orders"]["candidate"], orders["candidate_first"])
        self.assertIs(report["orders"]["candidate-reference"], orders["candidate_first"])

        with self.assertRaises(Conflict):
            promote(self.store, self.plan["id"], "trial", 0)
        with self.store.session() as session:
            self.assertEqual(channel_head(session, "trial")["build"], "classic")
            self.assertEqual(session.deliveries("trial"), [])

        # The report stays JSON-serializable (archive/HTTP path).
        json.dumps(view, allow_nan=False)

    def test_legacy_pooled_recheck_still_cuts_over_for_same_mixed_evidence(self):
        # The pre-feature plan keeps the pooled scheduler and decision: the same
        # four measurements in arm order R, C, R, C mix the two sequences and
        # the promotion succeeds at the equality boundary.
        legacy = register(self.store, {
            "scene": "manifest", "minimum": 2, "attempt_limit": 16,
        })
        values = {0: 50, 1: 60, 2: 50, 3: 300}
        arms = []
        for ordinal in range(4):
            ticket = claim_sample(self.store, legacy["id"])["ticket"]
            self.assertIsNotNone(ticket)
            arms.append(ticket["arm"])
            settle_sample(self.store, ticket["id"], {
                "state": "complete",
                "payload": observation(ticket, elapsed=values[ordinal]),
            })
        self.assertEqual(arms, ["reference", "candidate", "reference", "candidate"])
        view = review_experiment(self.store, legacy["id"])
        self.assertEqual(view["assessment"]["outcome"], "eligible",
                         view["assessment"]["reason"])
        head = promote(self.store, legacy["id"], "trial", 0)
        self.assertEqual(head["build"], "indexed")

    def test_both_orders_passing_allows_promotion_with_order_receipt(self):
        plan = register(self.store, {
            "scene": "manifest", "minimum": 2, "attempt_limit": 64,
            "order_recheck": True,
        })
        self.plan = plan
        sequence = self.drive_order({
            ("reference_first", "first", "reference"): 50,
            ("reference_first", "second", "candidate"): 55,
            ("candidate_first", "first", "candidate"): 55,
            ("candidate_first", "second", "reference"): 50,
        })
        self.assertEqual(sequence, [
            ("reference_first", "first", "reference"),
            ("reference_first", "first", "reference"),
            ("reference_first", "second", "candidate"),
            ("reference_first", "second", "candidate"),
            ("candidate_first", "first", "candidate"),
            ("candidate_first", "first", "candidate"),
            ("candidate_first", "second", "reference"),
            ("candidate_first", "second", "reference"),
        ])

        view = self.review()
        self.assertEqual(view["assessment"]["outcome"], "eligible",
                         view["assessment"]["reason"])
        for order in view["assessment"]["order_reports"]:
            self.assertEqual(order["outcome"], "eligible")
            self.assertEqual(order["counts"], {"reference": 2, "candidate": 2})

        head = promote(self.store, self.plan["id"], "trial", 0)
        self.assertEqual(head["build"], "indexed")
        with self.store.session() as session:
            delivery = session.deliveries("trial")[0]
            receipt = delivery["details"]
            self.assertTrue(receipt["order_recheck"])
            self.assertEqual(set(receipt["orders"]),
                             {"reference_first", "candidate_first"})
            for key, order_receipt in receipt["orders"].items():
                self.assertEqual(order_receipt["outcome"], "eligible")
                self.assertEqual(
                    len(order_receipt["sample_ids"]["reference"]), 2,
                    key,
                )
                self.assertEqual(
                    len(order_receipt["sample_ids"]["candidate"]), 2,
                    key,
                )

    def test_withdrawal_reopens_the_missing_order_slot(self):
        self.drive_order({
            ("reference_first", "first", "reference"): 50,
            ("reference_first", "second", "candidate"): 50,
            ("candidate_first", "first", "candidate"): 50,
            ("candidate_first", "second", "reference"): 50,
        })
        view = self.review()
        self.assertEqual(view["assessment"]["outcome"], "eligible")

        # Withdraw the candidate-first order's second-arm reference sample.
        cf_second_ref = None
        for observation_row in view["observations"]:
            if (observation_row.get("order") == "candidate_first"
                    and observation_row.get("order_position") == "second"
                    and observation_row["arm"] == "reference"):
                cf_second_ref = observation_row["id"]
        self.assertIsNotNone(cf_second_ref)
        withdraw_sample(self.store, cf_second_ref, "Lab moved machines")

        view = self.review()
        self.assertEqual(view["assessment"]["outcome"], "insufficient")
        nxt = view["next"]
        self.assertEqual((nxt["order"], nxt["order_position"], nxt["arm"]),
                         ("candidate_first", "second", "reference"))
        with self.assertRaises(Conflict):
            promote(self.store, self.plan["id"], "trial", 0)

        replacement = self.claim()
        self.assertEqual((replacement["order"], replacement["order_position"],
                           replacement["arm"]),
                         ("candidate_first", "second", "reference"))
        self.complete(replacement, elapsed=50)
        self.assertEqual(self.review()["assessment"]["outcome"], "eligible")
        head = promote(self.store, self.plan["id"], "trial", 0)
        self.assertEqual(head["build"], "indexed")

    # -- HTTP wiring -----------------------------------------------------

    def test_http_claim_result_and_review_roundtrip(self):
        server = open_desk(Path(self.folder.name) / "http.sqlite3", quiet=True)
        with serve_for_capture(server) as origin:
            def post(path, record):
                request = urllib.request.Request(
                    origin + path,
                    data=json.dumps(record).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(request, timeout=10) as response:
                    return json.loads(response.read().decode("utf-8"))

            plan = post("/api/experiments", {
                "scene": "manifest", "minimum": 1, "attempt_limit": 16,
                "order_recheck": True,
            })
            claim = post(f"/api/claim/{plan['id']}", {})
            ticket = claim["ticket"]
            self.assertEqual(ticket["order"], "reference_first")
            payload = observation(ticket, elapsed=50)
            post(f"/api/result/{ticket['id']}", {"state": "complete", "payload": payload})
            with urllib.request.urlopen(
                origin + f"/api/experiment/{plan['id']}", timeout=10
            ) as response:
                view = json.loads(response.read().decode("utf-8"))
            self.assertEqual(view["next"]["order"], "reference_first")
            self.assertIn("reference_first", view["assessment"]["orders"])


if __name__ == "__main__":
    unittest.main()
