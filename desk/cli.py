import argparse
import json
import sys
import webbrowser
from pathlib import Path

from capture.driver import browser_executable, capture_series
from desk.http import open_desk
from evidence.contract import Conflict, Missing
from evidence.store import LaboratoryStore
from lab.catalog import BUILDS, SCENES
from lab.plan import CHANNELS
from lab.policy import METRICS
from release.channels import channel_head, promote, rollback
from release.review import archive_evidence, experiment_listing, register, review_experiment


DATABASE = Path.cwd() / ".local" / "experiments.sqlite3"


def show_json(value):
    print(json.dumps(value, indent=2, ensure_ascii=False))


def measurement(value, precision):
    return "—" if value is None else f"{value:.{precision}f}"


def show_review(view):
    plan = view["plan"]
    report = view["assessment"]
    next_step = view["next"]
    print(f"{plan['id']}  {plan['title']}")
    print(f"{plan['reference']} → {plan['candidate']}  |  {plan['scene']}")
    print(f"{report['outcome'].upper()}  {report['reason']}")
    print(f"{'Measure':36} {'Reference':>12} {'Candidate':>12} {'Limit':>12}  Verdict")
    for row in report["metrics"]:
        definition = METRICS[row["key"]]
        values = [row["reference"]["median"], row["candidate"]["median"], row["limit"]]
        text = (measurement(value, definition.precision) for value in values)
        reference, candidate, limit = text
        print(f"{definition.title:36} {reference:>12} {candidate:>12} {limit:>12}  {row['state']}")
    preferred = report["samples"]["preferred"]
    if preferred:
        counts = preferred["counts"]
        conditions = preferred["conditions"]
        width, height = conditions["viewport"]
        print(f"Compared {counts['reference']} reference / {counts['candidate']} candidate samples")
        print(f"Conditions {width}×{height} @ {conditions['dpr']}  {conditions['agent']}")
    skipped = report["samples"]["omitted"]
    if skipped:
        print(f"Outside comparison: {len(skipped)} attempts. Inspect with review --json.")
    if report.get("order_recheck"):
        print("Order re-verification (each execution order must pass separately):")
        for order in report.get("order_reports", []):
            counts = order["counts"]
            print(
                f"  {order['order']:<18} {order['outcome'].upper():<12} "
                f"reference {counts['reference']} / candidate {counts['candidate']}"
            )
            for row in order["metrics"]:
                if row["state"] == "over":
                    print(
                        f"      OVER {row['key']}: candidate median "
                        f"{measurement(row['candidate']['median'], METRICS[row['key']].precision)} "
                        f"> limit {measurement(row['limit'], METRICS[row['key']].precision)}"
                    )
            if order["outcome"] == "insufficient":
                need = ", ".join(
                    f"{arm} x{order['missing'][arm]}"
                    for arm in ("reference", "candidate") if order["missing"][arm]
                )
                print(f"      still missing: {need}")
    if next_step["arm"]:
        where = next_step.get("order")
        position = next_step.get("order_position")
        target = next_step["arm"]
        if where and position:
            target = f"{next_step['arm']} ({where} · {position} arm)"
        print(f"Collect next: {target} ({next_step['remaining']} slots left)")
    elif next_step["state"] == "exhausted":
        print("No collection slots remain. Review the omitted samples before starting again.")


def print_capture(ticket):
    msg = f"round {ticket['round']:2}  {ticket['arm']:10}  {ticket['status']:10}  {ticket['id']}"
    if ticket["note"]:
        msg += "  " + ticket["note"]
    print(msg, flush=True)


def collect_arguments(parser):
    parser.add_argument("--browser", help="Path to local Chrome or Edge")
    parser.add_argument("--width", type=int, default=1280, help="Browser window width")
    parser.add_argument("--height", type=int, default=900, help="Browser window height")
    parser.add_argument("--maximum", type=int, help="Stop before using this many attempts")
    parser.add_argument("--json", action="store_true", help="Print the resulting review as JSON")


def experiment_arguments(parser):
    parser.add_argument("--config", type=Path, help="Read an experiment configuration from JSON")
    parser.add_argument("--title")
    parser.add_argument("--scene", choices=SCENES)
    parser.add_argument("--reference", choices=BUILDS)
    parser.add_argument("--candidate", choices=BUILDS)
    parser.add_argument("--size", type=int)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--minimum", type=int)
    parser.add_argument("--attempt-limit", type=int)
    parser.add_argument("--timeout", type=int)
    parser.add_argument(
        "--order-recheck", action="store_true", default=None,
        help="Require both build-first execution orders to be measured and pass separately",
    )


def read_options(args):
    result = {}
    if args.config:
        result = json.loads(args.config.read_text(encoding="utf-8-sig"))
        if not isinstance(result, dict):
            raise ValueError("Expected a JSON configuration object")
    for key in ("title", "scene", "reference", "candidate", "size", "seed",
                "minimum", "attempt_limit", "timeout", "order_recheck"):
        value = getattr(args, key)
        if value is not None:
            result[key] = value
    return result


def parser_for_desk():
    parser = argparse.ArgumentParser(
        prog="python -m desk.cli",
        description="Compare two local versions of a dispatch manifest and decide what to release.",
    )
    parser.add_argument("--data", type=Path, default=DATABASE, help="Local SQLite database")
    commands = parser.add_subparsers(dest="action", required=True)
    server = commands.add_parser("serve", help="Open the workbench on the loopback interface")
    server.add_argument("--port", type=int, default=8756)
    server.add_argument("--open", action="store_true")
    create = commands.add_parser("create", help="Register an experiment")
    experiment_arguments(create)
    commands.add_parser("list", help="List experiments and channel heads")
    capture = commands.add_parser("capture", help="Collect missing observations in Chromium")
    capture.add_argument("experiment")
    collect_arguments(capture)
    demo = commands.add_parser("demo", help="Register and measure a new comparison")
    experiment_arguments(demo)
    collect_arguments(demo)
    view = commands.add_parser("review", help="Calculate the current comparison")
    view.add_argument("experiment")
    view.add_argument("--json", action="store_true")
    archive = commands.add_parser("archive", help="Export raw observations and the decision")
    archive.add_argument("experiment")
    archive.add_argument("--out", type=Path)
    publish = commands.add_parser("promote", help="Recheck the experiment and switch a preview channel")
    publish.add_argument("experiment")
    publish.add_argument("channel", choices=CHANNELS)
    publish.add_argument("revision", type=int, help="Channel revision seen in list")
    undo = commands.add_parser("rollback", help="Restore the previous channel build")
    undo.add_argument("channel", choices=CHANNELS)
    undo.add_argument("revision", type=int)
    history = commands.add_parser("history", help="Show recent channel changes")
    history.add_argument("channel", choices=CHANNELS)
    return parser


def collect(args, experiment):
    if not (800 <= args.width <= 3840 and 600 <= args.height <= 2160):
        raise ValueError("Use a browser window between 800×600 and 3840×2160")
    if args.maximum is not None and not 1 <= args.maximum <= 240:
        raise ValueError("Maximum collection attempts must be 1..240")
    browser = browser_executable(args.browser)
    server = open_desk(args.data, quiet=True)
    callback = (lambda ticket: None) if args.json else print_capture
    view = capture_series(
        server, experiment, browser, (args.width, args.height), callback, args.maximum,
    )
    if args.json:
        show_json(view)
    else:
        show_review(view)


def serve(args):
    if not 0 <= args.port <= 65535:
        raise ValueError("Port must be between 0 and 65535")
    with open_desk(args.data, args.port) as server:
        print(f"ReleaseSample listening on {server.origin}", flush=True)
        if args.open:
            webbrowser.open(server.origin)
        server.serve_forever()


def execute(args):
    if args.action == "serve":
        serve(args)
        return
    if args.action == "capture":
        collect(args, args.experiment)
        return
    store = LaboratoryStore(args.data)
    match args.action:
        case "create":
            show_json(register(store, read_options(args)))
        case "demo":
            browser_executable(args.browser)
            plan = register(store, read_options(args))
            collect(args, plan["id"])
        case "list":
            show_json(experiment_listing(store))
        case "review":
            review = review_experiment(store, args.experiment)
            (show_json if args.json else show_review)(review)
        case "archive":
            record = archive_evidence(store, args.experiment)
            if args.out:
                args.out.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
                print(args.out.resolve())
            else:
                show_json(record)
        case "promote":
            show_json(promote(store, args.experiment, args.channel, args.revision))
        case "rollback":
            show_json(rollback(store, args.channel, args.revision))
        case "history":
            with store.session() as session:
                show_json({
                    "head": channel_head(session, args.channel),
                    "deliveries": session.deliveries(args.channel),
                })


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = parser_for_desk().parse_args(argv)
    try:
        execute(args)
    except KeyboardInterrupt:
        return 130
    except (ValueError, Missing, OSError) as error:
        kind = "Cannot apply operation" if isinstance(error, Conflict) else "ReleaseSample"
        print(f"{kind}: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
