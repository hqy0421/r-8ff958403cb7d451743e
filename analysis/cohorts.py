from collections import Counter
from dataclasses import dataclass, field

from analysis.observations import ConditionsKey, exclusion
from lab.plan import ARMS


@dataclass
class Cohort:
    key: ConditionsKey
    first_ordinal: int
    arms: dict = field(default_factory=lambda: {name: [] for name in ARMS})

    def add(self, ticket):
        self.arms[ticket["arm"]].append(ticket)

    @property
    def counts(self):
        return {arm: len(rows) for arm, rows in self.arms.items()}

    def priority(self):
        counts = list(self.counts.values())
        return min(counts), sum(counts), -self.first_ordinal

    def inventory(self):
        return {
            "conditions": self.key.label(),
            "counts": self.counts,
            "samples": {
                arm: [row["id"] for row in rows]
                for arm, rows in self.arms.items()
            },
        }


@dataclass
class CohortSelection:
    cohorts: list
    skipped: dict
    states: dict

    @property
    def preferred(self):
        return self.cohorts[0] if self.cohorts else None

    def counts(self):
        if self.preferred:
            return self.preferred.counts
        return dict.fromkeys(ARMS, 0)

    def uncovered(self, minimum):
        return {
            arm: max(0, minimum - count)
            for arm, count in self.counts().items()
        }

    def document(self):
        return {
            "preferred": self.preferred.inventory() if self.preferred else None,
            "alternatives": [cohort.inventory() for cohort in self.cohorts[1:]],
            "omitted": self.skipped,
            "states": self.states,
        }


def select_cohort(plan, tickets):
    cohorts = {}
    skipped = {}
    states = Counter()
    for ticket in tickets:
        states[ticket["status"]] += 1
        reason = exclusion(ticket, plan)
        if reason is not None:
            skipped[ticket["id"]] = reason
            continue
        key = ConditionsKey.from_sample(ticket["payload"])
        if key not in cohorts:
            cohorts[key] = Cohort(key, ticket["ordinal"])
        cohorts[key].add(ticket)
    ordered = sorted(cohorts.values(), key=Cohort.priority, reverse=True)
    return CohortSelection(ordered, skipped, dict(states))
