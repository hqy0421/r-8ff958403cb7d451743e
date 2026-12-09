import os
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import urlencode, urlsplit

from evidence.contract import Conflict
from release.collection import claim_sample, expire_tickets, settle_sample
from release.review import review_experiment


def browser_executable(explicit=None):
    key = explicit or os.environ.get("RELEASE_SAMPLE_CHROMIUM")
    if key:
        browser = Path(key).resolve()
        if not browser.is_file():
            raise ValueError("The requested Chromium executable does not exist")
        return browser
    candidates = [
        (Path(program_files) / vendor / product / "Application" / executable)
        for program_files in (
            os.environ.get("PROGRAMFILES", "C:/Program Files"),
            os.environ.get("PROGRAMFILES(X86)", "C:/Program Files (x86)"),
            os.environ.get("LOCALAPPDATA", "C:/Program Files"),
        )
        for vendor, product, executable in (
            ("Google", "Chrome", "chrome.exe"),
            ("Microsoft", "Edge", "msedge.exe"),
        )
    ]
    for location in candidates:
        if location.is_file():
            return location
    raise ValueError("Select an installed Chrome or Edge executable with --browser")


def loopback_url(url):
    value = urlsplit(url)
    if value.scheme != "http" or value.hostname != "127.0.0.1" or value.port is None:
        raise ValueError("Browser runs require the local laboratory origin")
    return url


def browser_command(browser, profile, url, viewport):
    width, height = viewport
    return [
        str(browser),
        "--headless=new",
        "--disable-background-networking",
        "--disable-component-update",
        "--disable-sync",
        "--no-first-run",
        "--no-default-browser-check",
        "--metrics-recording-only",
        "--force-device-scale-factor=1",
        f"--window-size={width},{height}",
        f"--user-data-dir={profile}",
        loopback_url(url),
    ]


@contextmanager
def serve_for_capture(server):
    worker = Thread(target=server.serve_forever, name="loopback capture server", daemon=True)
    worker.start()
    try:
        yield server.origin
    finally:
        server.shutdown()
        worker.join()
        server.server_close()


def read_ticket(store, sample):
    with store.session() as session:
        return session.ticket(sample)


def bounded_log(path):
    if not path.is_file():
        return ""
    with path.open("rb") as stream:
        stream.seek(max(0, path.stat().st_size - 2048))
        return stream.read().decode("utf-8", errors="replace").strip()


def stop_browser(process):
    if process.poll() is not None:
        return
    if os.name == "nt":
        # The run owns this private Chromium tree and its unique profile.
        subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
        )
    else:
        process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def capture_ticket(store, origin, ticket, browser, viewport):
    directory = store.path.parent
    with TemporaryDirectory(prefix="chromium-", dir=directory, ignore_cleanup_errors=True) as work:
        folder = Path(work)
        browser_log = folder / "browser.log"
        url = origin + "/collect?" + urlencode({"ticket": ticket["id"]})
        command = browser_command(browser, folder / "profile", url, viewport)
        try:
            with browser_log.open("wb") as log:
                process = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT)
                try:
                    return await_capture(store, ticket, process, browser_log)
                finally:
                    stop_browser(process)
        except OSError as error:
            settle_failure(store, ticket, "Could not start Chromium: " + str(error))
            return read_ticket(store, ticket["id"])


def settle_failure(store, ticket, message):
    try:
        settle_sample(store, ticket["id"], {"state": "failed", "message": message[-1024:]})
    except Conflict:
        pass


def await_capture(store, ticket, process, browser_log):
    while True:
        current = read_ticket(store, ticket["id"])
        if current["status"] != "leased":
            return current
        now = time.time()
        if now >= ticket["expires"]:
            with store.session(write=True) as session:
                expire_tickets(session, ticket["experiment"], now)
            return read_ticket(store, ticket["id"])
        if process.poll() is not None:
            details = bounded_log(browser_log)
            settle_failure(store, ticket, f"Chromium exited ({process.returncode}). {details}")
            return read_ticket(store, ticket["id"])
        time.sleep(min(0.15, ticket["expires"] - now))


def capture_series(server, experiment, browser, viewport, completed, maximum=None):
    with serve_for_capture(server) as origin:
        processed = 0
        while maximum is None or processed < maximum:
            claimed = claim_sample(server.store, experiment)
            ticket = claimed["ticket"]
            if ticket is None:
                break
            result = capture_ticket(server.store, origin, ticket, browser, viewport)
            completed(result)
            processed += 1
    return review_experiment(server.store, experiment)
