import unittest

from analysis.drilldown import operation_details
from analysis.observations import measures
from evidence.timing import read_sample
from lab.plan import issue_ticket, make_plan
from tests.helpers import observation


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.ticket = issue_ticket(make_plan({}), "reference", 0, 200)

    def test_complete_raw_observation(self):
        raw = observation(self.ticket, elapsed=100, compute=12, blocking=25)
        validated = read_sample(raw, self.ticket)
        self.assertEqual(measures(validated), {
            "elapsed": 100, "compute": 12, "blocking": 25, "bytes": 2500,
        })
        detail = operation_details(validated)
        self.assertAlmostEqual(sum(p["duration"] for p in detail["phases"]), 100)
        self.assertAlmostEqual(sum(p["blocking"] for p in detail["phases"]), 25)
        self.assertTrue(detail["tasks"][0]["touches_before"])
        self.assertEqual(detail["resources"][0]["delivery"], "transferred")

    def test_scene_and_build_binding(self):
        for field, value in (("scene", "exceptions"), ("build", "indexed")):
            with self.subTest(field=field):
                raw = observation(self.ticket)
                raw[field] = value
                with self.assertRaisesRegex(ValueError, field):
                    read_sample(raw, self.ticket)

    def test_invalid_phase_order(self):
        raw = observation(self.ticket)
        raw["timeline"]["marks"].reverse()
        with self.assertRaises(ValueError):
            read_sample(raw, self.ticket)

    def test_uncorrupted_no_long_tasks(self):
        raw = observation(self.ticket)
        raw["timeline"]["supported"] = False
        payload = read_sample(raw, self.ticket)
        self.assertFalse(payload["timeline"]["supported"])
        self.assertEqual(operation_details(payload)["tasks"], [])

    def test_missing_output_boundary(self):
        raw = observation(self.ticket)
        raw["output"]["shown"] = 0
        with self.assertRaises(ValueError):
            read_sample(raw, self.ticket)

    def test_outside_resource_not_charged(self):
        raw = observation(self.ticket)
        resource = raw["timeline"]["resources"][0]
        resource["end"] = raw["timeline"]["end"] + 2
        resource["duration"] = resource["end"] - resource["start"]
        validated = read_sample(raw, self.ticket)
        self.assertEqual(measures(validated)["bytes"], 0)
        self.assertFalse(operation_details(validated)["resources"][0]["counted"])
