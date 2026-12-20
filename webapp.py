"""Tiny web demo for Manwelich — stdlib only, no extra dependencies.

Usage:
    python webapp.py                # http://127.0.0.1:8000
    python webapp.py --port 8080

Endpoints:
    GET  /               landing page + chat UI (web/index.html)
    GET  /api/health     service + model info
    GET  /api/sources    official portals list
    POST /api/chat       {"message": "..."}  (header X-Session-Id, optional)
    POST /api/reset      clear the session conversation
"""
from __future__ import annotations

import argparse
import json
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import agent_tools
from sources import OFFICIAL_SOURCES

HERE = Path(__file__).resolve().parent
INDEX = HERE / "web" / "index.html"

_sessions: dict[str, dict] = {}
_sessions_lock = threading.Lock()


def _session(session_id: str | None) -> tuple[str, dict]:
    with _sessions_lock:
        if session_id and session_id in _sessions:
            return session_id, _sessions[session_id]
        session_id = uuid.uuid4().hex
        entry = {
            "agent": agent_tools.ChatAgent(max_steps=6, language="auto"),
            "lock": threading.Lock(),
        }
        _sessions[session_id] = entry
        return session_id, entry


def _public_events(events: list[dict]) -> list[dict]:
    out = []
    for event in events:
        kind = event.get("type")
        if kind == "tool_call":
            out.append({"type": kind, "name": event.get("name"), "url": (event.get("args") or {}).get("url")})
        elif kind == "tool_result":
            out.append({"type": kind, "name": event.get("name"), "chars": event.get("chars")})
        elif kind in {"error", "step_limit"}:
            out.append(event)
    return out


class Handler(BaseHTTPRequestHandler):
    server_version = "ManwelichDemo/1.0"

    def _send(self, code: int, body: bytes, content_type: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, payload: dict | list) -> None:
        self._send(code, json.dumps(payload, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            data = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return {}
        return data if isinstance(data, dict) else {}

    def log_message(self, fmt: str, *args) -> None:  # quiet default access log
        if getattr(self.server, "verbose", False):
            super().log_message(fmt, *args)

    def do_GET(self) -> None:
        path = self.path.split("?", 1)[0]
        if path in {"/", "/index.html"}:
            if INDEX.exists():
                self._send(200, INDEX.read_bytes(), "text/html; charset=utf-8")
            else:
                self._json(500, {"error": "web/index.html is missing"})
        elif path == "/api/health":
            self._json(200, {"ok": True, "model": agent_tools.MODEL, "ollama_url": agent_tools.OLLAMA_CHAT_URL})
        elif path == "/api/sources":
            self._json(200, [
                {"name": s["name"], "name_ar": s["name_ar"], "url": s["url"],
                 "description": s["description"], "description_ar": s["description_ar"]}
                for s in OFFICIAL_SOURCES
            ])
        elif path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
        else:
            self._json(404, {"error": "not found"})

    def do_POST(self) -> None:
        path = self.path.split("?", 1)[0]
        if path == "/api/chat":
            self._handle_chat()
        elif path == "/api/reset":
            session_id = self.headers.get("X-Session-Id")
            if session_id and session_id in _sessions:
                with _sessions[session_id]["lock"]:
                    _sessions[session_id]["agent"].reset()
            self._json(200, {"ok": True})
        else:
            self._json(404, {"error": "not found"})

    def _handle_chat(self) -> None:
        data = self._read_json()
        message = str(data.get("message", "")).strip()
        if not message:
            self._json(400, {"error": "message is required"})
            return

        session_id, entry = _session(self.headers.get("X-Session-Id"))
        agent: agent_tools.ChatAgent = entry["agent"]
        with entry["lock"]:
            start = len(agent.trace)
            try:
                reply = agent.send(message)
            except Exception as error:  # never crash the demo server
                self._json(500, {"error": f"{type(error).__name__}: {error}", "session_id": session_id})
                return
            events = _public_events(agent.trace[start:])

        self._json(200, {
            "session_id": session_id,
            "reply": reply,
            "arabic": agent_tools.is_arabic_text(reply),
            "steps": len([e for e in events if e.get("type") == "tool_result"]),
            "events": events,
        })


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the Manwelich web demo.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()

    agent_tools.VERBOSE = False
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    server.verbose = args.verbose
    print(f"Manwelich demo running at http://{args.host}:{args.port}  (model: {agent_tools.MODEL})")
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
