"""HTTP server providing the Home Assistant Ingress Model Manager UI and JSON API."""

from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
from typing import Any
from urllib.parse import parse_qs, urlparse

# Ensure package imports resolve when executed directly as /webui/server.py
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from webui.catalog import build_enriched_catalog, fetch_remote_catalog  # noqa: E402
from webui.constants import INGRESS_HOST, INGRESS_PORT, LOCAL_ALLOWED_IPS  # noqa: E402
from webui.hardware import detect_hardware_profile  # noqa: E402
from webui.ollama_client import (  # noqa: E402
    PullJobManager,
    delete_local_model,
    fetch_installed_models,
)

STATIC_DIR = Path(__file__).resolve().parent / "static"
STATIC_ROUTES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "application/javascript; charset=utf-8"),
}
MAX_REQUEST_BYTES = 8192
PULL_MANAGER = PullJobManager()


def is_authorized_client(client_ip: str) -> bool:
    """Allow Home Assistant Supervisor Ingress proxy and loopback connections."""
    if os.environ.get("INGRESS_ALLOW_ALL") == "1":
        return True
    normalized = client_ip.removeprefix("::ffff:")
    return normalized in LOCAL_ALLOWED_IPS


def build_overview_payload(force_refresh: bool = False) -> dict[str, Any]:
    """Assemble hardware profile, daemon health, pull jobs, and sorted model catalog."""
    hardware = detect_hardware_profile()
    installed, daemon_online = fetch_installed_models()
    raw_catalog, catalog_source = fetch_remote_catalog(force_refresh=force_refresh)
    models = build_enriched_catalog(raw_catalog, installed, hardware)
    return {
        "daemon_online": daemon_online,
        "catalog_source": catalog_source,
        "hardware": hardware,
        "jobs": PULL_MANAGER.list_jobs(),
        "models": models,
    }


class IngressRequestHandler(BaseHTTPRequestHandler):
    """Serve relative static UI files and JSON endpoints for model management."""

    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: D401
        """Suppress noisy per-poll access logs while preserving error visibility."""
        return

    def do_GET(self) -> None:  # noqa: N802
        if not self._check_access():
            return
        parsed = urlparse(self.path)
        route = "/" + parsed.path.lstrip("/")
        if route.endswith("/api/overview") or route == "/api/overview":
            refresh = parse_qs(parsed.query).get("refresh", ["0"])[0] == "1"
            self._send_json(HTTPStatus.OK, build_overview_payload(force_refresh=refresh))
            return
        for suffix, (filename, content_type) in STATIC_ROUTES.items():
            if route == suffix or (suffix != "/" and route.endswith(suffix)):
                self._serve_static_file(filename, content_type)
                return
        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

    def do_POST(self) -> None:  # noqa: N802
        if not self._check_access():
            return
        parsed = urlparse(self.path)
        payload = self._read_json_body()
        if payload is None:
            return
        if parsed.path.endswith("/api/pull"):
            self._handle_pull(payload)
        elif parsed.path.endswith("/api/delete"):
            self._handle_delete(payload)
        else:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Unknown endpoint"})

    def _handle_pull(self, payload: dict[str, Any]) -> None:
        try:
            job = PULL_MANAGER.start_pull(str(payload.get("model") or ""))
            self._send_json(HTTPStatus.ACCEPTED, {"job": job})
        except ValueError as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})

    def _handle_delete(self, payload: dict[str, Any]) -> None:
        try:
            model_name = str(payload.get("model") or "")
            delete_local_model(model_name)
            self._send_json(HTTPStatus.OK, {"deleted": model_name})
        except ValueError as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        except Exception as exc:  # noqa: BLE001
            self._send_json(HTTPStatus.BAD_GATEWAY, {"error": f"Failed to delete model: {exc}"})

    def _check_access(self) -> bool:
        client_ip = self.client_address[0] if self.client_address else ""
        if is_authorized_client(client_ip):
            return True
        self._send_json(HTTPStatus.FORBIDDEN, {"error": "Direct external access denied; use Home Assistant Ingress."})
        return False

    def _read_json_body(self) -> dict[str, Any] | None:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > MAX_REQUEST_BYTES:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid request payload size."})
            return None
        try:
            raw = self.rfile.read(length).decode("utf-8")
            data = json.loads(raw)
            return data if isinstance(data, dict) else None
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Malformed JSON body."})
            return None

    def _serve_static_file(self, filename: str, content_type: str) -> None:
        file_path = STATIC_DIR / filename
        if not file_path.is_file():
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Asset missing"})
            return
        body = file_path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, status: HTTPStatus, payload: dict[str, Any]) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


def run_server(host: str = INGRESS_HOST, port: int = INGRESS_PORT) -> None:
    """Start the multi-threaded Ingress HTTP server."""
    server = ThreadingHTTPServer((host, port), IngressRequestHandler)
    print(f"Ollama Ingress Model Manager listening on {host}:{port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    run_server()
