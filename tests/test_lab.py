import unittest
from lab.catalog import laboratory_catalog, scene_recipe
from lab.plan import issue_ticket, make_plan
from lab.policy import allowed_value, read_budget


class PlanTests(unittest.TestCase):
    def test_all_scenes_and_builds(self):
        catalog = laboratory_catalog()
        self.assertEqual(len(catalog["scenes"]), 3)
        self.assertEqual(len(catalog["builds"]), 2)
        for scene in catalog["scenes"]:
            plan = make_plan({"scene": scene["key"], "size": 3000, "seed": 9})
            self.assertEqual(plan["recipe"], scene_recipe(plan))
            self.assertEqual(plan["recipe"]["operation"], scene["operation"])

    def test_configuration_rules(self):
        for options in (
            {"size": True}, {"size": 10}, {"minimum": 4, "attempt_limit": 7},
            {"reference": "indexed"}, {"candidate": "anything"}, {"scene": "anything"},
            {"budget": {"elapsed": {"relative": float("inf")}}},
        ):
            with self.subTest(options=options), self.assertRaises(ValueError):
                make_plan(options)

    def test_zero_reference_and_absolute_drift(self):
        rule = read_budget({"elapsed": {"absolute": 4, "relative": 25}})["elapsed"]
        self.assertEqual(allowed_value(0, rule), 4)
        self.assertEqual(allowed_value(100, rule), 129)

    def test_ticket_has_scene_recipe_and_arm(self):
        plan = make_plan({"scene": "exceptions"})
        ticket = issue_ticket(plan, "candidate", 3, 500)
        self.assertEqual(ticket["round"], 2)
        self.assertEqual(ticket["build"], "indexed")
        self.assertEqual(ticket["recipe"]["region"], "west")
        self.assertEqual(ticket["expires"], 535)
