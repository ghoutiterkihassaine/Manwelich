"""Tests for llm.py (the Gemini adapter) against a fake Gemini server. No internet, no real key.

Run:  uv run tests_llm.py
"""
import json
import os
import tempfile
import time
from pathlib import Path

import llm
from fake_gemini import TEST_KEY, FakeGemini, call_answer, check_conversation, error_answer, text_answer


def setup(fake: FakeGemini | None = None, key: str = TEST_KEY):
    os.environ["GEMINI_API_KEY"] = key
    os.environ["MANWELICH_PROVIDER"] = "gemini"
    os.environ["GEMINI_MODEL"] = "gemini-test"
    os.environ["GEMINI_TIMEOUT"] = "5"
    os.environ["GEMINI_FALLBACK_MODELS"] = ""  # the failover test switches them on
    for name in ("GEMINI_THINKING_LEVEL", "GOOGLE_API_KEY"):
        os.environ.pop(name, None)
    llm._cooldown.clear()
    llm.models_used.clear()
    llm._clock = time.monotonic
    if fake:
        os.environ["GEMINI_BASE_URL"] = fake.base_url
    llm._sleep = lambda seconds: None  # never really wait in the tests


def fails(action, **expected):
    try:
        action()
    except llm.LLMError as error:
        for name, value in expected.items():
            assert getattr(error, name) == value, (name, getattr(error, name), str(error))
        return str(error)
    raise AssertionError("an LLMError was expected")


TOOLS = [{"type": "function", "function": {"name": "fetch_page", "description": "Download a page.",
          "parameters": {"type": "object", "properties": {"url": {"type": "string", "description": "The URL"}}, "required": ["url"]}}}]
CALL_A = {"functionCall": {"name": "lookup", "args": {"topic": "passport"}, "id": "id-A"}, "thoughtSignature": "SIG-A"}
CALL_B = {"functionCall": {"name": "fetch_page", "args": {"url": "https://x.gov.dz"}, "id": "id-B"}}


def test_env_file_and_provider_choice():
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / ".env"
        path.write_bytes("\ufeff# my keys\nexport GEMINI_API_KEY = \"abc123\"  \nGEMINI_MODEL=model-x # note\nEMPTY_LINE_OK\n\nMANWELICH_PROVIDER='gemini'\nALREADY=from-file\n".encode("utf-8"))
        for name in ("GEMINI_API_KEY", "GEMINI_MODEL", "MANWELICH_PROVIDER", "ALREADY"):
            os.environ.pop(name, None)
        os.environ["ALREADY"] = "from-environment"
        llm._load_env_file(path)
        assert os.environ["GEMINI_API_KEY"] == "abc123" and os.environ["GEMINI_MODEL"] == "model-x"
        assert os.environ["MANWELICH_PROVIDER"] == "gemini" and os.environ["ALREADY"] == "from-environment"
        llm._load_env_file(Path(folder) / "missing.env")  # a missing file is fine

    for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "MANWELICH_PROVIDER", "GEMINI_MODEL", "MANWELICH_MODEL"):
        os.environ.pop(name, None)
    assert llm.provider() == "ollama" and llm.model_name() == "qwen3.5:4b"  # nothing set: stays local
    os.environ["GEMINI_API_KEY"] = "k"
    assert llm.provider() == "gemini" and llm.model_name() == llm.DEFAULT_GEMINI_MODEL  # a key is enough
    os.environ["MANWELICH_PROVIDER"] = "ollama"
    assert llm.provider() == "ollama"  # an explicit choice wins
    os.environ["MANWELICH_PROVIDER"] = "nonsense"
    assert llm.provider() == "gemini"


def test_conversation_conversion_keeps_signatures_ids_and_grouping():
    messages = [
        {"role": "system", "content": "You are helpful."},
        {"role": "user", "content": "passport?"},
        {"role": "assistant", "content": "", "tool_calls": [
            {"function": {"name": "lookup", "arguments": {"topic": "passport"}}, llm.PART_KEY: CALL_A},
            {"function": {"name": "fetch_page", "arguments": {"url": "https://x.gov.dz"}}, llm.PART_KEY: CALL_B},
        ]},
        {"role": "tool", "tool_name": "lookup", "content": "no record"},
        {"role": "tool", "tool_name": "fetch_page", "content": "page text"},
        {"role": "assistant", "content": "Here you go."},
        {"role": "user", "content": "and for a minor?"},
    ]
    system, contents = llm._convert(messages, native_tools=True)
    assert system == "You are helpful."
    assert [c["role"] for c in contents] == ["user", "model", "user", "model", "user"]
    assert contents[1]["parts"] == [CALL_A, CALL_B]  # the original parts, signature included
    assert contents[1]["parts"][0] is not CALL_A     # a copy: the agent's history is never modified
    assert contents[2]["parts"] == [
        {"functionResponse": {"name": "lookup", "response": {"result": "no record"}, "id": "id-A"}},
        {"functionResponse": {"name": "fetch_page", "response": {"result": "page text"}, "id": "id-B"}},
    ]
    assert check_conversation(contents) == []

    # a call that came from another source (no saved part) still converts
    plain = [{"role": "user", "content": "q"}, {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "t", "arguments": '{"a": 1}'}}]},
             {"role": "tool", "tool_name": "t", "content": "r"}]
    _, contents = llm._convert(plain, native_tools=True)
    assert contents[1]["parts"] == [{"functionCall": {"name": "t", "args": {"a": 1}}}]
    assert contents[2]["parts"] == [{"functionResponse": {"name": "t", "response": {"result": "r"}}}]

    # without tools declared everything becomes plain text, and the closing instruction joins the last user turn
    flat_messages = messages[:5] + [{"role": "user", "content": "Stop calling tools now."}]
    _, flat = llm._convert(flat_messages, native_tools=False)
    assert all("functionCall" not in p and "functionResponse" not in p for c in flat for p in c["parts"])
    assert [c["role"] for c in flat] == ["user", "model", "user"]
    assert "[I called the tool lookup" in flat[1]["parts"][0]["text"]
    assert "[Result of the tool fetch_page]\npage text" in [part.get("text") for part in flat[2]["parts"]]
    assert flat[2]["parts"][-1] == {"text": "Stop calling tools now."}


def test_request_body():
    setup()
    body = llm._build_body([{"role": "system", "content": "S"}, {"role": "user", "content": "hi"}], TOOLS)
    declaration = body["tools"][0]["functionDeclarations"][0]
    assert declaration["name"] == "fetch_page" and declaration["description"] == "Download a page."
    assert declaration["parameters"] == {"type": "OBJECT", "properties": {"url": {"type": "STRING", "description": "The URL"}}, "required": ["url"]}
    assert body["systemInstruction"] == {"parts": [{"text": "S"}]} and "generationConfig" not in body
    assert TOOLS[0]["function"]["parameters"]["type"] == "object"  # the agent's own tool list is not modified
    os.environ["GEMINI_TEMPERATURE"] = "0.4"  # ignored on purpose: Google ignores it on the newest models and plans to refuse it
    os.environ["GEMINI_THINKING_LEVEL"] = "low"
    assert llm._build_body([{"role": "user", "content": "x"}], None)["generationConfig"] == {"thinkingConfig": {"thinkingLevel": "low"}}
    os.environ.pop("GEMINI_TEMPERATURE"); os.environ.pop("GEMINI_THINKING_LEVEL")


def test_chat_round_trip_and_key_handling():
    fake = FakeGemini(lambda body, n: (200, {"candidates": [{"content": {"role": "model", "parts": [
        {"text": "thinking about it", "thought": True}, {"text": "Hello "}, {"text": "world"}]}}]}))
    setup(fake)
    try:
        reply = llm.gemini_chat([{"role": "system", "content": "S"}, {"role": "user", "content": "hi"}], TOOLS)
        assert reply == {"message": {"content": "Hello world"}}  # thought summaries are not shown to users
        request = fake.requests[0]
        assert request["path"] == "/v1beta/models/gemini-test:generateContent"
        assert request["key"] == TEST_KEY and TEST_KEY not in request["path"] and TEST_KEY not in json.dumps(request["body"])

        fake.respond = lambda body, n: (200, call_answer("fetch_page", {"url": "https://x.gov.dz"}, n))
        reply = llm.gemini_chat([{"role": "user", "content": "go"}], TOOLS)
        call = reply["message"]["tool_calls"][0]
        assert call["function"] == {"name": "fetch_page", "arguments": {"url": "https://x.gov.dz"}}
        assert call[llm.PART_KEY]["thoughtSignature"].startswith("SIG-")  # kept for the next request
        assert call[llm.MODEL_KEY] == "gemini-test" and llm.models_used == ["gemini-test"]
    finally:
        fake.stop()


def test_errors_are_readable_and_never_show_the_key():
    fake = FakeGemini()
    setup(fake)
    try:
        # wrong key
        os.environ["GEMINI_API_KEY"] = "AIzaWRONG_KEY_0123456789abcdefghijkl"
        message = fails(lambda: llm.gemini_chat([{"role": "user", "content": "x"}]), status=400, key_problem=True)
        assert "not valid" in message and "WRONG_KEY" not in message
        assert len(fake.requests) == 1  # a wrong key is not retried
        # no key at all
        os.environ.pop("GEMINI_API_KEY")
        assert "GEMINI_API_KEY is not set" in fails(lambda: llm.gemini_chat([{"role": "user", "content": "x"}]), key_problem=True)
        os.environ["GEMINI_API_KEY"] = TEST_KEY

        cases = [
            (lambda body, n: error_answer(404, "models/gemini-test is not found", state="NOT_FOUND"), "was not found", 404),
            (lambda body, n: error_answer(403, "Permission denied", state="PERMISSION_DENIED"), "permission denied", 403),
            (lambda body, n: error_answer(400, f"Bad thing, key={TEST_KEY}", state="INVALID_ARGUMENT"), "Gemini error 400", 400),
        ]
        for respond, expected, status in cases:
            fake.respond = respond
            message = fails(lambda: llm.gemini_chat([{"role": "user", "content": "x"}]), status=status)
            assert expected in message and TEST_KEY not in message, message

        # busy: waits as Google asks, then succeeds
        waits = []
        llm._sleep = waits.append
        fake.requests.clear()
        fake.respond = lambda body, n: error_answer(429, "slow down", "7s") if n == 1 else (200, text_answer("done"))
        assert llm.gemini_chat([{"role": "user", "content": "x"}])["message"]["content"] == "done"
        assert len(fake.requests) == 2 and waits == [7.5]

        # a server error is retried too
        fake.requests.clear()
        fake.respond = lambda body, n: error_answer(503, "overloaded", state="UNAVAILABLE") if n < 3 else (200, text_answer("finally"))
        assert llm.gemini_chat([{"role": "user", "content": "x"}])["message"]["content"] == "finally" and len(fake.requests) == 3

        # still busy after the retries, or asked to wait too long: a clear message, quickly
        fake.requests.clear()
        fake.respond = lambda body, n: error_answer(429, "quota", "2s")
        assert "is used up" in fails(lambda: llm.gemini_chat([{"role": "user", "content": "x"}]), status=429)
        assert len(fake.requests) == llm.MAX_RETRIES + 1
        fake.requests.clear()
        fake.respond = lambda body, n: error_answer(429, "daily quota", "3600s")
        fails(lambda: llm.gemini_chat([{"role": "user", "content": "x"}]), status=429)
        assert len(fake.requests) == 1  # it did not wait an hour

        # an answer with nothing in it
        fake.respond = lambda body, n: (200, {"promptFeedback": {"blockReason": "SAFETY"}})
        assert "SAFETY" in fails(lambda: llm.gemini_chat([{"role": "user", "content": "x"}]))
        fake.respond = lambda body, n: (200, {"candidates": [{"content": {"parts": []}, "finishReason": "MAX_TOKENS"}]})
        assert "MAX_TOKENS" in fails(lambda: llm.gemini_chat([{"role": "user", "content": "x"}]))
    finally:
        fake.stop()

    # the server is not there at all, and a server that is too slow
    os.environ["GEMINI_BASE_URL"] = "http://127.0.0.1:1/v1beta"
    assert "internet connection" in fails(lambda: llm.gemini_chat([{"role": "user", "content": "x"}]))
    import time
    slow = FakeGemini(lambda body, n: (time.sleep(1.5), (200, text_answer("late")))[1])
    setup(slow)
    os.environ["GEMINI_TIMEOUT"] = "0.3"
    try:
        assert "did not answer in time" in fails(lambda: llm.gemini_chat([{"role": "user", "content": "x"}]))
    finally:
        slow.stop()


def _model_of(fake):
    return fake.requests[-1]["path"].split("/models/")[1].split(":")[0]


def _models_asked(fake):
    return [request["path"].split("/models/")[1].split(":")[0] for request in fake.requests]


def test_failover_between_models():
    now = [0.0]
    fake = FakeGemini()
    setup(fake)
    llm._clock = lambda: now[0]
    os.environ["GEMINI_MODEL"] = "model-a"
    os.environ["GEMINI_FALLBACK_MODELS"] = "model-b, model-c ,model-a"
    ask = lambda: llm.gemini_chat([{"role": "user", "content": "x"}])["message"]["content"]
    try:
        assert llm.model_chain() == ["model-a", "model-b", "model-c"]  # spaces and duplicates are cleaned
        os.environ["GEMINI_FALLBACK_MODELS"] = ""
        assert llm.model_chain() == ["model-a"]  # an empty value means: no fallback
        os.environ["GEMINI_FALLBACK_MODELS"] = "model-b,model-c"

        busy = {"model-a"}
        fake.respond = lambda body, n: error_answer(503, "high demand", state="UNAVAILABLE") if _model_of(fake) in busy else (200, text_answer(f"answered by {_model_of(fake)}"))
        assert ask() == "answered by model-b"
        assert _models_asked(fake) == ["model-a", "model-a", "model-b"]  # one quick retry, then the next model
        assert llm.models_used == ["model-b"]

        fake.requests.clear()  # the failing model is skipped for a while...
        assert ask() == "answered by model-b" and _models_asked(fake) == ["model-b"]
        fake.requests.clear()
        now[0] = 61.0          # ...and tried again afterwards
        busy.clear()
        assert ask() == "answered by model-a" and _models_asked(fake) == ["model-a"]

        # asked to wait a long time (quota), or model not found: next model at once, no waiting
        for answer in (error_answer(429, "daily quota", "3600s"), error_answer(404, "no such model", state="NOT_FOUND")):
            llm._cooldown.clear()
            fake.requests.clear()
            fake.respond = lambda body, n, answer=answer: answer if _model_of(fake) == "model-a" else (200, text_answer("answered by b"))
            assert ask() == "answered by b" and _models_asked(fake) == ["model-a", "model-b"], _models_asked(fake)

        # everything is busy: every model is tried, the last one patiently, then a clear message
        llm._cooldown.clear()
        fake.requests.clear()
        fake.respond = lambda body, n: error_answer(503, "high demand", state="UNAVAILABLE")
        message = fails(lambda: ask())
        assert "All Gemini models are busy" in message and "model-a, model-b, model-c" in message
        assert _models_asked(fake) == ["model-a"] * 2 + ["model-b"] * 2 + ["model-c"] * (llm.MAX_RETRIES + 1)
        fake.requests.clear()
        fails(lambda: ask())  # all of them are cooling down: it still tries (better than refusing)
        assert len(fake.requests) > 0

        # a wrong key or a bad request is not a reason to switch model
        for answer in (error_answer(400, "API key not valid", state="INVALID_ARGUMENT"), error_answer(400, "bad request body", state="INVALID_ARGUMENT")):
            llm._cooldown.clear()
            fake.requests.clear()
            fake.respond = lambda body, n, answer=answer: answer
            fails(lambda: ask(), status=400)
            assert len(fake.requests) == 1
    finally:
        fake.stop()


def test_history_made_by_another_model_is_sent_as_plain_text():
    signed_call = {"functionCall": {"name": "fetch_page", "args": {"url": "u"}, "id": "id-S"}, "thoughtSignature": "SIG-S"}

    def calls(model):
        return [{"role": "user", "content": "q"},
                {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "fetch_page", "arguments": {"url": "u"}}, llm.PART_KEY: signed_call, llm.MODEL_KEY: model}]},
                {"role": "tool", "tool_name": "fetch_page", "content": "page text"}]

    def has_native(body):
        return any("functionCall" in p or "functionResponse" in p for c in body["contents"] for p in c["parts"])

    same = llm._build_body(calls("model-a"), TOOLS, model="model-a")
    other = llm._build_body(calls("model-a"), TOOLS, model="model-b")
    assert has_native(same) and not has_native(other)
    assert other["tools"] == same["tools"]  # the model can still call tools, only the past becomes text
    assert check_conversation(same["contents"]) == []
    assert any("[Result of the tool fetch_page]" in p.get("text", "") for c in other["contents"] for p in c["parts"])
    assert has_native(llm._build_body(calls(None), TOOLS, model="model-b"))  # calls with no recorded model stay native


def test_extraction_uses_the_schema_and_falls_back_safely():
    schema = {"type": "object", "properties": {"title": {"anyOf": [{"type": "string"}, {"type": "null"}]}}, "$defs": {}}
    fake = FakeGemini(lambda body, n: (200, text_answer('{"title": "Passeport"}')))
    setup(fake)
    try:
        assert llm.gemini_extract([{"role": "system", "content": "S"}, {"role": "user", "content": "page"}], schema) == '{"title": "Passeport"}'
        config = fake.requests[0]["body"]["generationConfig"]
        assert config == {"responseMimeType": "application/json", "responseJsonSchema": schema}
        assert "tools" not in fake.requests[0]["body"]

        # Gemini refuses the schema: one more try without it
        fake.requests.clear()
        fake.respond = lambda body, n: error_answer(400, "Unsupported schema", state="INVALID_ARGUMENT") if "responseJsonSchema" in body.get("generationConfig", {}) else (200, text_answer("{}"))
        assert llm.gemini_extract([{"role": "user", "content": "page"}], schema) == "{}"
        assert ["responseJsonSchema" in r["body"]["generationConfig"] for r in fake.requests] == [True, False]

        # a wrong key is NOT a schema problem: no second try
        fake.requests.clear()
        os.environ["GEMINI_API_KEY"] = "AIzaWRONG_KEY_0123456789abcdefghijkl"
        fails(lambda: llm.gemini_extract([{"role": "user", "content": "page"}], schema), key_problem=True)
        assert len(fake.requests) == 1
    finally:
        fake.stop()


def test_redaction():
    os.environ["GEMINI_API_KEY"] = "my-custom-secret-key"
    assert llm._redact("oops my-custom-secret-key and AIza0123456789abcdefghijklmnopqrstuvwx") == "oops [key removed] and [key removed]"


if __name__ == "__main__":
    test_env_file_and_provider_choice()
    test_conversation_conversion_keeps_signatures_ids_and_grouping()
    test_request_body()
    test_chat_round_trip_and_key_handling()
    test_errors_are_readable_and_never_show_the_key()
    test_failover_between_models()
    test_history_made_by_another_model_is_sent_as_plain_text()
    test_extraction_uses_the_schema_and_falls_back_safely()
    test_redaction()
    print("All Gemini adapter tests passed.")
