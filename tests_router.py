"""Offline tests for router.py (all API calls are fake). Run: uv run tests_router.py"""
import os
from concurrent.futures import ThreadPoolExecutor

import httpx

import llm
import router

MSG = [{"role": "user", "content": "q"}]


def setup(*statuses):
    for name in ("MANWELICH_PROVIDER", "SERVER_PROVIDER", "RENDER", "GOOGLE_API_KEY", "GROQ_MODEL", "GROQ_FALLBACK_MODEL"):
        os.environ.pop(name, None)
    os.environ.update(GROQ_API_KEY="k", GEMINI_API_KEY="k", LLM_MAX_RETRIES="0")
    router._cli.clear()
    router._cooldown.clear()
    seen, queue = [], list(statuses)

    def post(url, json=None, **kwargs):
        seen.append(json.get("model"))
        status = queue.pop(0) if queue else 200
        if status == "timeout":
            raise httpx.ReadTimeout("slow")
        return httpx.Response(status, json={"choices": [{"message": {"content": "groq"}}]})

    router.httpx.post = post
    llm.gemini_chat = lambda m, t=None: {"message": {"content": "gemini"}}
    llm.gemini_extract = lambda m, s=None: '{"a": 1}'
    return seen


def ask():
    return router.chat(MSG)["message"]["content"]


def main():
    seen = setup()
    assert ask() == "groq" and seen == ["openai/gpt-oss-120b"]
    seen = setup(503)
    assert ask() == "groq" and seen[-1] == "openai/gpt-oss-20b"
    for status, calls in ((429, 1), (401, 1), ("timeout", 2)):
        seen = setup(status, status)
        assert ask() == "gemini" and len(seen) == calls, (status, seen)
    setup(429)
    assert router.extract(MSG) == '{"a": 1}'
    setup(429)

    def down(m, t=None):
        raise llm.LLMError("503", 503, failover=True)

    llm.gemini_chat = down
    try:
        ask()
        raise AssertionError("expected an error")
    except llm.LLMError:
        pass
    seen = setup()
    os.environ["SERVER_PROVIDER"] = "auto"
    assert router.select_cli(["--provider", "ollama", "--model", "m", "--ar"]) == ["--ar"]
    assert router.selected() == "ollama" and router.ollama_model() == "m" and seen == []
    setup()
    os.environ.update(RENDER="true", SERVER_PROVIDER="ollama")
    try:
        router.selected()
        raise AssertionError("Ollama must be refused on Render")
    except llm.LLMError:
        pass
    setup()
    with ThreadPoolExecutor(8) as pool:
        assert set(pool.map(lambda _: ask(), range(40))) == {"groq"}
    history = MSG + [{"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "t", "arguments": {}}}]},
                     {"role": "tool", "content": "r"}]
    out = router._groq_messages(history, [{}])
    assert out[1]["tool_calls"][0]["id"] == out[2]["tool_call_id"]
    assert router._for_gemini(history)[1]["tool_calls"][0][llm.MODEL_KEY] == "other"
    print("All router tests passed.")


if __name__ == "__main__":
    main()
