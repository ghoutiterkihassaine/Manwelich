"""Ask the local LLM to turn page text into a validated Procedure.

Flow: split long text into chunks -> ask the model about each chunk -> validate with
Pydantic -> merge the chunk results -> check the result against the page (verifier.py).
"""
import json
import os
import re

import httpx
from pydantic import ValidationError

import llm
import router
from chunker import merge_procedures, split_text
from schema import Procedure
from verifier import verify_procedure

# Same environment variables as agent_tools.py, so one setting changes the model everywhere.
OLLAMA_CHAT_URL = os.environ.get("OLLAMA_CHAT_URL", "http://localhost:11434/api/chat")
MODEL = llm.model_name()  # chosen in llm.py: the Gemini model, or the Ollama model from `ollama list`
NUM_CTX = int(os.environ.get("MANWELICH_NUM_CTX", "16384"))
KEEP_ALIVE = os.environ.get("MANWELICH_KEEP_ALIVE", "30m")
OLLAMA_TIMEOUT = float(os.environ.get("MANWELICH_TIMEOUT", "300"))
CHUNK_CHARS = 6000  # small models extract better from shorter text

SYSTEM_PROMPT = (
    "You extract Algerian administrative procedure information from the text of an official web page.\n"
    "The text may be only one part of a longer page, so it is normal for many fields to be empty.\n"
    "Rules:\n"
    "- Use ONLY information written in the text. Never use your own knowledge.\n"
    "- If a field is not in the text, use null (or an empty list). Never guess.\n"
    "- Keep document names in the original language of the text. Do not translate.\n"
    "- For every required document, copy into source_quote the exact sentence or line of the text "
    "that mentions it, word for word.\n"
    "- Only write a URL in online_link if that exact URL is written in the text.\n"
    "- Put exceptions (minors, renewal, lost or stolen documents, residents abroad) in special_cases.\n"
    "- Reply with ONLY a JSON object that matches this schema, with no explanation:\n"
    + json.dumps(Procedure.model_json_schema(), ensure_ascii=False)
)


def _clean(raw: str) -> str:
    raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL)  # Qwen thinking text
    raw = raw.strip().removeprefix("```json").removeprefix("```").removesuffix("```")
    return raw.strip()


def _call_model(messages: list[dict], structured: bool = True) -> str:
    """One call to Ollama's native /api/chat.

    The native endpoint is used (not /v1) because only it lets us set num_ctx: the /v1 endpoint
    keeps a 4096-token window, which silently cuts long pages. With structured=True, Ollama
    forces the answer to follow our JSON schema while it writes.

    With Gemini selected (see llm.py), the same question is sent to Google instead.
    """
    if router.selected() != "ollama":
        return router.extract(messages, Procedure.model_json_schema() if structured else None)
    payload = {
        "model": router.ollama_model(),
        "messages": messages,
        "stream": False,
        "think": False,  # hidden reasoning makes CPU answers many times slower
        "keep_alive": KEEP_ALIVE,
        "format": Procedure.model_json_schema() if structured else "json",
        "options": {"num_ctx": NUM_CTX, "temperature": 0},  # temperature 0: we want facts
    }
    response = httpx.post(router.ollama_url(), json=payload, timeout=OLLAMA_TIMEOUT)
    response.raise_for_status()
    return response.json()["message"].get("content") or ""


def _ask(messages: list[dict]) -> str:
    """Ask with the schema enforced; if this Ollama/model rejects it, fall back to plain JSON mode."""
    try:
        return _call_model(messages, structured=True)
    except httpx.HTTPStatusError as error:
        if error.response.status_code not in (400, 500):
            raise  # for example 404: the model name is wrong
        print("  (schema mode refused by Ollama, using plain JSON mode)")
        return _call_model(messages, structured=False)


def _extract_chunk(chunk: str, retries: int) -> Procedure | None:
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": chunk},
    ]
    for attempt in range(retries + 1):
        raw = _clean(_ask(messages))
        try:
            return Procedure.model_validate_json(raw)  # Pydantic checks the structure
        except ValidationError as error:
            print(f"  Attempt {attempt + 1}: invalid output, asking the model to fix it...")
            messages += [
                {"role": "assistant", "content": raw},
                {"role": "user", "content": f"Invalid JSON: {error}. Reply again with ONLY valid JSON."},
            ]
    return None


def extract_with_report(page_text: str, retries: int = 2) -> tuple[Procedure | None, list[str]]:
    """Extract a Procedure from a whole page. Returns (procedure or None, warnings for the reviewer)."""
    chunks = split_text(page_text, CHUNK_CHARS)
    parts: list[Procedure] = []
    warnings: list[str] = []

    for number, chunk in enumerate(chunks, start=1):
        if len(chunks) > 1:
            print(f"  Reading part {number} of {len(chunks)}...")
        part = _extract_chunk(chunk, retries)
        if part is None:
            warnings.append(f"Part {number} of {len(chunks)} could not be extracted (invalid model output)")
        else:
            parts.append(part)

    if not parts:
        return None, warnings

    procedure, merge_warnings = merge_procedures(parts)
    warnings += merge_warnings
    warnings += verify_procedure(procedure, page_text)
    return procedure, warnings


def extract_procedure(page_text: str, retries: int = 2) -> Procedure | None:
    """Same as before: just the Procedure, without the warnings."""
    return extract_with_report(page_text, retries)[0]
