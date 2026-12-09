import argparse
import json
import subprocess
import tempfile
from pathlib import Path

from capture.driver import browser_command, browser_executable, capture_series, serve_for_capture
from desk.http import open_desk
from release.channels import promote, rollback
from release.review import archive_evidence, register


def capture_real_browser(browser, folder, scene):
    database = folder / (scene + ".sqlite")
    server = open_desk(database, quiet=True)
    options = {
        "scene": scene,
        "size": 40000,
        "minimum": 2,
        "attempt_limit": 6,
        "timeout": 60,
        "budget": {
            "elapsed": {"absolute": 1500},
            "compute": {"absolute": 1200},
            "blocking": {"absolute": 1200},
        },
    }
    plan = register(server.store, options)

    def observed(ticket):
        print(f"{scene} {ticket['arm']} {ticket['status']} {ticket['note'] or ''}", flush=True)

    view = capture_series(server, plan["id"], browser, (1280, 900), observed)
    report = view["assessment"]
    assert report["outcome"] == "eligible", json.dumps(report, indent=2)
    evidence = archive_evidence(server.store, plan["id"])
    tickets = evidence["tickets"]
    completed = [item for item in tickets if item["status"] == "complete"]
    for ticket in completed:
        payload = ticket["payload"]
        timeline = payload["timeline"]
        assert "Chrome/" in payload["conditions"]["agent"]
        assert payload["conditions"]["visibility"] == "visible"
        assert payload["timeline"]["supported"]
        assert timeline["end"] > timeline["start"]
        assert payload["frames"]["second"] >= payload["frames"]["first"]
        assert any(
            entry["path"] == "/assets/specimen/" + ticket["build"] + ".js"
            and entry["transfer"] > 0
            for entry in timeline["resources"]
        ), (ticket["build"], timeline["resources"])
    assert len(completed) >= 4
    assert len({json.dumps(ticket["payload"]["output"], sort_keys=True) for ticket in completed}) == 1
    head = promote(server.store, plan["id"], "trial", 0)
    verify_preview(browser, folder, database, "trial", "indexed")
    if scene == "dispatch":
        verify_workbench(browser, folder, database, plan["title"])
    restored = rollback(server.store, "trial", head["revision"])
    verify_preview(browser, folder, database, "trial", "classic")
    return {
        "scene": scene,
        "evidence": evidence,
        "promotion": head,
        "rollback": restored,
    }


def verify_preview(browser, folder, database, channel, edition):
    html = render_page(browser, folder, database, "/preview?channel=" + channel)
    assert "Published manifest" in html, html[-1600:]
    assert f'id="edition">{edition}<' in html, html[-1600:]
    assert "<tbody>" in html, html[-1600:]


def verify_workbench(browser, folder, database, title):
    html = render_page(browser, folder, database, "/")
    assert f'id="experiment-title">{title}<' in html
    assert "Eligible for release" in html and "Reference median" in html
    assert "Round 1" in html and "/assets/specimen/classic.js" in html


def render_page(browser, folder, database, path):
    server = open_desk(database, quiet=True)
    with serve_for_capture(server) as origin:
        with tempfile.TemporaryDirectory(dir=folder, ignore_cleanup_errors=True) as profile:
            url = origin + path
            command = browser_command(browser, profile, url, (1280, 900))
            command[1:1] = ["--dump-dom", "--virtual-time-budget=3500"]
            result = subprocess.run(command, capture_output=True, timeout=60)
            html = result.stdout.decode("utf-8", "replace")
            assert result.returncode == 0, result.stderr.decode("utf-8", "replace")[-1500:]
            return html


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--browser")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    browser = browser_executable(args.browser)
    scratch = Path(__file__).resolve().parent.parent / ".local"
    scratch.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=scratch, ignore_cleanup_errors=True) as work:
        scenes = [capture_real_browser(browser, Path(work), scene) for scene in ("dispatch", "exceptions", "manifest")]
    report = {"executable": str(browser), "scenes": scenes}
    if args.out:
        args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Chromium browser probe passed: {len(scenes)} live scenarios; paired builds, promotion and rollback.")


if __name__ == "__main__":
    main()
