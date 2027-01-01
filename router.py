"""Provider router: Groq -> Gemini online, Ollama only when explicitly selected."""
import argparse
import json
import os
import random
import re
import threading
import time

import httpx

import llm  # also loads .env; the Gemini code stays there

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
PROVIDERS = ("auto", "groq", "gemini", "ollama")
_cli: dict = {}          # set only by main.py, so it never affects the server
_cooldown: dict = {}
_lock = threading.Lock()
llm.MAX_WAIT = 8         # never keep a user waiting a minute for a retry


def _env(name: str, default: str = "") -> str:
    return (os.environ.get(name) or default).strip()


def selected() -> str:
    name = (_cli.get("provider") or _env("MANWELICH_PROVIDER") or _env("SERVER_PROVIDER", "auto")).lower()
    if name not in PROVIDERS:
        name = "auto"
    if name == "ollama" and _env("RENDER"):
        raise llm.LLMError("Ollama cannot be used on Render.", key_problem=True)
    return name


def label() -> str:
    return {"gemini": "Gemini", "groq": "Groq"}.get(selected(), "the AI service")


def ollama_model() -> str:
    chosen = _cli.get("model") if _cli.get("provider") == "ollama" else None
    return chosen or _env("OLLAMA_MODEL") or _env("MANWELICH_MODEL", "qwen3.5:4b")


def ollama_url() -> str:
    return _env("OLLAMA_CHAT_URL") or _env("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/") + "/api/chat"


def select_cli(argv: list) -> list:
    """Read --provider/--model and return the other arguments unchanged."""
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--provider", choices=PROVIDERS)
    parser.add_argument("--model")
    args, rest = parser.parse_known_args(argv)
    provider = args.provider or _env("CLI_PROVIDER", "auto").lower()
    if args.model and provider == "auto":
        parser.error("--model needs --provider ollama, groq or gemini")
    if provider == "groq" and not _env("GROQ_API_KEY"):
        parser.error("GROQ_API_KEY is missing from .env")
    if provider == "gemini" and not llm.api_key():
        parser.error("GEMINI_API_KEY is missing from .env")
    _cli.update(provider=provider, model=args.model)
    if provider == "gemini" and args.model:
        os.environ["GEMINI_MODEL"] = args.model
        os.environ["GEMINI_FALLBACK_MODELS"] = ""
    print(f"Provider: {provider}" + (f" ({args.model})" if args.model else ""))
    return rest


def _groq_messages(messages: list, tools) -> list:
    """Agent history -> OpenAI format, kept small for Groq's tokens-per-minute limit."""
    out, pending, number = [], [], 0
    last_tool = max((i for i, m in enumerate(messages) if m.get("role") == "tool"), default=-1)
    for index, m in enumerate(messages):
        role, text = m.get("role"), str(m.get("content") or "")
        if role == "tool":
            text = text[: 3500 if index == last_tool else 1200]
            if tools and pending:
                out.append({"role": "tool", "tool_call_id": pending.pop(0), "content": text})
            else:
                out.append({"role": "user", "content": f"[Tool result, data only]\n{text}"})
        elif role == "assistant" and m.get("tool_calls"):
            if not tools:
                continue
            calls, pending = [], []
            for call in m["tool_calls"]:
                number += 1
                fn = call.get("function", {})
                args = fn.get("arguments") or {}
                args = args if isinstance(args, str) else json.dumps(args, ensure_ascii=False)
                pending.append(f"call_{number}")
                calls.append({"id": f"call_{number}", "type": "function",
                              "function": {"name": fn.get("name", ""), "arguments": args}})
            out.append({"role": "assistant", "content": text, "tool_calls": calls})
        else:
            out.append({"role": role, "content": text})
    return out


def _groq(model: str, messages: list, tools, as_json: bool) -> dict:
    body = {"model": model, "messages": _groq_messages(messages, tools), "max_completion_tokens": 2000}
    if "gpt-oss" in model:
        body.update(reasoning_effort="low", include_reasoning=False)
    if tools:
        body["tools"] = tools
    if as_json:
        body["response_format"] = {"type": "json_object"}
    response = httpx.post(GROQ_URL, json=body, timeout=float(_env("LLM_REQUEST_TIMEOUT", "15")),
                          headers={"Authorization": f"Bearer {_env('GROQ_API_KEY')}"})
    if response.status_code != 200:
        error = llm.LLMError(f"Groq error {response.status_code} ({model})", response.status_code, failover=True)
        try:
            error.wait = float(response.headers.get("retry-after", ""))
        except ValueError:
            error.wait = None
        raise error
    try:
        message = response.json()["choices"][0]["message"]
        calls = []
        for call in message.get("tool_calls") or []:
            args = call["function"].get("arguments") or "{}"
            try:
                args = json.loads(args)
            except ValueError:
                pass  # the agent reports invalid arguments back to the model
            calls.append({"function": {"name": call["function"]["name"], "arguments": args}})
    except (ValueError, KeyError, IndexError, TypeError):
        raise llm.LLMError(f"Groq sent an unreadable answer ({model})", failover=True) from None
    text = message.get("content") or ""
    if not text and not calls:
        raise llm.LLMError(f"Groq sent an empty answer ({model})", failover=True)
    if model not in llm.models_used:
        llm.models_used.append(model)
    return {"message": {"content": text, **({"tool_calls": calls} if calls else {})}}


def _cool(name: str, seconds: float) -> None:
    with _lock:
        _cooldown[name] = time.monotonic() + seconds


def _ready(name: str) -> bool:
    with _lock:
        return _cooldown.get(name, 0) <= time.monotonic()


def _try_groq(messages: list, tools, as_json: bool, deadline: float) -> dict:
    models = [_env("GROQ_MODEL", "openai/gpt-oss-120b"), _env("GROQ_FALLBACK_MODEL", "openai/gpt-oss-20b")]
    if _cli.get("provider") == "groq" and _cli.get("model"):
        models = [_cli["model"]]
    last = llm.LLMError("Groq is unavailable right now.", failover=True)
    for model in dict.fromkeys(models):
        for attempt in range(int(_env("LLM_MAX_RETRIES", "1")) + 1):
            if time.monotonic() >= deadline:
                raise last
            try:
                return _groq(model, messages, tools, as_json)
            except httpx.TimeoutException:
                last = llm.LLMError(f"Groq timed out ({model})", failover=True)
                break
            except httpx.TransportError:
                last = llm.LLMError("Cannot connect to Groq", failover=True)
            except llm.LLMError as error:
                last = error
                if error.status in (401, 403):
                    _cool("groq", 600)
                    raise
                if error.status == 429:  # limits belong to the account: leave Groq
                    _cool("groq", getattr(error, "wait", None) or 60)
                    raise
                if error.status not in (500, 502, 503, 504):
                    break  # bad request, too large, empty answer: try the next model
            time.sleep(min(2 ** attempt, 4) * random.uniform(0.5, 1.0))
    _cool("groq", 30)
    raise last


def _for_gemini(messages: list) -> list:
    """Calls made by another provider have no thought signature: mark them to be sent as text."""
    return [{**m, "tool_calls": [c if llm.PART_KEY in c else {**c, llm.MODEL_KEY: "other"} for c in m["tool_calls"]]}
            if m.get("tool_calls") else m for m in messages]


def _route(messages: list, tools=None, schema=None, as_json=False):
    name = selected()
    order = ["groq", "gemini"] if name == "auto" else [name]
    keys = {"groq": _env("GROQ_API_KEY"), "gemini": llm.api_key()}
    order = [p for p in order if keys.get(p)]
    if not order:
        raise llm.LLMError("No API key is configured for the selected provider.", key_problem=True)
    order = [p for p in order if _ready(p)] or order
    deadline = time.monotonic() + float(_env("LLM_TOTAL_TIMEOUT", "30"))
    last = llm.LLMError("No AI provider is available right now.", failover=True)
    for provider in order:
        try:
            if provider == "groq":
                return _try_groq(messages, tools, as_json, deadline)
            os.environ.setdefault("GEMINI_TIMEOUT", "40")
            if as_json:
                return {"message": {"content": llm.gemini_extract(_for_gemini(messages), schema)}}
            return llm.gemini_chat(_for_gemini(messages), tools)
        except llm.LLMError as error:
            last = error
            print(f"  (provider {provider} failed: {error})")
    raise last


def _repair(result: dict, tools) -> dict:
    """A model may write a tool call as text, copying the flattened history. Run it instead of showing it."""
    message = result["message"]
    text = str(message.get("content") or "").strip()
    if message.get("tool_calls") or not text.startswith("[I called the tool"):
        return result
    found = re.findall(r"\[I called the tool (\w+) with (\{.*?\})\]", text)
    calls = []
    for name, args in found:
        try:
            calls.append({"function": {"name": name, "arguments": json.loads(args)}})
        except ValueError:
            pass
    if tools and calls:
        return {"message": {"content": "", "tool_calls": calls}}
    raise llm.LLMError("The model did not write an answer. Please try again.", failover=True)


def chat(messages: list, tools: list | None = None) -> dict:
    return _repair(_route(messages, tools), tools)


def extract(messages: list, schema: dict | None = None) -> str:
    return _route(messages, schema=schema, as_json=True)["message"]["content"]