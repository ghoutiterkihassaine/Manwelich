"""Which AI model answers: Gemini (Google AI API) or Ollama (local)?

Everything about Gemini lives in this file, so the rest of the project barely changes.

Setup (once):
  1. Create a key in Google AI Studio (https://aistudio.google.com/apikey).
  2. Put it in a file named .env, next to this file:        GEMINI_API_KEY=your-key-here
  3. Check it:                                               uv run llm.py

.env is private to your computer: it is listed in .gitignore and must NEVER be committed, sent in a
chat, or put inside the mobile app. Only the Python server talks to Google; the app talks to the server.

Settings (environment variables or .env):
  GEMINI_API_KEY          the key (GOOGLE_API_KEY also works)
  GEMINI_MODEL            the model tried first, default gemini-3.8-flash (exact names: see AI Studio)
  GEMINI_FALLBACK_MODELS  models tried, in this order, when the first is busy or out of quota
                          (default gemini-3.6-flash,gemini-3.5-flash-lite; an empty value means none)
  MANWELICH_PROVIDER      "gemini" or "ollama". If empty: Gemini when a key exists, otherwise Ollama
  GEMINI_THINKING_LEVEL   optional, for example "low" (only if your models support it)
  GEMINI_TIMEOUT          seconds to wait for one answer (default 60)
  GEMINI_BASE_URL         only for tests

Reliability: when a model answers "busy" (503), "quota" (429) or does not answer, the next model is
tried at once, and the failing model is skipped for COOLDOWN_SECONDS. No setting makes a free key
100% reliable: for a real launch use a paid key too (see the notes the assistant gave you).

Owner: B (Extractor).
"""
import copy
import json
import os
import re
import sys
import time
from pathlib import Path

import httpx

ENV_FILE = Path(__file__).resolve().parent / ".env"
DEFAULT_GEMINI_MODEL = "gemini-3.6-flash"
DEFAULT_FALLBACK_MODELS = "gemini-3.8-flash,gemini-3.5-flash-lite"
DEFAULT_OLLAMA_MODEL = "qwen3.5:4b"
MAX_RETRIES = 2          # extra tries on the LAST model when Google says "busy"
MAX_WAIT = 65            # never wait longer than this many seconds for a retry on the last model
FAST_RETRIES = 1         # extra tries on a model that has another model behind it
FAST_WAIT = 8            # ...and only for short waits: otherwise switch model at once
COOLDOWN_SECONDS = 60    # a model that just failed is skipped for this long
PART_KEY = "_gemini_part"    # where a tool call keeps Gemini's original part (it holds the thought signature)
MODEL_KEY = "_gemini_model"  # which model produced that part (a signature is only valid for its own model)

_cooldown: dict[str, float] = {}   # model -> time until which it is skipped
_clock = time.monotonic            # replaced in tests
models_used: list[str] = []        # models that answered since the last clear(): the extractor saves them


def _load_env_file(path: Path = ENV_FILE) -> None:
    """Read KEY=value lines of .env into the environment (a variable that is already set wins)."""
    try:
        text = path.read_text(encoding="utf-8-sig")  # utf-8-sig: Windows Notepad adds an invisible mark
    except OSError:
        return
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, _, value = line.partition("=")
        name = name.strip().removeprefix("export ").strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        elif " #" in value:
            value = value.split(" #", 1)[0].strip()
        if name and name not in os.environ:
            os.environ[name] = value


_load_env_file()


class LLMError(Exception):
    """A readable problem with the AI service. The message never contains the API key."""

    def __init__(self, message: str, status: int | None = None, key_problem: bool = False,
                 failover: bool = False) -> None:
        super().__init__(message)
        self.status = status
        self.key_problem = key_problem
        self.failover = failover  # True: another model may well answer this


def api_key() -> str:
    return (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip()


def provider() -> str:
    chosen = (os.environ.get("MANWELICH_PROVIDER") or "").strip().lower()
    if chosen in {"gemini", "ollama"}:
        return chosen
    return "gemini" if api_key() else "ollama"


def use_gemini() -> bool:
    return provider() == "gemini"


def model_name() -> str:
    if use_gemini():
        return os.environ.get("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL
    return os.environ.get("MANWELICH_MODEL") or DEFAULT_OLLAMA_MODEL


def model_chain() -> list[str]:
    """The Gemini models to try, in order: the main one, then the fallbacks."""
    fallbacks = os.environ.get("GEMINI_FALLBACK_MODELS")
    if fallbacks is None:
        fallbacks = DEFAULT_FALLBACK_MODELS
    chain: list[str] = []
    for name in [model_name(), *fallbacks.split(",")]:
        name = name.strip()
        if name and name not in chain:
            chain.append(name)
    return chain


def _candidates() -> list[str]:
    """The chain without the models that failed a moment ago (if all failed, try them all)."""
    now = _clock()
    chain = model_chain()
    ready = [name for name in chain if _cooldown.get(name, 0) <= now]
    return ready or chain


def _redact(text: str) -> str:
    """Remove anything that looks like an API key from a text before it is shown or logged."""
    key = api_key()
    if key:
        text = text.replace(key, "[key removed]")
    return re.sub(r"AIza[0-9A-Za-z_\-]{20,}", "[key removed]", text)


# ---------------------------------------------------------------- conversation -> Gemini format

def _upper_types(node):
    """Gemini's function schemas use upper-case type names (STRING, OBJECT...)."""
    if isinstance(node, dict):
        return {k: (v.upper() if k == "type" and isinstance(v, str) else _upper_types(v)) for k, v in node.items()}
    if isinstance(node, list):
        return [_upper_types(item) for item in node]
    return node


def _convert(messages: list[dict], native_tools: bool, model: str | None = None) -> tuple[str, list[dict]]:
    """The agent's messages (Ollama style) -> (system text, Gemini contents).

    With native_tools=True the tool calls and results become real functionCall / functionResponse
    parts, and the original call part (with its thought signature) is sent back unchanged.
    With native_tools=False (no tools declared) they become plain text.
    The same happens if some earlier call was made by ANOTHER model than `model`: a thought
    signature is only valid for the model that created it, so the history is sent as plain text.
    """
    if native_tools and model is not None:
        for message in messages:
            for call in message.get("tool_calls") or []:
                if call.get(MODEL_KEY) not in (None, model):
                    native_tools = False

    system_parts: list[str] = []
    contents: list[dict] = []
    pending: list[dict] = []  # function calls of the last assistant turn that still wait for their result

    def add(role: str, parts: list[dict]) -> None:
        if contents and contents[-1]["role"] == role:  # Gemini wants alternating turns: join neighbours
            contents[-1]["parts"].extend(parts)
        else:
            contents.append({"role": role, "parts": list(parts)})

    for message in messages:
        role = message.get("role")
        text = str(message.get("content") or "")
        if role == "system":
            if text:
                system_parts.append(text)
        elif role == "user":
            add("user", [{"text": text}])
        elif role == "assistant":
            parts: list[dict] = [{"text": text}] if text else []
            pending = []
            for call in message.get("tool_calls") or []:
                function = call.get("function") or {}
                name = str(function.get("name", ""))
                args = function.get("arguments") or {}
                if isinstance(args, str):
                    try:
                        args = json.loads(args or "{}")
                    except ValueError:
                        args = {}
                if native_tools:
                    part = copy.deepcopy(call.get(PART_KEY)) or {"functionCall": {"name": name, "args": args}}
                    parts.append(part)
                    pending.append(part["functionCall"])
                else:
                    parts.append({"text": f"[I called the tool {name} with {json.dumps(args, ensure_ascii=False)}]"})
            if parts:
                add("model", parts)
        elif role == "tool":
            name = str(message.get("tool_name") or "")
            if native_tools:
                call = pending.pop(0) if pending else {"name": name}
                response = {"name": call.get("name") or name, "response": {"result": text}}
                if call.get("id"):
                    response["id"] = call["id"]  # Google asks for the exact id of the call
                add("user", [{"functionResponse": response}])
            else:
                add("user", [{"text": f"[Result of the tool {name}]\n{text}"}])
    return "\n\n".join(system_parts), contents


def _build_body(messages: list[dict], tools: list[dict] | None, generation: dict | None = None,
                model: str | None = None) -> dict:
    system, contents = _convert(messages, native_tools=bool(tools), model=model)
    body: dict = {"contents": contents}
    if system:
        body["systemInstruction"] = {"parts": [{"text": system}]}
    if tools:
        declarations = []
        for tool in tools:
            function = tool.get("function") or {}
            declarations.append({
                "name": function.get("name", ""),
                "description": function.get("description", ""),
                "parameters": _upper_types(function.get("parameters") or {"type": "object", "properties": {}}),
            })
        body["tools"] = [{"functionDeclarations": declarations}]

    config = dict(generation or {})
    # No temperature setting on purpose: Google ignores it on the newest models and plans to refuse it.
    if os.environ.get("GEMINI_THINKING_LEVEL"):
        config["thinkingConfig"] = {"thinkingLevel": os.environ["GEMINI_THINKING_LEVEL"]}
    if config:
        body["generationConfig"] = config
    return body


# ---------------------------------------------------------------- talking to Google

_sleep = time.sleep  # replaced in tests


def _retry_delay(response: httpx.Response) -> float | None:
    """How many seconds Google asks us to wait, if it says so."""
    try:
        for detail in response.json().get("error", {}).get("details", []):
            if str(detail.get("@type", "")).endswith("RetryInfo"):
                return float(str(detail.get("retryDelay", "")).rstrip("s"))
    except (ValueError, AttributeError):
        pass
    try:
        return float(response.headers.get("Retry-After", ""))
    except ValueError:
        return None


def _error_from(response: httpx.Response, model: str) -> LLMError:
    status = response.status_code
    try:
        message = str(response.json().get("error", {}).get("message", ""))
    except (ValueError, AttributeError):
        message = response.text[:200]
    message = _redact(message)
    if status in (400, 401, 403) and ("api key" in message.lower() or "api_key" in message.lower()):
        return LLMError("The Gemini API key is not valid. Check GEMINI_API_KEY in your .env file.", status, key_problem=True)
    if status in (401, 403):
        return LLMError("Gemini refused the request (permission denied). Check that your key can use the Gemini API.", status, key_problem=True)
    if status == 404:
        return LLMError(f"The model '{model}' was not found. Check GEMINI_MODEL: AI Studio lists the exact names.", status, failover=True)
    if status == 429:
        return LLMError(f"The Gemini quota of '{model}' is used up for now (free tier limit).", status, failover=True)
    return LLMError(f"Gemini error {status}: {message[:300] or 'no details'}", status, failover=status in (500, 502, 503, 504))


def _post(body: dict, model: str, patient: bool = True) -> dict:
    """One request to one model. patient=False is for a model that has another model behind it:
    it gives up quickly so that the next model can answer."""
    key = api_key()
    if not key:
        raise LLMError("GEMINI_API_KEY is not set. Put it in your .env file (see llm.py).", key_problem=True)
    base = os.environ.get("GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
    url = f"{base}/models/{model}:generateContent"
    headers = {"x-goog-api-key": key, "Content-Type": "application/json"}  # the key goes in a header, never in the URL
    timeout = float(os.environ.get("GEMINI_TIMEOUT", "60"))
    retries = MAX_RETRIES if patient else FAST_RETRIES
    longest_wait = MAX_WAIT if patient else FAST_WAIT

    for attempt in range(retries + 1):
        try:
            response = httpx.post(url, json=body, headers=headers, timeout=timeout)
        except httpx.TimeoutException:
            raise LLMError("Gemini did not answer in time. Try again.", failover=True) from None
        except httpx.TransportError:
            if attempt < retries:
                _sleep(2)
                continue
            raise LLMError("Could not reach the Gemini service. Check the internet connection.", failover=True) from None

        if response.status_code == 200:
            return response.json()
        if response.status_code in (429, 500, 502, 503, 504) and attempt < retries:
            delay = _retry_delay(response)
            if delay is None:
                delay = 2.0 * (attempt + 1)
            if delay <= longest_wait:
                print(f"  (Gemini is busy, waiting {delay:.0f} s...)", file=sys.stderr)
                _sleep(delay + 0.5)
                continue
        raise _error_from(response, model)
    raise LLMError("Gemini did not answer.", failover=True)  # not reachable, keeps the type checker calm


def _parse(data: dict, model: str | None = None) -> dict:
    """Gemini's answer -> the shape the agent already understands: {"message": {content, tool_calls}}."""
    candidates = data.get("candidates") or []
    if not candidates:
        reason = (data.get("promptFeedback") or {}).get("blockReason")
        raise LLMError(f"Gemini returned no answer ({reason or 'empty response'}).")
    candidate = candidates[0]
    parts = (candidate.get("content") or {}).get("parts") or []
    text = "".join(part["text"] for part in parts if part.get("text") and not part.get("thought"))
    calls = []
    for part in parts:
        call = part.get("functionCall")
        if call:
            calls.append({
                "function": {"name": call.get("name", ""), "arguments": call.get("args") or {}},
                PART_KEY: part,    # keep the original part: it carries the thought signature
                MODEL_KEY: model,  # ...which is only valid for the model that made it
            })
    if not text and not calls:
        raise LLMError(f"Gemini returned an empty answer (reason: {candidate.get('finishReason', 'unknown')}).")
    message: dict = {"content": text}
    if calls:
        message["tool_calls"] = calls
    return {"message": message}


def _run(build, model_hint: str | None = None) -> dict:
    """Ask the models of the chain one after the other until one answers.

    build(model) returns the request body for that model. Only "busy", "quota", "not found" and
    "no answer" move on to the next model: a wrong key or a bad request stops at once.
    """
    names = _candidates()
    last_error: LLMError | None = None
    for index, model in enumerate(names):
        last = index == len(names) - 1
        try:
            data = _post(build(model), model, patient=last)
            parsed = _parse(data, model)
            if model not in models_used:
                models_used.append(model)
            return parsed
        except LLMError as error:
            if not error.failover:
                raise
            _cooldown[model] = _clock() + COOLDOWN_SECONDS
            last_error = error
            if not last:
                print(f"  ({model}: {error} Trying {names[index + 1]}...)", file=sys.stderr)
    assert last_error is not None
    if len(names) == 1:
        raise last_error
    raise LLMError(
        f"All Gemini models are busy or out of quota right now ({', '.join(names)}). Please try again in a minute.",
        status=last_error.status,
    )


def gemini_chat(messages: list[dict], tools: list[dict] | None = None) -> dict:
    """Same input and output as the agent's Ollama call, but answered by Gemini."""
    fast = {"thinkingConfig": {"thinkingLevel": "low"}}
    return _run(lambda model: _build_body(messages, tools, fast, model=model))

def gemini_extract(messages: list[dict], schema: dict | None = None) -> str:
    """Ask Gemini for a JSON answer (used by the extractor). Returns the JSON text."""
    config: dict = {"responseMimeType": "application/json"}
    if schema:
        config["responseJsonSchema"] = schema
    try:
        result = _run(lambda model: _build_body(messages, None, config, model))
    except LLMError as error:
        if not (schema and error.status == 400 and not error.key_problem):
            raise
        print("  (schema mode refused by Gemini, using plain JSON mode)")
        result = _run(lambda model: _build_body(messages, None, {"responseMimeType": "application/json"}, model))
    return result["message"]["content"]


def main() -> None:
    """uv run llm.py : shows the settings and sends one tiny test question."""
    print(f"provider: {provider()}")
    print(f"model:    {model_name()}")
    if use_gemini():
        print(f"fallback: {', '.join(model_chain()[1:]) or '(none)'}")
    if not use_gemini():
        print("Gemini is not selected: no GEMINI_API_KEY was found (and MANWELICH_PROVIDER is not 'gemini').")
        return
    print(f"key:      {'found (not shown)' if api_key() else 'MISSING'}")
    try:
        reply = gemini_chat([{"role": "user", "content": "Reply with the single word: OK"}])
        print("Gemini answered:", reply["message"]["content"].strip(), f"(by {', '.join(models_used)})")
    except LLMError as error:
        print("PROBLEM:", error)
        sys.exit(1)


if __name__ == "__main__":
    main()
