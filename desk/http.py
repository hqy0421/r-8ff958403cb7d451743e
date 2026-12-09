import json
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from analysis.drilldown import inspect_ticket
from evidence.contract import Conflict, Missing, object_record
from evidence.store import LaboratoryStore
from lab.catalog import laboratory_catalog
from lab.plan import check_channel
from lab.policy import metric_catalog, whole
from release.channels import preview_config, promote, rollback
from release.collection import claim_sample, settle_sample, withdraw_sample
from release.review import archive_evidence, experiment_listing, register, review_experiment


ROOT = Path(__file__).resolve().parent.parent
MAX_BODY = 1_500_000
STATIC_AREAS = {"desk", "specimen", "capture"}
STATIC_TYPES = {".js": "text/javascript", ".css": "text/css"}
PAGES = {"/": "index.html", "/collect": "collect.html", "/preview": "collect.html"}


def route_parts(path):
    return path.strip("/").split("/")


def catalogue():
    result = laboratory_catalog()
    result["metrics"] = metric_catalog()
    return result


def find_asset(path):
    parts = route_parts(path)
    if len(parts) != 3 or parts[0] != "assets" or parts[1] not in STATIC_AREAS:
        raise Missing("Asset not found")
    name = parts[2]
    if Path(name).name != name or not all(ch.isascii() and (ch.isalnum() or ch in "-_.") for ch in name):
        raise Missing("Asset not found")
    asset = ROOT / parts[1] / name
    if asset.suffix not in STATIC_TYPES or not asset.is_file():
        raise Missing("Asset not found")
    return asset, STATIC_TYPES[asset.suffix]


class DeskServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, store, quiet=False):
        self.store = store
        self.quiet = quiet
        super().__init__(address, DeskRequest)

    @property
    def origin(self):
        return f"http://127.0.0.1:{self.server_port}"


class DeskRequest(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def handle(self):
        try:
            super().handle()
        except (ConnectionResetError, BrokenPipeError):
            self.close_connection = True

    @property
    def store(self):
        return self.server.store

    def log_message(self, format, *args):
        if not self.server.quiet:
            super().log_message(format, *args)

    def do_GET(self):
        self.handle_request("GET")

    def do_POST(self):
        self.handle_request("POST")

    def send_bytes(self, status, content_type, content, *, filename=None):
        self.send_response(status)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'",
        )
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(content)

    def send_record(self, status, record, *, filename=None):
        content = json.dumps(record, ensure_ascii=False, allow_nan=False).encode("utf-8")
        self.send_bytes(status, "application/json", content, filename=filename)

    def read_body(self):
        if self.headers.get_content_type() != "application/json":
            raise ValueError("Send an application/json request")
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError as error:
            raise ValueError("Invalid request length") from error
        if not 1 <= size <= MAX_BODY:
            raise ValueError("Request body is empty or too large")
        try:
            return object_record(json.loads(self.rfile.read(size)), "request body")
        except (UnicodeError, json.JSONDecodeError) as error:
            raise ValueError("Invalid JSON") from error

    def handle_request(self, method):
        try:
            path = urlsplit(self.path).path
            if method == "POST":
                origin = self.headers.get("Origin")
                if origin is not None and origin != self.server.origin:
                    self.close_connection = True
                    self.send_record(HTTPStatus.FORBIDDEN, {"error": "Open the workbench on its loopback origin"})
                    return
                record = self.read_body()
                self.dispatch_post(route_parts(path), record)
            else:
                self.dispatch_get(path)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except Missing as error:
            self.send_record(HTTPStatus.NOT_FOUND, {"error": str(error)})
        except Conflict as error:
            self.send_record(HTTPStatus.CONFLICT, {"error": str(error)})
        except ValueError as error:
            if method == "POST":
                self.close_connection = True
            self.send_record(HTTPStatus.BAD_REQUEST, {"error": str(error)})

    def dispatch_get(self, path):
        if path in PAGES:
            file = ROOT / "desk" / PAGES[path]
            self.send_bytes(200, "text/html", file.read_bytes())
            return
        if path.startswith("/assets/"):
            file, media_type = find_asset(path)
            self.send_bytes(200, media_type, file.read_bytes())
            return
        parts = route_parts(path)
        filename = None
        match parts:
            case ["api", "catalog"]:
                result = catalogue()
            case ["api", "experiments"]:
                result = experiment_listing(self.store)
            case ["api", "experiment", experiment]:
                result = review_experiment(self.store, experiment)
            case ["api", "archive", experiment]:
                result = archive_evidence(self.store, experiment)
                filename = result["plan"]["id"] + ".json"
            case ["api", "ticket", sample]:
                with self.store.session() as session:
                    ticket = session.ticket(sample)
                if ticket["status"] != "leased":
                    raise Conflict("Ticket has already settled")
                result = {"recipe": ticket["recipe"], "build": ticket["build"]}
            case ["api", "sample", sample]:
                with self.store.session() as session:
                    ticket = session.ticket(sample)
                    result = inspect_ticket(session.plan(ticket["experiment"]), ticket)
            case ["api", "preview", channel]:
                with self.store.session() as session:
                    result = preview_config(session, channel)
            case ["api", "history", channel]:
                check_channel(channel)
                with self.store.session() as session:
                    result = {"deliveries": session.deliveries(channel)}
            case _:
                raise Missing("Page or API endpoint not found")
        self.send_record(200, result, filename=filename)

    def dispatch_post(self, parts, record):
        status = HTTPStatus.OK
        match parts:
            case ["api", "experiments"]:
                result = register(self.store, record)
                status = HTTPStatus.CREATED
            case ["api", "claim", experiment]:
                result = claim_sample(self.store, experiment)
            case ["api", "result", sample]:
                result = settle_sample(self.store, sample, record)
            case ["api", "withdraw", sample]:
                result = withdraw_sample(self.store, sample, record.get("reason"))
            case ["api", "promote", experiment, channel]:
                result = promote(self.store, experiment, channel, revision_from(record))
            case ["api", "rollback", channel]:
                result = rollback(self.store, channel, revision_from(record))
            case _:
                raise Missing("Operation not found")
        self.send_record(status, result)


def revision_from(record):
    return whole(record.get("revision"), "channel revision", 0, 2 ** 53 - 1)


def open_desk(path, port=0, quiet=False):
    return DeskServer(("127.0.0.1", port), LaboratoryStore(path), quiet)
