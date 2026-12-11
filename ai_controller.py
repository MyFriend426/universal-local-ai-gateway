#!/usr/bin/env python3
"""Universal Local AI Gateway — dependency-free local HTTP reverse proxy.

Run after moving llama-server to port 10001:
  python ai_controller.py
Dashboard: http://127.0.0.1:10000/dashboard
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import socket
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from ai_extensions import Settings, budget_report, inspect_request

ROOT = Path(__file__).resolve().parent
CONTEXT_SIZE = int(os.getenv("AIGW_CONTEXT_SIZE", "5376"))
OUTPUT_RESERVE = int(os.getenv("AIGW_OUTPUT_RESERVE", "512"))
LOG = logging.getLogger("aigw")


class GatewayHandler(BaseHTTPRequestHandler):
    # Close-delimited streaming avoids buffering and chunked-transfer rewriting.
    protocol_version = "HTTP/1.0"
    server_version = "LocalAIGateway/0.1"
    sys_version = ""

    def log_message(self, fmt: str, *args: object) -> None:
        LOG.info("%s - %s", self.client_address[0], fmt % args)

    def send_json(self, status: int, data: dict) -> None:
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        if path == "/health":
            upstream = self.check_upstream()
            self.send_json(200 if upstream["ok"] else 503, {
                "status": "ok" if upstream["ok"] else "degraded",
                "gateway": "ok",
                "upstream": upstream,
            })
            return
        if path == "/status":
            upstream = self.check_upstream()
            self.send_json(200, {
                "gateway": "running",
                "listen": f"{self.server.settings.listen_host}:{self.server.settings.listen_port}",
                "upstream": upstream,
                "context_size_configured": CONTEXT_SIZE,
                "output_reserve_configured": OUTPUT_RESERVE,
                "diagnostics": "metadata-only; request bodies are not logged",
            })
            return
        if path in ("/", "/dashboard"):
            self.serve_dashboard()
            return
        self.send_json(404, {"error": "not_found"})

    def do_HEAD(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()

    def do_POST(self) -> None:
        settings = self.server.settings
        length_header = self.headers.get("Content-Length")
        if not length_header:
            self.send_json(411, {"error": "content_length_required"})
            return
        try:
            length = int(length_header)
        except ValueError:
            self.send_json(400, {"error": "invalid_content_length"})
            return
        if length < 0 or length > settings.max_body_bytes:
            self.send_json(413, {"error": "request_too_large", "limit_bytes": settings.max_body_bytes})
            return

        body = self.rfile.read(length)
        if len(body) != length:
            self.send_json(400, {"error": "incomplete_request_body"})
            return

        metadata = inspect_request(body)
        budget = budget_report(metadata, CONTEXT_SIZE, OUTPUT_RESERVE)
        # Metadata only: no prompt, message text, or tool schema is written to logs.
        LOG.info(
            "proxy %s bytes=%s messages=%s tools=%s approx_tokens=%s stream=%s budget_ok=%s",
            self.path, metadata["body_bytes"], metadata["message_count"],
            metadata["tool_count"], metadata["estimated_prompt_tokens"],
            metadata["stream"], budget["within_estimated_budget"],
        )

        connection = HTTPConnection(
            settings.upstream_host, settings.upstream_port,
            timeout=settings.request_timeout,
        )
        response_started = False
        try:
            incoming = {}
            for key, value in self.headers.items():
                lower = key.lower()
                if lower in {"host", "connection", "content-length", "transfer-encoding", "accept-encoding"}:
                    continue
                incoming[key] = value
            incoming["Content-Length"] = str(len(body))
            incoming["Accept-Encoding"] = "identity"
            connection.request("POST", self.path, body=body, headers=incoming)
            response = connection.getresponse()
            self.send_response(response.status, response.reason)
            for key, value in response.getheaders():
                lower = key.lower()
                if lower in {"connection", "transfer-encoding", "keep-alive", "proxy-authenticate", "proxy-authorization", "upgrade", "content-encoding"}:
                    continue
                self.send_header(key, value)
            self.send_header("Connection", "close")
            self.end_headers()
            response_started = True

            # read1 returns available data promptly; read(65536) can delay SSE chunks.
            while True:
                chunk = response.read1(65536)
                if not chunk:
                    break
                self.wfile.write(chunk)
                self.wfile.flush()
        except (OSError, HTTPException, socket.timeout) as exc:
            LOG.warning("upstream connection failed: %s", type(exc).__name__)
            # Once response headers/body have started, never append a JSON error to SSE.
            if not response_started and not self.wfile.closed:
                try:
                    self.send_json(502, {"error": "upstream_unavailable", "detail": str(exc)[:160]})
                except (OSError, BrokenPipeError):
                    pass
        finally:
            connection.close()

    def check_upstream(self) -> dict:
        settings = self.server.settings
        connection = HTTPConnection(settings.upstream_host, settings.upstream_port, timeout=2)
        try:
            connection.request("GET", "/health")
            response = connection.getresponse()
            response.read(4096)
            return {"ok": 200 <= response.status < 300, "http_status": response.status,
                    "address": f"{settings.upstream_host}:{settings.upstream_port}"}
        except (OSError, HTTPException, socket.timeout):
            return {"ok": False, "address": f"{settings.upstream_host}:{settings.upstream_port}"}
        finally:
            connection.close()

    def serve_dashboard(self) -> None:
        path = ROOT / "dashboard.html"
        try:
            data = path.read_bytes()
        except OSError:
            self.send_json(500, {"error": "dashboard_file_missing"})
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)


class GatewayServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, handler, settings):
        self.settings = settings
        super().__init__(address, handler)


def self_test() -> int:
    sample = {
        "model": "local",
        "messages": [{"role": "system", "content": "system prompt"}, {"role": "user", "content": "hi"}],
        "tools": [{"type": "function", "function": {"name": "demo"}}],
        "stream": True,
    }
    info = inspect_request(json.dumps(sample).encode())
    assert info["json_valid"] and info["message_count"] == 2
    assert info["tool_count"] == 1 and info["stream"] is True
    assert info["estimated_prompt_tokens"] > 0
    print("SELF_TEST_OK")
    print(json.dumps(info, indent=2))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Offline local AI API gateway")
    parser.add_argument("--self-test", action="store_true", help="run lightweight offline checks")
    args = parser.parse_args()
    if args.self_test:
        return self_test()

    settings = Settings.from_env()
    logging.basicConfig(
        level=getattr(logging, settings.log_level, logging.INFO),
        format="%(asctime)s %(levelname)s %(message)s",
    )
    server = GatewayServer((settings.listen_host, settings.listen_port), GatewayHandler, settings)
    LOG.info("gateway listening at http://%s:%s", settings.listen_host, settings.listen_port)
    LOG.info("upstream configured at %s:%s", settings.upstream_host, settings.upstream_port)
    LOG.info("dashboard: http://%s:%s/dashboard", settings.listen_host, settings.listen_port)
    LOG.warning("No prompt truncation or rewriting. Token estimates are approximate.")
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        LOG.info("stopping gateway")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
