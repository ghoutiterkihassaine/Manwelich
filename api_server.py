"""HTTP API for the Manwelich mobile app (standard library only).

    uv run api_server.py                    http://127.0.0.1:8000  (emulator on this computer)
    uv run api_server.py --host 0.0.0.0     also reachable from a phone on the same Wi-Fi

Endpoints (JSON):
    GET  /api/health
    POST /api/chat    {"message": "..."}  header X-Session-Id (optional)
                      -> {session_id, reply, verified, sources, live_pages}
    POST /api/reset   header X-Session-Id
    POST /api/report  {"message", "question", "answer", "source_url", "language"}

This is a PROTOTYPE server: no login, plain HTTP, open CORS. Before real users: HTTPS, a real
database for reports, per-user limits, and a server (or hosted model) that can answer many people.

Owner: B (Extractor).
"""
import argparse
import json
import re
import socket
import sys
import threading
import time
import uuid
from collections import defaultdict, deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import reports

MAX_BODY = 20_000          # bytes
MAX_MESSAGE = 1000         # characters in one question
SESSION_TTL = 3600         # seconds without use before a conversation is forgotten
MAX_SESSIONS = 200
RATE_LIMITS = {"chat": (30, 600), "report": (5, 600)}  # (requests, seconds) per client address
SESSION_ID = re.compile(r"^[0-9a-f]{32}$")
SOURCE_LINE = re.compile(r"^Source: (\S+)", re.MULTILINE)


class RateLimiter:
    def __init__(self, limits: dict | None = None) -> None:
        self._limits = limits or RATE_LIMITS
        self._hits: dict[tuple[str, str], deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, kind: str, client: str) -> bool:
        limit, window = self._limits[kind]
        now = time.monotonic()
        with self._lock:
            hits = self._hits[(kind, client)]
            while hits and now - hits[0] > window:
                hits.popleft()
            if len(hits) >= limit:
                return False
            hits.append(now)
            return True


class Sessions:
    """One agent (one conversation) per session id, forgotten after SESSION_TTL."""

    def __init__(self, agent_factory) -> None:
        self._factory = agent_factory
        self._items: dict[str, dict] = {}
        self._lock = threading.Lock()

    def get(self, session_id: str | None) -> tuple[str, dict]:
        now = time.monotonic()
        with self._lock:
            for key in [k for k, v in self._items.items() if now - v["last_used"] > SESSION_TTL]:
                del self._items[key]
            if session_id and SESSION_ID.match(session_id) and session_id in self._items:
                entry = self._items[session_id]
                entry["last_used"] = now
                return session_id, entry
            while len(self._items) >= MAX_SESSIONS:  # forget the oldest conversation
                del self._items[min(self._items, key=lambda k: self._items[k]["last_used"])]
            session_id = uuid.uuid4().hex
            entry = {"agent": self._factory(), "lock": threading.Lock(), "last_used": now}
            self._items[session_id] = entry
            return session_id, entry


class AppState:
    def __init__(self, agent_factory, reports_dir: Path | None, rate_limits: dict | None = None) -> None:
        self.sessions = Sessions(agent_factory)
        self.limiter = RateLimiter(rate_limits)
        self.reports_dir = reports_dir


def default_agent_factory():
    import agent_tools  # imported here so the server can be tested without Ollama

    agent_tools.VERBOSE = False
    return agent_tools.ChatAgent(max_steps=8, language="auto")


def summarize_events(events: list[dict]) -> dict:
    """What the app needs to show: was the answer verified by the team, and which pages were read."""
    verified = False
    sources: list[str] = []
    live_pages: list[str] = []
    for event in events:
        if event.get("type") == "tool_result" and event.get("name") == "lookup_verified_procedure":
            text = str(event.get("text") or "")
            if text.startswith("VERIFIED RECORD"):
                verified = True
                sources += [url for url in SOURCE_LINE.findall(text) if url not in sources]
        elif event.get("type") == "tool_call" and event.get("name") == "fetch_page":
            url = str((event.get("args") or {}).get("url", ""))
            if url and url not in live_pages:
                live_pages.append(url)
    return {"verified": verified, "sources": sources, "live_pages": live_pages}


class Handler(BaseHTTPRequestHandler):
    server_version = "ManwelichAPI/1.0"

    @property
    def state(self) -> AppState:
        return self.server.state  # type: ignore[attr-defined]

    def log_message(self, fmt: str, *args) -> None:
        if getattr(self.server, "verbose", False):
            super().log_message(fmt, *args)

    def _send_json(self, code: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict | None:
        """The JSON object sent by the client, or None (an error has then already been sent)."""
        if self.headers.get("Content-Length") is None:  # for example a "chunked" body: not supported
            self._send_json(411, {"error": "The request must say how long it is (Content-Length)."})
            return None
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if length < 0 or length > MAX_BODY:
            self._send_json(413, {"error": "The request is too large."})
            return None
        try:
            data = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
        except (ValueError, UnicodeDecodeError):
            data = None
        if not isinstance(data, dict):
            self._send_json(400, {"error": "The request must be a JSON object."})
            return None
        return data

    def _client(self) -> str:
        return self.client_address[0]

    def do_OPTIONS(self) -> None:  # answers the browser's pre-flight check (Flutter web)
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Session-Id")
        self.end_headers()

    def do_GET(self) -> None:
        if self.path.split("?", 1)[0] == "/api/health":
            self._send_json(200, {"ok": True})
        else:
            self._send_json(404, {"error": "Not found."})

    def do_POST(self) -> None:
        path = self.path.split("?", 1)[0]
        if path == "/api/chat":
            self._chat()
        elif path == "/api/reset":
            self._reset()
        elif path == "/api/report":
            self._report()
        else:
            self._send_json(404, {"error": "Not found."})

    def _chat(self) -> None:
        data = self._read_json()
        if data is None:
            return
        message = str(data.get("message") or "").strip()
        if not message:
            self._send_json(400, {"error": "The message is empty."})
            return
        if len(message) > MAX_MESSAGE:
            self._send_json(400, {"error": f"The message is too long (maximum {MAX_MESSAGE} characters)."})
            return
        if not self.state.limiter.allow("chat", self._client()):
            self._send_json(429, {"error": "Too many requests. Please wait a few minutes."})
            return

        session_id, entry = self.state.sessions.get(self.headers.get("X-Session-Id"))
        with entry["lock"]:
            agent = entry["agent"]
            start = len(agent.trace)
            try:
                reply = agent.send(message)
            except Exception as error:  # never show internal details to the app
                print(f"chat error: {type(error).__name__}: {error}", file=sys.stderr)
                self._send_json(500, {"error": "The assistant had a problem. Please try again."})
                return
            events = list(agent.trace[start:])

        if any(event.get("type") == "error" for event in events):  # for example Ollama is not running
            self._send_json(503, {"error": "The assistant is not available right now."})
            return
        self._send_json(200, {"session_id": session_id, "reply": reply, **summarize_events(events)})

    def _reset(self) -> None:
        session_id, entry = self.state.sessions.get(self.headers.get("X-Session-Id"))
        with entry["lock"]:
            entry["agent"].reset()
        self._send_json(200, {"ok": True, "session_id": session_id})

    def _report(self) -> None:
        data = self._read_json()
        if data is None:
            return
        if not self.state.limiter.allow("report", self._client()):
            self._send_json(429, {"error": "Too many reports. Please wait a few minutes."})
            return
        try:
            saved = reports.save_report(
                message=str(data.get("message") or ""),
                question=str(data.get("question") or ""),
                answer=str(data.get("answer") or ""),
                source_url=str(data.get("source_url") or ""),
                language=str(data.get("language") or ""),
                reports_dir=self.state.reports_dir,
            )
        except ValueError as error:
            self._send_json(400, {"error": str(error)})
            return
        self._send_json(200, {"ok": True, "id": saved["id"]})


def create_server(host: str = "127.0.0.1", port: int = 8000, agent_factory=None,
                  reports_dir: Path | None = None, rate_limits: dict | None = None) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((host, port), Handler)
    server.state = AppState(agent_factory or default_agent_factory, reports_dir, rate_limits)  # type: ignore[attr-defined]
    return server


def lan_address() -> str:
    """This computer's address on the local network (what a phone must type)."""
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("10.255.255.255", 1))  # nothing is sent: this only picks the right network card
        return probe.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        probe.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the Manwelich API for the mobile app.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()

    server = create_server(args.host, args.port)
    server.verbose = args.verbose  # type: ignore[attr-defined]
    print(f"Manwelich API running on http://{args.host}:{args.port}")
    print("  Android emulator: http://10.0.2.2:%d" % args.port)
    if args.host == "0.0.0.0":
        print(f"  Phone on the same Wi-Fi: http://{lan_address()}:{args.port}")
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
