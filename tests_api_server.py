"""Tests for the app's HTTP API: a real server on a local port, with a fake agent (no Ollama).

Run:  uv run tests_api_server.py
"""
import json
import tempfile
import threading
import urllib.error
import urllib.request
from pathlib import Path

import api_server
import reports


class FakeAgent:
    """Behaves like ChatAgent: send() returns text and records events in .trace."""

    def __init__(self) -> None:
        self.trace: list[dict] = []
        self.turns = 0

    def reset(self) -> None:
        self.trace.clear()
        self.turns = 0

    def send(self, message: str) -> str:
        self.turns += 1
        if "boom" in message:
            raise RuntimeError("secret internal detail")
        if "ollama" in message:
            self.trace.append({"type": "error", "error": "connection refused http://localhost:11434"})
            return "Could not reach the local model"
        if "passeport" in message:
            self.trace.append({"type": "tool_result", "name": "lookup_verified_procedure",
                               "text": "VERIFIED RECORD: Passeport\nSource: https://passeport.interieur.gov.dz/Ar/x\nFees: 6 000 DA"})
        elif "aadl" in message:
            self.trace.append({"type": "tool_result", "name": "lookup_verified_procedure", "text": "No team-verified record for 'aadl'."})
            self.trace.append({"type": "tool_call", "name": "fetch_page", "args": {"url": "https://www.aadl.com.dz"}})
            self.trace.append({"type": "tool_call", "name": "fetch_page", "args": {"url": "https://www.aadl.com.dz"}})
        return f"answer {self.turns} to: {message}"


def call(base, method, path, body=None, headers=None, raw=None):
    data = raw if raw is not None else (json.dumps(body).encode("utf-8") if body is not None else None)
    request = urllib.request.Request(base + path, data=data, method=method, headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, json.loads(response.read().decode("utf-8") or "{}"), dict(response.headers)
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read().decode("utf-8") or "{}"), dict(error.headers)


def start(folder: Path):
    server = api_server.create_server("127.0.0.1", 0, agent_factory=FakeAgent, reports_dir=folder)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


def test_whole_api():
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        server, base = start(folder)
        try:
            assert call(base, "GET", "/api/health")[:2] == (200, {"ok": True})
            assert call(base, "GET", "/nothing")[0] == 404

            # a verified answer: the app learns it was verified and which page it came from
            code, data, headers = call(base, "POST", "/api/chat", {"message": "Quels documents pour un passeport ?"})
            assert code == 200 and data["verified"] is True
            assert data["sources"] == ["https://passeport.interieur.gov.dz/Ar/x"] and data["live_pages"] == []
            assert headers["Access-Control-Allow-Origin"] == "*"
            session = data["session_id"]
            assert len(session) == 32

            # same session: the conversation continues (turn 2), and only THIS turn's events are reported
            code, data, _ = call(base, "POST", "/api/chat", {"message": "aadl logement"}, {"X-Session-Id": session})
            assert data["reply"].startswith("answer 2") and data["session_id"] == session
            assert data["verified"] is False and data["sources"] == [] and data["live_pages"] == ["https://www.aadl.com.dz"]

            # a made-up session id gets a new conversation
            _, data, _ = call(base, "POST", "/api/chat", {"message": "bonjour"}, {"X-Session-Id": "../../etc/passwd"})
            assert data["session_id"] != session and data["reply"].startswith("answer 1")

            # reset starts the conversation again
            assert call(base, "POST", "/api/reset", headers={"X-Session-Id": session})[1]["ok"] is True
            assert call(base, "POST", "/api/chat", {"message": "bonjour"}, {"X-Session-Id": session})[1]["reply"].startswith("answer 1")

            # bad input
            assert call(base, "POST", "/api/chat", {"message": "   "})[0] == 400
            assert call(base, "POST", "/api/chat", {"message": "x" * 1001})[0] == 400
            assert call(base, "POST", "/api/chat", raw=b"not json")[0] == 400
            assert call(base, "POST", "/api/chat", raw=b"[1, 2]")[0] == 400
            assert call(base, "POST", "/api/chat", raw=b"x" * 30_000)[0] == 413

            # internal errors never leak details to the app
            code, data, _ = call(base, "POST", "/api/chat", {"message": "boom"})
            assert code == 500 and "secret" not in json.dumps(data)
            code, data, _ = call(base, "POST", "/api/chat", {"message": "ollama down"})
            assert code == 503 and "11434" not in json.dumps(data)

            # reports are saved, scrubbed, and checked
            code, data, _ = call(base, "POST", "/api/report", {
                "message": "طلبوا 3 صور. اتصلوا بي 0555123456", "question": "q", "answer": "a",
                "source_url": "https://passeport.interieur.gov.dz/Ar/x", "language": "ar"})
            assert code == 200 and data["ok"] is True
            saved = reports.list_reports("new", folder)
            assert len(saved) == 1 and "0555123456" not in saved[0][1]["message"] and saved[0][1]["language"] == "ar"
            assert call(base, "POST", "/api/report", {"message": "no"})[0] == 400

            # the browser pre-flight check
            code, _, headers = call(base, "OPTIONS", "/api/chat")
            assert code == 204 and "X-Session-Id" in headers["Access-Control-Allow-Headers"]
        finally:
            server.shutdown()


def test_chunked_bodies_get_a_clear_error_not_an_empty_message():
    import http.client

    with tempfile.TemporaryDirectory() as folder:
        server, base = start(Path(folder))
        try:
            connection = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=10)
            connection.request("POST", "/api/chat", body=iter([b'{"message": "bonjour"}']),
                               headers={"Content-Type": "application/json"}, encode_chunked=True)
            response = connection.getresponse()
            assert response.status == 411 and "Content-Length" in json.loads(response.read())["error"]
            connection.close()
        finally:
            server.shutdown()


def test_rate_limits():
    with tempfile.TemporaryDirectory() as folder:
        server = api_server.create_server("127.0.0.1", 0, agent_factory=FakeAgent, reports_dir=Path(folder),
                                          rate_limits={"chat": (2, 600), "report": (1, 600)})
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{server.server_address[1]}"
        try:
            assert [call(base, "POST", "/api/chat", {"message": "bonjour"})[0] for _ in range(3)] == [200, 200, 429]
            body = {"message": "a real report text"}
            assert [call(base, "POST", "/api/report", body)[0] for _ in range(2)] == [200, 429]
        finally:
            server.shutdown()


def test_old_conversations_are_forgotten():
    sessions = api_server.Sessions(FakeAgent)
    first, _ = sessions.get(None)
    original = api_server.MAX_SESSIONS
    api_server.MAX_SESSIONS = 3
    try:
        ids = [sessions.get(None)[0] for _ in range(5)]
        assert len(sessions._items) == 3 and first not in sessions._items and ids[-1] in sessions._items
    finally:
        api_server.MAX_SESSIONS = original


if __name__ == "__main__":
    test_whole_api()
    test_chunked_bodies_get_a_clear_error_not_an_empty_message()
    test_rate_limits()
    test_old_conversations_are_forgotten()
    print("All API tests passed.")
