"""A fake Gemini server for the tests: it follows the real API's rules (key in a header, thought
signatures, function responses next to their calls) and records every request.

Not part of the product: only the tests use it.
"""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TEST_KEY = "AIzaSyTEST_KEY_0123456789_abcdefghijklmnop"


class FakeGemini:
    def __init__(self, respond=None):
        self.requests: list[dict] = []   # {"path", "key", "body"}
        self.respond = respond           # function(body, request_number) -> (status, json) ; None = always a text answer
        self.violations: list[str] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                outer.requests.append({"path": self.path, "key": self.headers.get("x-goog-api-key"), "body": body})
                if self.headers.get("x-goog-api-key") != TEST_KEY:
                    status, payload = 400, {"error": {"code": 400, "message": "API key not valid. Please pass a valid API key.", "status": "INVALID_ARGUMENT"}}
                elif outer.respond:
                    status, payload = outer.respond(body, len(outer.requests))
                else:
                    status, payload = 200, text_answer("ok")
                data = json.dumps(payload).encode("utf-8")
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                except OSError:
                    pass  # the client gave up (the "too slow" test does this on purpose): nothing to report

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base_url = f"http://127.0.0.1:{self.server.server_address[1]}/v1beta"

    def stop(self):
        self.server.shutdown()
        self.server.server_close()


def text_answer(text: str) -> dict:
    return {"candidates": [{"content": {"role": "model", "parts": [{"text": text}]}, "finishReason": "STOP"}]}


def call_answer(name: str, args: dict, number: int) -> dict:
    part = {"functionCall": {"name": name, "args": args, "id": f"call-{number}"}, "thoughtSignature": f"SIG-{number}"}
    return {"candidates": [{"content": {"role": "model", "parts": [part]}, "finishReason": "STOP"}]}


def error_answer(status: int, message: str, retry_delay: str | None = None, state: str = "RESOURCE_EXHAUSTED") -> tuple[int, dict]:
    error = {"code": status, "message": message, "status": state}
    if retry_delay:
        error["details"] = [{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": retry_delay}]
    return status, {"error": error}


def check_conversation(contents: list[dict]) -> list[str]:
    """The rules Gemini 3 enforces on a conversation that uses function calling. Returns the broken ones."""
    broken = []
    if not contents or contents[0]["role"] != "user":
        broken.append("the conversation must start with a user turn")
    for earlier, later in zip(contents, contents[1:]):
        if earlier["role"] == later["role"]:
            broken.append("two turns in a row have the same role")
    last_user_text = max((i for i, c in enumerate(contents) if c["role"] == "user" and any("text" in p for p in c["parts"])), default=0)
    for index, content in enumerate(contents):
        calls = [p for p in content["parts"] if "functionCall" in p]
        if content["role"] == "model" and calls:
            if index >= last_user_text and "thoughtSignature" not in calls[0]:
                broken.append("function call without its thought signature (400 on the real API)")
            following = contents[index + 1] if index + 1 < len(contents) else None
            if following is not None:
                answers = [p for p in following["parts"] if "functionResponse" in p]
                if following["role"] != "user" or len(answers) != len(calls) or len(answers) != len(following["parts"]):
                    broken.append("the results must come together in the next user turn, one per call")
                else:
                    for call, answer in zip(calls, answers):
                        if answer["functionResponse"].get("id") != call["functionCall"].get("id"):
                            broken.append("a function response does not carry the id of its call")
                        if answer["functionResponse"].get("name") != call["functionCall"].get("name"):
                            broken.append("a function response has the wrong function name")
    return broken