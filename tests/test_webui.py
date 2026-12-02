"""Unit and HTTP integration tests for the Ollama Ingress Model Manager."""

import ast
import json
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent
OLLAMA_DIR = REPO_ROOT / "ollama"
if str(OLLAMA_DIR) not in sys.path:
    sys.path.insert(0, str(OLLAMA_DIR))

from webui.catalog import build_enriched_catalog, parse_catalog_html, parse_pull_count  # noqa: E402
from webui.constants import COMPAT_FITS, COMPAT_TIGHT, COMPAT_TOO_LARGE, FALLBACK_MODELS  # noqa: E402
from webui.hardware import (  # noqa: E402
    _apply_cgroup_limit_gb,
    _read_meminfo_gb,
    estimate_required_memory_gb,
    evaluate_compatibility,
    parse_parameter_billions,
)
from webui.ollama_client import validate_model_name  # noqa: E402
from webui.server import IngressRequestHandler, is_authorized_client  # noqa: E402

SAMPLE_HTML = """
<ul>
  <li>
    <a href="/library/deepseek-r1">
      <span x-test-search-response-title>deepseek-r1</span>
      <p>Open reasoning family across scales.</p>
      <span x-test-size>1.5b</span>
      <span x-test-size>8b</span>
      <span x-test-size>70b</span>
      <span x-test-capability>thinking</span>
      <span x-test-pull-count>64.5M</span>
    </a>
  </li>
  <li>
    <a href="/library/llama3.3">
      <span x-test-search-response-title>llama3.3</span>
      <p>Large 70B model.</p>
      <span x-test-size>70b</span>
      <span x-test-capability>tools</span>
      <span x-test-pull-count>95.0M</span>
    </a>
  </li>
  <li>
    <a href="/library/cloud-only-model">
      <span x-test-search-response-title>cloud-only-model</span>
      <span x-test-capability>cloud</span>
      <span x-test-pull-count>999M</span>
    </a>
  </li>
</ul>
"""


class HardwareAndCompatibilityTests(unittest.TestCase):
    def test_parse_parameter_billions(self) -> None:
        self.assertEqual(parse_parameter_billions("3b"), 3.0)
        self.assertAlmostEqual(parse_parameter_billions("360m") or 0.0, 0.36)
        self.assertEqual(parse_parameter_billions("e4b"), 4.0)
        self.assertEqual(parse_parameter_billions("qwen2.5:1.5b"), 1.5)
        self.assertIsNone(parse_parameter_billions("latest"))

    def test_meminfo_and_cgroup_parsing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mem_file = Path(tmp) / "meminfo"
            mem_file.write_text("MemTotal:       16777216 kB\nMemAvailable:   12582912 kB\n", encoding="utf-8")
            total_gb, avail_gb = _read_meminfo_gb(str(mem_file))
            self.assertEqual(total_gb, 16.0)
            self.assertEqual(avail_gb, 12.0)
            cg_file = Path(tmp) / "memory.max"
            cg_file.write_text(str(8 * 1024 ** 3), encoding="utf-8")
            self.assertEqual(_apply_cgroup_limit_gb(total_gb, str(cg_file)), 8.0)

    def test_compatibility_tiers(self) -> None:
        req_small = estimate_required_memory_gb("1.5b")
        req_mid = estimate_required_memory_gb("8b")
        req_huge = estimate_required_memory_gb("70b")
        self.assertEqual(evaluate_compatibility(req_small, 8.0)["status"], COMPAT_FITS)
        self.assertEqual(evaluate_compatibility(req_mid, 7.0)["status"], COMPAT_TIGHT)
        self.assertEqual(evaluate_compatibility(req_huge, 8.0)["status"], COMPAT_TOO_LARGE)


class CatalogAndSecurityTests(unittest.TestCase):
    def test_parse_pull_counts_and_html(self) -> None:
        self.assertEqual(parse_pull_count("64.5M"), 64_500_000)
        self.assertEqual(parse_pull_count("322.9K"), 322_900)
        models = parse_catalog_html(SAMPLE_HTML)
        self.assertEqual([m["name"] for m in models], ["deepseek-r1", "llama3.3"])
        self.assertEqual(models[0]["sizes"], ["1.5b", "8b", "70b"])

    def test_sorting_prioritizes_compatibility_then_popularity(self) -> None:
        parsed = parse_catalog_html(SAMPLE_HTML)
        installed = [{"name": "my-custom:latest", "size": 2 * 1024 ** 3}]
        enriched_8gb = build_enriched_catalog(parsed, installed, {"effective_memory_gb": 8.0})
        names = [item["name"] for item in enriched_8gb]
        # llama3.3 has higher pulls (95M) than deepseek-r1 (64.5M), but 70b is too_large on 8 GB RAM
        self.assertEqual(names, ["deepseek-r1", "my-custom", "llama3.3"])
        self.assertEqual(enriched_8gb[0]["recommended_tag"], "1.5b")
        enriched_12gb = build_enriched_catalog(parsed, installed, {"effective_memory_gb": 12.0})
        self.assertEqual(enriched_12gb[0]["recommended_tag"], "8b")
        self.assertGreater(len(FALLBACK_MODELS), 10)

    def test_validation_and_ingress_authorization(self) -> None:
        self.assertEqual(validate_model_name("llama3.2:3b"), "llama3.2:3b")
        for bad in ["", "../etc/passwd", "llama3; rm -rf /", "model space:1b"]:
            with self.assertRaises(ValueError):
                validate_model_name(bad)
        self.assertTrue(is_authorized_client("172.30.32.2"))
        self.assertTrue(is_authorized_client("127.0.0.1"))
        self.assertFalse(is_authorized_client("192.168.1.55"))


class _DummyServer:
    server_name = "localhost"
    server_port = 8099


def _send_raw_http(raw_request: bytes, client_ip: str = "172.30.32.2") -> tuple[int, str]:
    client_sock, server_sock = socket.socketpair()

    def _serve() -> None:
        try:
            IngressRequestHandler(server_sock, (client_ip, 54321), _DummyServer())
        finally:
            server_sock.close()

    try:
        worker = threading.Thread(target=_serve, daemon=True)
        worker.start()
        client_sock.sendall(raw_request)
        client_sock.shutdown(socket.SHUT_WR)
        chunks: list[bytes] = []
        while True:
            data = client_sock.recv(4096)
            if not data:
                break
            chunks.append(data)
        worker.join(timeout=5)
    finally:
        client_sock.close()
    raw_resp = b"".join(chunks).decode("utf-8")
    head, _, body = raw_resp.partition("\r\n\r\n")
    status_code = int(head.splitlines()[0].split()[1])
    return (status_code, body)


class IngressServerAndCodeQualityTests(unittest.TestCase):
    @patch("webui.server.fetch_remote_catalog", return_value=(list(FALLBACK_MODELS), "fallback"))
    @patch("webui.server.fetch_installed_models", return_value=([], False))
    def test_http_ingress_subpath_and_validation(self, _mock_inst: object, _mock_cat: object) -> None:
        code, html_body = _send_raw_http(b"GET /api/hassio_ingress/tok/index.html HTTP/1.0\r\nHost: localhost\r\n\r\n")
        self.assertEqual(code, 200)
        self.assertIn("Ollama Model Manager", html_body)

        code, json_body = _send_raw_http(b"GET /api/hassio_ingress/tok/api/overview HTTP/1.0\r\nHost: localhost\r\n\r\n")
        self.assertEqual(code, 200)
        payload = json.loads(json_body)
        self.assertIn("hardware", payload)
        self.assertTrue(len(payload["models"]) > 0)

        bad_body = b'{"model":"bad;inject"}'
        bad_req = (
            b"POST /api/hassio_ingress/tok/api/pull HTTP/1.0\r\n"
            b"Content-Type: application/json\r\n"
            + f"Content-Length: {len(bad_body)}\r\n\r\n".encode("utf-8")
            + bad_body
        )
        code, _ = _send_raw_http(bad_req)
        self.assertEqual(code, 400)

        code, _ = _send_raw_http(b"GET /api/overview HTTP/1.0\r\n\r\n", client_ip="192.168.1.99")
        self.assertEqual(code, 403)

    def test_js_movebefore_detached_and_connected_nodes(self) -> None:
        if not shutil.which("node"):
            self.skipTest("node not installed")
        app_js = (OLLAMA_DIR / "webui" / "static" / "app.js").read_text(encoding="utf-8")
        fn_src = app_js.split("function reorderDomNodes(", 1)[1].split("\nfunction ", 1)[0]
        script = (
            "function reorderDomNodes(" + fn_src + "\n"
            "const makeNode = (id) => ({ id, parentNode: null, remove() { this.parentNode.children = this.parentNode.children.filter(c => c !== this); this.parentNode = null; } });\n"
            "const container = {\n"
            "  isConnected: true,\n"
            "  children: [],\n"
            "  append(n) { this.children = this.children.filter(c => c !== n); n.parentNode = this; this.children.push(n); },\n"
            "  moveBefore(n) {\n"
            "    if (!this.isConnected || n.parentNode !== this) throw new Error('State-preserving atomic move cannot be performed on nodes participating in an invalid hierarchy.');\n"
            "    this.children = this.children.filter(c => c !== n); this.children.push(n);\n"
            "  }\n"
            "};\n"
            "const a = makeNode('a'), b = makeNode('b'), c = makeNode('c');\n"
            "reorderDomNodes(container, [a, b, c]);\n"
            "reorderDomNodes(container, [c, a]);\n"
            "console.log(container.children.map(x => x.id).join(','));\n"
        )
        res = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
        self.assertEqual(res.stdout.strip(), "c,a")

    def test_code_smell_limits(self) -> None:
        webui_dir = OLLAMA_DIR / "webui"
        for path in webui_dir.rglob("*"):
            if path.is_file() and path.suffix in {".py", ".js", ".css", ".html"}:
                lines = path.read_text(encoding="utf-8").splitlines()
                self.assertLessEqual(len(lines), 300, f"{path.name} exceeds 300 lines")
            if path.is_file() and path.suffix == ".py":
                tree = ast.parse(path.read_text(encoding="utf-8"))
                for node in ast.walk(tree):
                    if isinstance(node, ast.FunctionDef):
                        span = (node.end_lineno or node.lineno) - node.lineno + 1
                        self.assertLessEqual(span, 30, f"{path.name}:{node.name} is {span} lines (>30)")


if __name__ == "__main__":
    unittest.main()
