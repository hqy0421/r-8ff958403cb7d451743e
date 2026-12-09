from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class Scene:
    key: str
    title: str
    operation: str
    region: str
    order: str
    limit: int
    description: str

    def document(self):
        return asdict(self)


SCENES = {
    scene.key: scene
    for scene in (
        Scene(
            "dispatch", "Dispatch by depot", "group", "all", "weight", 10,
            "Filter outstanding consignments and rank depots by outstanding weight.",
        ),
        Scene(
            "exceptions", "Overdue consignment review", "late", "west", "age", 24,
            "Inspect the oldest overdue consignments in the western region.",
        ),
        Scene(
            "manifest", "Regional manifest", "list", "north", "reference", 32,
            "Open the next dispatch manifest for the northern region.",
        ),
    )
}


@dataclass(frozen=True)
class Build:
    key: str
    title: str
    module: str
    edition: int
    technique: str

    def document(self):
        return asdict(self)


BUILDS = {
    build.key: build
    for build in (
        Build("classic", "Classic ledger", "classic.js", 1, "scan each depot at reporting time"),
        Build("indexed", "Indexed ledger", "indexed.js", 2, "build depot and region indexes"),
    )
}


def scene_for(name):
    if not isinstance(name, str) or name not in SCENES:
        raise ValueError("Unknown laboratory scene")
    return SCENES[name]


def build_for(name):
    if not isinstance(name, str) or name not in BUILDS:
        raise ValueError("Unknown local build")
    return BUILDS[name]


def scene_recipe(plan):
    scene = scene_for(plan["scene"])
    return {
        "scene": scene.key,
        "operation": scene.operation,
        "region": scene.region,
        "order": scene.order,
        "limit": scene.limit,
        "size": plan["size"],
        "seed": plan["seed"],
        "revision": 1,
    }


def laboratory_catalog():
    return {
        "scenes": [scene.document() for scene in SCENES.values()],
        "builds": [build.document() for build in BUILDS.values()],
    }
